# server/services/video_yolo_worker.py

import time

import cv2
import requests
from ultralytics import YOLO
from sqlalchemy.orm import Session

from config import YOLO_MODEL_PATH
from db.session import SessionLocal
from models.video_detection import VideoDetection
from models.drone_mission import DroneMission

# 몇 프레임마다 추론할지
INFER_EVERY_N_FRAMES = 5
CONF_THRESHOLD = 0.5
TARGET_CLASS_NAMES = {"person", "fire", "smoke"}  

# YOLO 입력 해상도 
YOLO_IMG_SIZE = 512
SERVER_URL = "http://127.0.0.1:8000"

# 센서/카메라 ID 
SENSOR_ID = "drone-camera-01"

CAM_SOURCE = 1

LAST_RTL_MISSION_ID = None


def get_db() -> Session:
    return SessionLocal()


def send_event(object_type: str, confidence: float, bbox, ts: float) -> None:
    payload = {
        "sensor_id": SENSOR_ID,
        "prob_help": float(confidence),
        "features": {},
        "meta": {
            "object_type": object_type,
            "bbox": bbox,
            "source": "yolo_worker",
            "ts_unix": ts,
        },
    }

    try:
        r = requests.post(f"{SERVER_URL}/event/new", json=payload, timeout=3)
        print(f"[YOLO] POST /event/new -> {r.status_code}")
    except Exception as e:
        print(f"[YOLO] failed to send event: {e}")


def trigger_rtl_if_needed(db: Session) -> None:
    global LAST_RTL_MISSION_ID

    mission = (
        db.query(DroneMission)
        .filter(DroneMission.status == "in_progress")
        .order_by(DroneMission.id.desc())
        .first()
    )

    if not mission:
        return

    if LAST_RTL_MISSION_ID == mission.id:
        return

    print(f"[YOLO] 사람 검출 → 미션 {mission.id} RTL 요청")

    try:
        r = requests.post(
            f"{SERVER_URL}/mission/rtl",
            json={"mission_id": mission.id},
            timeout=5,
        )
        print("[YOLO] RTL POST ->", r.status_code, r.text)

        if r.ok:
            LAST_RTL_MISSION_ID = mission.id
    except Exception as e:
        print("[YOLO] RTL 요청 실패:", e)


def _open_capture():
    #  Windows 인덱스 캡처 안정: MSMF
    cap = cv2.VideoCapture(CAM_SOURCE, cv2.CAP_MSMF)

    try:
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    except Exception:
        pass

    return cap


def run_yolo_loop():
    print(f"[YOLO] loading model: {YOLO_MODEL_PATH}")
    model = YOLO(YOLO_MODEL_PATH)

    print(f"[YOLO] opening capture: {CAM_SOURCE} (MSMF)")
    cap = _open_capture()

    if not cap.isOpened():
        print("[YOLO] failed to open capture device")
        return

    db = get_db()
    frame_idx = 0
    fail_count = 0

    try:
        while True:
            # grab()은 장치에 따라 부작용 있으니 최소로만
            try:
                cap.grab()
            except Exception:
                pass

            ok, frame = cap.read()
            if not ok or frame is None:
                fail_count += 1
                print(f"[YOLO] frame read failed ({fail_count})")

                # 너무 오래 실패하면 재오픈
                if fail_count >= 30:
                    print("[YOLO] too many failures, reopening capture...")
                    try:
                        cap.release()
                    except Exception:
                        pass
                    cap = _open_capture()
                    fail_count = 0
                    time.sleep(0.5)
                else:
                    time.sleep(0.05)
                continue

            fail_count = 0

            frame_idx += 1
            if frame_idx % INFER_EVERY_N_FRAMES != 0:
                continue

            ts = time.time()

            results = model(frame, verbose=False, imgsz=YOLO_IMG_SIZE)
            if not results:
                continue

            r0 = results[0]
            boxes = r0.boxes
            if boxes is None:
                continue

            for box in boxes:
                conf = float(box.conf[0])
                if conf < CONF_THRESHOLD:
                    continue

                cls_id = int(box.cls[0])
                cls_name = str(r0.names.get(cls_id, "unknown"))

                if cls_name not in TARGET_CLASS_NAMES:
                    continue

                x1, y1, x2, y2 = box.xyxy[0].tolist()
                bbox = [x1, y1, x2, y2]

                det = VideoDetection(
                    stream_id="drone-main",
                    object_type=cls_name,
                    confidence=conf,
                    bbox=bbox,
                    frame_ts=ts,
                    extra={"cls_id": cls_id},
                )
                db.add(det)
                db.commit()

                print(f"[YOLO] detected {cls_name} conf={conf:.2f} at {ts}")

                send_event(object_type=cls_name, confidence=conf, bbox=bbox, ts=ts)

                if cls_name == "person" and conf >= 0.8:
                    trigger_rtl_if_needed(db)

            time.sleep(0.01)

    except KeyboardInterrupt:
        print("\n[YOLO] interrupted by user")
    finally:
        try:
            cap.release()
        except Exception:
            pass
        db.close()


if __name__ == "__main__":
    print("[YOLO] video detection worker starting...")
    run_yolo_loop()
