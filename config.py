# server/config.py
import os
from dotenv import load_dotenv

# .env 파일 로드
load_dotenv()

# ----------------------------------------
# BASE DIR (server 폴더 절대경로)
# ----------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ----------------------------------------
# Database URL
# ----------------------------------------
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{os.path.join(BASE_DIR, 'drowni.db')}")

# ----------------------------------------
# TDOA JSON 파일 저장 경로 (절대경로 고정)
# ----------------------------------------
TDOA_JSON_PATH = os.path.join(BASE_DIR, "tdoa_last.json")

# ----------------------------------------
# Streaming / YOLO 설정
# ----------------------------------------
# 기본값은 웹캠 0 사용
STREAM_FROM_ENV = os.getenv("DRONE_STREAM_URL")
if STREAM_FROM_ENV and STREAM_FROM_ENV.strip() != "":
    # 환경변수에 RTMP/RTSP/HTTP/FILE 경로가 있으면 그걸 사용
    DRONE_STREAM_URL = STREAM_FROM_ENV
else:
    # 없으면 웹캠 기본
    DRONE_STREAM_URL = 0

# YOLO 모델 경로
YOLO_MODEL_PATH = os.getenv("YOLO_MODEL_PATH", "yolov8n.pt")

# ----------------------------------------
# 기타 공용 설정 필요하면 여기에 추가
# ----------------------------------------
