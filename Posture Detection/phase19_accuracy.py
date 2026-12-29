"""Measure held-out clip endpoints with the same input scale used for live replay."""
from pathlib import Path
import json,sys
from zipfile import ZipFile

import cv2
import numpy as np
from phase16_extract import metadata
from phase17_runtime import Classifier17,session
from phase14_data import features
from phase15_visual import crop
from phase19_runtime import Accelerated


def check(root,device):
    ids=json.loads((root/"run16/report.json").read_text())["video_indices"]["test"]
    pipe=Accelerated(root/"run18",device)
    model=Classifier17(root/"run18",threshold=0.)
    model.encoder=pipe.encoder
    head=session(root/"run19/recovery.onnx")
    base=json.loads((root/"run18/accuracy.json").read_text())["ort512"]
    report=[]
    for i in ids:
        with ZipFile(root/"p16"/f"mid{i:03}.zip") as z:
            target,_,_=metadata(z.namelist())
            images={j:cv2.imdecode(np.frombuffer(z.read(p),np.uint8),1) for j,p in enumerate(z.namelist())}
        poses=pipe.detect(images)
        model.reset(0)
        row=dict(index=i,target=target,base=-1,recovery=-1)
        for j,img in images.items():
            eligible=[p for p in poses[j] if p.score>.15 and any(not p.points[k]["occluded"]
                      for k in ("left_shoulder","right_shoulder"))]
            if not eligible:
                break
            p=max(eligible,key=lambda p:float(np.prod(p.box[2:]-p.box[:2]))*p.score)
            result=model.update(0,[0],features(p.points)[None],crop(img,p.box)[None])[0]
        else:
            x=np.stack(model.history[0][0])[None]
            v=head.run(None,dict(history=x,length=np.array([6],np.int64)))[0][0]
            row.update(base=model.labels.index(result["label"]),recovery=int(v.argmax()),
                       confidence=float(v.max()))
        report.append(row)
    print("GPU baseline parity",sum(r["base"]==k for r,k in zip(report,base["pred"])),
          "correct",sum(r["target"]==r["recovery"] for r in report),flush=True)
    with (root/"run19/accuracy.json").open("x") as f:
        json.dump(report,f,indent=2)


if __name__=="__main__":
    check(Path(sys.argv[1]),int(sys.argv[2]))
