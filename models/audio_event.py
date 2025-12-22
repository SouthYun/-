# server/models/audio_event.py
from sqlalchemy import Column, Integer, Float, String, JSON
from models.base import Base


class AudioEvent(Base):
    __tablename__ = "audio_events"

    id = Column(Integer, primary_key=True, index=True)
    sensor_id = Column(String, index=True)
    prob_help = Column(Float)
    ts = Column(String, nullable=True)
    meta = Column(JSON, nullable=True)

    def as_dict(self):
        return {
            "id": self.id,
            "sensor_id": self.sensor_id,
            "prob_help": self.prob_help,
            "ts": self.ts,
            "meta": self.meta,
        }
