"""Opt-in batched inference. No worker, API or event writes."""
from collections import defaultdict,deque
import cv2
import numpy as np
from phase17_runtime import session
from phase14_data import features
from phase15_visual import crop
from src.engine import Pose
from src.Keypoints import build_person_keypoints
from src.tracking import SessionTracker
from src.occlusion import assess


def letterbox(frame,size):
    h,w=frame.shape[:2]
    gain=size/max(h,w)
    rw,rh=round(w*gain),round(h*gain)
    dx,dy=(-rw)%32,(-rh)%32
    tile=cv2.resize(frame,(rw,rh),interpolation=cv2.INTER_LINEAR)
    return cv2.copyMakeBorder(tile,dy//2,dy-dy//2,dx//2,dx-dx//2,
                              cv2.BORDER_CONSTANT,value=(114,114,114)),gain


def decode(pred,shape,original,gain):
    h,w=original[:2]
    data=pred[:,pred[4]>.1].T.copy()
    if not len(data):
        return []
    box=data[:,:4].copy()
    box[:,:2]-=box[:,2:]/2
    keep=np.asarray(cv2.dnn.NMSBoxes(box.tolist(),data[:,4].tolist(),.1,.7)).reshape(-1)[:300]
    if not len(keep):
        return []
    box=box[keep]
    box[:,2:]+=box[:,:2]
    pad=np.array([(shape[1]-w*gain)/2,(shape[0]-h*gain)/2])
    box-=np.tile(np.round(pad-.1),2)
    box/=gain
    box[:,::2]=box[:,::2].clip(0,w)
    box[:,1::2]=box[:,1::2].clip(0,h)
    points=data[keep,5:].reshape(-1,17,3)
    xy=points[:,:,:2]
    xy-=pad
    xy/=gain
    np.clip(xy,0,[w,h],out=xy)
    return [Pose(i,box[i],build_person_keypoints(xy,points[:,:,2],i),float(data[j,4]))
            for i,j in enumerate(keep)]


class Detector:
    def __init__(self,path,size=640):
        if size<32 or size%32:
            raise ValueError("Expected a multiple of 32")
        self.net=session(path)
        self.size=size

    def __call__(self,frames):
        groups=defaultdict(list)
        result={}
        for cam,img in frames.items():
            tile,gain=letterbox(img,self.size)
            groups[tile.shape].append((cam,tile,gain))
        for shape,rows in groups.items():
            batch=cv2.dnn.blobFromImages([r[1] for r in rows],1/255,swapRB=True)
            raw=self.net.run(None,{"images":batch})[0]
            for (cam,_,gain),pred in zip(rows,raw,strict=True):
                result[cam]=decode(pred,shape,frames[cam].shape,gain)
        return result


class Pipeline:
    def __init__(self,detect,classifiers):
        self.detect=detect
        self.encoder=session(classifiers/"encoder.onnx")
        self.head=session(classifiers/"head.onnx")
        self.trackers={}
        self.history={}

    def reset(self,cam):
        self.trackers.pop(cam,None)
        self.history.pop(cam,None)

    def update(self,frames):
        detected=self.detect(frames)
        items=[]
        for cam,img in frames.items():
            if cam not in self.trackers:
                self.trackers[cam]=SessionTracker()
            tracks=self.trackers[cam].update(detected[cam],img.shape)
            poses=[p for _,p in tracks]
            valid=[(k,p) for k,p in tracks if assess(p,poses).status!="insufficient"]
            old=self.history.get(cam,{})
            self.history[cam]={k:old.get(k,deque(maxlen=6)) for k,p in valid}
            items.extend((cam,k,p,img) for k,p in valid)
        if not items:
            return {}
        pose=np.stack([features(p.points) for _,_,p,_ in items])
        rgb=np.stack([crop(img,p.box) for _,_,p,img in items])
        emb=self.encoder.run(None,dict(pose=pose,rgb=rgb))[0]
        seq=np.zeros((len(items),6,192),np.float32)
        lengths=np.zeros(len(items),np.int64)
        for i,(cam,k,_,_) in enumerate(items):
            q=self.history[cam][k]
            q.append(emb[i].copy())
            seq[i,:len(q)]=np.stack(q)
            lengths[i]=len(q)
        probs=self.head.run(None,dict(history=seq,length=lengths))[0]
        return {(c,k):v for (c,k,_,_),v in zip(items,probs,strict=True)}


class Adaptive:
    """Limit sampling by measured service time. Refresh static scenes at least every 0.5 s."""
    def __init__(self):
        self.cost=.04
        self.last={}

    def observe(self,seconds):
        self.cost=.8*self.cost+.2*min(1.,max(.001,seconds))

    def due(self,cam,frame,now):
        thumb=cv2.resize(cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY),(64,36),interpolation=cv2.INTER_AREA)
        if cam in self.last:
            timestamp,old=self.last[cam]
            motion=cv2.absdiff(thumb,old).mean()
            interval=min(.5,max(1/30,self.cost*(.90 if motion>=2 else 1.4)))
            if now-timestamp<interval:
                return False
        self.last[cam]=(now,thumb)
        return True
