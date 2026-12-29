"""Local-only webcam preview. No network stream or recording is created."""
import argparse

import cv2
import numpy as np

from config import LABEL_COLORS, LABEL_NAMES
from src.engine import Engine, Settings


def annotate(frame, estimates, names=LABEL_NAMES, colors=LABEL_COLORS):
    counts = dict.fromkeys(names, 0)
    image = frame.copy()
    for item in estimates:
        counts[item.label] += 1
        left, top, right, bottom = map(int, item.box)
        color = colors[item.label]
        text = f"{names[item.label]} {item.confidence:.0%}"
        font = cv2.FONT_HERSHEY_SIMPLEX
        width = cv2.getTextSize(text, font, .48, 1)[0][0] + 8
        x = max(0, min(left, image.shape[1] - width))
        y = max(22, top)
        cv2.rectangle(image, (left, top), (right, bottom), color, 2)
        cv2.rectangle(image, (x, y - 22), (x + width, y), (18, 32, 48), -1)
        cv2.putText(image, text, (x + 4, y - 6), font, .48, (255, 255, 255), 1,
                    cv2.LINE_AA)
    bar = np.full((64, image.shape[1], 3), (56, 36, 17), dtype=np.uint8)
    summary = "   ".join(f"{names[k]} {n}" for k, n in counts.items())
    for text, y in [(f"Classified: {len(estimates)}     Q to stop", 23), (summary, 49)]:
        cv2.putText(bar, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX,
                    min(.5, image.shape[1] / 1250), (255, 255, 255), 1, cv2.LINE_AA)
    return np.vstack([bar, image])


def main(index, phase21=False):
    names, colors = LABEL_NAMES, LABEL_COLORS
    if phase21:
        from phase21_runtime import NAMES as names
        colors = [(80,200,240),(110,210,150),(230,140,90),(200,200,100),(150,110,240),(190,180,150)]
    camera = cv2.VideoCapture(index)
    try:
        if not camera.isOpened():
            raise SystemExit("Cannot open webcam. Check permissions and camera index.")
        engine = Engine.load(Settings(image_size=320), phase21=True) if phase21 else Engine.load(Settings())
        while True:
            ok, frame = camera.read()
            if not ok:
                raise SystemExit("Webcam disconnected.")
            cv2.imshow("PoseIntel Live", annotate(frame, engine.predict(frame), names, colors))
            if cv2.waitKey(1) & 255 in (27, ord("q"), ord("Q")):
                break
            if cv2.getWindowProperty("PoseIntel Live", cv2.WND_PROP_VISIBLE) < 1:
                break
    finally:
        camera.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--phase21", action="store_true")
    args = parser.parse_args()
    main(args.camera, args.phase21)

