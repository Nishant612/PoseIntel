"""Portable CPU classifier for SQ's optional three-label candidate."""
from pathlib import Path
from collections import deque
import numpy as np


def session(path):
    import onnxruntime as ort
    options=ort.SessionOptions()
    options.intra_op_num_threads=2
    options.inter_op_num_threads=1
    return ort.InferenceSession(str(path),options,providers=["CPUExecutionProvider"])


class Classifier17:
    """Call once per processed camera frame. Use a new instance per worker."""
    labels=("hand_raising","reading","writing")

    def __init__(self, folder, threshold=.70):
        if not 0<=threshold<=1:
            raise ValueError("Invalid confidence threshold")
        self.encoder=session(Path(folder)/"encoder.onnx")
        self.head=session(Path(folder)/"head.onnx")
        self.threshold=threshold
        self.history={}

    def reset(self,camera):
        self.history.pop(camera,None)

    def update(self,camera,track_ids,pose,rgb):
        ids=list(track_ids)
        if len(set(ids))!=len(ids):
            raise ValueError("Duplicate track ID")
        if not ids:
            self.reset(camera)
            return []
        if (pose.shape!=(len(ids),28) or pose.dtype!=np.float32 or
                not np.isfinite(pose).all() or rgb.shape!=(len(ids),128,128,3) or rgb.dtype!=np.uint8):
            raise ValueError("Expected finite float32 pose features and uint8 RGB tiles")
        emb=self.encoder.run(None,dict(pose=pose,rgb=rgb))[0]
        previous=self.history.get(camera,{})
        pending={}
        for key,v in zip(ids,emb):
            q=deque(previous.get(key,()),maxlen=6)
            q.append(v.copy())
            pending[key]=q
        seq=np.zeros((len(ids),6,192),np.float32)
        lengths=np.array([len(q) for q in pending.values()],np.int64)
        for i,q in enumerate(pending.values()):
            seq[i,:len(q)]=np.stack(q)
        probs=self.head.run(None,dict(history=seq,length=lengths))[0]
        if not np.isfinite(probs).all():
            raise ValueError("Non-finite model output")
        self.history[camera]=pending
        return [dict(track=key,confidence=float(p.max()),
                     label=self.labels[int(p.argmax())] if p.max()>=self.threshold else None)
                for key,p in zip(ids,probs)]
