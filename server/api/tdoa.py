# server/api/tdoa.py
import json
import os
import time
from typing import Optional, Dict, Any

from fastapi import APIRouter, Depends, Body
from sqlalchemy.orm import Session

from db.session import get_db
from models.location_event import LocationEvent
from config import TDOA_JSON_PATH

router = APIRouter()


def _load_tdoa_json():
    if not os.path.isfile(TDOA_JSON_PATH):
        return None
    try:
        with open(TDOA_JSON_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _safe_float(x, default: Optional[float] = None) -> Optional[float]:
    try:
        if x is None:
            return default
        v = float(x)
        if v != v:  # NaN
            return default
        return v
    except Exception:
        return default


def _extract_enu(payload: Dict[str, Any]) -> Dict[str, float]:
    enu = payload.get("enu")
    if isinstance(enu, dict):
        return {
            "x": _safe_float(enu.get("x"), 0.0) or 0.0,
            "y": _safe_float(enu.get("y"), 0.0) or 0.0,
            "z": _safe_float(enu.get("z"), 0.0) or 0.0,
        }
    # fallback: flat keys
    return {
        "x": _safe_float(payload.get("enu_x"), 0.0) or 0.0,
        "y": _safe_float(payload.get("enu_y"), 0.0) or 0.0,
        "z": _safe_float(payload.get("enu_z"), 0.0) or 0.0,
    }


def _store_tdoa(payload: Dict[str, Any], db: Session) -> Dict[str, Any]:
    """
    공통 저장 로직:
    1) 파일 저장
    2) 가능하면 DB 저장
    """
    # 1) 파일 저장 (최대한 실패 안 하게)
    try:
        os.makedirs(os.path.dirname(TDOA_JSON_PATH), exist_ok=True)
    except Exception:
        pass

    try:
        with open(TDOA_JSON_PATH, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        print(f"[TDOA] saved file: {TDOA_JSON_PATH}")
    except Exception as e:
        print(f"[TDOA] file save failed: {e}")

    # 2) DB 저장 (필수 필드 방어적으로 꺼내기)
    lat = _safe_float(payload.get("lat"))
    lon = _safe_float(payload.get("lon"))
    alt = _safe_float(payload.get("alt"), 0.0) or 0.0
    residual_m = _safe_float(payload.get("residual_m"), None)
    ts = _safe_float(payload.get("timestamp"), None)

    # timestamp 없으면 지금이라도 넣어줌(대시보드/미션 자동화 안정)
    if ts is None:
        ts = time.time()
        payload["timestamp"] = ts

    if lat is None or lon is None:
        return {"status": "saved_file_only", "detail": "lat/lon missing (db insert skipped)"}

    enu = _extract_enu(payload)

    try:
        item = LocationEvent(
            lat=lat,
            lon=lon,
            alt=alt,
            enu_x=enu["x"],
            enu_y=enu["y"],
            enu_z=enu["z"],
            residual_m=residual_m if residual_m is not None else 0.0,
            timestamp=ts,
        )
        db.add(item)
        db.commit()
        db.refresh(item)
        return {"status": "stored", "id": item.id}
    except Exception as e:
        print(f"[TDOA] db insert failed: {e}")
        db.rollback()
        return {"status": "saved_file_only", "detail": "db insert failed"}


@router.post("/save_latest", status_code=201)
def save_latest_tdoa(payload: dict = Body(...), db: Session = Depends(get_db)):
    """
    Jetson/tdoa_server가 보낸 데이터를
    1) tdoa_last.json으로 저장하고
    2) DB(location_events)에 저장한다.
    """
    return _store_tdoa(payload, db)


# =========================
# ✅ 안전 커버용 Alias 엔드포인트들
# (네 tdoa_server가 후보로 쏘던 경로 404를 영구 제거)
# =========================
@router.post("/ingest", status_code=201)
def ingest_alias(payload: dict = Body(...), db: Session = Depends(get_db)):
    return _store_tdoa(payload, db)


@router.post("/new", status_code=201)
def new_alias(payload: dict = Body(...), db: Session = Depends(get_db)):
    return _store_tdoa(payload, db)


@router.post("/result", status_code=201)
def result_alias(payload: dict = Body(...), db: Session = Depends(get_db)):
    return _store_tdoa(payload, db)


# event 쪽으로 쏘는 경우도 커버 (main.py에 ingest_router prefix="/event"가 있어서 가능)
# 실제 라우트는 server/api/tdoa.py니까, 여기서만 alias 제공하면 되고,
# 만약 /event/tdoa 로도 받고 싶으면 ingest_router 쪽에 붙이는 게 정석이지만,
# 지금은 "404 방지"가 목적이라 아래처럼 별도 라우터로 쓰는게 가장 안전함.
event_router = APIRouter()

@event_router.post("/tdoa", status_code=201)
def event_tdoa_alias(payload: dict = Body(...), db: Session = Depends(get_db)):
    return _store_tdoa(payload, db)

@event_router.post("/new-location", status_code=201)
def event_new_location_alias(payload: dict = Body(...), db: Session = Depends(get_db)):
    return _store_tdoa(payload, db)
