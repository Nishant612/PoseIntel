import numpy as np
import pytest

pytest.importorskip("onnxruntime")
import phase19_runtime as runtime


class Fake:
    def __init__(self,shape):
        self.shape=shape

    def run(self,outputs,inputs):
        n=self.shape["batch"]
        assert all(len(x)==n for x in inputs.values())
        return [np.arange(n)]


def test_dynamic_buckets(monkeypatch):
    monkeypatch.setattr(runtime,"fixed_session",lambda _,dims,device:Fake(dims))
    b=runtime.Buckets("fake",1)
    for n in (3,4,2,1):
        result=b.run(None,{"pose":np.ones((n,28)),"rgb":np.ones((n,1))})[0]
        np.testing.assert_array_equal(result,np.arange(n))
    assert len(b.cache)==2


def test_pose_shapes_and_cache_bound(monkeypatch):
    monkeypatch.setattr(runtime,"fixed_session",lambda _,dims,device:Fake(dims))
    b=runtime.Buckets("fake",1)
    for n in range(1,9):
        assert len(b.run(None,{"images":np.empty((n,3,288,512),np.float32)})[0])==n
    assert len(b.cache)==6
    assert all(s.shape["anchors"]==3024 for s in b.cache.values())


def test_reject_missing_provider(monkeypatch):
    monkeypatch.setattr(runtime.ort,"get_available_providers",lambda:["CPUExecutionProvider"])
    with pytest.raises(RuntimeError,match="DirectML"):
        runtime.fixed_session("missing",{},1)


def test_reject_invalid_size():
    with pytest.raises(ValueError):
        runtime.Accelerated(".",1,513)
