"""Warm the GPU before starting the local sender and enforce a 30 FPS input check."""
import os,sys,time,json,threading
from pathlib import Path
import cv2
from phase18_rtsp import Feed,scans,trial
from phase19_runtime import Accelerated
from phase17_runtime import session


def run(root,device,seconds):
    os.environ["POSEINTEL_RTSP_HOSTS"]="127.0.0.1"
    cv2.setNumThreads(3)
    path=root/"intel.mp4"
    pipe=Accelerated(root/"run18",device)
    pipe.head=session(root/"run19/recovery.onnx")
    cap=cv2.VideoCapture(str(path))
    try:
        for _ in range(10):
            ok,img=cap.read()
            if not ok:
                raise ValueError("Video input")
            pipe.update({0:cv2.resize(img,(640,360))})
    finally:
        cap.release()
    pipe.reset(0)
    stop=threading.Event()
    feed=Feed(scans(path),stop)
    try:
        start=time.monotonic()
        while not feed.latest or feed.latest[0]<90:
            if time.monotonic()-start>15:
                raise RuntimeError("No stable stream")
            time.sleep(.02)
        trial([feed],pipe,5,False)
        metrics=trial([feed],pipe,seconds,False)
        print(metrics)
        if abs(metrics["streams"][0]["received_fps"]-30)>.2 or metrics["elapsed"]>seconds+1:
            raise RuntimeError("Invalid pacing")
        with (root/"run19/steady.json").open("x") as f:
            json.dump(metrics,f,indent=2)
    finally:
        stop.set()
        feed.listener.close()
        feed.reader.join(5)
        feed.server.join(5)


if __name__=="__main__":
    run(Path(sys.argv[1]),int(sys.argv[2]),int(sys.argv[3]))
