import numpy as np

from src.engine import Engine, Pose, Settings, YoloPose
from src.tracking import SessionTracker, TemporalSmoother


def pose(x, score=.92):
    return Pose(0, np.array([x, 10, x+30, 60]), {}, score)


def ids(tracker, poses):
    return {int(p.box[0]): k for k, p in tracker.update(poses, (100, 220))}


def test_reordering_and_weak_second_stage():
    tracker = SessionTracker()
    first = ids(tracker, [pose(10), pose(90)])
    assert len(first) == 2
    assert ids(tracker, [pose(90), pose(10, .18)]) == first
    assert ids(tracker, []) == {}
    assert ids(tracker, [pose(90), pose(10)]) == first


def test_new_camera_does_not_reset_existing_counter():
    a = SessionTracker()
    ids(a, [pose(10), pose(90)])
    b = SessionTracker()
    assert ids(b, [pose(20)]) == {20: 1}
    for _ in range(2):
        result = ids(a, [pose(10), pose(90), pose(160)])
    assert result == {10: 1, 90: 2, 160: 3}


def test_expiry_prunes_history():
    tracker = SessionTracker()
    vote = TemporalSmoother()
    vote.update(ids(tracker, [pose(10)])[10], 2)
    for _ in range(35):
        ids(tracker, [])
    tracker.prune(vote)
    assert not vote.buffers


def test_reset_and_still_image_compatibility():
    detector = object.__new__(YoloPose)
    detector.conf = .25
    detector.detect = lambda frame, confidence: [pose(10)]
    engine = Engine(Settings(), detector, None)
    still = Engine(Settings(tracking=False), detector, None)
    frame = np.zeros((100, 220, 3), dtype=np.uint8)
    assert still.observations(frame)[0][0] == 0
    assert engine.observations(frame)[0][0] == 1
    engine.smoother.update(1, 2)
    engine.reset()
    assert not engine.smoother.buffers
    assert engine.tracker.backend.frame_id == 0
