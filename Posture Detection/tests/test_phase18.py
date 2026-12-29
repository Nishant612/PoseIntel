import numpy as np
from phase18_runtime import Adaptive,Detector,Pipeline,decode,letterbox


def test_padding_and_reverse_mapping():
    image=np.zeros((360,640,3),np.uint8)
    tile,gain=letterbox(image,640)
    assert tile.shape==(384,640,3)
    raw=np.zeros((56,2),np.float32)
    raw[:5]=np.array([100,112,100,100,.9])[:,None]
    raw[5:]=np.tile([100.,112.,.85],17)[:,None]
    result=decode(raw,tile.shape,image.shape,gain)
    assert len(result)==1
    np.testing.assert_allclose(result[0].box,[50,50,150,150])
    assert result[0].points["nose"]["y"]==100


def test_shape_buckets_keep_camera_keys():
    class Fake:
        def __init__(self):
            self.calls=[]
        def run(self,_,d):
            x=d["images"]
            self.calls.append(len(x))
            return [np.zeros((len(x),56,1),np.float32)]
    detector=Detector.__new__(Detector)
    detector.net=Fake()
    detector.size=640
    a=np.zeros((360,640,3),np.uint8)
    result=detector({"a":a,"b":a.transpose(1,0,2),"c":a})
    assert result=={"a":[],"b":[],"c":[]}
    assert detector.net.calls==[2,1]


def test_motion_and_deadline():
    s=Adaptive()
    a=np.zeros((100,100,3),np.uint8)
    assert s.due(1,a,0) and s.due(2,a,0)
    assert not s.due(1,a,.04)
    assert s.due(2,a+200,.04)
    s.observe(.8)
    assert not s.due(1,a,.10)
    assert s.due(1,a,.51)


def test_reset_camera_only():
    p=Pipeline.__new__(Pipeline)
    p.history={0:{},1:{}}
    p.trackers={0:None,1:None}
    p.reset(0)
    assert set(p.history)==set(p.trackers)=={1}
