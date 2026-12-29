"""Extract the complete SCB5 three-class archive into resumable JSONL shards."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from time import monotonic
from zipfile import ZipFile


def extract(archive, output, rank, workers):
    import cv2
    import numpy as np
    import torch
    from phase11 import annotations, people
    from src.engine import Settings, YoloPose

    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    model = YoloPose(Settings(image_size=960, detector_conf=.15))
    output.mkdir(exist_ok=True, parents=True)
    start = monotonic()
    with ZipFile(archive) as z:
        images = sorted(p for p in z.namelist() if "/images/" in p and p.endswith(".jpg"))
        if len(images) != 6864:
            raise ValueError("Expected the complete SCB5 Handrise Read Write release")
        for n in range(rank, len(images), workers):
            dest = output/f"{n:05}.json"
            if dest.exists():
                continue
            name = images[n]
            frame = cv2.imdecode(np.frombuffer(z.read(name), np.uint8), cv2.IMREAD_COLOR)
            h, w = frame.shape[:2]
            lines = z.read(name.replace("/images/", "/labels/")[:-4]+".txt").decode("utf-8-sig")
            labels, invalid = [], []
            for i, line in enumerate(lines.splitlines()):
                if not line.strip():
                    continue
                try:
                    labels.extend(annotations(line, w, h))
                except ValueError:
                    invalid.append(i+1)
            gray = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (17,16),
                              interpolation=cv2.INTER_AREA)
            fingerprint = np.packbits(gray[:,1:] > gray[:,:-1]).tobytes().hex()
            matches = list(people(labels, list(model(frame))))
            record = dict(image=name, digest=sha256(frame).hexdigest(), fingerprint=fingerprint,
                          invalid=invalid, counts=Counter(r["status"] for r in matches),
                          samples=[r for r in matches if r["status"] == "matched"])
            tmp = dest.with_suffix(".tmp")
            tmp.write_text(json.dumps(record, allow_nan=False))
            tmp.replace(dest)
            if n // workers % 250 == 0:
                print(rank, n, round(monotonic()-start, 1), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(args.workers) as pool:
        jobs = [pool.submit(extract, args.archive, args.output, i, args.workers)
                for i in range(args.workers)]
        for job in jobs:
            job.result()
