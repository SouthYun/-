# server/models/video_detection.py
from sqlalchemy import Column, Integer, Float, String, JSON
from models.base import Base


class VideoDetection(Base):


    __tablename__ = "video_detections"

    id = Column(Integer, primary_key=True, index=True)
    stream_id = Column(String, default="drone-main", index=True)
    object_type = Column(String, index=True)  # "person", "fire", "smoke", ...
    confidence = Column(Float)
    bbox = Column(JSON, nullable=True)        # [x1, y1, x2, y2]
    frame_ts = Column(Float, index=True)      # unix time
    extra = Column(JSON, nullable=True)       # 여유 필드 (cls_id 등)

    def as_dict(self):
        return {
            "id": self.id,
            "stream_id": self.stream_id,
            "object_type": self.object_type,
            "confidence": self.confidence,
            "bbox": self.bbox,
            "frame_ts": self.frame_ts,
            "extra": self.extra,
        }
