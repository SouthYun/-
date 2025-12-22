# server/models/tdoa_eval.py
from sqlalchemy import Column, Integer, Float
from models.base import Base

class TdoaEval(Base):

    __tablename__ = "tdoa_eval"

    id         = Column(Integer, primary_key=True, index=True)
    true_x     = Column(Float)
    true_y     = Column(Float)
    est_x      = Column(Float)
    est_y      = Column(Float)
    residual_m = Column(Float)
    error_m    = Column(Float)
    timestamp  = Column(Float)

    def as_dict(self):
        return {
            "id": self.id,
            "true_x": self.true_x,
            "true_y": self.true_y,
            "est_x": self.est_x,
            "est_y": self.est_y,
            "residual_m": self.residual_m,
            "error_m": self.error_m,
            "timestamp": self.timestamp,
        }
