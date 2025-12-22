# server/models/drone_mission.py
from sqlalchemy import Column, Integer, Float, String
from models.base import Base


class DroneMission(Base):
    __tablename__ = "drone_missions"

    id = Column(Integer, primary_key=True, index=True)
    lat = Column(Float)
    lon = Column(Float)
    alt = Column(Float)
    yaw_deg = Column(Float, default=0.0)
    status = Column(String, default="pending")  # pending/in_progress/done/canceled

    def as_dict(self):
        return {
            "id": self.id,
            "lat": self.lat,
            "lon": self.lon,
            "alt": self.alt,
            "yaw_deg": self.yaw_deg,
            "status": self.status,
        }
