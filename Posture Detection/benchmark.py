"""Measure sampled frames from decode completion through annotation, before encoding."""
import argparse
import hashlib
import importlib.util
import json
import platform
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
import torch
import ultralytics
import config


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("--legacy", type=Path)
    args = parser.parse_args()
    cap = cv2.VideoCapture(config.INPUT_VIDEO)
    fps = cap.get(cv2.CAP_PROP_FPS)
    if not cap.isOpened():
        raise RuntimeError(config.INPUT_VIDEO)
    if args.legacy:
        config.OUTPUT_FPS = fps
        spec = importlib.util.spec_from_file_location("legacy", args.legacy)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    else:
        from src import Inference as module

    samples = []
    index = 0
    start = 0
    digest = hashlib.sha256()
    counts = []
    original_stats = module.draw_stats

    def stats(frame, idx, count, labels):
        counts.append(count)
        original_stats(frame, idx, count, labels)

    class Reader:
        def __getattr__(self, name):
            return getattr(cap, name)

        def read(self):
            nonlocal index, start
            result = cap.read()
            index += int(result[0])
            start = time.perf_counter()
            return result

    class Sink:
        def isOpened(self):
            return True

        def write(self, frame):
            if index % config.INFERENCE_EVERY_N_FRAMES == 0:
                samples.append(1000 * (time.perf_counter() - start))
            digest.update(frame)

        def release(self):
            pass

    with (patch.object(cv2, "VideoCapture", return_value=Reader()),
          patch.object(cv2, "VideoWriter", return_value=Sink()),
          patch.object(cv2, "imshow"), patch.object(cv2, "waitKey", return_value=-1),
          patch.object(cv2, "destroyAllWindows"), patch.object(module, "draw_stats", stats)):
        module.run_inference()
    if len(samples) < 6 or len(samples) != len(counts):
        raise RuntimeError("Insufficient frames or inconsistent sampling")
    warm = samples[5:]
    report = dict(cpu=platform.processor(), threads=torch.get_num_threads(),
                  python=platform.python_version(), torch=torch.__version__,
                  opencv=cv2.__version__, numpy=np.__version__, ultralytics=ultralytics.__version__,
                  cuda=torch.cuda.is_available(), source_fps=fps, frames=index,
                  stride=config.INFERENCE_EVERY_N_FRAMES, warmup=5,
                  fps=1000 / np.mean(warm), p50_p95_p99_ms=np.percentile(warm, [50,95,99]).tolist(),
                  sha256=digest.hexdigest(), accepted=sum(counts))
    print(report)
    args.report.write_text(json.dumps(dict(report, ms=samples, counts=counts), indent=2))


if __name__ == "__main__":
    main()
