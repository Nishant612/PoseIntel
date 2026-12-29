"""Opt-in SQ camera worker. Outputs per-track scores for six visible actions."""
from pathlib import Path
import numpy as np
from phase20_data import Detector,Buckets,features,tile
from phase18_runtime import SessionTracker,assess
from phase17_runtime import session

LABELS=('hand_raising','reading','writing','looking_forward','standing','turning_around')

def probabilities(logits):
    a=np.exp(logits-logits.max(1,keepdims=True))
    return a/a.sum(1,keepdims=True)

class Mobile:
    def __init__(self,folder,device=-1,size=320,hz=12):
        if not 0<hz<=60 or size<32 or size%32 or device < -1:
            raise ValueError('Invalid inference settings')
        folder=Path(folder)
        self.detect=Detector(folder/'pose.onnx',size)
        if device>=0:
            self.detect.net=Buckets(folder/'pose.onnx',device)
        self.model=session(folder/'candidate.onnx')
        self.interval=1/hz
        self.last={}
        self.history={}
        self.trackers={}

    def reset(self,cam):
        for store in (self.last,self.history,self.trackers):
            store.pop(cam,None)

    def sample(self,frames,now):
        """Monotonic seconds. Skip excess input without replaying stale results."""
        due={}
        for cam,img in frames.items():
            dt=now-self.last.get(cam,-np.inf)
            if dt<0 or dt>1:
                self.reset(cam)
            elif dt<self.interval-1e-9:
                continue
            due[cam]=img
        result=self.update(due) if due else {}
        self.last.update(dict.fromkeys(due,now))
        return result

    def update(self,frames):
        poses=self.detect(frames)
        items=[]
        for cam,img in frames.items():
            if cam not in self.trackers:self.trackers[cam]=SessionTracker()
            tracks=self.trackers[cam].update(poses[cam],img.shape)
            old=self.history.get(cam,{})
            self.history[cam]={}
            for k,p in tracks:
                if assess(p,[v for _,v in tracks]).status=='insufficient':continue
                items.append((cam,k,features(p.points),tile(img,p.box),old.get(k)))
        if not items:return {}
        z=self.model.run(None,dict(pose=np.stack([i[2] for i in items]),rgb=np.stack([i[3] for i in items])))[0]
        out={}
        for (cam,k,_,_,prev),row in zip(items,probabilities(z),strict=True):
            q=row if prev is None else .4*row+.6*prev
            self.history[cam][k]=q
            out[cam,k]=q.copy()
        return out
