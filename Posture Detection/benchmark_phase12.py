"""Compare consecutive box associations without exporting video or identities."""
import argparse
import json
from pathlib import Path

import cv2
import torch

from phase11 import iou
from src.engine import Engine, Settings
from src.FeatureExtraction import extract_features


def measure(engine, video, limit):
    cap = cv2.VideoCapture(str(video))
    previous = []
    frames = tracks = usable = multi = pairs = swaps = slot_changes = 0
    ids = set()
    engine.reset()
    try:
        while frames < limit:
            ok, frame = cap.read()
            if not ok:
                break
            current = engine.observations(frame)
            assert len({k for k, _ in current}) == len(current)
            frames += 1
            tracks += len(current)
            multi += int(len(current) >= 2)
            for key, pose in current:
                ids.add(key)
                usable += int(extract_features(pose.points) is not None)
                matches = [(k, p) for k, p in previous if iou(p.box, pose.box) >= .7]
                if len(matches) == 1:
                    k, p = matches[0]
                    if sum(iou(q.box, p.box) >= .7 for _, q in current) == 1:
                        pairs += 1
                        swaps += int(k != key)
                        slot_changes += int(p.slot != pose.slot)
            previous = current
    finally:
        cap.release()
    if not frames:
        raise ValueError(f"No frames decoded from {video}")
    return dict(file=video.name, frames=frames, multi_person_frames=multi,
                observations=tracks, usable=usable, distinct_ids=len(ids),
                overlap_pairs=pairs, id_changes=swaps, slot_changes=slot_changes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("videos", nargs="+", type=Path)
    parser.add_argument("--frames", type=int, default=100)
    parser.add_argument("--size", type=int, default=640)
    args = parser.parse_args()
    torch.set_num_threads(2)
    engine = Engine.load(Settings(image_size=args.size))
    for video in args.videos:
        print(json.dumps(measure(engine, video, args.frames)), flush=True)
