"""Opt-in DirectML acceleration. One Pipeline per serialized worker."""
from collections import OrderedDict
from pathlib import Path
import numpy as np
import onnxruntime as ort
from phase18_runtime import Detector, Pipeline
from phase17_runtime import session


def fixed_session(path,shape,device):
    if "DmlExecutionProvider" not in ort.get_available_providers():
        raise RuntimeError("DirectML is unavailable. Use device=-1 for CPU.")
    cfg=ort.SessionOptions()
    cfg.enable_mem_pattern=False
    cfg.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
    cfg.intra_op_num_threads=2
    cfg.log_severity_level=3
    for key,value in shape.items():
        cfg.add_free_dimension_override_by_name(key,int(value))
    s=ort.InferenceSession(str(path),cfg,providers=[
        ("DmlExecutionProvider",{"device_id":str(device)}),"CPUExecutionProvider"])
    if s.get_providers()[0]!="DmlExecutionProvider":
        raise RuntimeError("Requested GPU could not initialize")
    s.disable_fallback()
    return s


class Buckets:
    def __init__(self,path,device):
        self.path=path
        self.device=device
        self.cache=OrderedDict()

    def run(self,outputs,inputs):
        n=len(next(iter(inputs.values())))
        if "images" in inputs:
            _,_,h,w=inputs["images"].shape
            shape=dict(batch=n,height=h,width=w,anchors=h*w*21//1024)
        else:
            bucket=next((v for v in (2,4,8,16,32,64) if n<=v),n)
            shape=dict(batch=bucket)
            if bucket!=n:
                inputs={k:np.concatenate([x,np.zeros((bucket-n,*x.shape[1:]),x.dtype)]) for k,x in inputs.items()}
        key=tuple(shape.items())
        if key not in self.cache:
            if len(self.cache)>=6:
                self.cache.popitem(last=False)
            self.cache[key]=fixed_session(self.path,shape,self.device)
        self.cache.move_to_end(key)
        return [self.cache[key].run(outputs,inputs)[0][:n]]


class Accelerated(Pipeline):
    def __init__(self,folder,device=1,size=512):
        folder=Path(folder)
        if device==-1:
            super().__init__(Detector(folder/"pose.onnx",size),folder)
            return
        if size<32 or size%32 or device<0:
            raise ValueError("Invalid size or adapter")
        self.detect=Detector.__new__(Detector)
        self.detect.size=size
        self.detect.net=Buckets(folder/"pose.onnx",device)
        self.encoder=Buckets(folder/"encoder.onnx",device)
        self.head=session(folder/"head.onnx")
        self.history={}
        self.trackers={}
