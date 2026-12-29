"""A local RTSP/TCP server for looped classroom JPEG frames (RTP payload 26)."""
import socket
import struct
import threading
import time

import cv2
import numpy as np

from src.sources import Source


def serve(listener, scans, stop):
    try:
        peer, _ = listener.accept()
        with peer:
            peer.settimeout(5)
            stream = peer.makefile("rb")
            with stream:
                while line := stream.readline():
                    method = line.split()[0]
                    headers = {}
                    while (line := stream.readline()) not in (b"\r\n", b""):
                        k, v = line.decode().split(":", 1)
                        headers[k.lower()] = v.strip()
                    body = ""
                    extra = ""
                    if method == b"OPTIONS":
                        extra = "Public: OPTIONS, DESCRIBE, SETUP, PLAY, TEARDOWN\r\n"
                    elif method == b"DESCRIBE":
                        extra = "Content-Type: application/sdp\r\n"
                        body = ("v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\ns=Local\r\n"
                                "c=IN IP4 127.0.0.1\r\nt=0 0\r\nm=video 0 RTP/AVP 26\r\n"
                                "a=rtpmap:26 JPEG/90000\r\na=control:track1\r\n")
                    elif method == b"SETUP":
                        extra = "Transport: RTP/AVP/TCP;unicast;interleaved=0-1\r\n"
                    response = (f"RTSP/1.0 200 OK\r\nCSeq: {headers['cseq']}\r\n"
                                f"Session: 12345\r\n{extra}Content-Length: {len(body)}\r\n\r\n{body}")
                    peer.sendall(response.encode())
                    if method == b"PLAY":
                        break
                start=time.monotonic()
                seq=0
                while not stop.is_set():
                    scan=scans[seq%len(scans)]
                    rtp=struct.pack("!BBHII",128,154,seq%65536,(seq*3000)%4294967296,1)
                    payload=rtp+bytes([0,0,0,0,1,75,80,45])+scan
                    peer.sendall(struct.pack("!BBH",36,0,len(payload))+payload)
                    seq+=1
                    stop.wait(max(0,start+seq/30-time.monotonic()))
    except OSError:
        pass


import os
import sys
import json
from pathlib import Path
from collections import Counter
import psutil
import torch
from phase18_runtime import Pipeline,Detector,Adaptive
from src.engine import Engine,Settings


def scans(path):
    cap=cv2.VideoCapture(str(path))
    out=[]
    try:
        for _ in range(120):
            ok,frame=cap.read()
            if not ok:
                raise ValueError(path)
            img=cv2.resize(frame,(640,360))
            jpg=cv2.imencode(".jpg",img,[cv2.IMWRITE_JPEG_QUALITY,75])[1].tobytes()
            pos=jpg.index(b"\xff\xda")
            scan=jpg[pos+2+int.from_bytes(jpg[pos+2:pos+4],"big"):-2]
            if len(scan)>65515:
                raise ValueError("RTP packet too large")
            out.append(scan)
    finally:
        cap.release()
    return out


class Feed:
    def __init__(self,images,stop):
        self.stop=stop
        self.listener=socket.socket()
        self.listener.bind(("127.0.0.1",0))
        self.listener.listen(1)
        self.listener.settimeout(8)
        self.server=threading.Thread(target=serve,args=(self.listener,images,stop),daemon=True)
        self.server.start()
        port=self.listener.getsockname()[1]
        self.latest=None
        self.error=False
        self.reader=threading.Thread(target=self.read,args=(port,),daemon=True)
        self.reader.start()

    def read(self,port):
        capture=Source("RTSP",f"rtsp://127.0.0.1:{port}/local").open()
        count=0
        try:
            while not self.stop.is_set():
                ok,frame=capture.read()
                if not ok:
                    self.error=not self.stop.is_set()
                    break
                count+=1
                self.latest=(count,time.monotonic(),frame)
        finally:
            capture.release()


def trial(feeds,pipe,seconds,adaptive):
    sampler=Adaptive()
    last=[f.latest[0] for f in feeds]
    first=last.copy()
    accepted=Counter()
    skipped=Counter()
    inferred=Counter()
    ages=[]
    batch=[]
    rss=[]
    cpu=psutil.Process()
    start=time.monotonic()
    while time.monotonic()-start<seconds:
        frames={}
        times={}
        for k,f in enumerate(feeds):
            index,t,frame=f.latest
            if f.error or time.monotonic()-t>2:
                raise RuntimeError("RTSP stream stalled")
            if index==last[k]:
                continue
            last[k]=index
            if adaptive and not sampler.due(k,frame,time.monotonic()):
                skipped[k]+=1
                continue
            frames[k]=frame
            times[k]=t
        if not frames:
            time.sleep(.002)
            continue
        tick=time.monotonic()
        preds=pipe.update(frames)
        end=time.monotonic()
        sampler.observe(end-tick)
        for (k,_),probs in preds.items():
            accepted[k]+=int(probs.max()>=.7)
        for k in frames:
            ages.append((end-times[k])*1000)
            inferred[k]+=1
        batch.append(len(frames))
        rss.append(cpu.memory_info().rss/1048576)
    elapsed=time.monotonic()-start
    cameras=[]
    for k,f in enumerate(feeds):
        received=f.latest[0]-first[k]
        cameras.append(dict(received=received,received_fps=received/elapsed,processed=inferred[k],
                            inferred_fps=inferred[k]/elapsed,sampled_out=skipped[k],
                            superseded_or_pending=received-inferred[k]-skipped[k],accepted=accepted[k]))
    return dict(streams=cameras,elapsed=elapsed,mean_batch=float(np.mean(batch)),
                p95_decode_to_result_ms=float(np.percentile(ages,95)),peak_rss_mib=max(rss))


def run(root,seconds):
    os.environ["POSEINTEL_RTSP_HOSTS"]="127.0.0.1"
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    model=Engine.load(Settings(tracking=False))
    detectors={"phase17":lambda frames:{k:list(model.detect.detect(v,.1)) for k,v in frames.items()},
               "phase18":Detector(root/"run18/pose.onnx"),"adaptive512":Detector(root/"run18/pose.onnx",512)}
    clips=[scans(root/(s+".mp4")) for s in ("intel","classroom","classvision")]
    stop=threading.Event()
    feeds=[]
    report={}
    try:
        for clip in clips:
            feeds.append(Feed(clip,stop))
        start=time.monotonic()
        while any(f.latest is None for f in feeds):
            if time.monotonic()-start>16:
                raise RuntimeError("RTSP setup failed")
            time.sleep(.05)
        for mode in ["phase17","phase18","adaptive640","adaptive512"]:
            pipe=Pipeline(detectors["phase18" if mode=="adaptive640" else mode],root/"run17")
            for _ in range(3):
                pipe.update({k:f.latest[2] for k,f in enumerate(feeds)})
            report[mode]=trial(feeds,pipe,seconds,mode.startswith("adaptive"))
            print(mode,report[mode],flush=True)
        with (root/"run18/rtsp.json").open("x") as f:
            json.dump(report,f,indent=2)
    finally:
        stop.set()
        for feed in feeds:
            feed.listener.close()
            feed.reader.join(5)
            feed.server.join(5)


if __name__=="__main__":
    run(Path(sys.argv[1]),int(sys.argv[2]))
