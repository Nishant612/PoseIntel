"""Optional SQ source runner. Uses local source policy, reports aggregates, never publishes."""
import argparse
from collections import Counter,deque
import json
from pathlib import Path
import threading
import time

import cv2
import numpy as np
from phase18_runtime import Adaptive
from phase19_runtime import Accelerated
from phase17_runtime import session
from src.sources import load_sources


def reader(source,latest,key,stop):
    sequence=0
    for generation in range(source.retries+1):
        if stop.is_set():
            return
        cap=source.open()
        try:
            period=source.period(cap)
            while not stop.is_set():
                start=time.monotonic()
                ok,frame=cap.read()
                if not ok:
                    break
                sequence+=1
                latest[key]=(sequence,generation,time.monotonic(),frame)
                if period:
                    stop.wait(max(0,period-(time.monotonic()-start)))
        finally:
            cap.release()
        if source.kind=="FILE" or stop.wait(min(4,.25*2**min(generation,4))):
            return


def run(folder,config,seconds,size,device,recovery,adaptive):
    sources=load_sources(str(config))
    if not sources or seconds<=0:
        raise ValueError("Expected cameras and positive duration")
    pipe=Accelerated(folder,device,size)
    if recovery:
        pipe.head=session(folder/"recovery.onnx")
    sampling=Adaptive()
    stop=threading.Event()
    latest,last,generations={},{},{}
    stats={k:Counter() for k in sources}
    peaks={k:deque(maxlen=2048) for k in sources}
    threads=[threading.Thread(target=reader,args=(v,latest,k,stop),daemon=True)
             for k,v in sources.items()]
    for thread in threads:
        thread.start()
    start=time.monotonic()
    try:
        while time.monotonic()-start<seconds:
            frames={}
            for key,source in sources.items():
                if key not in latest:
                    continue
                index,generation,stamp,frame=latest[key]
                if last.get(key)==index:
                    continue
                last[key]=index
                if generations.get(key)!=generation:
                    pipe.reset(key)
                    sampling.last.pop(key,None)
                    generations[key]=generation
                if (time.monotonic()-stamp)*1000>source.max_age_ms:
                    stats[key]["expired"]+=1
                elif not adaptive or sampling.due(key,frame,time.monotonic()):
                    frames[key]=frame
                else:
                    stats[key]["sampled_out"]+=1
            if not frames:
                if not any(t.is_alive() for t in threads):
                    break
                time.sleep(.002)
                continue
            tick=time.monotonic()
            result=pipe.update(frames)
            sampling.observe(time.monotonic()-tick)
            for k in frames:
                stats[k]["processed"]+=1
            for (key,_),probs in result.items():
                peaks[key].append(float(probs.max()))
                stats[key]["accepted" if probs.max()>=.7 else "abstained"]+=1
        for k in sources:
            stats[k]["received"]=latest[k][0] if k in latest else 0
            if peaks[k]:
                stats[k]["median_confidence"]=float(np.median(peaks[k]))
        print(json.dumps(stats))
        if any(not v["processed"] for v in stats.values()):
            raise RuntimeError("At least one camera produced no processed frames")
    finally:
        stop.set()
        for thread in threads:
            thread.join(6)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("models",type=Path)
    parser.add_argument("config",type=Path)
    parser.add_argument("--seconds",type=float,default=30)
    parser.add_argument("--size",type=int,choices=(512,640),default=512)
    parser.add_argument("--device",type=int,default=-1,help="DirectML adapter index or -1 for CPU")
    parser.add_argument("--recovery",action="store_true",help="Evaluate experimental Phase 19 head")
    parser.add_argument("--adaptive",action="store_true",help="Prefer motion under load")
    args=parser.parse_args()
    cv2.setNumThreads(3)
    run(args.models,args.config,args.seconds,args.size,args.device,args.recovery,args.adaptive)
