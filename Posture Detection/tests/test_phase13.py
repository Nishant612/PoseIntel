from types import SimpleNamespace

import numpy as np
import pytest

from src.engine import Pose
from src.occlusion import PoseFilter, WEIGHTS, assess


def pose(hidden=(), shift=0):
    points = {name: dict(x=None if name in hidden else i*10+shift,
                         y=None if name in hidden else i, conf=0 if name in hidden else 1,
                         occluded=name in hidden) for i, name in enumerate(WEIGHTS)}
    return Pose(0, np.array([0, 0, 100, 100]), points)


def classifier(label):
    return SimpleNamespace(probabilities=lambda features: np.eye(4)[label])


def test_overlap_requires_missing_evidence():
    p = pose()
    assert assess(p, [p, pose()]).status == "visible"
    partial = pose(["nose"])
    q = assess(partial, [partial, p])
    assert q.status == "partial" and q.overlap == 1 and q.score == pytest.approx(.68)
    assert assess(pose(["left_shoulder", "right_shoulder"]), []).status == "insufficient"


def test_gap_and_recovery():
    f = PoseFilter()
    assert f.update([(1, pose())], classifier(0), .7)
    for _ in range(2):
        assert not f.update([(1, pose(WEIGHTS))], classifier(2), .7)
    assert 1 in f.histories
    f.update([], classifier(0), .7)
    assert not f.histories
    assert f.update([(1, pose())], classifier(2), .7)[0][2] == 2


def test_hand_evidence_and_no_imputation():
    f = PoseFilter()
    f.update([(1, pose())], classifier(2), .7)
    hidden = pose(["left_wrist", "right_wrist"])
    assert not f.update([(1, hidden)], classifier(2), .7)
    assert f.histories[1].points["left_wrist"]["x"] is None


def test_track_local_coordinates_and_confidence():
    f = PoseFilter()
    f.update([(1, pose())], classifier(0), .7)
    moved = pose(shift=2)
    f.update([(1, moved), (2, pose(shift=20))], classifier(1), .7)
    assert 0 < f.histories[1].points["nose"]["x"] < 2
    assert moved.points["nose"]["x"] == 2
    assert f.histories[2].points["nose"]["x"] == 20
    assert not f.update([(1, moved)], classifier(1), .7)
    result = f.update([(1, moved)], classifier(1), .7)
    assert result[0][2] == 1
    assert result[0][3] == pytest.approx(f.histories[1].probs[1])
