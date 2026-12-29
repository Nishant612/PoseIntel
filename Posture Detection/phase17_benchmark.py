"""Synchronized multi-source replay. Separate tracking per camera, shared CPU models."""
from collections import deque
from pathlib import Path
from time import perf_counter
import json
import sys
import cv2
import numpy as np
import psutil
import torch

from src.engine import Engine, Settings
from src.occlusion import assess
from phase14_data import features
from phase15_visual import crop
from phase17_export import Encoder, Head, session


class Runtime:
    def __init__(self,run):
        self.encoder=session(run/"encoder.onnx")
        self.head=session(run/"head.onnx")
        self.history={}

    def reset(self):
        self.history.clear()

    def prune(self,keys):
        self.history={k:self.history[k] for k in keys if k in self.history}

    def batch(self,items,encode,score):
        self.prune([k for k,_,_ in items])
        if not items:
            return np.empty((0,3))
        pose=np.stack([features(p.points) for _,p,_ in items])
        rgb=np.stack([crop(img,p.box) for _,p,img in items])
        emb=encode(pose,rgb)
        seq=np.zeros((len(items),6,192),np.float32)
        lengths=np.zeros(len(items),np.int64)
        for i,((key,_,_),vector) in enumerate(zip(items,emb)):
            q=self.history.setdefault(key,deque(maxlen=6))
            q.append(vector.copy())
            seq[i,:len(q)]=np.stack(q)
            lengths[i]=len(q)
        return score(seq,lengths)

    def infer(self,items):
        return self.batch(items,lambda p,r:self.encoder.run(None,dict(pose=p,rgb=r))[0],
                          lambda x,l:self.head.run(None,dict(history=x,length=l))[0])


@torch.inference_mode()
def measure(root,run,rounds):
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    shared=Engine.load(Settings())
    cpu=psutil.Process()
    runtime=Runtime(run)
    ref=Runtime.__new__(Runtime)
    ref.history={}
    enc=Encoder(root).eval()
    head=Head(root,run).eval()
    def apply(module):
        return lambda a,b:module(torch.from_numpy(a),torch.from_numpy(b)).numpy()
    records=[]
    for n in (1,2,3):
        runtime.reset()
        ref.reset()
        engines=[Engine(Settings(),shared.detect,shared.classify) for _ in range(n)]
        sources=["intel","classroom","classvision"][:n]
        caps=[cv2.VideoCapture(str(root/(s+".mp4"))) for s in sources]
        times=[]
        max_error=0.
        try:
            for i in range(rounds+5):
                t=perf_counter()
                items=[]
                for camera,(engine,cap) in enumerate(zip(engines,caps)):
                    ok,frame=cap.read()
                    if not ok:
                        raise RuntimeError("Input ended early")
                    tracks=engine.observations(frame)
                    poses=[p for k,p in tracks]
                    items.extend(((camera,k),p,frame) for k,p in tracks
                                 if assess(p,poses).status!="insufficient")
                a=perf_counter()
                def ort():
                    return runtime.infer(items)
                def pyt():
                    return ref.batch(items,apply(enc),apply(head))
                first,second=(ort,pyt) if i%2 else (pyt,ort)
                p=first()
                b=perf_counter()
                q=second()
                c=perf_counter()
                if len(p):
                    max_error=max(max_error,float(abs(p-q).max()))
                    np.testing.assert_allclose(p,q,atol=1e-4,rtol=1e-4)
                if i>=5:
                    ot,pt=(b-a,c-b) if i%2 else (c-b,b-a)
                    times.append((a-t,ot,pt,len(p),cpu.memory_info().rss/1048576))
        finally:
            for cap in caps:
                cap.release()
        shared_s,ot,pt,size,rss=np.array(times).T
        result=dict(cameras=n,sources=sources,rounds=rounds,max_error=max_error,
                    peak_process_mb=float(rss.max()),mean_people_per_round=float(size.mean()),
                    shared_ms=float(shared_s.mean()*1000))
        for label,seconds in [("onnx",ot),("torch",pt)]:
            total=shared_s+seconds
            result[label]=dict(total_fps=float(n/total.mean()),fps_per_camera=float(1/total.mean()),
                               round_p95_ms=float(np.percentile(total,95)*1000),
                               classifier_ms=float(seconds.mean()*1000))
        print(result,flush=True)
        records.append(result)
    with (run/"benchmark.json").open("x") as f:
        json.dump(records,f,indent=2)


if __name__=="__main__":
    measure(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]))
