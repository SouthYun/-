# server/api/mission.py

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from db.session import get_db
from models.drone_mission import DroneMission
from models.location_event import LocationEvent

router = APIRouter()

# 공통 모델들
class MissionCreate(BaseModel):
    lat: float
    lon: float
    alt: float
    yaw_deg: float = 0.0


class MissionStatusUpdate(BaseModel):
    status: str  # "pending" / "in_progress" / "completed" / "rtl_requested" 등


class RTLRequest(BaseModel):
    mission_id: int

# 임의 좌표로 미션 생성

@router.post("/new", status_code=201)
def create_mission(payload: MissionCreate, db: Session = Depends(get_db)):
    mission = DroneMission(
        lat=payload.lat,
        lon=payload.lon,
        alt=payload.alt,
        yaw_deg=payload.yaw_deg,
        status="pending",
    )
    db.add(mission)
    db.commit()
    db.refresh(mission)
    return {"status": "created", "mission": mission.as_dict()}



#  최신 TDOA로 출동 미션

@router.post("/from_latest_tdoa", status_code=201)
def mission_from_latest_tdoa(db: Session = Depends(get_db)):
    loc = db.query(LocationEvent).order_by(LocationEvent.id.desc()).first()
    if not loc:
        return {"status": "no_location"}

    # loc.alt가 없으면 기본 50m로 설정
    alt = loc.alt if hasattr(loc, "alt") and loc.alt is not None else 50.0

    mission = DroneMission(
        lat=loc.lat,
        lon=loc.lon,
        alt=alt,
        yaw_deg=0.0,
        status="pending",
    )
    db.add(mission)
    db.commit()
    db.refresh(mission)
    return {"status": "created", "mission": mission.as_dict()}


#  YOLO → RTL 요청

@router.post("/rtl")
def create_rtl_mission(payload: RTLRequest, db: Session = Depends(get_db)):
    """
    YOLO가 사람을 인식했을 때, 해당 mission_id 기준으로
    '복귀 요청'을 거는 API.

    video_yolo_worker.py에서 이걸 호출:
      POST /mission/rtl  { "mission_id": ... }
    """
    mission = db.query(DroneMission).filter(DroneMission.id == payload.mission_id).first()
    if not mission:
        return {"status": "not_found"}

    mission.status = "rtl_requested"
    db.commit()

    return {
        "status": "rtl_requested",
        "mission_id": mission.id,
        "action": "rtl",
    }


#  Jetson → next mission

@router.get("/next")
def get_next_mission(db: Session = Depends(get_db)):
    # 1) RTL 먼저 처리 (YOLO가 요청한 복귀)
    rtl = (
        db.query(DroneMission)
        .filter(DroneMission.status == "rtl_requested")
        .order_by(DroneMission.id.asc())
        .first()
    )
    if rtl:
        return {
            "status": "ok",
            "action": "rtl",
            "mission_id": rtl.id,
        }

    # 2) 일반 pending 미션
    mission = (
        db.query(DroneMission)
        .filter(DroneMission.status == "pending")
        .order_by(DroneMission.id.asc())
        .first()
    )
    if not mission:
        return {"status": "no_mission"}

    mission.status = "in_progress"
    db.commit()
    db.refresh(mission)

    return {"status": "ok", "mission": mission.as_dict()}

#  Jetson → 상태 업데이트
@router.post("/{mission_id}/status")
def update_mission_status(
    mission_id: int,
    payload: MissionStatusUpdate,
    db: Session = Depends(get_db),
):
    
    mission = db.query(DroneMission).filter(DroneMission.id == mission_id).first()
    if not mission:
        return {"status": "not_found"}

    mission.status = payload.status
    db.commit()
    return {"status": "updated"}
