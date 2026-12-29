"""Strict causal track fragments. Never use behavior labels to link detections."""
from collections import defaultdict
from pathlib import Path
import re

import numpy as np


def windows(frames, boxes, length=6):
    result = np.full((len(boxes), length), -1, np.int64)
    result[:, -1] = np.arange(len(boxes))
    for (source, time), ids in sorted(frames.items()):
        prev = frames.get((source,time-1))
        if not prev:
            continue
        a, b = boxes[ids,None,:], boxes[None,prev,:]
        wh = (np.minimum(a[...,2:],b[...,2:])-np.maximum(a[...,:2],b[...,:2])).clip(0)
        overlap = wh.prod(-1)
        union = (a[...,2:]-a[...,:2]).prod(-1)+(b[...,2:]-b[...,:2]).prod(-1)-overlap
        iou = overlap / np.maximum(union,1e-6)
        for i,j in zip(*np.where(iou >= .65)):
            if (iou[i]>.40).sum()==1 and (iou[:,j]>.40).sum()==1:
                result[ids[i],:-1] = result[prev[j],1:]
    return result


def scb_windows(images, boxes):
    frames = defaultdict(list)
    for i,name in enumerate(images):
        m = re.fullmatch(r"(\d+)_(\d+)",Path(name).stem)
        if m:
            frames[m[1],int(m[2])].append(i)
    return windows(frames,boxes)
