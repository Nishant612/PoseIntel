from pathlib import Path
import json,sys,time
import cv2,numpy as np,torch
from phase18_runtime import Pipeline,Detector
from src.engine import Engine,Settings


def run(root,rounds):
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    model=Engine.load(Settings(tracking=False))
    def original(frames):
        return {cam:list(model.detect.detect(img,.1)) for cam,img in frames.items()}
    result=[]
    for n in (1,2,3):
        names=["intel","classroom","classvision"][:n]
        refs=[]
        for mode in ["legacy","p17","p18","fast512"]:
            engines=[Engine(Settings(tracking=False),model.detect,model.classify) for _ in names]
            detect=original if mode in ("legacy","p17") else Detector(root/"run18/pose.onnx",512 if mode=="fast512" else 640)
            pipe=Pipeline(detect,root/"run17")
            caps=[cv2.VideoCapture(str(root/(s+".mp4"))) for s in names]
            times=[]
            people=same=common=accepted=0
            try:
                for i in range(rounds+5):
                    start=time.perf_counter()
                    frames={k:v.read()[1] for k,v in enumerate(caps)}
                    if mode=="legacy":
                        pred={(k,e.slot):None for k,img in frames.items() for e in engines[k].predict(img)}
                    else:
                        pred=pipe.update(frames)
                    elapsed=time.perf_counter()-start
                    if i<5:
                        continue
                    times.append(elapsed)
                    if mode=="p17":
                        refs.append(pred)
                    people+=len(pred)
                    if mode!="legacy":
                        accepted+=sum(float(v.max())>=.7 for v in pred.values())
                    if mode in ("p18","fast512"):
                        ref=refs[i-5]
                        for key in ref.keys()&pred.keys():
                            common+=1
                            same+=int(ref[key].argmax()==pred[key].argmax())
            finally:
                for v in caps:
                    v.release()
            rec=dict(cams=n,mode=mode,rounds=rounds,fps=float(1/np.mean(times)),
                     p95=float(np.percentile(times,95)*1000),outputs=people,
                     accepted=accepted if mode!="legacy" else people,common=common,same=same)
            print(rec,flush=True)
            result.append(rec)
    with (root/"run18/replay.json").open("x") as f:
        json.dump(result,f,indent=2)


if __name__=="__main__":
    run(Path(sys.argv[1]),int(sys.argv[2]))
