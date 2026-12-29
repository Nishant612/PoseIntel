"""Offline supervised candidate. All previous phases are read only."""
import csv
import json
from pathlib import Path
import sys
import numpy as np
import torch
from torch.nn import functional as F
from phase11 import LABELS
from phase14_train import Candidate, evaluate
from phase15_train import Fusion, Temporal
from phase16_train import Supervised, load, scores


def calibrate(p, temperature):
    return (p.clamp_min(1e-8).log()/temperature).softmax(-1)


def fit_temperature(p,y):
    temps = torch.linspace(.4,3.,261)
    losses = [F.nll_loss(calibrate(p,t).log(),y).item() for t in temps]
    return round(float(temps[np.argmin(losses)]),2)


def stats(y,p):
    top,label = p.max(1)
    correct = (label==y).float()
    bins = (top*10).long().clamp_max(9)
    ece = sum(abs(float((correct[bins==i]-top[bins==i]).sum())) for i in range(10))/len(y)
    mask = top>=.7
    return dict(n=len(y), accuracy=float(correct.mean()),macro_f1=evaluate(y.numpy(),p.numpy())["macro_f1"],
                nll=float(F.nll_loss(p.clamp_min(1e-8).log(),y)),ece=ece,
                brier=float((p-F.one_hot(y,3)).square().sum(1).mean()),
                coverage=float(mask.float().mean()),accepted=int(mask.sum()),
                accepted_accuracy=float(correct[mask].mean()) if mask.any() else None)


def keys(r):
    return {str(r["clip"]).split("_")[0],*map(str,r["hashes"])}


def extra(root,dest):
    blocked=set()
    for i in range(84):
        with np.load(root/"features16"/f"{i:03}.npz") as r:
            blocked.update(keys(r))
    rows=[]
    seen=set()
    with (dest/"expansion.csv").open("x",newline="") as f:
        w=csv.writer(f)
        w.writerow(["index","source","action","status"])
        for i in range(107):
            with np.load(root/"features17"/f"{i:03}.npz") as file:
                r=dict(file)
            if str(r["subject"]) not in ("ID1","ID2") or blocked & keys(r):
                raise ValueError("Source overlap")
            status="train"
            if not r["visible"].all():
                status="missing_pose"
            elif seen.intersection(r["hashes"]):
                status="duplicate"
            else:
                rows.append(r)
                seen.update(r["hashes"])
            w.writerow([i,str(r["clip"]),LABELS[int(r["y"])],status])
    return rows


def modules(root):
    c=torch.load(root/"run15/scb_hybrid.pt",map_location="cpu",weights_only=True)
    pose,frame,gru=Candidate().eval(),Fusion().eval(),Temporal().eval()
    for m,state in [(pose,c["pose"]["state"]),(frame,c["frame"]),(gru,c["gru"])]:
        m.load_state_dict(state)
    return c,pose,frame,gru


@torch.no_grad()
def embeddings(root,rows):
    c,pose,frame,_=modules(root)
    b=c["pose"]
    x=torch.from_numpy(np.stack([r["x"] for r in rows]))
    v=torch.from_numpy(np.stack([r["v"] for r in rows]))
    return torch.cat([pose.net[:-1]((x-b["mean"])/b["scale"]),
                      frame.visual((v-c["mean"])/c["scale"])],-1)


def train(root,dest):
    dest.mkdir(exist_ok=False)
    torch.set_num_threads(2)
    data,_=load(root)
    rows=extra(root,dest)
    x,l,y,_=[torch.cat(col) for col in zip(data["scb","train"],data["video","train"])]
    mask=l>1
    x=torch.cat((x[mask],embeddings(root,rows)))
    l=torch.cat((l[mask],torch.full((len(rows),),6)))
    y=torch.cat((y[mask],torch.tensor([int(r["y"]) for r in rows])))
    torch.manual_seed(17)
    model=Supervised()
    opt=torch.optim.AdamW(model.parameters(),lr=.002,weight_decay=.02)
    weights=torch.bincount(y).float().rsqrt()
    best=-1
    curve=[]
    # Model selection uses only video validation. SCB validation is for calibration.
    val=data["video","validation"]
    for epoch in range(1,16):
        model.train()
        for idx in torch.randperm(len(x)).split(64):
            loss=F.cross_entropy(model(x[idx],l[idx]),y[idx],weight=weights,label_smoothing=.05)
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(),1.)
            opt.step()
        model.eval()
        prob=torch.from_numpy(scores(model,val,.5))
        score=float(F.nll_loss(prob.log(),val[2]))
        curve.append(score)
        if best<0 or score<best:
            best=score
            chosen=epoch
            state={k:v.clone() for k,v in model.state_dict().items()}
    model.load_state_dict(state)
    val=data["scb","validation"]
    temp=fit_temperature(torch.from_numpy(scores(model,val,.5)),val[2])
    report=dict(counts=torch.bincount(y).tolist(),added=len(rows),epoch=chosen,temperature=temp,
                video_validation_loss=curve,labels=LABELS)
    torch.save(dict(state=state,temperature=temp,weight=.5,labels=list(LABELS)),dest/"supervised17.pt")
    for domain,split in [("scb","validation"),("scb","test"),("video","test")]:
        name=domain+"_"+split
        batch=data[domain,split]
        x,l,y,_=batch
        raw=torch.from_numpy(scores(model,batch,.5))
        p=calibrate(raw,temp)
        with np.load(root/"run16"/(name+".npz")) as f:
            old=torch.from_numpy(f["phase16"])
            np.testing.assert_array_equal(f["y"],y.numpy())
        for subset,m in [("",l>=1),("_history",l>1)]:
            report[name+subset]={k:stats(y[m],v[m]) for k,v in
                                 [("phase16",old),("raw",raw),("calibrated",p)]}
        if split=="test":
            np.savez(dest/(name+".npz"),x=x.numpy(),length=l.numpy(),p=p.numpy())
    (dest/"metrics.json").write_text(json.dumps(report,indent=2))
    print(report["counts"],chosen,temp,report["scb_test"])


if __name__=="__main__":
    train(Path(sys.argv[1]),Path(sys.argv[2]))
