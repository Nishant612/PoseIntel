"""Paced, concurrent file replay. Report aggregate throughput including drain."""
import argparse
import json
import platform
from pathlib import Path
from threading import Lock
from time import monotonic, process_time

import cv2
import numpy as np
import torch
import config
from src.engine import Engine, Settings
from src.sources import Source
from src.streams import Stream


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--counts", type=int, nargs="+", default=[1, 2, 4, 8])
    parser.add_argument("--stride", type=int, default=4)
    parser.add_argument("--capacity", type=int, default=3)
    args = parser.parse_args()
    settings = Settings(stride=args.stride)
    source = Source("FILE", config.INPUT_VIDEO, stride=args.stride, capacity=args.capacity)
    shared = Engine.load(settings)
    capture = cv2.VideoCapture(config.INPUT_VIDEO)
    try:
        ok, frame = capture.read()
        if not ok:
            raise OSError("Cannot read sample")
        shared.predict(frame)
    finally:
        capture.release()
    report = dict(python=platform.python_version(), cpu=platform.processor(),
                  torch=torch.__version__, threads=torch.get_num_threads(), cuda=torch.cuda.is_available(),
                  opencv=cv2.__version__, stride=args.stride, capacity=source.capacity,
                  max_age_ms=source.max_age_ms, runs=[])
    for count in args.counts:
        if not 1 <= count <= 8:
            raise ValueError("Use 1–8 streams")
        model_lock = Lock()
        samples = [[] for _ in range(count)]
        streams = [Stream(source, Engine(settings, shared.detect, shared.classify),
                          model_lock, observe=lambda item, log=log: log.append(
                              [item["sequence"], item["latency_ms"]])) for log in samples]
        started = []
        begin, cpu = monotonic(), process_time()
        try:
            for stream in streams:
                stream.start()
                started.append(stream)
            for stream in started:
                stream.join(90)
        finally:
            for stream in started:
                stream.cancel()
            for stream in started:
                stream.join()
        seconds, cpu_seconds = monotonic()-begin, process_time()-cpu
        states = [stream.status() for stream in streams]
        for state in states:
            state.pop("latest")
            if state["state"] != "ended" or not state["processed"]:
                raise RuntimeError(state)
        times = [ms for log in samples for _, ms in log]
        run = dict(count=count, seconds=seconds, cpu_seconds=cpu_seconds,
                   aggregate_fps=len(times)/seconds, p50_p95_p99_ms=np.percentile(times,[50,95,99]).tolist(),
                   cameras=states, sequence_latency_ms=samples)
        report["runs"].append(run)
        args.output.write_text(json.dumps(report, indent=2))
        print(count, run["aggregate_fps"], [s["processed"] for s in states], flush=True)


if __name__ == "__main__":
    main()
