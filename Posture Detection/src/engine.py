"""Per-video inference. Create a fresh engine for each ordered session."""
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import config
from src.FeatureExtraction import extract_features
from src.Keypoints import build_person_keypoints
from src.classification import Classifier
from src.tracking import TemporalSmoother, detection_ids


@dataclass(frozen=True)
class Settings:
    pose_path: str = str(Path(config.BASE_DIR) / config.YOLO_MODEL)
    classifier_path: str = config.CLASSIFIER_MODEL
    stride: int = config.INFERENCE_EVERY_N_FRAMES
    window: int = config.SMOOTH_WINDOW
    visibility: float = config.KEYPOINT_CONF_THRESHOLD
    confidence: float = config.CLASSIFIER_CONF_THRESHOLD

    def __post_init__(self):
        if self.stride < 1 or self.window < 1:
            raise ValueError("Stride and window must be positive")
        if not (0 <= self.visibility <= 1 and 0 <= self.confidence <= 1):
            raise ValueError("Thresholds must lie in [0, 1]")


@dataclass(frozen=True)
class Pose:
    slot: int
    box: np.ndarray
    points: dict


@dataclass(frozen=True)
class Estimate:
    slot: int
    box: np.ndarray
    label: int
    confidence: float


class YoloPose:
    def __init__(self, settings: Settings):
        from ultralytics import YOLO
        if not Path(settings.pose_path).is_file():
            raise FileNotFoundError(settings.pose_path)
        self.model = YOLO(settings.pose_path)
        self.threshold = settings.visibility

    def __call__(self, frame: np.ndarray) -> Iterable[Pose]:
        for result in self.model(frame, verbose=False):
            if result.keypoints is None:
                continue
            xy = result.keypoints.xy.cpu().numpy()
            conf = result.keypoints.conf.cpu().numpy()
            boxes = result.boxes.xyxy.cpu().numpy()
            for slot in detection_ids(len(xy)):
                yield Pose(slot, boxes[slot], build_person_keypoints(xy, conf, slot, self.threshold))


class Engine:
    def __init__(self, settings: Settings,
                 detect: Callable[[np.ndarray], Iterable[Pose]],
                 classify: Callable[[list[float]], tuple[int, float]]):
        self.detect = detect
        self.classify = classify
        self.threshold = settings.confidence
        self.smoother = TemporalSmoother(settings.window)

    @classmethod
    def load(cls, settings: Settings):
        return cls(settings, YoloPose(settings), Classifier(settings.classifier_path))

    def predict(self, frame: np.ndarray) -> list[Estimate]:
        estimates = []
        for pose in self.detect(frame):
            features = extract_features(pose.points)
            if features is None:
                continue
            label, confidence = self.classify(features)
            if confidence >= self.threshold:
                stable = self.smoother.update(pose.slot, label)
                estimates.append(Estimate(pose.slot, pose.box, stable, confidence))
        return estimates
