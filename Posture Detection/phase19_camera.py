"""Compare the opening four seconds and later actions without changing the threshold."""
import json,sys
from pathlib import Path
import cv2
import numpy as np
from phase19_runtime import Accelerated
from phase17_runtime import session


def run(root,device,recovery=False):
    cv2.setNumThreads(1)
    pipe=Accelerated(root/"run18",device)
    if recovery:
        pipe.head=session(root/"run19/recovery.onnx")
    cap=cv2.VideoCapture(str(root/"classvision.mp4"))
    report={}
    try:
        for name,start in [("opening",0),("reading_window",355),("later",760)]:
            cap.set(1,start)
            frames=[]
            for i in range(120):
                ok,img=cap.read()
                if not ok:
                    raise ValueError("Missing frame")
                frames.append(img)
            for mode in ["native","rtsp_like"]:
                pipe.reset("cam")
                rows={}
                for img in frames:
                    if mode=="rtsp_like":
                        img=cv2.imdecode(cv2.imencode(".jpg",cv2.resize(img,(640,360)),
                             [cv2.IMWRITE_JPEG_QUALITY,75])[1],cv2.IMREAD_COLOR)
                    pred=pipe.update({"cam":img})
                    for (_,track),prob in pred.items():
                        rows.setdefault(track,[]).append(prob)
                report[name+"_"+mode]={k:dict(n=len(p),median=float(np.median(np.max(p,1))),
                   accepted=int((np.max(p,1)>=.70).sum()),mean=np.mean(p,0).tolist(),
                   top=np.bincount(np.argmax(p,1),minlength=3).tolist()) for k,p in rows.items()}
                print(name,mode,report[name+"_"+mode],flush=True)
    finally:
        cap.release()
    with (root/"run19"/("camera_recovery.json" if recovery else "camera.json")).open("x") as f:
        json.dump(report,f,indent=2)


if __name__=="__main__":
    run(Path(sys.argv[1]),int(sys.argv[2]),"--recovery" in sys.argv)
