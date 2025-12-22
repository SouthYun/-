# server/api/ingest.py
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
from sqlalchemy.orm import Session

from db.session import get_db
from models.audio_event import AudioEvent

router = APIRouter()


class IngestPayload(BaseModel):
    sensor_id: str = Field(..., examples=["sensor-001"])
    prob_help: float = Field(..., ge=0.0, le=1.0)
    ts: Optional[str] = None
    battery: Optional[float] = None
    features: Optional[Dict[str, Any]] = None
    meta: Optional[Dict[str, Any]] = None


@router.post("/new", status_code=201)
def ingest_event(p: IngestPayload, db: Session = Depends(get_db)):
    """
    센서(ESP32/야외 노드)에서 올라오는 'help' 확률 이벤트 저장.
    prob_help 필터링은 여기서 조정 가능.
    """
    # 필요하면 임계값 조정 (예: 0.9 미만 무시)
    if p.prob_help < 0.9:
        return {"status": "ignored", "reason": "prob_help < 0.9"}

    item = AudioEvent(
        sensor_id=p.sensor_id,
        prob_help=p.prob_help,
        ts=p.ts,
        meta=p.meta,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"status": "stored", "id": item.id}
