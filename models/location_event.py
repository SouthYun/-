# server/models/location_event.py
from sqlalchemy import Column, Integer, Float
from models.base import Base


class LocationEvent(Base):
    __tablename__ = "location_events"

    id = Column(Integer, primary_key=True, index=True)
    lat = Column(Float, index=True)
    lon = Column(Float, index=True)
    alt = Column(Float)
    enu_x = Column(Float)
    enu_y = Column(Float)
    enu_z = Column(Float)
    residual_m = Column(Float)
    timestamp = Column(Float)  # unix time

    def as_dict(self):
        return {
            "id": self.id,
            "lat": self.lat,
            "lon": self.lon,
            "alt": self.alt,
            "enu": {
                "x": self.enu_x,
                "y": self.enu_y,
                "z": self.enu_z,
            },
            "residual_m": self.residual_m,
            "timestamp": self.timestamp,
        }
