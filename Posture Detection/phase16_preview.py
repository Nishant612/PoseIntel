"""Opt-in local video preview for Phase 16. No writes to the SQ event pipeline."""
import argparse
from collections import Counter, deque
from pathlib import Path

import cv2
import torch

from phase11 import LABELS
from phase16_train import Supervised
from phase14_data import features
from phase14_train import Candidate
from phase15_train import Fusion, Temporal
from phase15_visual import backbone, crop, encode
from src.engine import Engine, Settings
from src.occlusion import assess


class Preview:
    def __init__(self, weights, mobile, supervised):
        checkpoint = torch.load(supervised,map_location="cpu",weights_only=True)
        self.supervised = Supervised().eval()
        self.supervised.load_state_dict(checkpoint["state"])
        self.weight = checkpoint["weight"]
        c = torch.load(weights, map_location="cpu", weights_only=True)
        self.mobile = backbone(mobile)
        self.pose = Candidate().eval()
        self.frame = Fusion().eval()
        self.temporal = Temporal().eval()
        self.pose.load_state_dict(c["pose"]["state"])
        self.frame.load_state_dict(c["frame"])
        self.temporal.load_state_dict(c["gru"])
        self.c = c
        self.history = {}

    @torch.inference_mode()
    def update(self, image, tracks):
        poses = [p for _,p in tracks]
        valid = [(k,p) for k,p in tracks if assess(p,poses).status!="insufficient"]
        self.history = {k:self.history.get(k,deque(maxlen=5)) for k,p in valid}
        if not valid:
            return []
        rgb = torch.from_numpy(encode(self.mobile,[crop(image,p.box) for k,p in valid]))
        visual = self.frame.visual((rgb-self.c["mean"])/self.c["scale"])
        bundle = self.c["pose"]
        result = []
        for (k,p),v in zip(valid,visual):
            hist = self.history[k]
            raw = v
            if hist:
                pred = self.temporal(torch.stack(list(hist))[None,:,64:])[0,-1]
                v = torch.lerp(v,pred,self.c["alpha"])
            used = bool(hist)
            x = (torch.from_numpy(features(p.points))-bundle["mean"])/bundle["scale"]
            hidden = self.pose.net[:-1](x)
            prob = self.frame.head(torch.cat([hidden,v])).softmax(0)
            current = torch.cat([hidden,raw])
            if used:
                seq = torch.stack([*hist,current])[None]
                logits = self.supervised(seq, torch.tensor([seq.size(1)]))
                prob = torch.lerp(prob,logits[0].softmax(0),self.weight)
            hist.append(current)
            result.append((k,LABELS[int(prob.argmax())],float(prob.max()),used))
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("weights",type=Path)
    parser.add_argument("mobile",type=Path)
    parser.add_argument("supervised",type=Path)
    parser.add_argument("videos",nargs="+")
    parser.add_argument("--frames",type=int,default=30)
    args = parser.parse_args()
    torch.set_num_threads(2)
    engine = Engine.load(Settings())
    preview = Preview(args.weights,args.mobile,args.supervised)
    for video in args.videos:
        cap = cv2.VideoCapture(video)
        engine.reset()
        preview.history.clear()
        counts = Counter()
        try:
            for _ in range(args.frames):
                ok,img = cap.read()
                if not ok:
                    break
                counts["frames"] += 1
                for _,label,_,used in preview.update(img,engine.observations(img)):
                    counts[label] += 1
                    counts["history_used"] += int(used)
        finally:
            cap.release()
        if not counts["frames"]:
            raise ValueError(video)
        print(Path(video).name,dict(counts),flush=True)
