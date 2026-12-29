"""Track-local quality estimates. Missing joints are never imputed."""
from dataclasses import dataclass
from math import exp, hypot

import numpy as np

from config import LABEL_MAP
from src.FeatureExtraction import extract_features

WEIGHTS = {"nose": .2, "left_shoulder": .15, "right_shoulder": .15,
           "left_elbow": .1, "right_elbow": .1, "left_wrist": .15, "right_wrist": .15}


@dataclass(frozen=True)
class Quality:
    status: str
    score: float
    missing: tuple[str, ...]
    overlap: float


def assess(pose, others):
    points = pose.points
    missing = tuple(k for k in WEIGHTS if k not in points or points[k]["occluded"]
                    or points[k]["x"] is None or points[k]["y"] is None)
    score = sum(w * points[k]["conf"] for k, w in WEIGHTS.items() if k not in missing)
    x, y, r, b = map(float, pose.box)
    area = max(1., (r-x)*(b-y))
    overlap = 0.
    for other in others:
        if other is pose:
            continue
        l, t, right, bottom = map(float, other.box)
        shared = max(0., min(r, right)-max(x, l)) * max(0., min(b, bottom)-max(y, t))
        overlap = max(overlap, shared / area)
    if missing and overlap > .45:
        score *= .85
    if score < .35 or {"left_shoulder", "right_shoulder"} <= set(missing):
        status = "insufficient"
    elif missing or score < .75:
        status = "partial"
    else:
        status = "visible"
    return Quality(status, score, missing, overlap)


class History:
    def __init__(self):
        self.points = {}
        self.probs = None
        self.last = None
        self.pending = None
        self.gap = 0

    def filter(self, pose, quality):
        result = {k: dict(v) for k, v in pose.points.items()}
        scale = max(1., float(pose.box[2] - pose.box[0]))
        for name in WEIGHTS:
            if name in quality.missing or name not in self.points:
                continue
            old, new = self.points[name], result[name]
            if old["occluded"] or old["x"] is None or old["y"] is None:
                continue
            motion = hypot(new["x"]-old["x"], new["y"]-old["y"]) / scale
            alpha = min(1., .15 + .35*new["conf"] + 2*motion)
            for axis in ("x", "y"):
                new[axis] = old[axis] + alpha*(new[axis]-old[axis])
        self.points = result
        return result

    def decide(self, probs, quality, threshold):
        alpha = 1 - exp(-.65 * quality.score)
        self.probs = probs if self.probs is None else self.probs + alpha*(probs-self.probs)
        label = int(np.argmax(self.probs))
        confidence = float(self.probs[label])
        needs_hand = label in (LABEL_MAP["hand_raising"], LABEL_MAP["writing"])
        if (confidence < threshold or
                (needs_hand and {"left_wrist", "right_wrist"} <= set(quality.missing))):
            self.pending = None
            return None
        if self.last is not None and label != self.last and self.pending != label:
            self.pending = label
            return None
        self.last, self.pending = label, None
        return label, confidence


class PoseFilter:
    def __init__(self):
        self.histories = {}
        self.quality = {}

    def update(self, observations, classify, threshold):
        poses = [p for _, p in observations]
        self.quality = {key: assess(p, poses) for key, p in observations}
        for key, state in list(self.histories.items()):
            if key not in self.quality or self.quality[key].status == "insufficient":
                state.gap += 1
                state.pending = None
                state.points.clear()
                if state.gap >= 3:
                    del self.histories[key]
        output = []
        for key, pose in observations:
            quality = self.quality[key]
            if quality.status == "insufficient":
                continue
            state = self.histories.setdefault(key, History())
            state.gap = 0
            features = extract_features(state.filter(pose, quality))
            if features is None:
                continue
            decision = state.decide(classify.probabilities(features), quality, threshold)
            if decision is not None:
                output.append((key, pose.box, *decision))
        return output
