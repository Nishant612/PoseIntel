from collections import deque
from config import SMOOTH_WINDOW


def detection_ids(count: int) -> range:
    # Frame-local slots can mix histories when detection order changes.
    return range(count)


class TemporalSmoother:

    def __init__(self, window: int = SMOOTH_WINDOW):
        if window < 1:
            raise ValueError('window must be positive')
        self.window  = window
        self.buffers = {}

    def update(self, person_id: int, prediction: int) -> int:
        if person_id not in self.buffers:
            self.buffers[person_id] = deque(maxlen=self.window)
        self.buffers[person_id].append(prediction)
        buf = list(self.buffers[person_id])
        return max(set(buf), key=buf.count)

    def reset(self) -> None:
        self.buffers.clear()


class SessionTracker:
    """One ByteTrack instance per ordered camera session, never per shared YOLO."""
    def __init__(self):
        from itertools import count
        from types import SimpleNamespace
        from ultralytics.trackers.byte_tracker import BYTETracker, STrack

        # Ultralytics normally resets a global ID counter on tracker creation.
        ids = count(1)

        class LocalTrack(STrack):
            @staticmethod
            def next_id():
                return next(ids)

        class LocalTracker(BYTETracker):
            track_class = LocalTrack

            @staticmethod
            def reset_id():
                pass  # Each session starts with a fresh counter above.

        self.backend = LocalTracker(SimpleNamespace(
            track_high_thresh=0.25, track_low_thresh=0.1, new_track_thresh=0.25,
            track_buffer=30, match_thresh=0.8, fuse_score=True))

    def update(self, poses, shape):
        import numpy as np
        from ultralytics.engine.results import Boxes

        rows = np.asarray([[*p.box, p.score, 0] for p in poses], dtype=np.float32)
        tracks = self.backend.update(Boxes(rows.reshape(-1, 6), shape[:2]))
        # Last column refers to the original detection, even after score filtering.
        return [(int(t[4]), poses[int(t[-1])]) for t in tracks]

    def prune(self, smoother):
        live = {t.track_id for t in self.backend.tracked_stracks + self.backend.lost_stracks}
        for key in set(smoother.buffers) - live:
            del smoother.buffers[key]
