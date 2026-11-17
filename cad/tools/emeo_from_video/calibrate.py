"""Rotation / camera / axis / scale calibration of the EMEO spin video.

    cd cad && python -m tools.emeo_from_video.calibrate     (run masks.py first)

Writes build/emeo_scan/calib.json and diagnostics in build/emeo_scan/diag/.
See README.md for the conventions and what the numbers mean.
"""
import json

import cv2
import matplotlib
import numpy as np
from scipy.optimize import minimize

from .common import CALIB, DIAG, FRAMES, MASKS, VIDEO, load_masks

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402

W, H, FPS = 2048, 480, 24
N_REV = 3
CX, CY = W / 2, H / 2

# Scale candidates (cad/components/catalog.yaml, emeo_mk1). Measured px values are
# filled in by measure_scale(); the owner's caliper reading replaces SCALE_OVERRIDE.
SCALE_OVERRIDE = None      # e.g. {'mm_per_px': 0.29, 'source': 'caliper bottom OD ...'}
BOTTOM_OD_MM = 57.0        # confidence: derived (Nerd-Sniped clamp fit)
OD_100_130_MM = 50.5       # confidence: derived
LENGTH_MM = 500.0          # confidence: product spec, probably incl. neck (not shown in video)


# --------------------------------------------------------------------------- helpers
def soft(m, s=1.5):
    return cv2.GaussianBlur(m.astype(np.float32), (0, 0), s)


def iou(a, b):
    return float(np.minimum(a, b).sum() / max(np.maximum(a, b).sum(), 1e-9))


def shift(m, dx, dy):
    A = np.float32([[1, 0, dx], [0, 1, dy]])
    return cv2.warpAffine(m, A, (m.shape[1], m.shape[0]), flags=cv2.INTER_LINEAR)


def robust_line(x, y, w=None, it=8):
    keep = np.ones(len(x), bool)
    w = np.ones(len(x)) if w is None else w
    for _ in range(it):
        G = np.c_[x, np.ones_like(x)] * w[:, None]
        c = np.linalg.lstsq(G[keep], (y * w)[keep], rcond=None)[0]
        r = y - (c[0] * x + c[1])
        s = 1.4826 * np.median(np.abs(r[keep])) + 1e-6
        keep = np.abs(r) < 3 * s
    return c, s, keep


def sinfit(t, y, w):
    G = np.c_[np.ones_like(t), np.cos(w * t), np.sin(w * t)]
    ok = np.isfinite(y)
    c = np.linalg.lstsq(G[ok], y[ok], rcond=None)[0]
    return c, float(np.std(y[ok] - G[ok] @ c))


# --------------------------------------------------------------------------- finishes
def finish_labels(stats):
    """satin / black / gold cores and crossfades, from the mean colour (R-B) of the object."""
    rb = np.array([s['mean_rgb'][0] - s['mean_rgb'][2] for s in stats])
    blk = np.flatnonzero(rb <= -2)
    b0, b1 = blk[0], blk[-1]
    s_end = max(i for i in range(b0) if rb[i] >= 9.5)
    g_start = min(i for i in range(b1, len(rb)) if rb[i] >= 24)
    lab = []
    for i in range(len(rb)):
        if i <= s_end:
            lab.append('satin')
        elif b0 <= i <= b1:
            lab.append('black')
        elif i >= g_start:
            lab.append('gold')
        else:
            lab.append('xfade')
    return lab, rb


# --------------------------------------------------------------------------- period
def period_analysis(Ms, lab):
    """IoU of frame k vs k+L. Satin<->gold pairs (lag ~2P) are the reliable ones."""
    N = len(Ms)
    S = [soft(m) for m in Ms]
    good = {i for i, l in enumerate(lab) if l in ('satin', 'gold')}
    curve = {}
    for L in range(236, 253):
        v = [iou(S[k], S[k + L]) for k in range(N - L) if k in good and k + L in good]
        curve[L] = float(np.mean(v))
    Ls = np.array(sorted(curve))
    vs = np.array([curve[L] for L in Ls])
    m = int(np.argmax(vs))
    den = vs[m - 1] - 2 * vs[m] + vs[m + 1]
    L2 = Ls[m] + 0.5 * (vs[m - 1] - vs[m + 1]) / den
    # per-frame best lag (sub-frame) satin -> gold: constant if speed is constant
    per = []
    for k in range(N):
        if lab[k] != 'satin':
            continue
        js = [j for j in range(k + 240, k + 249) if j < N and lab[j] in ('gold', 'xfade')]
        if len(js) < 5:
            continue
        v = np.array([iou(S[k], S[j]) for j in js])
        mm = int(np.argmax(v))
        if 0 < mm < len(v) - 1:
            d = v[mm - 1] - 2 * v[mm] + v[mm + 1]
            per.append((k, js[mm] + 0.5 * (v[mm - 1] - v[mm + 1]) / d - k))
    per = np.array(per)
    adj = np.array([1 - iou(S[k], S[k + 1]) for k in range(N - 1)])
    return {'lag_curve': curve, 'two_period_frames': float(L2), 'per_frame_lag': per, 'adjacent_change': adj}


# --------------------------------------------------------------------------- tracks
def klt_tracks(frames_idx):
    lk = dict(winSize=(15, 15), maxLevel=3,
              criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01))
    gs = [cv2.cvtColor(cv2.imread(str(FRAMES / f'f_{i:03d}.png')), cv2.COLOR_BGR2GRAY) for i in frames_idx]
    ms = [cv2.imread(str(MASKS / f'm_{i:03d}.png'), 0) for i in frames_idx]
    done, active = [], []
    for t in range(len(gs)):
        if t and active:
            p0 = np.float32([tr[-1][1:] for tr in active]).reshape(-1, 1, 2)
            p1, s1, _ = cv2.calcOpticalFlowPyrLK(gs[t - 1], gs[t], p0, None, **lk)
            pb, sb, _ = cv2.calcOpticalFlowPyrLK(gs[t], gs[t - 1], p1, None, **lk)
            fb = np.linalg.norm((pb - p0).reshape(-1, 2), axis=1)
            nxt = []
            for tr, p, ok, e in zip(active, p1.reshape(-1, 2), (s1 & sb).ravel(), fb):
                x, y = p
                if ok and e < 0.3 and 0 <= x < W and 0 <= y < H and ms[t][int(y), int(x)]:
                    tr.append((frames_idx[t], float(x), float(y)))
                    nxt.append(tr)
                else:
                    done.append(tr)
            active = nxt
        mk = ms[t].copy()
        for tr in active:
            cv2.circle(mk, (int(tr[-1][1]), int(tr[-1][2])), 8, 0, -1)
        mk = cv2.erode(mk, np.ones((5, 5), np.uint8))
        pts = cv2.goodFeaturesToTrack(gs[t], 400, 0.02, 8, mask=mk)
        if pts is not None:
            active += [[(frames_idx[t], float(p[0]), float(p[1]))] for p in pts.reshape(-1, 2)]
    return [np.array(tr) for tr in done + active if len(tr) >= 15]


def track_analysis(tracks, P):
    """Fit x(t), y(t) of every track with a sinusoid of the rotation frequency.

    Rigid rotation, orthographic: y = y_axis + R cos(wt+phi), x = const.
    Perspective adds an x-oscillation in quadrature with y whose amplitude is
    (x0 - cx) * R / f  -> regress Im(X/Y) on x0: slope 1/f, zero crossing cx,
    sign = rotation direction (which side comes toward the camera)."""
    w = 2 * np.pi / P
    rows = []
    for tr in tracks:
        t, x, y = tr[:, 0], tr[:, 1], tr[:, 2]
        G = np.c_[np.ones_like(t), np.cos(w * t), np.sin(w * t)]
        cy_ = np.linalg.lstsq(G, y, rcond=None)[0]
        cx_ = np.linalg.lstsq(G, x, rcond=None)[0]
        ry = np.sqrt(np.mean((G @ cy_ - y) ** 2))
        rx = np.sqrt(np.mean((G @ cx_ - x) ** 2))
        Y = cy_[1] - 1j * cy_[2]
        X = cx_[1] - 1j * cx_[2]
        span = (t.max() - t.min()) * 360 / P
        rows.append((cx_[0], cy_[0], abs(Y), (X / Y).real, (X / Y).imag, rx, ry, span, t.mean()))
    A = np.array(rows)
    ok = (A[:, 6] < 0.6) & (A[:, 5] < 0.6) & (A[:, 2] > 25) & (A[:, 7] > 60)
    B = A[ok]
    c, s, keep = robust_line(B[:, 0], B[:, 4])
    rng = np.random.default_rng(0)
    boots = []
    for _ in range(300):
        idx = rng.integers(0, len(B), len(B))
        cb, _, _ = robust_line(B[idx, 0], B[idx, 4])
        boots.append((-cb[1] / cb[0], 1 / cb[0]))
    boots = np.array(boots)
    # f with cx fixed at the image centre
    x0 = B[keep, 0] - CX
    a = (x0 @ B[keep, 4]) / (x0 @ x0)
    # direction check independent of perspective: image-y velocity of features
    # crossing the middle of the tube (= front surface, the side facing the camera)
    ca, _, _ = robust_line(B[:, 0], B[:, 1])
    dys = []
    for tr in tracks:
        yax = ca[0] * tr[:, 1] + ca[1]
        sel = np.abs(tr[:, 2] - yax) < 10
        d = np.diff(tr[:, 2])
        dys.extend(d[sel[:-1]].tolist())
    dys = np.array(dys)
    return {
        'n_tracks': int(len(A)), 'n_used': int(keep.sum()),
        'slope_im_per_px': float(c[0]), 'cx_fit': float(-c[1] / c[0]), 'f_fit': float(1 / c[0]),
        'cx_boot_sd': float(boots[:, 0].std()), 'f_boot_sd': float(boots[:, 1].std()),
        'f_cx_fixed': float(1 / a), 'resid_sigma': float(s),
        'in_phase_median': float(np.median(B[:, 3])),
        'front_dy_median': float(np.median(dys)), 'front_dy_frac_down': float((dys > 0).mean()),
        'fits': B, 'keep': keep,
    }


# --------------------------------------------------------------------------- axis
def mirror_axis(Ms, pairs):
    """Rotation by 180 deg about the axis = mirror of the silhouette about the axis
    line (exact for ortho; for this lens the y-mirror holds to < 1 px near the axis
    row because the axis is within a few px of the image centre row). Fit the line
    y = y0 + s (x - CX) maximising IoU(mask_k, mirror(mask_k+P/2)). Half resolution."""
    out = []
    h, w = Ms.shape[1:]
    xs = (np.arange(w) * 2 + 0.5)
    for k, j in pairs:
        a = soft(Ms[k], 1.0)
        b = soft(Ms[j], 1.0)

        def mir(p):
            y0, s = p
            line = (y0 + s * (xs - CX) - 0.5) / 2          # half-res row of the axis per column
            ys = np.arange(h)[:, None]
            mapy = (2 * line[None, :] - ys).astype(np.float32)
            mapx = np.broadcast_to(np.arange(w, dtype=np.float32), (h, w)).copy()
            return cv2.remap(b, mapx, mapy, cv2.INTER_LINEAR, borderValue=0)

        best = max(((iou(a, mir((y0, 0.0))), y0) for y0 in np.arange(226, 252, 1.0)))
        r = minimize(lambda p: -iou(a, mir(p)), [best[1], 0.0], method='Powell',
                     options={'xtol': 0.02, 'ftol': 1e-6})
        out.append((k, j, r.x[0], r.x[1], -r.fun))
    return np.array(out)


def tenon_wobble(M, lab, P, xs=np.arange(1790, 1880, 3), seed=238):
    """Top/bottom silhouette edge of the bare tenon cylinder per frame."""
    tb = np.full((len(M), 2), np.nan)
    for i, m in enumerate(M):
        r = []
        for x in xs:
            col = m[:, x]
            if not col[seed]:
                continue
            a = col[:seed + 1][::-1]
            b = col[seed:]
            r.append((seed - np.argmin(a) + 0.5, seed + np.argmin(b) - 0.5))
        if r:
            tb[i] = np.median(np.array(r), 0)
    w = 2 * np.pi / P
    res = {}
    for rev in range(N_REV):
        fr = np.arange(rev * P, (rev + 1) * P).astype(int)
        fr = fr[fr < len(M)]
        mid = tb[fr].mean(1)
        c, sd = sinfit(fr.astype(float), mid, w)
        wid = tb[fr, 1] - tb[fr, 0]
        res[rev] = {'centre_y': float(c[0]), 'wobble_amp_px': float(np.hypot(c[1], c[2])),
                    'wobble_phase_deg': float(np.degrees(np.arctan2(-c[2], c[1]))),
                    'fit_sd_px': sd, 'width_median_px': float(np.nanmedian(wid)),
                    'width_p10_p90': [float(v) for v in np.nanpercentile(wid, [10, 90])]}
    return tb, res


# --------------------------------------------------------------------------- scale
def measure_scale(M, lab, axis_y_at, use):
    """Per-frame silhouette diameter through the axis row (solid run up + down).
    Keys only make it larger, false holes smaller -> take a low percentile over the
    good frames. Returns profile and the candidate scales."""
    idx = [i for i in range(len(M)) if use[i]]
    xs = np.arange(W)
    rows = np.round(axis_y_at(xs)).astype(int)
    D = np.full((len(idx), W), np.nan)
    for n, i in enumerate(idx):
        m = M[i]
        for x in range(100, 1950):
            s = rows[x]
            col = m[:, x]
            if not col[s]:
                continue
            a = col[:s + 1][::-1]
            b = col[s:]
            u = np.argmin(a) if not a.all() else len(a)
            d = np.argmin(b) if not b.all() else len(b)
            D[n, x] = u + d - 1
    p5 = np.nanpercentile(D, 5, axis=0)
    ext = [np.flatnonzero(M[i].any(0))[[0, -1]] for i in idx]
    left = float(np.median([e[0] for e in ext]))
    right = float(np.median([e[1] for e in ext]))
    length_px = right - left + 1
    # bottom ring: max of the low-percentile profile within 80 px of the left end
    zone = slice(int(left) + 20, int(left) + 80)
    bottom_px = float(np.nanmax(p5[zone]))
    bottom_x = int(np.nanargmax(p5[zone]) + zone.start)
    cands = {
        'bottom_od': {'mm': BOTTOM_OD_MM, 'px': bottom_px, 'at_x': bottom_x,
                      'mm_per_px': BOTTOM_OD_MM / bottom_px, 'mm_confidence': 'derived',
                      'note': 'widest silhouette diameter near the bottom end (metal ring), '
                              'low percentile over good frames'},
        'length': {'mm': LENGTH_MM, 'px': length_px, 'mm_per_px': LENGTH_MM / length_px,
                   'mm_confidence': 'product',
                   'note': 'silhouette x-extent (no neck in video); product length likely '
                           'includes the neck -> upper bound on mm_per_px'},
    }
    # OD 100-130 mm from the bottom end, located with the bottom-OD scale
    s0 = cands['bottom_od']['mm_per_px']
    x_lo, x_hi = int(left + 100 / s0), int(left + 130 / s0)
    seg = p5[x_lo:x_hi + 1]
    od_px = float(np.nanmin(seg))
    cands['od_at_100_130mm'] = {
        'mm': OD_100_130_MM, 'px': od_px, 'x_range': [x_lo, x_hi],
        'mm_per_px': OD_100_130_MM / od_px, 'mm_confidence': 'derived',
        'note': 'minimum diameter in the 100-130 mm window (window placed with the '
                'bottom-OD scale); bare-tube spots there are few, keys may inflate it'}
    cands['ratio_check'] = {'expected_bottom_over_od100': BOTTOM_OD_MM / OD_100_130_MM,
                            'measured': bottom_px / od_px}
    return {'profile_p5': p5, 'left_px': left, 'right_px': right, 'candidates': cands}


# --------------------------------------------------------------------------- quality
def mask_quality(Ms, lab, stats, P):
    """Consistency of each mask with the same angle in the other good revolution
    (after the best small 2-D shift, which absorbs the per-revolution placement
    offset), times the contrast support from masks.py."""
    N = len(Ms)
    S = [soft(m) for m in Ms]
    q = []
    for k in range(N):
        cands = []
        for d in (-2 * P, -P, P, 2 * P):
            j = int(round(k + d))
            if 0 <= j < N and lab[j] != 'black':
                cands.append(j)
        pref = [j for j in cands if lab[j] in ('satin', 'gold') and lab[j] != lab[k]]
        cands = pref or cands
        best = 0.0
        for j in cands:
            for dy in range(-5, 6):       # half-res px
                for dx in (-2, -1, 0, 1, 2):
                    best = max(best, iou(S[k], shift(S[j], dx, dy)))
        q.append((best, stats[k]['support']))
    return np.array(q)


# --------------------------------------------------------------------------- main
def main():
    stats = json.loads((MASKS / 'mask_stats.json').read_text())['frames']
    M = load_masks()
    N = len(M)
    assert M.shape[1:] == (H, W), M.shape
    Ms = M[:, ::2, ::2].astype(np.float32)
    DIAG.mkdir(parents=True, exist_ok=True)
    lab, rb = finish_labels(stats)
    print('finish segments:', {l: [i for i in range(N) if lab[i] == l][:1] + [i for i in range(N) if lab[i] == l][-1:]
                               for l in ('satin', 'black', 'gold')})

    # ---- period / speed
    per = period_analysis(Ms, lab)
    P_meas = per['two_period_frames'] / 2
    P = N / N_REV                      # 122.0: 366 frames = 3 revolutions exactly
    lagk = per['per_frame_lag']
    print(f'period: 2P from satin<->gold IoU = {per["two_period_frames"]:.2f} -> P = {P_meas:.2f}; '
          f'N/3 = {P}; per-frame lag sd = {lagk[:, 1].std():.2f}')

    # ---- tracks: camera + direction
    tracks = klt_tracks(list(range(0, int(P)))) + klt_tracks(list(range(int(2 * P), N)))
    ta = track_analysis(tracks, P)
    print('tracks:', {k: v for k, v in ta.items() if k not in ('fits', 'keep')})

    # ---- axis (mirror symmetry within each good revolution)
    half = int(round(P / 2))
    pairs = [(k, k + half) for k in range(N - half)
             if lab[k] in ('satin', 'gold') and lab[k + half] == lab[k]
             and int(k // P) == int((k + half) // P)]
    mir = mirror_axis(Ms, pairs)
    axis_rev = {}
    for name in ('satin', 'gold'):
        sel = np.array([lab[int(k)] == name for k in mir[:, 0]])
        y0 = np.median(mir[sel, 2])
        s = np.median(mir[sel, 3])
        axis_rev[name] = {'y_at_cx': float(y0), 'slope': float(s), 'n_pairs': int(sel.sum()),
                          'y0_sd': float(mir[sel, 2].std()), 'slope_sd': float(mir[sel, 3].std()),
                          'iou_median': float(np.median(mir[:, 4][sel]))}
    print('mirror axis:', axis_rev)
    tb, wob = tenon_wobble(M, lab, P)
    print('tenon wobble per revolution:', wob)
    # final axis: gold revolution (cleanest masks, the one recommended for carving)
    ag = axis_rev['gold']
    y_at = lambda x: ag['y_at_cx'] + ag['slope'] * (np.asarray(x, float) - CX)  # noqa: E731
    # residual of the axis vs the per-column midline of the tenon wobble centre (gold)
    x0p, x1p = 0.0, float(W - 1)

    # ---- quality + use flags
    q = mask_quality(Ms, lab, stats, P)
    quality = q[:, 0] * q[:, 1]
    rev = (np.arange(N) // P).astype(int)
    # use: pure gold only. The fade-in 244-255 blends two scene instances (ghosting, cross-rev IoU
    # 0.90-0.91, validation/v1_worst_252.png); the 0-35 deg it would cover is seen by the mirror views at
    # 180-215 deg. Satin is geometrically consistent but the object sits up to ~9 px differently
    # relative to the rotation axis than in the gold revolution (different scene instance per finish),
    # black masks lose dark parts.
    gold0 = min(i for i in range(N) if lab[i] == 'gold')
    use = [(rev[i] == 2 and i >= gold0 and quality[i] >= 0.85) for i in range(N)]

    # ---- scale
    # scale is measured on the full gold revolution incl. the fade-in (as in the first calib.json, 0.2968),
    # so excluding the crossfade frames from `use` doesn't move the provisional scale
    use_scale = [(rev[i] == 2 and quality[i] >= 0.85) for i in range(N)]
    sc = measure_scale(M, lab, y_at, use_scale)
    cand = sc['candidates']
    if SCALE_OVERRIDE:
        scale = dict(SCALE_OVERRIDE, confidence='measured')
    else:
        scale = {'mm_per_px': round(cand['bottom_od']['mm_per_px'], 5),
                 'source': f'bottom_od {BOTTOM_OD_MM} mm (catalog, derived) / '
                           f'{cand["bottom_od"]["px"]:.0f} px widest silhouette diameter at the bottom end; '
                           'replace by the caliper reading (SCALE_OVERRIDE in calibrate.py). Treat as an '
                           'UPPER BOUND: it makes the body 523 mm long (product: 500 mm); 0.28-0.29 mm/px is '
                           'more consistent (independent validation)',
                 'confidence': 'video-provisional', 'bound': 'upper'}
    print('scale candidates:', json.dumps(cand, indent=1))

    # ---- write calib.json
    f_px = ta['f_cx_fixed']
    frames_out = []
    for i in range(N):
        frames_out.append({
            'i': i, 'angle_deg': round((360.0 * i / P) % 360.0, 4),
            'angle_unwrapped_deg': round(360.0 * i / P, 4),
            'use': bool(use[i]), 'mask_quality': round(float(quality[i]), 4),
            'rev': int(rev[i]), 'finish': lab[i],
            'cross_rev_iou': round(float(q[i, 0]), 4), 'contrast_support': round(float(q[i, 1]), 4),
        })
    calib = {
        'video': VIDEO.name, 'width': W, 'height': H, 'fps': FPS, 'n_frames': N,
        'frames': frames_out,
        'axis_px': {'x0': x0p, 'y0': round(float(y_at(x0p)), 3), 'x1': x1p, 'y1': round(float(y_at(x1p)), 3)},
        'bottom_end': 'left',
        'camera': {'type': 'perspective', 'f_px': round(f_px, 1), 'cx': CX, 'cy': CY,
                   'distance_px': round(f_px, 1),
                   'f_px_sd': round(ta['f_boot_sd'], 1),
                   'notes': 'pinhole, square pixels, principal point assumed at the image centre '
                            f'(fitted cx = {ta["cx_fit"]:.1f} +- {ta["cx_boot_sd"]:.1f}); cy not observable, '
                            'assumed H/2. distance_px = camera-centre-to-rotation-axis distance in units '
                            'of one image pixel at the axis depth (= f_px, by definition of mm_per_px at '
                            'the axis depth): distance_mm = distance_px * mm_per_px. The camera looks '
                            'perpendicular to the rotation axis (axis tilt in the image < 0.5 deg).'},
        'scale': scale,
        'rotation': {'period_frames': P, 'period_frames_measured': round(P_meas, 3),
                     'direction': '+ = top of tube moves toward camera',
                     'constant_speed': True,
                     'angle_zero_frame': 0,
                     'deg_per_frame': 360.0 / P},
        'conventions': {
            'object_frame': 'X along the tube axis from the bottom end (left in the image) toward '
                            'the neck socket (right); Y = image up and Z = toward the camera at angle 0; '
                            'right-handed.',
            'angle': 'angle_deg = right-hand rotation about +X (bottom -> neck) applied to the object; '
                     'world_point = R_x(angle) * object_point. At angle 0 the camera looks along the '
                     'object\'s -Z. Positive rotation moves the top (+Y) toward the camera (+Z); this '
                     'is the direction the video plays.',
            'angle_zero': 'frame 0 (first frame of the animation; 366 frames = exactly 3 revolutions, '
                          'so frames 0/122/244 are the same pose). At angle 0 the camera sees the '
                          'thumb-rest / octave-key side (player side). The pearl key touches cross the '
                          'axis row on the camera side at ~235 deg (fitted 235-239 deg, frame ~80; '
                          'validation/v6_pearls_fit.json); their faces are tilted ~30 deg from radial '
                          '(touch disc area peaks at ~195-207 deg).',
            'pixels': 'x right, y down, pixel centres at integer coordinates; masks 0/255 same size as video',
            'projection': 'Units: 1 = one image pixel at the depth of the rotation axis (mm = units * '
                          'mm_per_px). Object point p (object frame above, origin on the rotation axis '
                          'at the point imaged at u = cx). Rotated point q = R_x(angle) p. Camera-frame '
                          'point c = (q_x, q_y + (cy - axis_y(cx)), q_z - D), D = distance_px (camera at '
                          'origin looking along -z, y up; the tiny in-image axis tilt is neglected or '
                          'applied as an image rotation about (cx, axis_y(cx))). Pixel: '
                          'u = cx + f_px * c_x / (-c_z), v = cy - f_px * c_y / (-c_z).',
        },
        'per_revolution': {
            'note': 'Each finish is its own scene instance: relative to the rotation axis the object '
                    'sits slightly differently in each revolution (tenon wobble below; satin->gold '
                    'registration shifts up to ~9 px). Combine revolutions only with a per-revolution '
                    'pose correction.',
            'mirror_axis': axis_rev, 'tenon_wobble': wob,
            'finish_ranges': {l: [int(min(i for i in range(N) if lab[i] == l)),
                                  int(max(i for i in range(N) if lab[i] == l))]
                              for l in ('satin', 'black', 'gold')},
        },
        'evidence': {
            'period_from_satin_gold_iou_frames': round(P_meas, 3),
            'per_frame_lag_sd_frames': round(float(lagk[:, 1].std()), 3),
            'per_frame_lag_trend_frames_per_rev': round(float(np.polyfit(lagk[:, 0], lagk[:, 1], 1)[0] * P), 3),
            'adjacent_frame_change_first10_last10_median':
                [round(float(np.median(per['adjacent_change'][:10])), 4),
                 round(float(np.median(per['adjacent_change'][-10:])), 4),
                 round(float(np.median(per['adjacent_change'])), 4)],
            'tracks': {k: (round(v, 5) if isinstance(v, float) else v)
                       for k, v in ta.items() if k not in ('fits', 'keep')},
            'scale_candidates': cand,
        },
    }
    CALIB.write_text(json.dumps(calib, indent=1))
    print(f'wrote {CALIB}')

    diagnostics(M, lab, rb, quality, use, per, ta, mir, tb, wob, sc, y_at, P)


# --------------------------------------------------------------------------- diag
def diagnostics(M, lab, rb, quality, use, per, ta, mir, tb, wob, sc, y_at, P):
    N = len(M)
    t = np.arange(N)
    # contact sheet: every 8th frame, mask contour over the frame
    tiles = []
    for i in range(0, N, 8):
        im = cv2.imread(str(FRAMES / f'f_{i:03d}.png'))
        g = np.clip((im.astype(int) - 15) * 2, 0, 255).astype(np.uint8)
        cs, _ = cv2.findContours((M[i] * 255).astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(g, cs, -1, (0, 0, 255) if use[i] else (0, 165, 255), 2)
        g = cv2.resize(g, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
        cv2.putText(g, f'{i} {lab[i]} q{quality[i]:.2f}', (6, 18), 0, 0.5, (0, 255, 0), 1)
        tiles.append(g)
    while len(tiles) % 4:
        tiles.append(np.zeros_like(tiles[0]))
    sheet = np.vstack([np.hstack(tiles[r:r + 4]) for r in range(0, len(tiles), 4)])
    cv2.imwrite(str(DIAG / 'mask_contact_sheet.jpg'), sheet, [cv2.IMWRITE_JPEG_QUALITY, 85])

    # axis overlay on a few frames (full res, cropped to the ends)
    xs = np.arange(W)
    outs = []
    for i in (0, 61, 264, 325):
        im = cv2.imread(str(FRAMES / f'f_{i:03d}.png'))
        cs, _ = cv2.findContours((M[i] * 255).astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(im, cs, -1, (0, 0, 255), 1)
        pts = np.c_[xs, y_at(xs)].astype(np.int32)
        cv2.polylines(im, [pts], False, (0, 255, 255), 1)
        if np.isfinite(tb[i]).all():
            for x in range(1790, 1880, 3):
                cv2.circle(im, (x, int(tb[i, 0])), 1, (255, 0, 255), -1)
                cv2.circle(im, (x, int(tb[i, 1])), 1, (255, 0, 255), -1)
        cv2.putText(im, f'frame {i}', (20, 30), 0, 0.8, (0, 255, 0), 2)
        outs.append(np.hstack([im[:, 80:680], im[:, 1400:2000]]))
    cv2.imwrite(str(DIAG / 'axis_overlay.png'), np.vstack(outs))

    fig, ax = plt.subplots(4, 1, figsize=(12, 13))
    ang = 360 * t / P
    ax[0].plot(t, ang % 360, '.', ms=3, label='angle_deg (wrapped)')
    lagk = per['per_frame_lag']
    ax0 = ax[0].twinx()
    ax0.plot(lagk[:, 0], lagk[:, 1] - 2 * P, 'r-', lw=1, label='satin->gold best lag - 2P (frames)')
    ax0.set_ylabel('lag - 2P [frames]', color='r')
    ax0.set_ylim(-4, 4)
    ax[0].set_title(f'angle vs frame (P = {P} frames, {360 / P:.4f} deg/frame); red: per-frame '
                    'matched lag satin->gold (flat = constant speed)')
    ax[0].set_xlabel('frame')
    for v in (P, 2 * P):
        ax[0].axvline(v, color='k', lw=.5)
    ax[1].plot(t[:-1], per['adjacent_change'], lw=1)
    ax[1].set_title('1 - IoU(frame k, k+1): no easing at start / end / transitions')
    ax[2].plot(t, rb, label='object R-B (finish)')
    ax[2].plot(t, 100 * quality, label='mask_quality x100')
    ax[2].scatter(t[np.array(use)], np.full(sum(use), 5), s=3, c='g', label='use')
    ax[2].legend()
    ax[2].set_title('finish / quality / use')
    for rev, c in zip(range(3), ('C0', 'C2', 'C1')):
        fr = np.arange(int(rev * P), min(N, int((rev + 1) * P)))
        a = (360 * fr / P) % 360
        ax[3].plot(a, tb[fr, 1] - tb[fr, 0], '.', c=c, ms=3, label=f'rev {rev} tenon width')
        ax[3].plot(a, tb[fr].mean(1) - 150, 'x', c=c, ms=3, label=f'rev {rev} tenon centre y - 150')
        h = np.array([np.ptp(np.flatnonzero(M[i].any(1))) for i in fr])
        ax[3].plot(a, h - 250, '-', c=c, lw=1, label=f'rev {rev} silhouette height - 250')
    ax[3].set_xlabel('angle [deg]')
    ax[3].set_ylabel('px')
    ax[3].legend(fontsize=7, ncol=3)
    ax[3].set_title('apparent width vs angle (tenon cylinder should be constant)')
    for a in ax:
        a.grid(alpha=.3)
    plt.tight_layout()
    plt.savefig(DIAG / 'rotation_plots.png', dpi=70)
    plt.close(fig)

    fig, ax = plt.subplots(2, 1, figsize=(12, 8))
    B, keep = ta['fits'], ta['keep']
    ax[0].scatter(B[keep, 0], B[keep, 4], s=4, label='tracks used')
    ax[0].scatter(B[~keep, 0], B[~keep, 4], s=4, c='0.7', label='outliers')
    xx = np.array([0, W])
    ax[0].plot(xx, (xx - CX) / ta['f_cx_fixed'], 'r', label=f'(x-cx)/f, f={ta["f_cx_fixed"]:.0f} px')
    ax[0].axhline(0, color='k', lw=.5)
    ax[0].set_ylim(-0.3, 0.3)
    ax[0].set_xlabel('track mean x [px]')
    ax[0].set_ylabel('x-oscillation in quadrature / y-amplitude')
    ax[0].set_title('perspective test: orthographic predicts 0 everywhere')
    ax[0].legend()
    ax[1].plot(sc['profile_p5'], lw=1)
    ax[1].set_xlim(100, 1950)
    ax[1].set_ylim(50, 260)
    for k, v in sc['candidates'].items():
        if 'at_x' in v:
            ax[1].plot(v['at_x'], v['px'], 'ro')
        if 'x_range' in v:
            ax[1].axvspan(*v['x_range'], color='orange', alpha=.3)
    ax[1].set_title('silhouette diameter through the axis, 5th percentile over used frames (keys only add)')
    ax[1].set_xlabel('x [px]')
    for a in ax:
        a.grid(alpha=.3)
    plt.tight_layout()
    plt.savefig(DIAG / 'camera_scale.png', dpi=70)
    plt.close(fig)
    print(f'diagnostics in {DIAG}')


if __name__ == '__main__':
    main()
