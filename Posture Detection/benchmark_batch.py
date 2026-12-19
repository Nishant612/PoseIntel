"""Compare two independent camera inputs with the existing YOLO detector on CPU."""
import json
from pathlib import Path
import sys
from time import perf_counter

import cv2
import numpy as np
import torch

import config
from src.engine import Settings, YoloPose


def main(output):
    cap = cv2.VideoCapture(config.INPUT_VIDEO)
    try:
        frames = []
        for i in range(24):
            ok, frame = cap.read()
            if not ok:
                raise RuntimeError("Missing sample frame")
            if i in (7, 23):
                frames.append(frame)
    finally:
        cap.release()
    detector = YoloPose(Settings()).model

    def predict(batched):
        inputs = [frames] if batched else [[f] for f in frames]
        return [r for chunk in inputs for r in detector(chunk, verbose=False, device="cpu")]

    single, pair = predict(False), predict(True)
    aligned = all(a.keypoints.data.shape == b.keypoints.data.shape for a, b in zip(single, pair))
    samples = {"sequential": [], "batch2": []}
    for trial in range(6):
        for mode in (trial % 2, 1 - trial % 2):
            start = perf_counter()
            predict(mode)
            samples["batch2" if mode else "sequential"].append(1000 * (perf_counter() - start))
    report = dict(frames=[8, 24], device="cpu", torch=torch.__version__,
                  threads=torch.get_num_threads(), sequential_counts=[len(r.boxes) for r in single],
                  batch_counts=[len(r.boxes) for r in pair], pair_ms=samples,
                  median_pair_ms={k: float(np.median(v)) for k, v in samples.items()})
    if aligned:
        report["max_keypoint_abs_diff"] = max(
            float((a.keypoints.data-b.keypoints.data).abs().max()) if len(a.boxes) else 0
            for a, b in zip(single, pair))
    Path(output).write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    main(sys.argv[1])
