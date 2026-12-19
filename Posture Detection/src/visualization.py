import cv2
from config import LABEL_COLORS, LABEL_NAMES


def draw_person(frame, bbox, label_idx, confidence, person_id):

    x1, y1, x2, y2 = map(int, bbox)
    color      = LABEL_COLORS[label_idx]
    label_text = f"P{person_id}: {LABEL_NAMES[label_idx]} ({confidence:.0%})"

    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)

    (tw, th), _ = cv2.getTextSize(label_text,
                                   cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
    cv2.rectangle(frame, (x1, y1 - th - 8), (x1 + tw + 4, y1), color, -1)

    cv2.putText(frame, label_text, (x1 + 2, y1 - 4),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1)


def draw_stats(frame, frame_idx, person_count, behaviour_counts):

    h, w = frame.shape[:2]
    panel_x = w - 220
    panel_y = 10

    lines = [
        f"Frame: {frame_idx}",
        f"People: {person_count}",
        "---",
    ] + [f"{LABEL_NAMES[k]}: {v}" for k, v in sorted(behaviour_counts.items())]

    for i, line in enumerate(lines):
        cv2.putText(frame, line,
                    (panel_x, panel_y + i * 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                    (220, 220, 220), 1)
