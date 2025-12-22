# server/services/mission_auto.py

from __future__ import annotations

import math
import time
from sqlalchemy.orm import Session

from models.location_event import LocationEvent
from models.drone_mission import DroneMission

# "구해줘" 라고 판단할 최소 확률
HELP_THRESHOLD = 0.90

# 안전장치
DEDUP_WINDOW_SEC = 15        # 최근 15초 내 중복 방지
DEDUP_RADIUS_M = 8.0         # 8m 이내면 같은 이벤트로 보고 중복 미션 생성 금지

# 너무 이상한 좌표 방지
KOR_LAT_MIN, KOR_LAT_MAX = 30.0, 40.0
KOR_LON_MIN, KOR_LON_MAX = 120.0, 132.0

#센서 노드별 고정 위경도 좌표(TDOA 실패 시 대비용)
SENSORS_WGS84 = {
    "NODE_A": (37.560689, 127.210650),
    "NODE_B": (37.560803, 127.210609),
    "NODE_C": (37.560698, 127.210522),
}


def _is_finite(x) -> bool:
    try:
        return x is not None and math.isfinite(float(x))
    except Exception:
        return False


def _haversine_m(lat1, lon1, lat2, lon2) -> float:
    R = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c


def create_mission_if_help(
    db: Session,
    sensor_id: str,
    prob_help: float,
    alt_default: float = 20.0,
):
   

    #  prob_help 유효성
    if not _is_finite(prob_help):
        print("[MISSION] skip: prob_help invalid (NaN/inf/None)")
        return None

    prob_help = float(prob_help)
    if prob_help < HELP_THRESHOLD:
        # 임계값 미만은 아무것도 안 함
        return None

    # 좌표 결정 로직 (TDOA 결과 우선, 없으면 센서 위치 사용)
    lat, lon = None, None

    #  최신 위치 이벤트 가져오기
    #    - sensor_id로 필터하려면 모델에 sensor_id 컬럼이 있어야 함
    q = db.query(LocationEvent).order_by(LocationEvent.id.desc())
    if sensor_id and hasattr(LocationEvent, "sensor_id"):
        q = q.filter(LocationEvent.sensor_id == sensor_id)

    loc = q.first()

    if loc and _is_finite(loc.lat) and _is_finite(loc.lon):
        # TDOA 연산 결과가 존재하면 해당 좌표 사용
        lat = float(loc.lat)
        lon = float(loc.lon)
        print(f"[MISSION] Using TDOA result: lat={lat}, lon={lon}")
    elif sensor_id in SENSORS_WGS84:
        # TDOA 결과가 없으면, 소리를 감지한 단일 센서의 좌표 사용
        lat, lon = SENSORS_WGS84[sensor_id]
        print(f"[MISSION] TDOA failed/missing. Falling back to sensor {sensor_id} location: lat={lat}, lon={lon}")
    else:
        # 둘 다 없으면 미션 생성 불가
        print(f"[MISSION] skip: no LocationEvent and unknown sensor_id ({sensor_id})")
        return None

    #  한국 범위 밖이면 스킵 
    if not (KOR_LAT_MIN < lat < KOR_LAT_MAX and KOR_LON_MIN < lon < KOR_LON_MAX):
        print(f"[MISSION] skip: location out of range lat={lat} lon={lon}")
        return None

    #  중복 미션 방지 
    now_ts = time.time()
    try:
        # DroneMission 모델에 created_at 같은게 없을 수 있으니,
        # 최소한 "최근 id 몇 개"를 보면서 중복을 거른다.
        recent = db.query(DroneMission).order_by(DroneMission.id.desc()).limit(10).all()
        for m in recent:
            if not (hasattr(m, "lat") and hasattr(m, "lon")):
                continue
            if not (_is_finite(m.lat) and _is_finite(m.lon)):
                continue

            dist = _haversine_m(lat, lon, float(m.lat), float(m.lon))

            # 시간이 비교 가능한 필드가 없을 수도 있으니,
            # status가 pending/active 같은 상태면 더 강하게 막는다.
            status = getattr(m, "status", None)
            if dist <= DEDUP_RADIUS_M and status in ("pending", "active", "flying"):
                print(f"[MISSION] skip: duplicate near mission id={m.id} dist={dist:.1f}m status={status}")
                return None
    except Exception as e:
        # 중복검사 실패해도 “안전”을 위해 생성 자체를 막는 쪽이 낫다
        print("[MISSION] skip: dedup check error -> safer to skip:", e)
        return None

    # 4) 미션 생성
    try:
        mission = DroneMission(
            lat=lat,
            lon=lon,
            alt=float(alt_default),
            yaw_deg=0.0,
            status="pending",
        )
        db.add(mission)
        db.commit()
        db.refresh(mission)

        print(
            f"[MISSION] created id={mission.id} "
            f"(lat={mission.lat}, lon={mission.lon}, alt={mission.alt}, prob_help={prob_help:.3f})"
        )
        return mission

    except Exception as e:
        print("[MISSION] create error:", e)
        db.rollback()
        return None
