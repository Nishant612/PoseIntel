"""SCB-only classifier comparison. No changes to the SQ runtime or checkpoints."""
import argparse
import copy
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn
import xgboost as xgb

from phase11 import LABELS, metrics
from phase14_data import JOINTS, prepare


class Candidate(nn.Module):
    def __init__(self):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(28, 128), nn.LayerNorm(128), nn.GELU(),
                                 nn.Dropout(.25), nn.Linear(128, 64), nn.GELU(),
                                 nn.Dropout(.15), nn.Linear(64, len(LABELS)))

    def forward(self, x):
        return self.net(x)


def fit_mlp(x, y, weights, vx, vy):
    inputs = torch.from_numpy(x)
    targets = torch.from_numpy(y).long()
    mean = inputs.mean(0)
    scale = inputs.std(0, unbiased=False).clamp_min(1e-5)
    inputs = (inputs-mean)/scale
    validation = (torch.from_numpy(vx)-mean)/scale
    model = Candidate()
    optim = torch.optim.AdamW(model.parameters(), lr=.002, weight_decay=.005)
    loss = nn.CrossEntropyLoss(weight=torch.tensor(weights, dtype=torch.float32))
    best, history = -1, []
    for epoch in range(1, 81):
        model.train()
        for batch in torch.randperm(len(inputs)).split(256):
            optim.zero_grad()
            value = loss(model(inputs[batch]), targets[batch])
            value.backward()
            optim.step()
        model.eval()
        with torch.no_grad():
            pred = model(validation).argmax(1).numpy()
        score = metrics(vy, pred)["macro_f1"]
        history.append([epoch, score])
        if score > best:
            best, chosen = score, epoch
            state = copy.deepcopy(model.state_dict())
        if epoch - chosen >= 12:
            break
    return dict(state=state, mean=mean, scale=scale, labels=list(LABELS), epoch=chosen), history


def fit_xgb(x, y, weights, vx, vy):
    train = xgb.DMatrix(x, label=y, weight=weights[y], nthread=2)
    options = dict(objective="multi:softprob", num_class=3, max_depth=5,
                   eta=.06, subsample=.85, colsample_bytree=.85, min_child_weight=4,
                   tree_method="hist", seed=14, nthread=2)
    model = xgb.train(options, train, num_boost_round=300)
    history = []
    for end in range(5, 301, 5):
        pred = model.inplace_predict(vx, iteration_range=(0, end)).argmax(1)
        history.append([end, metrics(vy, pred)["macro_f1"]])
    chosen = max(history, key=lambda item: item[1])[0]
    return model[:chosen], history


def evaluate(y, probs):
    assert probs.shape == (len(y), len(LABELS)) and np.isfinite(probs).all()
    result = metrics(y, probs.argmax(1))
    matrix = np.array(result["confusion"])
    for name, axis in [("precision", 0), ("recall", 1)]:
        result[name] = dict(zip(LABELS, (matrix.diagonal()/np.maximum(1, matrix.sum(axis))).tolist()))
    return result


def compare(data, output):
    torch.set_num_threads(2)
    torch.manual_seed(14)
    x, y = (np.concatenate(pair) for pair in zip(data["train"], data["augmented"]))
    vx, vy = data["validation"]
    weights = len(y)/(len(LABELS)*np.bincount(y))
    mlp, mcurve = fit_mlp(x, y, weights, vx, vy)
    tree, tcurve = fit_xgb(x, y, weights, vx, vy)
    torch.save(mlp, output/"scb_mlp.pt")
    tree.save_model(output/"scb_xgb.ubj")
    # Score the saved artifacts to catch incompatible serialization.
    bundle = torch.load(output/"scb_mlp.pt", map_location="cpu", weights_only=True)
    net = Candidate().eval()
    net.load_state_dict(bundle["state"])
    booster = xgb.Booster(params={"nthread": 2})
    booster.load_model(output/"scb_xgb.ubj")
    report = dict(labels=LABELS, seed=14, versions=dict(torch=str(torch.__version__),
                  xgboost=xgb.__version__, numpy=np.__version__), joints=JOINTS,
                  mlp_epoch=bundle["epoch"], xgb_rounds=booster.num_boosted_rounds())
    for name in ("validation", "test"):
        a, b = data[name]
        with torch.no_grad():
            p = net((torch.from_numpy(a)-bundle["mean"])/bundle["scale"]).softmax(1).numpy()
        q = booster.inplace_predict(a)
        report[name] = dict(mlp=evaluate(b, p), xgb=evaluate(b, q),
                            majority=evaluate(b, np.eye(3)[np.full(len(b), np.bincount(y).argmax())]))
        if name == "validation":
            report["selected_on_validation"] = max(["mlp", "xgb"],
                                                    key=lambda k: report[name][k]["macro_f1"])
        np.savez_compressed(output/(name+"_predictions.npz"), y=b, mlp=p, xgb=q)
    (output/"curves.json").write_text(json.dumps(dict(mlp=mcurve, xgb=tcurve)))
    (output/"comparison.json").write_text(json.dumps(report, indent=2))
    print(report["selected_on_validation"], report["test"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("scenes", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    compare(prepare(args.folder, args.scenes, args.output), args.output)
