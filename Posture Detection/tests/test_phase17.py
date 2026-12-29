import numpy as np
import pytest
from phase17_runtime import Classifier17


class Fake:
    def run(self,_,data):
        if "pose" in data:
            return [np.ones((len(data["pose"]),192),np.float32)]
        return [np.tile([.5,.3,.2],(len(data["length"]),1))]


def fake():
    app=Classifier17.__new__(Classifier17)
    app.threshold=.7
    app.encoder=app.head=Fake()
    app.history={}
    return app


def test_abstain_isolate_expire():
    app=fake()
    args=(np.ones((1,28),np.float32),np.zeros((1,128,128,3),np.uint8))
    for _ in range(9):
        assert app.update("a",[1],*args)[0]["label"] is None
    app.update("b",[1],*args)
    assert len(app.history["a"][1])==6 and len(app.history["b"][1])==1
    app.update("a",[2],*args)
    assert set(app.history["a"])=={2}
    app.update("a",[],None,None)
    assert set(app.history)=={"b"}


def test_input_guard():
    app=fake()
    with pytest.raises(ValueError):
        app.update(1,[1,1],None,None)
    with pytest.raises(ValueError):
        app.update(1,[1],np.full((1,28),np.nan,np.float32),np.zeros((1,128,128,3),np.uint8))
    assert not app.history


def test_temperature():
    pytest.importorskip("xgboost")
    import torch
    from phase17_train import calibrate,fit_temperature
    p=torch.tensor([[.99,.005,.005],[.01,.98,.01]])
    t=fit_temperature(p,torch.tensor([0,0]))
    q=calibrate(p,t)
    assert t>1 and torch.equal(p.argmax(1),q.argmax(1))
    torch.testing.assert_close(q.sum(1),torch.ones(2))

