"""Loopback only. Same source clips and reader policy as Phase 18."""
import json,os,sys,time,threading
from pathlib import Path
import cv2
from phase18_rtsp import Feed,scans,trial
from phase19_runtime import Accelerated
from phase17_runtime import session


def run(root,device,seconds):
    os.environ["POSEINTEL_RTSP_HOSTS"]="127.0.0.1"
    cv2.setNumThreads(3)
    clips=[scans(root/(n+".mp4")) for n in ["intel","classroom","classvision"]]
    report={}
    for count in [1,3]:
        stop=threading.Event()
        feeds=[]
        try:
            for clip in clips[:count]:
                feeds.append(Feed(clip,stop))
            t=time.monotonic()
            while any(f.latest is None for f in feeds):
                if time.monotonic()-t>20:
                    raise RuntimeError("Failed to open RTSP source")
                time.sleep(.05)
            for backend in [-1,device]:
                pipe=Accelerated(root/"run18",backend)
                if backend>=0:
                    pipe.head=session(root/"run19/recovery.onnx")
                for n in range(1,count+1):
                    for _ in range(3):
                        pipe.update({k:f.latest[2] for k,f in enumerate(feeds[:n])})
                result=trial(feeds,pipe,seconds,False)
                if result["elapsed"]>seconds+3 or any(c["received_fps"]<25 for c in result["streams"]):
                    raise RuntimeError("Timing invalid, rerun with uninterrupted feeds")
                with (root/"run19"/f"trial_{count}_{backend}.json").open("x") as f:
                    json.dump(result,f,indent=2)
                report[f"{count}_{backend}"]=result
                print(count,backend,[round(s["inferred_fps"],2) for s in result["streams"]],
                      result["p95_decode_to_result_ms"],flush=True)
        finally:
            stop.set()
            for f in feeds:
                f.listener.close()
                f.reader.join(5)
                f.server.join(5)
    with (root/"run19/rtsp.json").open("x") as f:
        json.dump(report,f,indent=2)


if __name__=="__main__":
    run(Path(sys.argv[1]),int(sys.argv[2]),int(sys.argv[3]))

