"""Offline SCB preparation. No writes to production models or data."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
import re
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from src.FeatureExtraction import extract_features

LABELS = ("hand_raising", "reading", "writing")
SPLITS = ("train", "validation", "test")


def annotations(text, width, height):
    for line in text.splitlines():
        if not line.strip():
            continue
        label, *coords = line.split()
        x, y, w, h = map(float, coords)
        if label not in ("0", "1", "2") or not (0 <= x <= 1 and 0 <= y <= 1
                                                and 0 < w <= 1 and 0 < h <= 1):
            raise ValueError(f"Invalid SCB annotation: {line}")
        yield LABELS[int(label)], [max(0, x-w/2)*width, max(0, y-h/2)*height,
                                   min(1, x+w/2)*width, min(1, y+h/2)*height]


def iou(a, b):
    def area(box):
        return max(0, box[2]-box[0]) * max(0, box[3]-box[1])
    intersection = area([max(a[0], b[0]), max(a[1], b[1]),
                         min(a[2], b[2]), min(a[3], b[3])])
    return float(intersection / max(1e-9, area(a)+area(b)-intersection))


def people(labels, poses):
    """Require a clear mutual best match in both directions."""
    scores = np.array([[iou(box, p.box) for p in poses] for _, box in labels])
    for index, (label, box) in enumerate(labels):
        row = dict(person=index, label=label, box=box, status="unmatched")
        if poses and scores[index].max() >= 0.5:
            j = scores[index].argmax()
            score = float(scores[index, j])
            row.update(iou=score, pose_box=poses[j].box.tolist())
            if (np.count_nonzero(scores[index] > score-0.1) > 1 or
                    np.count_nonzero(scores[:, j] > score-0.1) > 1):
                row["status"] = "ambiguous"
            else:
                features = extract_features(poses[j].points)
                if features is None or not np.isfinite(features).all():
                    row["status"] = "unusable"
                else:
                    row.update(status="matched", features=features,
                               keypoints=poses[j].points)
        yield row


def sequence(image):
    match = re.fullmatch(r"(\d+)_\d+", Path(image).stem)
    return str(int(match[1])) if match else None


def partition(counts):
    """Choose a group assignment by class support only, before scoring."""
    groups = sorted(counts)
    if len(groups) < 3:
        raise ValueError("Need at least three independent groups")
    totals = np.array([[counts[g][label] for label in LABELS] for g in groups])
    target = np.array([.70, .15, .15])
    best, mapping = float("inf"), None
    rng = np.random.default_rng(11)
    for _ in range(2000):
        ids = rng.choice(3, len(groups), p=target)
        support = np.stack([totals[ids == i].sum(0) for i in range(3)])
        if support.min() == 0:
            continue
        loss = np.square(support / totals.sum(0) - target[:, None]).sum()
        if loss < best:
            best = loss
            mapping = {g: SPLITS[i] for g, i in zip(groups, ids)}
    if mapping is None:
        raise ValueError("No candidate split covers all classes")
    return mapping


def assign(source):
    counts = {}
    images = {}
    with (source/"people.jsonl").open(encoding="utf8") as stream:
        for row in map(json.loads, stream):
            group = sequence(row["image"])
            if group is None:
                raise ValueError("Use manually verified groups for mixed sources")
            images[row["image"]] = group
            counts.setdefault(group, Counter())
            if row["status"] == "matched":
                counts[group][row["label"]] += 1
    splits = partition(counts)
    with (source/"sequence_groups.csv").open("x", newline="", encoding="utf8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["image", "group", "split"])
        for image, group in images.items():
            writer.writerow([image, group, splits[group]])


def prepare(archive, output, limit, sequences=False, dense=False):
    import cv2
    from src.engine import Settings, YoloPose

    detector = YoloPose(Settings(image_size=960, detector_conf=0.15) if dense else Settings())
    counts = Counter()
    with ZipFile(archive) as z:
        names = set(z.namelist())
        images = sorted((p for p in names if p.lower().endswith((".jpg", ".png", ".jpeg"))
                         and "images" in p.split("/")), key=lambda p: sha256(p.encode()).digest())
        if sequences:
            images = [p for p in images if sequence(p)]
        if not images:
            raise ValueError("No SCB images")
        output.mkdir(parents=True, exist_ok=False)
        with (output/"people.jsonl").open("x", encoding="utf8") as out, (
                output/"groups.csv").open("x", newline="", encoding="utf8") as groups:
            writer = csv.writer(groups)
            writer.writerow(["image", "group", "split"])
            for image in images[:limit]:
                parts = image.split("/")
                parts[parts.index("images")] = "labels"
                label_file = "/".join(parts).rsplit(".", 1)[0]+".txt"
                if label_file not in names:
                    counts["missing_label_file"] += 1
                    continue
                frame = cv2.imdecode(np.frombuffer(z.read(image), np.uint8), cv2.IMREAD_COLOR)
                if frame is None:
                    raise ValueError(image)
                labels = list(annotations(z.read(label_file).decode("utf-8-sig"),
                                          frame.shape[1], frame.shape[0]))
                digest = sha256(frame.tobytes()).hexdigest()
                group = sequence(image) if sequences else ""
                writer.writerow([image, group, ""])
                gray = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY),
                                  (17, 16), interpolation=cv2.INTER_AREA)
                fingerprint = np.packbits(gray[:, 1:] > gray[:, :-1]).tobytes().hex()
                counts["images"] += 1
                for row in people(labels, list(detector(frame))):
                    row.update(image=image, digest=digest, fingerprint=fingerprint)
                    counts[row["status"]] += 1
                    if row["status"] == "matched":
                        counts[row["label"]] += 1
                    print(json.dumps(row, allow_nan=False), file=out)
    (output/"counts.json").write_text(json.dumps(counts, indent=2))
    print(counts)


def grouped_rows(rows, assignments):
    mapping, owners, hashes, seen = {}, {}, {}, set()
    for entry in assignments:
        image, group, split = (entry[k].strip() for k in ("image", "group", "split"))
        if not group or split not in SPLITS or image in mapping:
            raise ValueError(f"Missing or duplicate assignment: {image}")
        if owners.setdefault(group, split) != split:
            raise ValueError(f"Group crosses partitions: {group}")
        mapping[image] = (group, split)
    data = {s: [] for s in SPLITS}
    for row in rows:
        if row["status"] != "matched":
            continue
        image, digest = row["image"], row["digest"]
        group, split = mapping[image]
        key = (digest, row["person"])
        if key in seen:
            raise ValueError(f"Duplicate person observation: {image}")
        seen.add(key)
        if digest not in hashes:
            value = int(row["fingerprint"], 16)
            for other, owner, path in hashes.values():
                if split != owner and (value ^ other).bit_count() <= 12:
                    raise ValueError(f"Possible near duplicate: {path} and {image}")
            hashes[digest] = value, split, image
        elif hashes[digest][1:] != (split, image):
            raise ValueError(f"Duplicate frame: {image}")
        data[split].append(dict(row, group=group))
    for name, samples in data.items():
        if {r["label"] for r in samples} != set(LABELS):
            raise ValueError(f"Incomplete class coverage: {name}")
    return data


def metrics(y, predictions):
    matrix = np.zeros((len(LABELS), len(LABELS)), dtype=int)
    np.add.at(matrix, (y, predictions), 1)
    f1 = 2*matrix.diagonal() / np.maximum(1, matrix.sum(0)+matrix.sum(1))
    return dict(accuracy=float(np.mean(y == predictions)), macro_f1=float(f1.mean()),
                f1=dict(zip(LABELS, f1.tolist())), confusion=matrix.tolist())


def evaluate(source, output, sequences=False):
    manifest = "sequence_groups.csv" if sequences else "groups.csv"
    with (source/"people.jsonl").open(encoding="utf8") as people_file, (
            source/manifest).open(encoding="utf-8-sig", newline="") as groups:
        data = grouped_rows(map(json.loads, people_file), csv.DictReader(groups))
    output.mkdir(parents=True, exist_ok=False)
    report = {"labels": LABELS, "baseline": "train-standardized nearest centroid"}
    arrays = {}
    for name, rows in data.items():
        x = np.asarray([r["features"] for r in rows], dtype=np.float32)
        y = np.asarray([LABELS.index(r["label"]) for r in rows])
        if x.shape != (len(y), 14) or not np.isfinite(x).all():
            raise ValueError("Invalid feature matrix")
        arrays[name] = x, y
        np.savez_compressed(output/(name+".npz"), X=x, y=y, labels=LABELS,
                            group=[r["group"] for r in rows], image=[r["image"] for r in rows],
                            person=[r["person"] for r in rows])
        report[name] = dict(groups=sorted({r["group"] for r in rows}),
                            counts=Counter(r["label"] for r in rows))
    x, y = arrays["train"]
    scale = np.maximum(x.std(0), 1e-6)
    centers = np.stack([x[y == c].mean(0) for c in range(len(LABELS))])
    for name in SPLITS[1:]:
        x, y = arrays[name]
        distance = (((x[:, None] - centers) / scale)**2).sum(axis=2)
        report[name].update(metrics(y, distance.argmin(1)))
    (output/"report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("archive", type=Path)
    prep.add_argument("output", type=Path)
    prep.add_argument("--dense", action="store_true", help="960px, 0.15 detector confidence")
    prep.add_argument("--limit", type=int)
    prep.add_argument("--sequences", action="store_true")
    commands.add_parser("assign").add_argument("source", type=Path)
    check = commands.add_parser("evaluate")
    check.add_argument("source", type=Path)
    check.add_argument("output", type=Path)
    check.add_argument("--sequences", action="store_true")
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.archive, args.output, args.limit, args.sequences, args.dense)
    elif args.command == "assign":
        assign(args.source)
    else:
        evaluate(args.source, args.output, args.sequences)
