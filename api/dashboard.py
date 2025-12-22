# server/api/dashboard.py

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from typing import Optional, Dict, Any
import sys
import os
import json
import tempfile  # 임시 폴더 사용

# 상위 폴더 경로 추가
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.session import get_db
from models.audio_event import AudioEvent
from models.location_event import LocationEvent
from models.drone_mission import DroneMission
from models.video_detection import VideoDetection

router = APIRouter()

# tdoa_server.py와 동일한 임시 폴더 경로 사용
TDOA_RESULT_FILE = os.path.join(tempfile.gettempdir(), "tdoa_last.json")


def row_to_dict(row) -> Optional[Dict[str, Any]]:
    if row is None:
        return None
    if hasattr(row, "as_dict"):
        try:
            return row.as_dict()
        except Exception:
            pass
    d: Dict[str, Any] = {}
    for col in getattr(row, "__table__", []).columns:
        try:
            d[col.name] = getattr(row, col.name)
        except Exception:
            d[col.name] = None
    return d


def _get_first_attr(obj, keys):
    """obj에서 keys 중 존재하는 첫 속성 값을 반환. 없으면 None."""
    if obj is None:
        return None
    for k in keys:
        if hasattr(obj, k):
            v = getattr(obj, k)
            if v is not None:
                return v
    return None


@router.get("/state")
def get_dashboard_state(db: Session = Depends(get_db)):

    # ORM row를 먼저 잡아둬야 (FK 따라가기) B안이 깔끔하게 됨
    latest_audio_row = db.query(AudioEvent).order_by(AudioEvent.id.desc()).first()
    latest_loc_row = db.query(LocationEvent).order_by(LocationEvent.id.desc()).first()
    latest_mission_row = db.query(DroneMission).order_by(DroneMission.id.desc()).first()
    latest_det_row = db.query(VideoDetection).order_by(VideoDetection.id.desc()).first()

    result = {
        "latest_audio_event": row_to_dict(latest_audio_row),
        "latest_location": row_to_dict(latest_loc_row),
        "latest_mission": row_to_dict(latest_mission_row),
        "latest_detection": row_to_dict(latest_det_row),
    }

    #  미션이 참조한 LocationEvent 좌표를 따라가기

    result["mission_location"] = None
    try:
        loc_id = _get_first_attr(
            latest_mission_row,
            keys=("location_event_id", "location_id", "loc_event_id", "event_location_id"),
        )

        if loc_id is not None:
            mission_loc_row = (
                db.query(LocationEvent).filter(LocationEvent.id == loc_id).first()
            )
            result["mission_location"] = row_to_dict(mission_loc_row)
    except Exception as e:
        print(f"[Dashboard] mission_location resolve error: {e}")

    # 실시간 결과 파일 읽기 (빨간 점)
    result["latest_location_runtime"] = None
    if os.path.exists(TDOA_RESULT_FILE):
        try:
            with open(TDOA_RESULT_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                # FAIL이 자주 떠도 지도에 점을 유지하기 위해 30초로 완화
                import time

                if time.time() - data.get("timestamp", 0) < 30.0:
                    result["latest_location_runtime"] = data
        except Exception as e:
            print(f"[Dashboard] JSON read error: {e}")

    # 센서 위치 설정 가져오기 
    sensor_list = []
    try:
        # tdoa_server.py import 시도
        try:
            import services.tdoa_server as tdoa_srv
        except ImportError:
            import tdoa_server as tdoa_srv

        # 설정값 가져오기
        ref_lat = getattr(tdoa_srv, "REF_LAT", 37.543703)
        ref_lon = getattr(tdoa_srv, "REF_LON", 127.077350)
        ref_alt = getattr(tdoa_srv, "REF_ALT", 50.0)
        sensors_enu = getattr(tdoa_srv, "SENSORS_ENU", {})
        enu_to_wgs84 = getattr(tdoa_srv, "enu_to_wgs84", None)

        # 변환
        if enu_to_wgs84 and sensors_enu:
            for node_id, enu_pos in sensors_enu.items():
                lat, lon, _ = enu_to_wgs84(
                    enu_pos[0], enu_pos[1], enu_pos[2], ref_lat, ref_lon, ref_alt
                )
                sensor_list.append({"id": node_id, "lat": lat, "lon": lon})

    except Exception:
        # 실패 시 하드코딩
        base_lat = 37.543703
        base_lon = 127.077350
        sensor_list = [
            {"id": "NODE_A", "lat": base_lat + 0.000052, "lon": base_lon},
            {"id": "NODE_B", "lat": base_lat - 0.000026, "lon": base_lon - 0.000057},
            {"id": "NODE_C", "lat": base_lat - 0.000026, "lon": base_lon + 0.000057},
        ]

    result["sensors"] = sensor_list
    return result
