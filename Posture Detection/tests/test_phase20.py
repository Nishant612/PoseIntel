import numpy as np
import pytest
from phase20_runtime import Mobile, LABELS, probabilities

def test_class_order():
    assert LABELS[:3]==('hand_raising','reading','writing')
    assert len(set(LABELS))==6

def test_scores():
    p=probabilities(np.array([[1000.,1001.],[-1000.,-1000.]]))
    np.testing.assert_allclose(p.sum(1),1)
    assert p[0,1]>p[0,0] and p[1,1]==.5

def test_sampling():
    m=Mobile.__new__(Mobile)
    m.history,m.trackers,m.last,m.interval={},{},{},.1
    m.update=lambda frames:frames
    assert m.sample({1:1},0)=={1:1}
    assert m.sample({1:2,2:1},.05)=={2:1}
    assert m.sample({1:3},.1)=={1:3}
    m.history={1:1,2:2}
    assert m.sample({1:4},2)=={1:4}
    assert m.history=={2:2}
    m.reset(2)
    assert 2 not in m.last and not m.history

@pytest.mark.parametrize('settings',[dict(size=321),dict(hz=0),dict(device=-2)])
def test_invalid(settings):
    with pytest.raises(ValueError):Mobile('.',**settings)
