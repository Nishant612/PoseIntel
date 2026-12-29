"""Bounded asynchronous decode for offline replay. No skipped frames."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter
import json,sys
import cv2
import numpy as np
from phase19_runtime import Accelerated
from phase17_runtime import session


def measure(root,device,n,size,rounds,recovery=False):
    pipe=Accelerated(root/"run18",device,size)
    if recovery:
        pipe.head=session(root/"run19/recovery.onnx")
    caps=[cv2.VideoCapture(str(root/(s+".mp4"))) for s in ("intel","classroom","classvision")[:n]]
    times=[]
    outputs=accepted=0
    try:
        with ThreadPoolExecutor(max_workers=n) as pool:
            jobs=[pool.submit(cap.read) for cap in caps]
            for i in range(rounds+12):
                start=perf_counter()
                frames={k:j.result()[1] for k,j in enumerate(jobs)}
                if any(img is None for img in frames.values()):
                    raise RuntimeError("Video ended")
                if i+1<rounds+12:
                    jobs=[pool.submit(cap.read) for cap in caps]
                preds=pipe.update(frames)
                if i>=12:
                    times.append(perf_counter()-start)
                    outputs+=len(preds)
                    accepted+=sum(int(p.max()>=.7) for p in preds.values())
    finally:
        for cap in caps:
            cap.release()
    return dict(cameras=n,size=size,rounds=rounds,fps=1/float(np.mean(times)),
                p95_ms=float(np.percentile(times,95)*1000),outputs=outputs,accepted=accepted)


if __name__=="__main__":
    root=Path(sys.argv[1])
    cv2.setNumThreads(3)
    rows=[]
    for n,size in [(1,512),(1,416),(3,512)]:
        row=measure(root,int(sys.argv[2]),n,size,120,"--recovery" in sys.argv)
        print(row,flush=True)
        rows.append(row)
    with (root/"run19"/("candidate_replay.json" if "--recovery" in sys.argv else "prefetch.json")).open("x") as f:
        json.dump(rows,f,indent=2)
