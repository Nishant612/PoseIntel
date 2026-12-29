"""Collect order-preserving visual tracks from the three Phase 13 clips."""
import json
from pathlib import Path
import sys
import cv2
import numpy as np
import torch
from phase15_visual import backbone, crop, encode


def collect(root, dest):
    torch.set_num_threads(2)
    model = backbone(root/"p15/mobile.pth")
    tiles, arrays, keys = [], [], []
    for name in ["intel","classroom","classvision"]:
        cap = cv2.VideoCapture(str(root/(name+".mp4")))
        with (root/"p13"/(name+".jsonl")).open() as f:
            for i, line in enumerate(f):
                ok, frame = cap.read()
                if not ok:
                    raise ValueError(name)
                if i%3:
                    continue
                for track,box,_,_ in json.loads(line)[0]:
                    keys.append((name,track,i//3))
                    tiles.append(crop(frame,box))
                    if len(tiles)==64:
                        arrays.append(encode(model,tiles))
                        tiles.clear()
        cap.release()
    if tiles:
        arrays.append(encode(model,tiles))
    ix = {k:i for i,k in enumerate(keys)}
    samples = [[ix[name,track,t-j] for j in reversed(range(6))]
               for name,track,t in keys if all((name,track,t-j) in ix for j in range(6))]
    print(len(keys),len(samples))
    with dest.open("xb") as f:
        np.savez_compressed(f,features=np.concatenate(arrays), windows=samples)


if __name__ == "__main__":
    collect(Path(sys.argv[1]),Path(sys.argv[2]))
