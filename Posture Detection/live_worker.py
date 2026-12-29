"""Ordered frame adapter for the existing pose engine. One process per session."""
import base64
import json
import sys
import time
from contextlib import redirect_stdout

with redirect_stdout(sys.stderr):
    import cv2
    import numpy as np
    from config import LABEL_NAMES
    from src.engine import Engine, Settings
    from src.occlusion import assess
    engine = Engine.load(Settings(stride=1))


def predict(frame):
    start = time.perf_counter()
    observations = engine.observations(frame)
    estimates = {p.slot: p for p in engine.estimate(observations)}
    poses = [p for _, p in observations]
    people = []
    for slot, pose in observations:
        quality = assess(pose, poses)
        estimate = estimates.get(slot)
        points = {name: [round(float(p["x"]), 1), round(float(p["y"]), 1)]
                  for name, p in pose.points.items()
                  if not p["occluded"] and p["x"] is not None and p["y"] is not None}
        people.append({
            "id": int(slot), "box": [round(float(v), 1) for v in pose.box],
            "points": points, "occlusion": quality.status,
            "label": LABEL_NAMES[estimate.label] if estimate else None,
            "confidence": float(estimate.confidence) if estimate else None,
        })
    return {"width": int(frame.shape[1]), "height": int(frame.shape[0]),
            "people": people, "fps": 1 / max(time.perf_counter() - start, .001)}


for line in sys.stdin:
    try:
        with redirect_stdout(sys.stderr):
            data = json.loads(line)
            raw = base64.b64decode(data["image"], validate=True)
            frame = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
            if frame is None or frame.shape[0] * frame.shape[1] > 1920 * 1080:
                raise ValueError("Unsupported frame")
            result = predict(frame)
        print(json.dumps(result), flush=True)
    except Exception as exc:
        print(json.dumps({"error": str(exc)}), flush=True)
