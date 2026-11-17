"""Shared paths and helpers for the EMEO-from-video pipeline (run from cad/)."""
from pathlib import Path

import cv2
import numpy as np

CAD = Path(__file__).resolve().parents[2]
SCAN = CAD / 'build' / 'emeo_scan'
VIDEO = SCAN / 'video' / 'spin_2048x480.mp4'
FRAMES = SCAN / 'frames'
MASKS = SCAN / 'masks'
DIAG = SCAN / 'diag'
CALIB = SCAN / 'calib.json'

BG_RGB = 27          # flat background grey of the render (verified: exactly 27,27,27 away from the object)


def read_frames(path=VIDEO):
    """Decode every frame of the video (BGR uint8)."""
    cap = cv2.VideoCapture(str(path))
    out = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        out.append(f)
    cap.release()
    if not out:
        raise SystemExit(f'no frames decoded from {path} - run fetch.py first')
    return out


def bg_distance(frame):
    """max_c |frame_c - BG| as uint8."""
    return np.abs(frame.astype(np.int16) - BG_RGB).max(2).astype(np.uint8)


def load_masks():
    files = sorted(MASKS.glob('m_*.png'))
    return np.stack([cv2.imread(str(f), cv2.IMREAD_GRAYSCALE) > 127 for f in files])
