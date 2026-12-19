"""Trusted local source configuration. HTTP clients supply only aliases."""
import json
import math
import os
from ipaddress import ip_address
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import cv2


@dataclass(frozen=True)
class Source:
    kind: str
    target: str | int
    stride: int = 2
    capacity: int = 3
    max_age_ms: int = 500
    retries: int = 5

    def __post_init__(self):
        for value, low, high in ((self.stride, 1, 1000), (self.capacity, 1, 32),
                                 (self.max_age_ms, 1, 60000), (self.retries, 0, 20)):
            if type(value) is not int or not low <= value <= high:
                raise ValueError("Invalid sampling, queue or retry setting")
        if self.kind == "WEBCAM":
            valid = type(self.target) is int and self.target >= 0
        elif self.kind == "FILE":
            valid = (isinstance(self.target, str) and not self.target.startswith(("//", "\\\\"))
                     and Path(self.target).suffix.lower() in {".mp4", ".avi", ".mov", ".mkv", ".webm"}
                     and Path(self.target).is_file())
        elif self.kind == "RTSP" and isinstance(self.target, str):
            url = urlsplit(self.target)
            # Match canonical numeric destinations only. DNS is never consulted.
            host = ip_address(url.hostname or "")
            allowed = os.getenv("POSEINTEL_RTSP_HOSTS", "").split(",")
            valid = (url.scheme == "rtsp" and str(host) in allowed and
                     not (host.is_link_local or host.is_multicast or host.is_unspecified
                          or host.is_reserved or getattr(host, "ipv4_mapped", None)) and
                     "%" not in str(host) and url.port != 0 and not url.fragment and
                     re.fullmatch(r"rtsp://(?:[0-9.]+|\[[0-9a-f:]+\])(?::[0-9]{1,5})?/[A-Za-z0-9_./~-]*", self.target))
        else:
            valid = False
        if not valid:
            raise ValueError("Invalid camera type or target")

    def open(self):
        if self.kind == "WEBCAM":
            return cv2.VideoCapture(self.target)
        return cv2.VideoCapture(self.target, cv2.CAP_FFMPEG, [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 3000,
            cv2.CAP_PROP_READ_TIMEOUT_MSEC, 3000,
        ])

    def period(self, capture):
        if self.kind != "FILE":
            return 0.0
        fps = capture.get(cv2.CAP_PROP_FPS)
        return 1 / fps if math.isfinite(fps) and fps > 0 else 1 / 30


def load_sources(path: str) -> dict[str, Source]:
    file = Path(path).resolve()
    entries = json.loads(file.read_text(encoding="utf-8-sig"))
    if not isinstance(entries, dict) or len(entries) > 8:
        raise ValueError("Expected up to eight camera aliases")
    sources = {}
    for alias, entry in entries.items():
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}", alias):
            raise ValueError("Invalid alias")
        if entry["kind"] == "FILE":
            target = entry["target"]
            if not isinstance(target, str) or target.startswith(("//", "\\\\")):
                raise ValueError("Expected local file")
            entry["target"] = str((file.parent / target).resolve())
        sources[alias] = Source(**entry)
    return sources
