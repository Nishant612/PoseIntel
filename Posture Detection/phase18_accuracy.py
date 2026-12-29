"""Repeat the Phase 17 labeled endpoint protocol with re-extracted poses."""
from pathlib import Path
from zipfile import ZipFile
import json
import sys

import cv2
import numpy as np
import torch
from phase16_extract import metadata
from phase17_runtime import Classifier17
from phase14_data import features
from phase15_visual import crop
from phase18_runtime import Detector
from src.engine import Settings,YoloPose


def test_clips(root):
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    ids=json.loads((root/"run16/report.json").read_text())["video_indices"]["test"]
    old=np.load(root/"run16/video_test.npz")
    clips=[]
    for i in ids:
        with ZipFile(root/"p16"/f"mid{i:03}.zip") as z:
            y,_,_=metadata(z.namelist())
            clips.append((y,[cv2.imdecode(np.frombuffer(z.read(p),np.uint8),1) for p in z.namelist()]))
    np.testing.assert_array_equal([c[0] for c in clips],old["y"])
    out={}
    cls=Classifier17(root/"run17",threshold=0.)
    for size in [416,640,512]:
        ref=YoloPose(Settings(image_size=size,detector_conf=.15))
        opt=Detector(root/"run18/pose.onnx",size)
        for kind in ["pt","ort"]:
            preds=[]
            conf=[]
            for i,(label,frames) in enumerate(clips):
                cls.reset(0)
                items=opt(dict(enumerate(frames))) if kind=="ort" else None
                for j,img in enumerate(frames):
                    candidates=items[j] if items is not None else list(ref(img))
                    valid=[p for p in candidates if p.score>.15 and any(not p.points[k]["occluded"]
                            for k in ("left_shoulder","right_shoulder"))]
                    if not valid:
                        break
                    p=max(valid,key=lambda p:float(np.prod(p.box[2:]-p.box[:2]))*p.score)
                    result=cls.update(0,[0],features(p.points)[None],crop(img,p.box)[None])[0]
                else:
                    preds.append(cls.labels.index(result["label"]))
                    conf.append(result["confidence"])
                    continue
                preds.append(-1)
                conf.append(0.)
            y=old["y"]
            accept=np.array(conf)>=.7
            row=dict(correct=int((preds==y).sum()),n=len(y),missing=preds.count(-1),
                     accepted=int(accept.sum()),correct_accepted=int(((preds==y)&accept).sum()),
                     pred=preds)
            out[kind+str(size)]=row
            print(kind,size,row,flush=True)
    with (root/"run18/accuracy.json").open("x") as f:
        json.dump(out,f,indent=2)


if __name__=="__main__":
    test_clips(Path(sys.argv[1]))

