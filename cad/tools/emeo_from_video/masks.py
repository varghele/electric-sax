"""Per-frame binary silhouette masks of the EMEO spin video.

    cd cad && python -m tools.emeo_from_video.masks

Writes build/emeo_scan/frames/f_%03d.png (decoded frames, if missing),
build/emeo_scan/masks/m_%03d.png (0/255, frame index 0-based, video size)
and build/emeo_scan/masks/mask_stats.json (per-frame contrast statistics; the
final per-frame quality score is assigned in calibrate.py, which also checks the
masks against the same angle in the other revolutions).

Method (the render's background is a flat RGB 27,27,27; far from the object
it is exact, near the object H.264 ringing adds |diff| <= ~3):
  1. d = max_c |rgb - 27|.  object = core (d >= T_CORE) plus pixels with d >= T_OBJ
     reachable from the core within GROW px (hysteresis, so isolated haze blocks don't count).
  2. Dark rim: the render outlines the silhouette with pixels darker than the
     background; those (>= T_DARK below bg) within RIM_GROW px of the object are
     object. CLOSE px elliptical closing bridges the zero-contrast band between rim
     and body and joins thin rods broken by compression; drop specks < MIN_COMP px.
  3. Hole handling: every enclosed region with d < T_OBJ is either real see-through
     background (gaps between key rods and the tube) or dark object (shadow,
     black lacquer). Real background is ~exactly 27, so an enclosed region counts
     as background only if it contains a seed of d <= T_BG pixels (eroded, so a
     few lucky pixels on a dark object don't qualify); the seed is grown into the
     haze ring (d < T_OBJ) by at most HAZE_GROW px. Everything else enclosed is
     filled as object. So specular/dark patches never punch holes; real gaps stay.
"""
import json

import cv2
import numpy as np
from scipy import ndimage as ndi

from .common import BG_RGB, FRAMES, MASKS, read_frames

T_CORE = 12       # |diff| >= this: certainly object
T_OBJ = 4         # |diff| >= this and within GROW px of the core (geodesic): object.
GROW = 10
T_DARK = 3        # pixels darker than the background by >= this (all channels) ...
RIM_GROW = 10     # ... reachable within this many px of the object: object (dark rim)
CLOSE = 5         # elliptical closing diameter; bridges the 1-2 px band where the rim's
                  # brightness crosses the background value
T_BG = 2          # |diff| at or below this = background candidate
SEED_ERODE = 2    # erode bg candidates by this many px before using them as seeds
HAZE_GROW = 4     # grow bg seeds through non-object px by at most this many px
MIN_COMP = 12     # drop connected object components smaller than this (px)
# Calibration of these numbers (bare tenon cylinder, x=1790..1880): the render draws
# a dark rim (2-8 px, up to ~10 levels below the background) around the whole
# silhouette, and the shadowed underside fades into the background. A plain
# |diff| > 10 threshold lost 8-16 px of tenon width on the satin finish. Sweep of
# T_OBJ (median tenon width satin/black/gold, px): 5 -> 92/84/95, 4 -> 94/96/96,
# 3 -> 94/97/98 (gold starts to swallow compression haze). 4 chosen.


def make_mask(frame):
    f = frame.astype(np.int16)
    d = np.abs(f - BG_RGB).max(2)
    dneg = BG_RGB - f.max(2)                       # > 0: darker than background in every channel
    core = d >= T_CORE
    obj = core | ndi.binary_dilation(core, np.ones((3, 3), bool), iterations=GROW, mask=d >= T_OBJ)
    contrast = obj.copy()
    rim_seed = ndi.binary_dilation(obj, np.ones((3, 3), bool), iterations=2)
    rim = ndi.binary_dilation(rim_seed & (dneg >= T_DARK), np.ones((3, 3), bool),
                              iterations=RIM_GROW, mask=dneg >= T_DARK)
    obj |= rim
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (CLOSE, CLOSE))
    obj = cv2.morphologyEx(obj.astype(np.uint8), cv2.MORPH_CLOSE, ker) > 0
    lab, n = ndi.label(obj, np.ones((3, 3)))
    if n:
        sz = ndi.sum(obj, lab, np.arange(1, n + 1))
        obj = np.isin(lab, 1 + np.flatnonzero(sz >= MIN_COMP))
    filled = ndi.binary_fill_holes(obj)
    enclosed = filled & ~obj
    seeds = ndi.binary_erosion((d <= T_BG) & enclosed, np.ones((2 * SEED_ERODE + 1,) * 2, bool))
    bg_in = ndi.binary_dilation(seeds, np.ones((3, 3), bool), iterations=SEED_ERODE + HAZE_GROW,
                                mask=enclosed)
    mask = filled & ~bg_in
    stats = {
        'area': int(mask.sum()),
        'area_contrast': int((mask & contrast).sum()),   # px with |diff| >= T_OBJ (hysteresis)
        'area_strong': int((mask & (d >= 18)).sum()),    # px with clear contrast
        'area_rim': int((mask & rim & ~contrast).sum()),
        'filled_dark': int((enclosed & ~bg_in).sum()),   # enclosed low-contrast px filled as object
        'holes_kept': int(bg_in.sum()),
        'mean_rgb': [float(v) for v in frame[d >= 18].mean(0)[::-1]] if (d >= 18).any() else None,
    }
    # fraction of the mask directly supported by contrast or dark rim (1.0 = nothing filled in)
    stats['support'] = (stats['area_contrast'] + stats['area_rim']) / max(stats['area'], 1)
    stats['strong_frac'] = stats['area_strong'] / max(stats['area'], 1)
    return mask, stats


def main():
    frames = read_frames()
    MASKS.mkdir(parents=True, exist_ok=True)
    for f in MASKS.glob('m_*.png'):
        f.unlink()
    FRAMES.mkdir(parents=True, exist_ok=True)
    allstats = []
    for i, fr in enumerate(frames):
        fp = FRAMES / f'f_{i:03d}.png'
        if not fp.exists():
            cv2.imwrite(str(fp), fr)
        m, st = make_mask(fr)
        cv2.imwrite(str(MASKS / f'm_{i:03d}.png'), (m * 255).astype(np.uint8))
        st['i'] = i
        allstats.append(st)
    (MASKS / 'mask_stats.json').write_text(json.dumps(
        {'params': {'T_CORE': T_CORE, 'T_OBJ': T_OBJ, 'GROW': GROW, 'T_DARK': T_DARK,
                    'RIM_GROW': RIM_GROW, 'CLOSE': CLOSE, 'T_BG': T_BG, 'SEED_ERODE': SEED_ERODE,
                    'HAZE_GROW': HAZE_GROW, 'MIN_COMP': MIN_COMP},
         'frames': allstats}, indent=1))
    print(f'wrote {len(frames)} masks to {MASKS}')


if __name__ == '__main__':
    main()
