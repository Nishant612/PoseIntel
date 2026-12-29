"""Per-video inference. Create a fresh engine for each ordered session."""
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import config
from src.FeatureExtraction import extract_features
from src.Keypoints import build_person_keypoints
from src.classification import Classifier
from src.occlusion import PoseFilter
from src.tracking import SessionTracker, TemporalSmoother, detection_ids


@dataclass(frozen=True)
class Settings:
    pose_path: str = str(Path(config.BASE_DIR) / config.YOLO_MODEL)
    classifier_path: str = config.CLASSIFIER_MODEL
    stride: int = config.INFERENCE_EVERY_N_FRAMES
    window: int = config.SMOOTH_WINDOW
    visibility: float = config.KEYPOINT_CONF_THRESHOLD
    confidence: float = config.CLASSIFIER_CONF_THRESHOLD

    tracking: bool = True
    image_size: int = 640
    detector_conf: float = 0.25
    adaptive: bool = True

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
    score: float = 1.0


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
        self.size = settings.image_size
        self.conf = settings.detector_conf

    def __call__(self, frame: np.ndarray) -> Iterable[Pose]:
        return self.detect(frame, self.conf)

    def detect(self, frame, confidence):
        for result in self.model(frame, verbose=False, imgsz=self.size, conf=confidence):
            if result.keypoints is None:
                continue
            xy = result.keypoints.xy.cpu().numpy()
            conf = result.keypoints.conf.cpu().numpy()
            boxes = result.boxes.xyxy.cpu().numpy()
            scores = result.boxes.conf.cpu().numpy()
            for slot in detection_ids(len(xy)):
                yield Pose(slot, boxes[slot], build_person_keypoints(xy, conf, slot, self.threshold),
                           float(scores[slot]))


class Engine:
    def __init__(self, settings: Settings,
                 detect: Callable[[np.ndarray], Iterable[Pose]],
                 classify: Callable[[list[float]], tuple[int, float]]):
        self.detect = detect
        self.classify = classify
        self.threshold = settings.confidence
        self.smoother = TemporalSmoother(settings.window)
        self.tracker = SessionTracker() if settings.tracking and isinstance(detect, YoloPose) else None

        self.pose_filter = (PoseFilter() if settings.adaptive and self.tracker is not None
                            and isinstance(classify, Classifier) else None)

    def reset(self):
        self.smoother.reset()
        if self.pose_filter is not None:
            self.pose_filter = PoseFilter()
        if self.tracker is not None:
            self.tracker = SessionTracker()

    def observations(self, frame):
        if self.tracker is None:
            return [(p.slot, p) for p in self.detect(frame)]
        poses = list(self.detect.detect(frame, 0.1))
        tracks = self.tracker.update(poses, frame.shape)
        self.tracker.prune(self.smoother)
        return tracks

    @classmethod
    def load(cls, settings: Settings, *, phase21=False):
        if phase21:
            from phase21_runtime import BehaviorEngine
            return BehaviorEngine(settings)
        return cls(settings, YoloPose(settings), Classifier(settings.classifier_path))

    def predict(self, frame: np.ndarray) -> list[Estimate]:
        return self.estimate(self.observations(frame))

    def estimate(self, observations):
        if self.pose_filter is not None:
            return [Estimate(*row) for row in self.pose_filter.update(
                observations, self.classify, self.threshold)]
        estimates = []
        for slot, pose in observations:
            features = extract_features(pose.points)
            if features is None:
                continue
            label, confidence = self.classify(features)
            if confidence >= self.threshold:
                stable = self.smoother.update(slot, label)
                estimates.append(Estimate(slot, pose.box, stable, confidence))
        return estimates
