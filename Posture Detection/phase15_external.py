"""Local external validation only. All annotated classes participate in matching."""
from collections import Counter,defaultdict
import json
import re
import sys
from pathlib import Path
from zipfile import ZipFile

import cv2
import numpy as np
import torch

from phase11 import people, LABELS
from phase14_data import features
from phase14_train import Candidate, evaluate
from phase15_train import Fusion, Temporal, predict
from phase15_sequences import windows
from phase15_visual import backbone, crop, encode
from src.engine import Settings, YoloPose


def run(root, dest):
    torch.set_num_threads(3)
    cv2.setNumThreads(1)
    detector = YoloPose(Settings(image_size=960,detector_conf=.15))
    mobile = backbone(root/"p15/mobile.pth")
    frames = defaultdict(list)
    counts = Counter()
    boxes, labels, inputs, tiles, embeddings = [], [], [], [], []
    with ZipFile(root/"p15/video.zip") as z:
        for n,name in enumerate(sorted(p for p in z.namelist() if p.endswith(".jpg"))):
            if n%100==0:
                print(n,flush=True)
            frame = cv2.imdecode(np.frombuffer(z.read(name),np.uint8),cv2.IMREAD_COLOR)
            h,w = frame.shape[:2]
            annotation = name.replace("/images/","/labels/")[:-4]+".txt"
            gt = []
            for line in z.read(annotation).decode().splitlines():
                if not line.strip():
                    continue
                c,x,y,a,b = map(float,line.split())
                gt.append(({0:0,2:1,7:2}.get(c,-1),
                           [(x-a/2)*w,(y-b/2)*h,(x+a/2)*w,(y+b/2)*h]))
            poses = list(detector(frame))
            match = re.search(r"([^/]+)_mp4-(\d+)_", name)
            if match:
                frames[match[1],int(match[2])].extend(range(len(boxes),len(boxes)+len(poses)))
            targets = {}
            for row in people(gt,poses):
                if row["label"]>=0:
                    counts[row["status"]]+=1
                    if row["status"]=="matched":
                        targets[tuple(row["pose_box"])]=row["label"]
            for p in poses:
                boxes.append(p.box)
                labels.append(targets.get(tuple(p.box),-1))
                inputs.append(features(p.points) if any(not p.points[k]["occluded"] for k in
                              ("left_shoulder","right_shoulder")) else np.zeros(28,np.float32))
                tiles.append(crop(frame,p.box))
                if len(tiles)==64:
                    embeddings.append(encode(mobile,tiles))
                    tiles.clear()
    if tiles:
        embeddings.append(encode(mobile,tiles))
    checkpoint = torch.load(root/"run15/scb_hybrid.pt",weights_only=True,map_location="cpu")
    pose,model,gru = Candidate().eval(),Fusion().eval(),Temporal().eval()
    bundle = checkpoint["pose"]
    pose.load_state_dict(bundle["state"])
    model.load_state_dict(checkpoint["frame"])
    gru.load_state_dict(checkpoint["gru"])
    x = (torch.from_numpy(np.stack(inputs))-bundle["mean"])/bundle["scale"]
    rgb = (torch.from_numpy(np.concatenate(embeddings))-checkpoint["mean"])/checkpoint["scale"]
    with torch.no_grad():
        hidden = pose.net[:-1](x)
        base = pose.net[-1](hidden).softmax(1).numpy()
    y = np.array(labels)
    w = windows(frames,np.array(boxes))
    history,scores = predict((hidden,rgb,y,torch.from_numpy(w),base),model,gru,checkpoint["alpha"])
    report = dict(images=n+1,counts=counts)
    for key,mask in [("all",y>=0),("sequence",(y>=0)&history)]:
        report[key] = dict(support=np.bincount(y[mask],minlength=3).tolist())
        for kind,probs in scores.items():
            report[key][kind] = evaluate(y[mask],probs[mask])
    with dest.open("x") as f:
        json.dump(report,f,indent=2)
    print(counts,report["all"]["support"])


if __name__ == "__main__":
    run(Path(sys.argv[1]),Path(sys.argv[2]))
