"""Create scene links before splitting, without using any labels or identities."""
import argparse
import json
from pathlib import Path
from zipfile import ZipFile

import cv2
import numpy as np


def scene_links(archive, dest):
    cv2.setNumThreads(1)
    with ZipFile(archive) as z:
        images = sorted(p for p in z.namelist() if "/images/" in p and p.endswith(".jpg"))
        vectors = []
        for image in images:
            a = cv2.imdecode(np.frombuffer(z.read(image), np.uint8), cv2.IMREAD_REDUCED_GRAYSCALE_8)
            v = cv2.resize(a, (32, 18), interpolation=cv2.INTER_AREA).astype(np.float32).ravel()
            v -= v.mean()
            vectors.append(v / max(np.linalg.norm(v), 1e-6))
    x = np.stack(vectors)
    pairs = []
    for start in range(0, len(x), 256):
        sim = x[start:start+256] @ x.T
        i, j = np.where(sim >= .92)
        pairs.extend((int(a+start), int(b)) for a,b in zip(i,j) if a+start < b)
    with dest.open("x") as f:
        json.dump(dict(images=images, links=pairs), f)
    print(len(images), len(pairs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    scene_links(args.archive, args.dest)
