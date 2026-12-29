import numpy as np
import torch

from phase15_sequences import scb_windows, windows
from phase15_train import Fusion, Temporal, predict
from phase15_visual import crop


def test_isolated_sources_and_gaps():
    names = ["1_03.jpg","1_02.jpg","2_01.jpg","1_05.jpg","111.jpg","112.jpg"]
    w = scb_windows(names,np.tile([0,0,20,20],(6,1)))
    assert w[0,-2:].tolist()==[1,0]
    assert np.all(w[1:,:-1]==-1)


def test_crossing_rejection_and_reordering():
    boxes = np.array([[0,0,20,20],[40,0,60,20],[40,0,60,20],[0,0,20,20]])
    frames = {("a",0):[0,1],("a",1):[2,3]}
    assert windows(frames,boxes)[2:,-2].tolist()==[1,0]
    boxes[1] = boxes[0]
    assert (windows(frames,boxes)[:,-2]==-1).all()


def test_no_future_and_capped_history():
    w = scb_windows([f"1_{i}.jpg" for i in range(9)],np.tile([0,0,20,20],(9,1)))
    assert w[-1].tolist()==[3,4,5,6,7,8]
    assert np.all(w[:,:-1]<np.arange(9)[:,None])


def test_no_history_fallback_and_causality():
    model = Fusion().eval()
    gru = Temporal().eval()
    w = torch.tensor([[-1,-1,-1,-1,-1,0],[-1,-1,-1,-1,0,1],[-1,-1,-1,0,1,2]])
    parts = (torch.randn(3,64),torch.randn(3,576),None,w,None)
    _,p = predict(parts,model,gru,.4)
    np.testing.assert_allclose(p["frame"][0],p["hybrid"][0])
    parts[1][2].zero_()
    _,q = predict(parts,model,gru,.4)
    np.testing.assert_allclose(p["hybrid"][:2],q["hybrid"][:2])


def test_crop_bounds_and_rgb():
    frame = np.zeros((12,12,3),np.uint8)
    frame[:,:,0]=200
    tile = crop(frame,[0,0,12,12])
    assert tile.shape==(128,128,3)
    assert tile[0,0].tolist()==[0,0,200]
