# server/main.py
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse

from api.ingest import router as ingest_router
from api.tdoa import router as tdoa_router
from api.mission import router as mission_router
from api.dashboard import router as dashboard_router
from api.video import router as video_router
from api.health import router as health_router
from api.tdoa_eval import router as tdoa_eval_router
from api.audio import router as audio_router

from db.init_db import init_db

app = FastAPI(title="DrownI Server", version="0.1.0")

# CORS 설정
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 정적 파일 (관제 대시보드) - 절대 경로 기반
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
os.makedirs(STATIC_DIR, exist_ok=True)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# 라우터 등록
app.include_router(health_router,    prefix="/health",    tags=["health"])
app.include_router(ingest_router,    prefix="/event",     tags=["event"])
app.include_router(tdoa_router,      prefix="/tdoa",      tags=["tdoa"])
app.include_router(tdoa_eval_router, prefix="/tdoa/eval", tags=["tdoa_eval"])
app.include_router(mission_router,   prefix="/mission",   tags=["mission"])
app.include_router(dashboard_router, prefix="/dashboard", tags=["dashboard"])
app.include_router(video_router,     prefix="/video",     tags=["video"])

# ESP32 요청과 정확히 일치하도록
app.include_router(audio_router, prefix="/audio", tags=["audio"])

# ingest를 /api 경로로도 제공
app.include_router(ingest_router, prefix="/api", tags=["ingest"])


@app.on_event("startup")
def on_startup():
    init_db()


# 루트("/")에서 관제 대시보드 바로 띄우기
@app.get("/", response_class=HTMLResponse)
def root():
    index_path = os.path.join(STATIC_DIR, "dashboard.html")
    if os.path.exists(index_path):
        with open(index_path, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>dashboard.html not found in static folder</h1>"
