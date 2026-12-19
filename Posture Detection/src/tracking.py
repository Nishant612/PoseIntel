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
