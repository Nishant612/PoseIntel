"""Decode selected RGB action excerpts locally. No labels are inferred from images."""
import hashlib
import re
import sys
import time
from pathlib import Path
from zipfile import ZipFile

import cv2
import numpy as np
import torch

from phase14_data import features
from phase15_visual import backbone, encode, crop
from src.engine import YoloPose, Settings

ACTIONS = ("Raising_Hand","Reading","Writting")


def metadata(names):
    if len(names) != 6 or len({Path(n).parent for n in names}) != 1:
        raise ValueError("Expected a single six-frame excerpt")
    frames = [int(re.search(r"frame(\d+)\.png$",n)[1]) for n in names]
    if not np.all(np.diff(frames)==1):
        raise ValueError("Nonconsecutive frames")
    _,action,subject,clip,_ = names[0].split("/")
    if subject not in ("ID1","ID2","ID3","ID4"):
        raise ValueError(subject)
    return ACTIONS.index(action), subject, clip


def extract(root, dest):
    dest.mkdir(exist_ok=True)
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    detect = YoloPose(Settings(image_size=416,detector_conf=.15))
    net = backbone(root/"p15/mobile.pth")
    for i in range(107):
        path = root/"p17"/f"mid{i:03}.zip"
        target = dest/f"{i:03}.npz"
        if target.exists():
            continue
        for _ in range(240):
            if path.exists():
                break
            time.sleep(2)
        xs,tiles,hashes,visible = [],[],[],[]
        with ZipFile(path) as z:
            y,subject,clip = metadata(z.namelist())
            for name in z.namelist():
                img=cv2.imdecode(np.frombuffer(z.read(name),np.uint8),cv2.IMREAD_COLOR)
                hashes.append(hashlib.sha256(img).hexdigest())
                poses=[p for p in detect(img) if any(not p.points[k]["occluded"]
                        for k in ("left_shoulder","right_shoulder"))]
                visible.append(bool(poses))
                if poses:
                    p=max(poses,key=lambda p:float(np.prod(p.box[2:]-p.box[:2]))*p.score)
                    xs.append(features(p.points))
                    tiles.append(crop(img,p.box))
                else:
                    xs.append(np.zeros(28,np.float32))
                    tiles.append(crop(img,[0,0,img.shape[1],img.shape[0]]))
        with target.open("xb") as f:
            np.savez(f,x=np.stack(xs),v=encode(net,tiles),y=y,subject=subject,clip=clip,
                     hashes=hashes,visible=visible)
        if i%10==0:
            print(i,flush=True)


if __name__=="__main__":
    extract(Path(sys.argv[1]),Path(sys.argv[2]))

