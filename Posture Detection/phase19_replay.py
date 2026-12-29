import json,sys,time
from pathlib import Path
import cv2,numpy as np
from phase19_runtime import Accelerated


def run(root,device,rounds):
    cv2.setNumThreads(1)
    out=[]
    for n in (1,2,3):
        refs=[]
        for backend in [-1,device]:
            pipe=Accelerated(root/"run18",backend)
            caps=[cv2.VideoCapture(str(root/(s+".mp4"))) for s in ("intel","classroom","classvision")[:n]]
            times=[]
            hits=common=accepted=total=0
            try:
                for i in range(rounds+8):
                    start=time.perf_counter()
                    frames={k:v.read()[1] for k,v in enumerate(caps)}
                    if any(f is None for f in frames.values()):
                        raise ValueError("Missing video frame")
                    pred=pipe.update(frames)
                    elapsed=time.perf_counter()-start
                    if i<8:
                        continue
                    times.append(elapsed)
                    total+=len(pred)
                    accepted+=sum(int(p.max()>=.7) for p in pred.values())
                    if backend==-1:
                        refs.append(pred)
                    else:
                        ref=refs[i-8]
                        for key in ref.keys()&pred.keys():
                            hits+=int(ref[key].argmax()==pred[key].argmax())
                            common+=1
            finally:
                for cap in caps:
                    cap.release()
            row=dict(cameras=n,device=backend,rounds=rounds,fps_per_camera=1/float(np.mean(times)),
                     p95_ms=float(np.percentile(times,95)*1000),total=total,accepted=accepted,
                     common=common,agree=hits)
            out.append(row)
            print(row,flush=True)
    with (root/"run19/replay.json").open("x") as f:
        json.dump(out,f,indent=2)


if __name__=="__main__":
    run(Path(sys.argv[1]),int(sys.argv[2]),int(sys.argv[3]))
