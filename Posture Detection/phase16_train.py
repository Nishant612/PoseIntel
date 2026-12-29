"""Supervised causal GRU on frozen Phase 15 features. No production imports write files."""
import copy
from collections import Counter
import json
from pathlib import Path
import sys

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from phase11 import LABELS
from phase14_train import Candidate, evaluate
from phase15_train import Fusion, Temporal, split, predict

SPLITS = ("train","validation","test")


def partition(records):
    # Prefer the held-out record when the same recording code appears under other IDs.
    used = set()
    result = {}
    for name,subjects in [("test",{"ID4"}), ("validation",{"ID3"}), ("train",{"ID1","ID2"})]:
        keep, local = [], set()
        for i,r in enumerate(records):
            if str(r["subject"]) not in subjects:
                continue
            keys = {str(r["clip"]).split("_")[0],*map(str,r["hashes"])}
            if keys & used or not r["visible"].all():
                continue
            keep.append(i)
            local.update(keys)
        used.update(local)
        result[name] = keep
    return result


class Supervised(nn.Module):
    def __init__(self):
        super().__init__()
        self.input = nn.Sequential(nn.LayerNorm(384),nn.Linear(384,64),nn.GELU(),nn.Dropout(.25))
        self.gru = nn.GRU(64,48,batch_first=True)
        self.out = nn.Sequential(nn.Dropout(.25),nn.Linear(48,3))

    def forward(self, x, lengths):
        delta = torch.diff(x,dim=1,prepend=x[:,:1])
        hidden = self.gru(self.input(torch.cat((x,delta),dim=-1)))[0]
        return self.out(hidden[torch.arange(len(x)),lengths-1])


def assemble(embedding, windows, y, baseline):
    lengths = (windows>=0).sum(1)
    ids = torch.arange(6)[None,:]+6-lengths[:,None]
    indices = torch.gather(windows,1,ids.clamp_max(5))
    return embedding[indices],lengths,y,torch.as_tensor(baseline).float()


@torch.no_grad()
def load(root):
    checkpoint = torch.load(root/"run15/scb_hybrid.pt",weights_only=True,map_location="cpu")
    b = checkpoint["pose"]
    pose, model, gru = Candidate().eval(), Fusion().eval(), Temporal().eval()
    pose.load_state_dict(b["state"])
    model.load_state_dict(checkpoint["frame"])
    gru.load_state_dict(checkpoint["gru"])
    records = []
    for i in range(84):
        with np.load(root/"features16"/f"{i:03}.npz") as f:
            records.append(dict(f))
    keep = partition(records)
    data = {}
    for name in SPLITS:
        h,rgb,y,w,base = split(root,name,pose,b)
        rgb = (rgb-checkpoint["mean"])/checkpoint["scale"]
        _,prob = predict((h,rgb,y,w,base),model,gru,checkpoint["alpha"])
        if name!="train":
            with np.load(root/"run15"/(name+".npz")) as old:
                np.testing.assert_allclose(prob["hybrid"],old["hybrid"],atol=1e-5)
                np.testing.assert_array_equal(y.numpy(),old["y"])
        data["scb",name] = assemble(torch.cat((h,model.visual(rgb)),1),w,y,prob["hybrid"])
        rows = [records[i] for i in keep[name]]
        x = torch.from_numpy(np.concatenate([r["x"] for r in rows]))
        raw = torch.from_numpy(np.concatenate([r["v"] for r in rows]))
        h = pose.net[:-1]((x-b["mean"])/b["scale"])
        rgb = (raw-checkpoint["mean"])/checkpoint["scale"]
        y = torch.tensor([int(r["y"]) for r in rows])
        if len(y.unique())!=3:
            raise ValueError("Incomplete video class coverage")
        w = torch.arange(len(raw)).reshape(-1,6)
        # Phase 15's endpoint pose plus its prediction from the five preceding images.
        visual = model.visual(rgb)
        prev = gru(visual[w[:,:-1]])[:,-1]
        last = torch.lerp(visual[w[:,-1]],prev,checkpoint["alpha"])
        baseline = model.head(torch.cat((h[w[:,-1]],last),1)).softmax(1)
        data["video",name] = assemble(torch.cat((h,visual),1),w,y,baseline)
    return data,keep


def combine(base, logits, lengths, weight):
    mixed = torch.lerp(base,logits.softmax(1),weight)
    return torch.where((lengths>1)[:,None],mixed,base)


@torch.no_grad()
def scores(net, batch, weight):
    x,l,y,p = batch
    logits = net(x,l)
    return combine(p,logits,l,weight).numpy()


def metrics(batch,probs,temporal_only=False):
    _,lengths,y,_ = batch
    m = (lengths>1).numpy() if temporal_only else np.ones(len(y),dtype=bool)
    return evaluate(y.numpy()[m],probs[m])


def train(root,out):
    out.mkdir(exist_ok=False)
    torch.set_num_threads(2)
    torch.manual_seed(16)
    data,keep = load(root)
    net = Supervised()
    opt = torch.optim.AdamW(net.parameters(),lr=.002,weight_decay=.02)
    batches = [data[d,"train"] for d in ("scb","video")]
    x,l,y,_ = [torch.cat(col) for col in zip(*batches)]
    eligible = l>1
    x,l,y = x[eligible],l[eligible],y[eligible]
    # Temper class weights so the single SCB hand-raise sequence cannot dominate.
    weights = torch.bincount(y).float().rsqrt()
    best = -1
    curve = []
    for epoch in range(1,41):
        net.train()
        for idx in torch.randperm(len(y)).split(64):
            pred = net(x[idx],l[idx])
            loss = F.cross_entropy(pred,y[idx],weight=weights,label_smoothing=.05)
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(),1.)
            opt.step()
        net.eval()
        for weight in (.1,.25,.5,.75,1.):
            vals = []
            for d in ("scb","video"):
                batch = data[d,"validation"]
                vals.append(metrics(batch,scores(net,batch,weight),True)["macro_f1"])
            curve.append([epoch,weight,*vals])
            if np.mean(vals)>best:
                best = np.mean(vals)
                chosen = dict(epoch=epoch,weight=weight,state=copy.deepcopy(net.state_dict()),
                              labels=list(LABELS),base="Phase 15 scb_hybrid.pt")
        if epoch-chosen["epoch"]>=10:
            break
    path = out/"supervised_gru.pt"
    torch.save(chosen,path)
    checkpoint = torch.load(path,map_location="cpu",weights_only=True)
    net.load_state_dict(checkpoint["state"])
    report = dict(epoch=checkpoint["epoch"],weight=checkpoint["weight"],video_indices=keep,
                  training_counts=torch.bincount(y).tolist(),labels=LABELS)
    for (domain,name),batch in data.items():
        if name=="train":
            continue
        p = scores(net,batch,checkpoint["weight"])
        base = batch[3].numpy()
        pure = scores(net,batch,1.)
        for hist in ([False,True] if domain=="scb" else [True]):
            label = domain+"_"+name+("_history" if hist and domain=="scb" else "")
            report[label] = {k:metrics(batch,v,hist) for k,v in
                             [("phase15",base),("phase16",p),("gru_only_with_fallback",pure)]}
            print(label,[(round(v["accuracy"],4),round(v["macro_f1"],4)) for v in report[label].values()])
        np.savez_compressed(out/(domain+"_"+name+".npz"),phase15=base,phase16=p,y=batch[2].numpy(),
                            length=batch[1].numpy())
    (out/"report.json").write_text(json.dumps(report,indent=2))
    (out/"validation_curve.json").write_text(json.dumps(curve))


if __name__=="__main__":
    train(Path(sys.argv[1]),Path(sys.argv[2]))
