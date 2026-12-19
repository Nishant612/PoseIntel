from unittest.mock import Mock

import cv2
import numpy as np
import pytest
import torch

import config
from src import Inference
from src.engine import Engine, Pose, Settings
from src.FeatureExtraction import extract_features, _compute_angle
from src.Keypoints import build_person_keypoints
from src.Train import PostureClassifier
from src.tracking import TemporalSmoother


def point(x, y):
    return dict(x=x, y=y, occluded=False)


def test_feature_contract():
    points = dict(left_shoulder=point(0, 0), right_shoulder=point(2, 0),
                  left_elbow=point(0, 2), left_wrist=point(2, 2), nose=point(1, -1))
    assert extract_features(points) == [-.5, 1, 0, 0, .5, 1, 0, 0, .5, 0, 1, 0, 0, -.5]
    assert _compute_angle((0, 0), (0, 0), (1, 1)) == 0
    assert extract_features({}) is None
    assert extract_features({"right_shoulder": point(2, 1)}) == [0] * 14


def test_occlusion_boundary():
    conf = np.full((1, 17), .5)
    conf[0, 5] = .49
    points = build_person_keypoints(np.ones((1, 17, 2)), conf, 0)
    assert points["left_shoulder"]["x"] is None
    assert points["right_shoulder"]["x"] == 1
    assert len(points) == 9


def test_independent_votes_and_eviction():
    vote = TemporalSmoother(3)
    assert [vote.update(0, i) for i in [1, 1, 2, 2]] == [1, 1, 1, 2]
    assert vote.update(1, 3) == 3
    vote.reset()
    assert not vote.buffers


@pytest.mark.parametrize("kwargs", [dict(stride=0), dict(window=-1), dict(confidence=1.1), dict(visibility=-1)])
def test_invalid_settings(kwargs):
    with pytest.raises(ValueError):
        Settings(**kwargs)


def test_filter_before_vote():
    box = np.zeros(4)
    valid = dict(left_shoulder=point(0, 0))
    classify = Mock(side_effect=[(1, .69), (2, .7)])
    engine = Engine(Settings(), lambda frame: [Pose(0, box, {}), Pose(1, box, valid),
                                               Pose(2, box, valid)], classify)
    result = engine.predict(np.zeros((4, 4, 3)))
    assert [(r.slot, r.label) for r in result] == [(2, 2)]
    assert list(engine.smoother.buffers) == [2]


def test_checkpoint_compatibility():
    model = PostureClassifier()
    model.load_state_dict(torch.load(config.CLASSIFIER_MODEL, weights_only=True, map_location="cpu"))
    assert model.eval()(torch.zeros(1, 14)).shape == (1, 4)


def test_cleanup_on_failure(monkeypatch, tmp_path):
    cap, writer = Mock(), Mock()
    cap.get.return_value = 30
    cap.read.return_value = True, np.zeros((30, 30, 3), dtype=np.uint8)
    monkeypatch.setattr(cv2, "VideoCapture", Mock(return_value=cap))
    monkeypatch.setattr(cv2, "VideoWriter", Mock(return_value=writer))
    engine = Mock()
    engine.predict.side_effect = RuntimeError("model failed")
    monkeypatch.setattr(Engine, "load", Mock(return_value=engine))
    with pytest.raises(RuntimeError, match="model failed"):
        Inference.run_inference(output=str(tmp_path / "out.mp4"), display=False)
    cap.release.assert_called_once()
    writer.release.assert_called_once()


def test_bundled_models():
    cap = cv2.VideoCapture(config.INPUT_VIDEO)
    try:
        engine = Engine.load(Settings())
        estimates = []
        for i in range(10):
            ok, frame = cap.read()
            assert ok
            if i % 2:
                estimates.extend(engine.predict(frame))
        assert estimates
        assert all(e.label in config.LABEL_NAMES for e in estimates)
    finally:
        cap.release()
