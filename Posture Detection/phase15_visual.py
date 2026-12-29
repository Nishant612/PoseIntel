"""Frozen MobileNet features for the exact Phase 14 pose matches."""
from pathlib import Path
import hashlib
import json
from zipfile import ZipFile

import cv2
import numpy as np
import torch
from torchvision.models import mobilenet_v3_small

SHA = "047dcff4addef86ea5bc2eff13c9614dc11f47ab1160d0a71a25e7db994f4e1f"


def backbone(weights):
    if hashlib.sha256(weights.read_bytes()).hexdigest() != SHA:
        raise ValueError("Unexpected MobileNetV3 Small weights")
    model = mobilenet_v3_small()
    model.load_state_dict(torch.load(weights, weights_only=True, map_location="cpu"))
    model.classifier = torch.nn.Identity()
    return model.eval()


def crop(frame, box):
    x, y, r, b = box
    dx, dy = .09*(r-x), .09*(b-y)
    tile = frame[max(0,int(y-dy)):int(b+dy), max(0,int(x-dx)):int(r+dx)]
    return cv2.resize(tile, (128,128), interpolation=cv2.INTER_AREA)[:,:,::-1]


@torch.inference_mode()
def encode(model, tiles):
    x = torch.from_numpy(np.stack(tiles)).float()/255
    x = (x-torch.tensor([.485,.456,.406]))/torch.tensor([.229,.224,.225])
    return model(x.permute(0,3,1,2)).numpy()


def extract(root, dest):
    torch.set_num_threads(3)
    cv2.setNumThreads(1)
    model = backbone(root/"p15/mobile.pth")
    dest.mkdir(exist_ok=False)
    index = {}
    arrays = {}
    for split in ("train","validation","test"):
        with np.load(root/"run14"/(split+".npz")) as data:
            rows = list(zip(data["image"], data["person"]))
            arrays[split] = np.full((len(rows),580), np.nan, dtype=np.float32)
            for i, key in enumerate(rows):
                index[key] = (split,i)
    tiles, pending = [], []

    def flush():
        if tiles:
            for (split,k,box), vec in zip(pending, encode(model, tiles)):
                arrays[split][k] = np.r_[box,vec]
            tiles.clear()
            pending.clear()

    with ZipFile(root/"scb.zip") as z:
        for n in range(6864):
            record = json.loads((root/"scb14"/f"{n:05}.json").read_text())
            name = record["image"]
            frame = None
            for sample in record["samples"]:
                key = (name, sample["person"])
                if key not in index:
                    continue
                if frame is None:
                    frame = cv2.imdecode(np.frombuffer(z.read(name), np.uint8), cv2.IMREAD_COLOR)
                    if hashlib.sha256(frame).hexdigest() != record["digest"]:
                        raise ValueError(name)
                box = sample["pose_box"]
                tiles.append(crop(frame,box))
                pending.append((*index.pop(key),box))
                if len(tiles) == 64:
                    flush()
            if n%500 == 0:
                print(n,len(index),flush=True)
    flush()
    if index:
        raise ValueError("Missing Phase 14 rows")
    for split, a in arrays.items():
        if not np.isfinite(a).all():
            raise ValueError(split)
        np.save(dest/(split+".npy"),a)


if __name__ == "__main__":
    import sys
    extract(Path(sys.argv[1]), Path(sys.argv[2]))
