"""Offline SCB fusion candidates. Phase 14 and production files are read only."""
from pathlib import Path
import copy
import json
import sys

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from phase11 import LABELS
from phase14_train import Candidate, evaluate
from phase15_sequences import scb_windows


class Fusion(nn.Module):
    def __init__(self):
        super().__init__()
        self.visual = nn.Sequential(nn.Linear(576,128), nn.LayerNorm(128), nn.GELU(), nn.Dropout(.35))
        self.head = nn.Sequential(nn.Linear(128+64,64), nn.GELU(), nn.Dropout(.25), nn.Linear(64,3))

    def forward(self, pose, rgb):
        return self.head(torch.cat([pose,self.visual(rgb)], dim=-1))


class Temporal(nn.Module):
    def __init__(self):
        super().__init__()
        self.gru = nn.GRU(128,96,batch_first=True)
        self.out = nn.Linear(96,128)

    def forward(self, x):
        return self.out(self.gru(x)[0])


def split(root, name, pose, bundle):
    d = np.load(root/"run14"/(name+".npz"))
    a = np.load(root/"visual15"/(name+".npy"))
    windows = scb_windows(d["image"], a[:,:4])
    x = (torch.from_numpy(d["X"])-bundle["mean"])/bundle["scale"]
    with torch.no_grad():
        h = pose.net[:-1](x)
        prob = pose.net[-1](h).softmax(1).numpy()
    if name != "train":
        saved = np.load(root/"run14"/(name+"_predictions.npz"))
        if not np.array_equal(saved["y"],d["y"]) or not np.allclose(saved["mlp"],prob,atol=1e-5):
            raise ValueError("Phase 14 comparison mismatch")
    return h, torch.from_numpy(a[:,4:]), torch.as_tensor(d["y"]).long(), torch.from_numpy(windows), prob


def fit_frame(data, model):
    pose, rgb, y = data["train"][:3]
    vx, vrgb, vy = data["validation"][:3]
    opt = torch.optim.AdamW(model.parameters(),lr=.001,weight_decay=.01)
    weights = len(y)/(3*torch.bincount(y))
    history, best = [], -1
    for epoch in range(1,41):
        model.train()
        for ids in torch.randperm(len(y)).split(256):
            logits = model(pose[ids],rgb[ids])
            loss = F.cross_entropy(logits,y[ids],weight=weights,label_smoothing=.03)
            opt.zero_grad()
            loss.backward()
            opt.step()
        model.eval()
        with torch.no_grad():
            scores = model(vx,vrgb).softmax(1).numpy()
        score = evaluate(vy.numpy(),scores)["macro_f1"]
        history.append(score)
        if score > best:
            best, chosen, state = score, epoch, copy.deepcopy(model.state_dict())
        if epoch-chosen>=8:
            break
    model.load_state_dict(state)
    return chosen, history


def fit_temporal(root, data, model, temporal, mean, scale):
    inputs, targets = [], []
    def add(features, windows):
        # All windows end at the observation being predicted. No target in input.
        with torch.no_grad():
            visual = model.visual(features)
        for row in windows:
            ids = row[row>=0]
            if len(ids)>1:
                inputs.append(visual[ids[:-1]])
                targets.append(visual[ids[-1]])
    add(data["train"][1],data["train"][3])
    sources = {}
    for filename in ["clips.npz","external.npz"]:
        path = root/"p15"/filename
        if path.exists():
            aux = np.load(path)
            add((torch.from_numpy(aux["features"])-mean)/scale,torch.from_numpy(aux["windows"]))
            sources[filename] = len(aux["windows"])
    lengths = torch.tensor(list(map(len,inputs)))
    x = nn.utils.rnn.pad_sequence(inputs,batch_first=True)
    y = torch.stack(targets)
    opt = torch.optim.AdamW(temporal.parameters(),lr=.003)
    curve = []
    for _ in range(16):
        losses = []
        for ids in torch.randperm(len(y)).split(128):
            pred = temporal(x[ids])[torch.arange(len(ids)),lengths[ids]-1]
            loss = F.smooth_l1_loss(pred,y[ids])
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(temporal.parameters(),1.)
            opt.step()
            losses.append(loss.item())
        curve.append(float(np.mean(losses)))
    return sources,curve


@torch.inference_mode()
def predict(parts, model, temporal, alpha):
    pose,rgb,y,w,baseline = parts
    visual = model.visual(rgb)
    selected = w[:,-2]>=0
    refined = visual.clone()
    for length in range(2,7):
        ids = (w>=0).sum(1)==length
        if ids.any():
            previous = visual[w[ids,-length:-1]]
            predicted = temporal(previous)[:,-1]
            refined[ids] = (1-alpha)*visual[ids]+alpha*predicted
    def score(v):
        return model.head(torch.cat([pose,v],dim=1)).softmax(1).numpy()
    return selected.numpy(),dict(phase14=baseline,frame=score(visual),hybrid=score(refined))


def train(root,dest):
    dest.mkdir(exist_ok=False)
    torch.manual_seed(15)
    torch.set_num_threads(2)
    bundle = torch.load(root/"run14/scb_mlp.pt",weights_only=True,map_location="cpu")
    pose = Candidate().eval()
    pose.load_state_dict(bundle["state"])
    data = {s:split(root,s,pose,bundle) for s in ("train","validation","test")}
    mean = data["train"][1].mean(0)
    scale = data["train"][1].std(0).clamp_min(.05)
    for parts in data.values():
        parts[1].sub_(mean).div_(scale)
    model, temporal = Fusion(), Temporal()
    epoch, curve = fit_frame(data,model)
    sources, loss = fit_temporal(root,data,model,temporal,mean,scale)
    temporal.eval()
    report = dict(epoch=epoch,frame_validation=curve,auxiliary=sources,gru_train_loss=loss,
                  labels=LABELS, sequence_counts={},validation_weights={})
    for alpha in [.1,.25,.4]:
        m,p = predict(data["validation"],model,temporal,alpha)
        report["validation_weights"][alpha] = evaluate(data["validation"][2].numpy()[m],p["hybrid"][m])["macro_f1"]
    alpha = max(report["validation_weights"],key=report["validation_weights"].get)
    report["alpha"] = alpha
    path = dest/"scb_hybrid.pt"
    torch.save(dict(pose=bundle,frame=model.state_dict(),gru=temporal.state_dict(),
                    alpha=alpha,mean=mean,scale=scale),path)
    check = torch.load(path,weights_only=True,map_location="cpu")
    model.load_state_dict(check["frame"])
    temporal.load_state_dict(check["gru"])
    for s,parts in data.items():
        y = parts[2].numpy()
        mask,p = predict(parts,model,temporal,alpha)
        report["sequence_counts"][s] = np.bincount(y[mask],minlength=3).tolist()
        if s=="train":
            continue
        np.testing.assert_allclose(p["frame"][~mask],p["hybrid"][~mask],atol=1e-6)
        for name,ids in [(s,np.ones(len(y),bool)),(s+"_sequence",mask)]:
            report[name] = {k:evaluate(y[ids],v[ids]) for k,v in p.items()}
            print(name,{k: (round(v["accuracy"],4),round(v["macro_f1"],4)) for k,v in report[name].items()})
        np.savez_compressed(dest/(s+".npz"),y=y,history=mask,**p)
    (dest/"comparison.json").write_text(json.dumps(report,indent=2))


if __name__ == "__main__":
    train(Path(sys.argv[1]),Path(sys.argv[2]))
