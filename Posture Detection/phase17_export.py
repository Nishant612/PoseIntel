"""Export FP32 CPU inference graphs and verify parity before benchmarking."""
import json
import sys
from pathlib import Path
import numpy as np
import torch
from torch import nn
import onnx
import onnxruntime as ort
from phase15_visual import backbone
from phase16_train import Supervised
from phase17_train import modules,calibrate


class Encoder(nn.Module):
    def __init__(self,root):
        super().__init__()
        c,pose,frame,_=modules(root)
        self.pose=pose.net[:-1]
        self.visual=frame.visual
        self.mobile=backbone(root/"p15/mobile.pth")
        self.register_buffer("mu",c["mean"])
        self.register_buffer("std",c["scale"])
        self.register_buffer("pm",c["pose"]["mean"])
        self.register_buffer("ps",c["pose"]["scale"])

    def forward(self,pose,rgb):
        img=(rgb.float()/255-torch.tensor([.485,.456,.406]))/torch.tensor([.229,.224,.225])
        visual=self.mobile(img.permute(0,3,1,2))
        return torch.cat([self.pose((pose-self.pm)/self.ps),self.visual((visual-self.mu)/self.std)],1)


def take(x,i):
    return x.gather(1,i[:,None,None].expand(-1,1,x.size(2))).squeeze(1)


class Head(nn.Module):
    def __init__(self,root,run):
        super().__init__()
        c,_,frame,self.temporal=modules(root)
        self.head=frame.head
        self.alpha=c["alpha"]
        ck=torch.load(run/"supervised17.pt",map_location="cpu",weights_only=True)
        self.net=Supervised()
        self.net.load_state_dict(ck["state"])
        self.weight=ck["weight"]
        self.temp=ck["temperature"]

    def forward(self,x,length):
        last=take(x,length-1)
        prior=take(self.temporal(x[:,:5,64:]),(length-2).clamp_min(0))
        valid=length[:,None]>1
        rgb=last[:,64:]
        v=torch.where(valid,rgb+self.alpha*(prior-rgb),rgb)
        base=self.head(torch.cat([last[:,:64],v],1)).softmax(1)
        delta=torch.cat((torch.zeros_like(x[:,:1]),x[:,1:]-x[:,:-1]),1)
        hidden=self.net.gru(self.net.input(torch.cat([x,delta],2)))[0]
        prob=self.net.out(take(hidden,length-1)).softmax(1)
        return calibrate(torch.where(valid,base+self.weight*(prob-base),base),self.temp)


def session(path):
    cfg=ort.SessionOptions()
    cfg.intra_op_num_threads=2
    cfg.inter_op_num_threads=1
    return ort.InferenceSession(str(path),cfg,providers=["CPUExecutionProvider"])


def export(model,args,names,path):
    if path.exists():
        raise FileExistsError(path)
    torch.onnx.export(model,args,str(path),input_names=names,output_names=["result"],
                      dynamic_axes={k:{0:"batch"} for k in names+["result"]},
                      opset_version=17,dynamo=False)
    onnx.checker.check_model(str(path))
    return session(path)


@torch.inference_mode()
def main(root,run):
    torch.set_num_threads(2)
    torch.manual_seed(17)
    enc,head=Encoder(root).eval(),Head(root,run).eval()
    a=export(enc,(torch.randn(2,28),torch.randint(256,(2,128,128,3),dtype=torch.uint8)),
             ["pose","rgb"],run/"encoder.onnx")
    b=export(head,(torch.randn(2,6,192),torch.tensor([1,6])),["history","length"],run/"head.onnx")
    report={}
    for n in (1,6,17):
        x=torch.randn(n,28)
        rgb=torch.randint(256,(n,128,128,3),dtype=torch.uint8)
        reference=enc(x,rgb).numpy()
        out=a.run(None,dict(pose=x.numpy(),rgb=rgb.numpy()))[0]
        np.testing.assert_allclose(out,reference,atol=3e-5,rtol=1e-4)
        report[f"encoder_{n}"]=float(abs(out-reference).max())
    for split in ["scb_test","video_test"]:
        z=np.load(run/(split+".npz"))
        x,l,p=z["x"],z["length"],z["p"]
        out=np.concatenate([b.run(None,dict(history=x[i:i+64],length=l[i:i+64]))[0]
                            for i in range(0,len(x),64)])
        np.testing.assert_allclose(out,p,atol=1e-5,rtol=1e-4)
        report[split]=dict(n=len(p),max_error=float(abs(out-p).max()),
                           flips=int((p.argmax(1)!=out.argmax(1)).sum()))
    print(report)
    (run/"parity.json").write_text(json.dumps(report,indent=2))


if __name__=="__main__":
    main(Path(sys.argv[1]),Path(sys.argv[2]))
