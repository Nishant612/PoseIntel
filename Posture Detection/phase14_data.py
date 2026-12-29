"""Freeze one conservative grouped split for both offline candidates."""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

import numpy as np

from phase11 import LABELS, SPLITS, sequence
from src.FeatureExtraction import extract_features

JOINTS = ("nose", "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
          "left_wrist", "right_wrist")
UNKNOWN = "unverified"


def groups(records, scenes):
    if scenes["images"] != [r["image"] for r in records]:
        raise ValueError("Scene manifest does not match extraction")
    source = [sequence(r["image"]) or UNKNOWN for r in records]
    parent = {s: s for s in source}

    def root(s):
        while parent[s] != s:
            s = parent[s]
        return s

    def link(i, j):
        a, b = root(source[i]), root(source[j])
        if a == UNKNOWN:
            a, b = b, a
        parent[a] = b

    for i, j in scenes["links"]:
        link(i, j)
    seen = {}
    hashes = []
    for i, r in enumerate(records):
        link(i, seen.setdefault(r["digest"], i))
        value = int(r["fingerprint"], 16)
        for j, other in enumerate(hashes):
            if source[i] != source[j] and (other ^ value).bit_count() <= 32:
                link(i, j)
        hashes.append(value)
    return [root(s) for s in source]


def choose_split(counts):
    keys = sorted(k for k in counts if k != UNKNOWN)
    if len(keys) < 4 or UNKNOWN not in counts:
        raise ValueError("Insufficient independent groups")
    support = np.array([[counts[k][label] for label in LABELS] for k in keys])
    fixed = np.array([counts[UNKNOWN][label] for label in LABELS])
    rng = np.random.default_rng(14)
    best, chosen = float("inf"), None
    for _ in range(5000):
        assignment = rng.choice(3, len(keys), p=[.2, .4, .4])
        if min(np.bincount(assignment, minlength=3)[1:]) < 2:
            continue
        sizes = np.stack([support[assignment == j].sum(0) for j in range(3)])
        sizes[0] += fixed
        if sizes.min() == 0:
            continue
        error = np.square(sizes / sizes.sum(0) - np.array([[.7], [.15], [.15]])).sum()
        if error < best:
            best = error
            chosen = {key: SPLITS[j] for key, j in zip(keys, assignment)}
    if chosen is None:
        raise ValueError("No valid class-complete split")
    chosen[UNKNOWN] = "train"
    return chosen


def features(points):
    base = extract_features(points)
    if base is None:
        raise ValueError("No shoulder")
    joints = [points[k] for k in JOINTS]
    x = np.array(base + [p["conf"] for p in joints] +
                 [float(not p["occluded"]) for p in joints], dtype=np.float32)
    if not np.isfinite(x).all():
        raise ValueError("Non-finite feature")
    return np.clip(x, -5, 5)


def augment(points, rng):
    # Reflect across a vertical axis and exchange left/right anatomy.
    result = {}
    for key in JOINTS:
        opposite = key.replace("left", "right") if "left" in key else key.replace("right", "left")
        p = dict(points[opposite])
        if not p["occluded"]:
            p["x"] = -p["x"]
        result[key] = p
    if rng.random() < .35:
        name = rng.choice(JOINTS[3:])
        result[name].update(occluded=True, x=None, y=None, conf=0.)
    return result


def audit_disjoint(data):
    owners = {}
    for name, rows in data.items():
        split = "train" if name == "augmented" else name
        for x, _, group, image, _ in rows:
            for key in (("group", group), ("image", image), ("features", x.tobytes())):
                if owners.setdefault(key, split) != split:
                    raise ValueError(f"Split collision for {key[0]} in {image}")


def prepare(folder, scene_file, dest):
    files = sorted(folder.glob("*.json"))
    if len(files) != 6864:
        raise ValueError("Expected all 6864 images")
    records = [json.loads(p.read_text()) for p in files]
    group = groups(records, json.loads(scene_file.read_text()))
    audit = Counter()
    counts = defaultdict(Counter)
    seen, selected = set(), []
    for g, r in zip(group, records):
        audit.update(r["counts"])
        audit["invalid"] += len(r["invalid"])
        if r["digest"] in seen:
            audit["duplicate_images"] += 1
            continue
        seen.add(r["digest"])
        boxes = set()
        for row in r["samples"]:
            box = tuple(row["box"])
            if box in boxes:
                raise ValueError("Duplicate matched box")
            boxes.add(box)
            counts[g][row["label"]] += 1
            selected.append((g, r["image"], row))
    if sum(audit[k] for k in ("invalid", "matched", "unmatched", "ambiguous", "unusable")) != 47372:
        raise ValueError("Annotation count mismatch")
    mapping = choose_split(counts)
    rng = np.random.default_rng(14)
    data = defaultdict(list)
    with (dest/"manifest.csv").open("x", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["image", "group", "split", "digest", "fingerprint", "invalid_lines"])
        for g, r in zip(group, records):
            writer.writerow([r["image"], g, mapping.get(g, "unused"), r["digest"],
                             r["fingerprint"], r["invalid"]])
    for g, image, row in selected:
        split = mapping[g]
        points = row["keypoints"]
        data[split].append((features(points), LABELS.index(row["label"]), g, image, row["person"]))
        if split == "train":
            data["augmented"].append((features(augment(points, rng)), LABELS.index(row["label"]),
                                      g, image, row["person"]))
    audit_disjoint(data)
    arrays, report = {}, dict(audit=dict(audit), groups=mapping)
    for name, rows in data.items():
        x, y, g, image, person = map(np.asarray, zip(*rows))
        arrays[name] = x, y
        report[name] = dict(zip(LABELS, np.bincount(y, minlength=3).tolist()))
        np.savez_compressed(dest/(name+".npz"), X=x, y=y, group=g, image=image, person=person)
    (dest/"dataset.json").write_text(json.dumps(report, indent=2))
    return arrays
