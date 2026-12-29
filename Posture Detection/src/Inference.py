"""OpenCV file runner and backwards-compatible CLI."""
import argparse
import math
import sys
from pathlib import Path

import cv2

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config
from src.engine import Engine, Settings
from src.tracking import TemporalSmoother
from src.visualization import draw_person, draw_stats


def run_inference(source: str = config.INPUT_VIDEO, output: str = config.OUTPUT_VIDEO,
                  display: bool = True, settings: Settings = Settings()) -> int:
    if not Path(source).is_file():
        raise FileNotFoundError(source)
    if Path(source).resolve() == Path(output).resolve():
        raise ValueError("Input and output paths must differ")
    cap = cv2.VideoCapture(str(source))
    writer = None
    index = 0
    last = None
    try:
        if not cap.isOpened():
            raise OSError(f"Cannot open {source}")
        engine = Engine.load(settings)
        fps = config.OUTPUT_FPS or cap.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(fps) or fps <= 0:
            fps = 30.0
        size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        writer = cv2.VideoWriter(str(output), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
        if not writer.isOpened():
            raise OSError(f"Cannot write {output}")
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            index += 1
            if index % settings.stride:
                if last is not None:
                    writer.write(last)
                continue
            estimates = engine.predict(frame)
            counts = dict.fromkeys(range(config.NUM_CLASSES), 0)
            for item in estimates:
                draw_person(frame, item.box, item.label, item.confidence, item.slot)
                counts[item.label] += 1
            draw_stats(frame, index, len(estimates), counts)
            writer.write(frame)
            last = frame.copy()
            if display:
                cv2.imshow("Classroom Analysis  |  Q = quit", frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
        if last is None:
            raise ValueError("No sampled frames. Check the video or reduce stride.")
        return index
    finally:
        cap.release()
        if writer is not None:
            writer.release()
        if display:
            cv2.destroyAllWindows()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=config.INPUT_VIDEO)
    parser.add_argument("--output", default=config.OUTPUT_VIDEO)
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--stride", type=int, default=config.INFERENCE_EVERY_N_FRAMES)
    parser.add_argument("--dense", action="store_true", help="Use 960px pose input for crowded scenes")
    parser.add_argument("--no-tracking", action="store_true", help="Use legacy frame slots")
    parser.add_argument("--legacy-smoothing", action="store_true", help="Use Phase 12 voting")
    args = parser.parse_args()
    frames = run_inference(args.input, args.output, not args.headless, Settings(
        stride=args.stride, image_size=960 if args.dense else 640, tracking=not args.no_tracking,
        adaptive=not args.legacy_smoothing))
    print(f"Read {frames} frames. Saved {args.output}")
