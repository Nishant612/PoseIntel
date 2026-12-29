from types import SimpleNamespace

import numpy as np
import pytest

from phase11 import annotations, grouped_rows, metrics, people, sequence, LABELS, SPLITS


def pose(box):
    return SimpleNamespace(box=np.array(box), points={
        "left_shoulder": dict(x=10, y=10, occluded=False),
        "right_shoulder": dict(x=20, y=10, occluded=False)})


def test_individual_labels_with_reversed_detection_order():
    labels = list(annotations("2 .25 .5 .5 1\n0 .75 .5 .5 1", 100, 100))
    result = list(people(labels, [pose(b) for _, b in reversed(labels)]))
    assert [r["label"] for r in result] == ["writing", "hand_raising"]
    assert all(r["box"] == r["pose_box"] and len(r["features"]) == 14 for r in result)


def test_reject_uncertain_pairs():
    box = [0, 0, 10, 10]
    labels = [("reading", box)]
    assert next(people(labels, []))["status"] == "unmatched"
    assert next(people(labels, [pose(box)]*2))["status"] == "ambiguous"
    assert all(r["status"] == "ambiguous" for r in people(labels*2, [pose(box)]))
    with pytest.raises(ValueError):
        list(annotations("3 .5 .5 .5 .5", 20, 20))


def sample():
    assignments = [dict(image=s, group=s, split=s) for s in SPLITS]
    rows = [dict(image=s, digest=s, person=i, status="matched", label=label,
                 fingerprint=f*64) for s, f in zip(SPLITS, "0fa")
            for i, label in enumerate(LABELS)]
    return rows, assignments


def test_group_and_class_guards():
    rows, groups = sample()
    assert len(grouped_rows(rows, groups)["train"]) == 3
    with pytest.raises(ValueError, match="coverage"):
        grouped_rows(rows[:-1], groups)
    groups[1]["group"] = "train"
    with pytest.raises(ValueError, match="crosses"):
        grouped_rows(rows, groups)


def test_repeated_data():
    rows, groups = sample()
    with pytest.raises(ValueError, match="Duplicate"):
        grouped_rows(rows + rows, groups)
    rows[3]["fingerprint"] = "1"
    with pytest.raises(ValueError, match="near duplicate"):
        grouped_rows(rows, groups)
    rows[3]["digest"] = "train"
    with pytest.raises(ValueError, match="Duplicate"):
        grouped_rows(rows, groups)


def test_source_and_metrics():
    assert sequence("x/001_123.jpg") == sequence("1_234.jpg") == "1"
    assert sequence("12345.jpg") is None
    assert metrics(np.arange(3), np.arange(3))["macro_f1"] == 1


def test_partition_is_repeatable_and_complete():
    from phase11 import partition
    counts = {str(i): dict.fromkeys(LABELS, 2) for i in range(15)}
    assert set(partition(counts).values()) == set(SPLITS)
    assert partition(counts) == partition(dict(reversed(list(counts.items()))))
    with pytest.raises(ValueError):
        partition({"one": counts["1"]})
