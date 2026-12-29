"""Six observable behaviors using the production engine's YOLO and track IDs."""
from pathlib import Path
import numpy as np
from src.engine import Engine,Estimate,YoloPose
from src.occlusion import assess
from phase14_data import features
from phase17_runtime import session
from phase20_data import tile
from phase20_runtime import LABELS,probabilities

NAMES=dict(enumerate(LABELS))
MODEL=Path(__file__).resolve().parent/'models'/'phase21'/'behavior21.onnx'

class BehaviorEngine(Engine):
    def __init__(self,settings,model=MODEL,detect=None):
        self.head=session(model)
        self.history={}
        super().__init__(settings,detect if detect is not None else YoloPose(settings),None)

    def reset(self):
        super().reset()
        self.history.clear()

    def estimate(self,observations):
        raise ValueError('Phase 21 requires RGB pixels. Call predict(frame).')

    def predict(self,frame):
        tracks=list(self.observations(frame))
        poses=[p for _,p in tracks]
        items=[]
        for slot,p in tracks:
            if assess(p,poses).status=='insufficient':continue
            try:x=features(p.points)
            except ValueError:continue
            items.append((slot,p,x,tile(frame,p.box)))
        previous=self.history if self.tracker is not None else {}
        self.history={}
        if not items:return []
        z=self.head.run(None,dict(pose=np.stack([v[2] for v in items]),rgb=np.stack([v[3] for v in items])))[0]
        results=[]
        for (slot,p,_,_),row in zip(items,probabilities(z),strict=True):
            q=.4*row+.6*previous[slot] if slot in previous else row
            self.history[slot]=q
            label=int(q.argmax())
            if q[label]>=self.threshold:
                results.append(Estimate(slot,p.box,label,float(q[label])))
        return results
