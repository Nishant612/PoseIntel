import numpy as np
import pytest
from src.engine import Engine,Settings,Estimate
from analyze import Timeline
from config import LABEL_NAMES

def test_timeline_separate_labels():
    a=Timeline()
    b=Timeline({0:'hand_raising'})
    for t in a,b:t.append(0,0,[Estimate(0,np.zeros(4),0,.95)])
    assert a.points[0][1][0][1]==LABEL_NAMES[0]
    assert b.points[0][1][0][1]=='hand_raising'

def test_selected_engine(monkeypatch):
    pytest.importorskip('onnxruntime')
    import phase21_runtime as m
    monkeypatch.setattr(m,'YoloPose',lambda settings:lambda frame:[])
    engine=Engine.load(Settings(),phase21=True)
    assert engine.predict(np.zeros((64,64,3),np.uint8))==[]
    engine.history[1]=np.ones(6)
    engine.reset()
    assert not engine.history
    logits=engine.head.run(None,dict(pose=np.zeros((2,28),'f'),rgb=np.zeros((2,32,32,3),'uint8')))[0]
    assert logits.shape==(2,6) and np.isfinite(logits).all()
    assert m.NAMES[3]=='looking_forward'
