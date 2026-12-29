"""Sample the existing paced replay process, including model loading."""
import argparse
import csv
from pathlib import Path
import subprocess
import sys
import time
import psutil

def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--soak", type=int, default=12, help="additional single-camera clips")
    parser.add_argument("--output", type=Path, default=Path("../docs/phase9"))
    args = parser.parse_args()
    folder = args.output
    folder.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, "-B", "benchmark_streams.py", str(folder/"streams.json"),
               "--counts", "1", "2", "4", "8"] + ["1"] * args.soak
    start = time.monotonic()
    with (folder/"resources.csv").open("w", newline="") as out, subprocess.Popen(command) as child:
        writer = csv.writer(out)
        writer.writerow(["elapsed_s", "rss_mib", "cpu_core_percent"])
        process = psutil.Process(child.pid)
        process.cpu_percent()
        while child.poll() is None:
            try:
                writer.writerow([round(time.monotonic()-start, 3),
                                 round(process.memory_info().rss/2**20, 2), process.cpu_percent()])
                out.flush()
                child.wait(timeout=1)
            except subprocess.TimeoutExpired:
                continue
            except psutil.NoSuchProcess:
                break
        sys.exit(child.wait())

if __name__ == "__main__":
    run()

