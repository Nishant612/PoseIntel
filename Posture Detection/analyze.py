"""Summarize a single local upload with the existing per-video engine."""
import json
import math
import sys
from contextlib import redirect_stdout

import cv2
from config import LABEL_NAMES

# Ultralytics can print configuration messages on first import. Keep stdout JSON-only.
with redirect_stdout(sys.stderr):
    from src.engine import Engine, Settings


class Timeline:
    """Thin long clips by powers of two without changing the full analysis totals."""

    def __init__(self, names=LABEL_NAMES):
        self.names = names
        self.points = []
        self.step = 1
        self.boxes = 0

    def append(self, index, ms, predictions):
        if index % self.step:
            return
        rows = [[int(p.slot), self.names[p.label], round(float(p.confidence), 4),
                 *[round(float(v)) for v in p.box]] for p in predictions]
        self.points.append([ms, rows])
        self.boxes += len(rows)
        if len(self.points) > 6000 or self.boxes > 24000:
            self.points = self.points[::2]
            self.boxes = sum(len(row) for _, row in self.points)
            self.step *= 2


def analyze(path, playback=False, *, phase21=False):
    names = LABEL_NAMES
    if phase21:
        from phase21_runtime import NAMES as names
    settings = Settings(image_size=320) if phase21 else Settings()
    capture = cv2.VideoCapture(path, cv2.CAP_FFMPEG)
    frames = samples = 0
    timeline = Timeline(names)
    fps = capture.get(cv2.CAP_PROP_FPS)
    if not math.isfinite(fps) or fps <= 0:
        fps = 30
    previous = -1
    counts = dict.fromkeys(names.values(), 0)
    try:
        if not capture.isOpened():
            raise ValueError("Cannot decode recording")
        width = capture.get(cv2.CAP_PROP_FRAME_WIDTH)
        height = capture.get(cv2.CAP_PROP_FRAME_HEIGHT)
        if not 0 < width * height <= 3840 * 2160:
            raise ValueError("Unsupported resolution")
        engine = Engine.load(settings, phase21=True) if phase21 else Engine.load(settings)
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            frames += 1
            if frames % settings.stride:
                continue
            estimates = engine.predict(frame)
            if playback:
                timestamp = capture.get(cv2.CAP_PROP_POS_MSEC)
                if not math.isfinite(timestamp) or timestamp <= previous:
                    timestamp = max(previous + 1, (frames - 1) * 1000 / fps)
                previous = timestamp
                timeline.append(samples, round(timestamp), estimates)
            samples += 1
            for estimate in estimates:
                counts[names[estimate.label]] += 1
        if not samples:
            raise ValueError("No sampled frames")
        result = {"frames": frames, "samples": samples, "counts": counts}
        if playback:
            result.update(width=int(width), height=int(height),
                          timeline=timeline.points, step=timeline.step)
        return result
    finally:
        capture.release()


if __name__ == "__main__":
    with redirect_stdout(sys.stderr):
        result = analyze(sys.argv[1], "--playback" in sys.argv, phase21="--phase21" in sys.argv[2:])
    print(json.dumps(result))
