# server/db/init_db.py
from models.base import Base
from db.session import engine

# 테이블 생성 위해 실제로 사용하지 않아도 import 만 해두면 된다.
import models.audio_event       # noqa: F401
import models.location_event    # noqa: F401
import models.drone_mission     # noqa: F401
import models.video_detection   # noqa: F401

def init_db():
    Base.metadata.create_all(bind=engine)
