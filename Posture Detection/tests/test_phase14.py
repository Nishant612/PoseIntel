from pathlib import Path
from collections import Counter
import numpy as np
import pytest

from phase14_data import UNKNOWN, JOINTS, LABELS, augment, choose_split, features, groups


def test_transitive_scene_and_duplicate_links():
    rows = [dict(image=name, digest=str(i), fingerprint=f*64)
            for i, (name, f) in enumerate(zip(["001_1.jpg", "1_2.jpg", "2_1.jpg",
                                              "3_1.jpg", "4_1.jpg", "123.jpg", "333.jpg"],
                                             "0a53cf6"))]
    rows[3]["digest"] = rows[2]["digest"]
    rows[4]["fingerprint"] = rows[3]["fingerprint"][:-1]+"2"
    manifest = dict(images=[r["image"] for r in rows], links=[[1,2]])
    ids = groups(rows, manifest)
    assert len(set(ids[:5])) == 1 and ids[5:] == [UNKNOWN, UNKNOWN]
    with pytest.raises(ValueError):
        groups(rows[::-1], manifest)


def test_split_is_repeatable_and_keeps_unknown_training_only():
    counts = {str(i): Counter(LABELS) for i in range(10)}
    counts[UNKNOWN] = Counter(LABELS*15)
    mapping = choose_split(counts)
    assert mapping == choose_split(dict(reversed(list(counts.items()))))
    assert mapping[UNKNOWN] == "train"
    assert all(list(mapping.values()).count(k) >= 2 for k in ["test", "validation"])
    with pytest.raises(ValueError):
        choose_split({UNKNOWN: Counter(LABELS)})


def test_augmentation_does_not_modify_source():
    points = {k: dict(x=i+1, y=i, conf=.9, occluded=False) for i, k in enumerate(JOINTS)}
    original = features(points)
    flipped = augment(points, np.random.default_rng(14))
    assert flipped["left_shoulder"]["x"] == -points["right_shoulder"]["x"]
    assert original.shape == (28,) and np.array_equal(features(points), original)
    assert np.isfinite(features(flipped)).all()


def test_incomplete_extraction_rejected(tmp_path):
    from phase14_data import prepare
    with pytest.raises(ValueError, match="6864"):
        prepare(tmp_path, Path("missing"), tmp_path)


def test_feature_leakage_guard():
    from phase14_data import audit_disjoint
    data = {"train": [(np.ones(28), 0, "A", "1.jpg", 1)],
            "test": [(np.ones(28), 0, "B", "2.jpg", 1)]}
    with pytest.raises(ValueError, match="features"):
        audit_disjoint(data)
