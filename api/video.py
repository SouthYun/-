# server/api/video.py

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

import cv2
import time
import numpy as np
from ultralytics import YOLO

from config import YOLO_MODEL_PATH
from db.session import get_db
from models.video_detection import VideoDetection

router = APIRouter()
#   DB 조회용 API

@router.get("/latest")
def get_latest_detection(db: Session = Depends(get_db)):
    det = (
        db.query(VideoDetection)
        .order_by(VideoDetection.id.desc())
        .first()
    )
    if not det:
        return {"status": "no_detection"}
    return {"status": "ok", "detection": det.as_dict()}


@router.get("/recent")
def get_recent_detections(limit: int = 20, db: Session = Depends(get_db)):
    items = (
        db.query(VideoDetection)
        .order_by(VideoDetection.id.desc())
        .limit(limit)
        .all()
    )
    return {"status": "ok", "items": [d.as_dict() for d in items]}

# VIDEO CONFIG

CAM_SOURCE = 1            
FRAME_SKIP = 3
YOLO_IMG_SIZE = 512
CONF_THRESHOLD = 0.5
TARGET_CLASS_NAMES = {"person", "fire", "smoke"}

# YOLO LOAD (1회)


print(f"[video] loading YOLO model: {YOLO_MODEL_PATH}")
yolo_model = YOLO(YOLO_MODEL_PATH)


# CAMERA OPEN 

print(f"[video] opening camera once: {CAM_SOURCE}")
cap = cv2.VideoCapture(CAM_SOURCE, cv2.CAP_MSMF)

if not cap.isOpened():
    print("[video] ❌ camera open failed")
else:
    print("[video] ✅ camera opened")

# 버퍼 최소화 
try:
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
except Exception:
    pass

#  YOLO ANNOTATION


def annotate_with_yolo(frame):
    results = yolo_model(frame, verbose=False, imgsz=YOLO_IMG_SIZE)
    if not results:
        return frame

    r0 = results[0]
    boxes = r0.boxes
    if boxes is None:
        return frame

    h, w = frame.shape[:2]

    for box in boxes:
        conf = float(box.conf[0])
        if conf < CONF_THRESHOLD:
            continue

        cls_id = int(box.cls[0])
        cls_name = str(r0.names.get(cls_id, "unknown"))

        if TARGET_CLASS_NAMES and cls_name not in TARGET_CLASS_NAMES:
            continue

        x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())

        x1 = max(0, min(x1, w - 1))
        x2 = max(0, min(x2, w - 1))
        y1 = max(0, min(y1, h - 1))
        y2 = max(0, min(y2, h - 1))

        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
        label = f"{cls_name} {conf:.2f}"
        cv2.putText(
            frame,
            label,
            (x1, max(20, y1 - 5)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (0, 255, 0),
            1,
        )

    return frame

#  MJPEG GENERATOR


def generate_frames():
    frame_idx = 0
    last_frame = np.zeros((480, 640, 3), dtype=np.uint8)

    while True:
        if cap.isOpened():
            ok, frame = cap.read()
            if ok:
                frame_idx += 1
                if frame_idx % FRAME_SKIP == 0:
                    frame = annotate_with_yolo(frame)
                last_frame = frame
            else:
                # 읽기 실패 시 마지막 프레임 유지
                frame = last_frame
        else:
            # 카메라 자체가 없을 때
            frame = last_frame

        ok, buffer = cv2.imencode(".jpg", frame)
        if not ok:
            time.sleep(0.05)
            continue

        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n\r\n" +
            buffer.tobytes() +
            b"\r\n"
        )

        time.sleep(0.03)  # 약 30fps 제한

#  ROUTE

@router.get("/mjpeg")
def video_mjpeg():
    return StreamingResponse(
        generate_frames(),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )
