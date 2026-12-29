"""Fit a residual linear classifier on pooled embeddings, with frozen previous models."""
import json,sys
from pathlib import Path
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from phase16_train import load
from phase17_train import stats
from phase17_export import Head,export,take


def pooled(x,l):
    live=(torch.arange(6,device=x.device)[None,:]<l[:,None]).float()
    average=(x*live[:,:,None]).sum(1)/l[:,None].float()
    return torch.cat([take(x,l-1),average],1)


class Recovery(nn.Module):
    def __init__(self,base):
        super().__init__()
        self.base=base
        self.linear=nn.Linear(384,3)
        self.weight=.5

    def forward(self,x,l):
        p=self.base(x,l)
        q=self.linear(pooled(x,l)).softmax(1)
        return p+self.weight*(q-p)


def fit(root):
    torch.set_num_threads(2)
    torch.manual_seed(19)
    dest=root/"run19"
    data,_=load(root)
    model=Recovery(Head(root,root/"run17").eval()).eval()
    x,l,y,_=data["scb","train"]
    h=pooled(x,l)
    vx,vl,vy,_=data["scb","validation"]
    with torch.no_grad():
        v0=model.base(vx,vl)
        vh=pooled(vx,vl)
    def quality(p):
        m=stats(vy,p)
        return (m["accuracy"]+m["macro_f1"])/2
    best=quality(v0)
    choice=(0,0.,0.)
    state=model.linear.state_dict()
    for power in (0.,.5,1.):
        linear=nn.Linear(384,3)
        opt=torch.optim.AdamW(linear.parameters(),lr=.002,weight_decay=.05)
        weights=torch.bincount(y).float().pow(-power)
        for epoch in range(1,16):
            for ids in torch.randperm(len(y)).split(512):
                loss=F.cross_entropy(linear(h[ids]),y[ids],weight=weights)
                opt.zero_grad()
                loss.backward()
                opt.step()
            with torch.no_grad():
                q=linear(vh).softmax(1)
                for w in (.2,.4,.6,.8):
                    score=quality(v0+w*(q-v0))
                    if score>best:
                        best=score
                        state={k:v.clone() for k,v in linear.state_dict().items()}
                        choice=(epoch,power,w)
    model.linear.load_state_dict(state)
    model.weight=choice[-1]
    report=dict(selection=choice)
    with torch.no_grad():
        onnx=export(model,(vx[:3],vl[:3]),["history","length"],dest/"recovery.onnx")
        for domain,name in [("scb","validation"),("scb","test"),("video","test")]:
            x,l,y,_=data[domain,name]
            p=model.base(x,l)
            q=model(x,l)
            pred=onnx.run(None,dict(history=x.numpy(),length=l.numpy()))[0]
            np.testing.assert_allclose(pred,q.numpy(),atol=1e-5)
            for suffix,mask in [("",l>0),("_history",l>1)]:
                report[domain+"_"+name+suffix]={k:stats(y[mask],v[mask]) for k,v in
                                             [("phase18",p),("candidate",q)]}
    print(choice,report["scb_test"],flush=True)
    with (dest/"recovery.json").open("x") as f:
        json.dump(report,f,indent=2)


if __name__=="__main__":
    fit(Path(sys.argv[1]))
