"""Paired video benchmark using identical ByteTrack observations for both policies."""
import argparse
from collections import Counter
import json
from pathlib import Path

import cv2
import torch

from src.engine import Engine, Settings


class Comparison:
    def __init__(self):
        self.quality = Counter()
        self.counts = [Counter(emitted=0, changes=0, interruptions=0, insufficient_emitted=0)
                       for _ in range(2)]
        self.last = [{}, {}]
        self.previous = [{}, {}]
        self.frames = 0

    def add(self, quality, old, new):
        self.frames += 1
        self.quality.update(q.status for q in quality.values())
        for i, estimates in enumerate([old, new]):
            now = {e.slot: e.label for e in estimates}
            c = self.counts[i]
            c["emitted"] += len(now)
            for key, label in now.items():
                c["insufficient_emitted"] += int(quality[key].status == "insufficient")
                c["changes"] += int(key in self.last[i] and self.last[i][key] != label)
                self.last[i][key] = label
            c["interruptions"] += len((self.previous[i].keys() & quality.keys()) - now.keys())
            self.previous[i] = now

    def report(self):
        return dict(frames=self.frames, visibility=self.quality, phase12=self.counts[0],
                    phase13=self.counts[1])


def measure(engine, video, limit):
    engine.reset()
    baseline = Engine(Settings(adaptive=False), engine.detect, engine.classify)
    result = Comparison()
    cap = cv2.VideoCapture(str(video))
    try:
        for _ in range(limit):
            ok, frame = cap.read()
            if not ok:
                break
            tracks = engine.observations(frame)
            engine.tracker.prune(baseline.smoother)
            old = baseline.estimate(tracks)
            new = engine.estimate(tracks)
            result.add(engine.pose_filter.quality, old, new)
    finally:
        cap.release()
    if not result.frames:
        raise ValueError(f"Cannot read {video}")
    return result.report()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("videos", nargs="+", type=Path)
    parser.add_argument("--frames", type=int, default=300)
    args = parser.parse_args()
    torch.set_num_threads(2)
    engine = Engine.load(Settings())
    for video in args.videos:
        print(json.dumps({video.name: measure(engine, video, args.frames)}), flush=True)
