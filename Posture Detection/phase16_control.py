"""Repeat only the supervised branch's last frame. Keep Phase 15 probabilities fixed."""
import json
from pathlib import Path
import sys
import torch
from phase16_train import Supervised, load, metrics, scores


def check(root, run):
    torch.set_num_threads(2)
    checkpoint = torch.load(run/"supervised_gru.pt",map_location="cpu",weights_only=True)
    net = Supervised().eval()
    net.load_state_dict(checkpoint["state"])
    data,_ = load(root)
    report = {}
    for domain in ("scb","video"):
        x,l,y,p = data[domain,"test"]
        repeated = (x[:,-1:].expand_as(x),l,y,p)
        v = scores(net,repeated,checkpoint["weight"])
        report[domain] = metrics(repeated,v,True)
        print(domain,report[domain]["accuracy"],report[domain]["macro_f1"])
    with (run/"control.json").open("x") as f:
        json.dump(report,f,indent=2)


if __name__=="__main__":
    check(Path(sys.argv[1]),Path(sys.argv[2]))
