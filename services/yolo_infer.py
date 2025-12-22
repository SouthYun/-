# services/yolo_infer.py
from ultralytics import YOLO
import config

model = YOLO(config.YOLO_MODEL_PATH)

def detect_objects(frame):
    results = model(frame)
    detections = []

    for r in results:
        for box in r.boxes:
            detections.append({
                "cls": int(box.cls),
                "conf": float(box.conf),
                "xyxy": box.xyxy.tolist(),
            })

    return detections
