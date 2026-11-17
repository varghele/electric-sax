"""Measuring tools for the simplified EMEO model (emeo_model.py builds the mesh from the yaml).

    cd cad && python -m tools.emeo_from_video.primitives tracks      # KLT point cloud -> build/emeo_scan/simple/
    cd cad && python -m tools.emeo_from_video.primitives maps        # unrolled (s, theta) maps of the point cloud
    cd cad && python -m tools.emeo_from_video.primitives grid 305    # frame with a px grid + axis, for reading coords

Everything here works in **reference units**: mm at the calib scale (calib.json scale.mm_per_px = 0.2968,
the "diameter" scale). The yaml stores these numbers; emeo_model.py rescales everything that is not a caliper
value with one factor (scale.active in cad/components/emeo_model.yaml).

Tube frame (the one the yaml uses):
  s     = mm along the tube axis from the bottom face of the bottom ring (object x, calib u0)
  theta = calib angle (deg) at which the point faces the camera (is nearest to it). theta 0 = what the camera
          sees at frame 0 (thumb rest side). Object point = (s, r sin theta, r cos theta) + tube-axis offset.
  r     = mm from the tube axis.
Gold revolution only (pure frames 256-365; 244-255 are crossfades).
"""
import json, math, sys
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import least_squares

from .common import SCAN, FRAMES, MASKS, CALIB

OUT = SCAN / 'simple'
GOLD = list(range(256, 366))
GOLD0 = 244                     # frame with calib angle 0 in the gold revolution


def angle_of(i):
    return (360.0 * (i - GOLD0) / 122.0) % 360.0


class Camera:
    """Projection of calib.json (perspective) with the object origin at the bottom face (u0 from reconstruct.Cam).
    Cached in build/emeo_scan/simple/camera.json so the masks are only loaded once."""

    def __init__(self):
        f = OUT / 'camera.json'
        if not f.exists():
            from . import reconstruct as R
            M, c, _ = R.load_inputs()
            views = [t for t in R.frame_table(c, M.shape[0]) if t[2] and M[t[0]].any()]
            cam = R.Cam(c, M, [v[0] for v in views])
            rep = json.loads((SCAN / 'recon_report.json').read_text())
            ta = rep['tube_axis']
            OUT.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(dict(O=cam.O.tolist(), eu=cam.eu.tolist(), ev=cam.ev.tolist(), c=cam.c.tolist(),
                                         D=cam.D, s=cam.s, u0=cam.u0, u1=cam.u1, axis_y=ta['ay'], axis_z=ta['az'],
                                         note='object x = 0 at the bottom face (u0); tube axis offset (ay, az) mm, '
                                              'from recon_report.json'), indent=1))
        d = json.loads(f.read_text())
        self.O, self.eu, self.ev, self.c = (np.array(d[k]) for k in ('O', 'eu', 'ev', 'c'))
        self.D, self.s = d['D'], d['s']
        self.L = (d['u1'] - d['u0']) * d['s']
        self.ax = np.array([0.0, d['axis_y'], d['axis_z']])

    def project(self, P, ang_deg):
        """P (n,3) object mm -> (n,2) pixel (col,row)."""
        t = math.radians(ang_deg); ct, st = math.cos(t), math.sin(t)
        P = np.atleast_2d(P)
        wx = P[:, 0]; wy = ct * P[:, 1] - st * P[:, 2]; wz = st * P[:, 1] + ct * P[:, 2]
        q = self.O + np.outer(wx / self.s, self.eu) + np.outer(wy / self.s, self.ev)
        m = self.D / (self.D - wz / self.s)
        return self.c + m[:, None] * (q - self.c)

    def depth(self, P, ang_deg):
        t = math.radians(ang_deg); P = np.atleast_2d(P)
        return math.sin(t) * P[:, 1] + math.cos(t) * P[:, 2]        # + = toward the camera

    # tube frame <-> object frame
    def tube_to_obj(self, s, th, r):
        th = np.radians(th)
        return np.c_[s, r * np.sin(th), r * np.cos(th)] + self.ax

    def obj_to_tube(self, P):
        Q = np.atleast_2d(P) - self.ax
        return Q[:, 0], np.degrees(np.arctan2(Q[:, 1], Q[:, 2])) % 360, np.hypot(Q[:, 1], Q[:, 2])


def load_gray(i):
    return cv2.imread(str(FRAMES / f'f_{i:03d}.png'), cv2.IMREAD_GRAYSCALE)


def load_mask(i):
    return cv2.imread(str(MASKS / f'm_{i:03d}.png'), cv2.IMREAD_GRAYSCALE) > 127


def fit_point(cam, obs):
    """obs: list of (angle_deg, u, v) -> object point (3,), rms px. Linear ortho start, then perspective LSQ."""
    obs = np.asarray(obs, float)
    a = np.radians(obs[:, 0])
    # ortho: up = (v_axis - v)/1 ~ cos a y - sin a z (px); along = u - O_u
    up = (obs[:, 1:] - cam.O) @ cam.ev
    G = np.c_[np.cos(a), -np.sin(a)]
    yz = np.linalg.lstsq(G, up, rcond=None)[0] * cam.s
    x0 = np.median((obs[:, 1:] - cam.O) @ cam.eu) * cam.s
    p0 = np.r_[x0, yz]
    fun = lambda p: (cam_proj_many(cam, p, obs[:, 0]) - obs[:, 1:]).ravel()
    r = least_squares(fun, p0, loss='soft_l1', f_scale=1.0)
    res = fun(r.x).reshape(-1, 2)
    return r.x, float(np.sqrt(np.mean((res ** 2).sum(1))))


def cam_proj_many(cam, p, angs):
    return np.vstack([cam.project(p[None], a)[0] for a in angs])


# ------------------------------------------------------------------------------------- KLT point cloud
def tracks(min_len=8, max_rms=0.8):
    cam = Camera()
    G = {i: load_gray(i) for i in GOLD}
    Mk = {i: cv2.dilate(load_mask(i).astype(np.uint8), np.ones((5, 5), np.uint8)) for i in GOLD}
    lk = dict(winSize=(15, 15), maxLevel=2, criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01))
    out = []
    for start in GOLD[:-min_len:2]:
        pts = cv2.goodFeaturesToTrack(G[start], 600, 0.01, 6, mask=Mk[start], blockSize=7)
        if pts is None:
            continue
        P = pts.reshape(-1, 2).astype(np.float32)
        hist = [[(angle_of(start), *p)] for p in P]
        alive = np.ones(len(P), bool)
        cur = P.copy()
        for t in range(start + 1, min(start + 40, 366)):
            p1, s1, _ = cv2.calcOpticalFlowPyrLK(G[t - 1], G[t], cur, None, **lk)
            pb, sb, _ = cv2.calcOpticalFlowPyrLK(G[t], G[t - 1], p1, None, **lk)
            ok = (s1.ravel() == 1) & (sb.ravel() == 1) & (np.linalg.norm(pb - cur, axis=1) < 0.3)
            alive &= ok
            if not alive.any():
                break
            for k in np.flatnonzero(alive):
                hist[k].append((angle_of(t), *p1[k]))
            cur = p1
        for h in hist:
            if len(h) >= min_len:
                out.append(h)
    print(len(out), 'tracks')
    pts = []
    for h in out:
        if abs(h[-1][0] - h[0][0]) < 20:
            continue
        p, rms = fit_point(cam, h)
        if rms <= max_rms:
            s, th, r = cam.obj_to_tube(p)
            pts.append([p[0], p[1], p[2], s[0], th[0], r[0], rms, len(h), h[0][1], h[0][2], h[0][0]])
    pts = np.array(pts)
    OUT.mkdir(parents=True, exist_ok=True)
    np.save(OUT / 'klt_points.npy', pts)
    print(len(pts), 'points fitted (rms <= %.1f px)' % max_rms)
    return pts


def maps():
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    P = np.load(OUT / 'klt_points.npy')
    s, th, r = P[:, 3], P[:, 4], P[:, 5]
    fig, ax = plt.subplots(2, 1, figsize=(26, 14))
    sc = ax[0].scatter(s, th, c=r, s=6, cmap='turbo', vmin=15, vmax=50)
    ax[0].set_xlabel('s mm'); ax[0].set_ylabel('theta deg'); ax[0].set_xticks(np.arange(0, 530, 10), minor=True)
    ax[0].set_xticks(np.arange(0, 530, 50)); ax[0].set_yticks(np.arange(0, 361, 30)); ax[0].grid(True, alpha=.3)
    ax[0].grid(True, which='minor', alpha=.1)
    plt.colorbar(sc, ax=ax[0], label='r mm')
    ax[1].scatter(s, r, c=th, s=6, cmap='hsv', vmin=0, vmax=360)
    ax[1].set_xlabel('s mm'); ax[1].set_ylabel('r mm'); ax[1].grid(True, alpha=.3)
    ax[1].set_xticks(np.arange(0, 530, 50))
    fig.tight_layout(); fig.savefig(OUT / 'klt_map.png', dpi=60)


def grid(i, x0=0, x1=2048, step=50):
    img = cv2.imread(str(FRAMES / f'f_{i:03d}.png'))[:, x0:x1].copy()
    for x in range((x0 // step) * step, x1, step):
        if x >= x0:
            cv2.line(img, (x - x0, 0), (x - x0, 479), (0, 255, 255) if x % 100 == 0 else (0, 120, 120), 1)
            if x % 100 == 0:
                cv2.putText(img, str(x), (x - x0 + 2, 12), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 255), 1)
    for y in range(0, 480, 25):
        cv2.line(img, (0, y), (img.shape[1], y), (0, 255, 255) if y % 100 == 0 else (0, 100, 100), 1)
        if y % 50 == 0:
            cv2.putText(img, str(y), (2, y - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 255), 1)
    p = OUT / f'grid_{i:03d}_{x0}_{x1}.png'; OUT.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(p), img)
    return p


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'tracks':
        tracks()
    elif cmd == 'maps':
        maps()
    elif cmd == 'grid':
        a = [int(v) for v in sys.argv[2:]]
        print(grid(*a))


# ------------------------------------------------------------------------------------- locate
_KLT = None


def locate(i, u, v, rad=10.0, depth_band=6.0, cam=None, verbose=True):
    """KLT 3D points that project within `rad` px of (u, v) in gold frame i and are front-most (within
    depth_band mm of the nearest one) -> dict(s, theta, r, n, spread). Reference-scale mm."""
    global _KLT
    if _KLT is None:
        _KLT = np.load(OUT / 'klt_points.npy')
    cam = cam or Camera()
    P = _KLT[:, :3]; a = angle_of(i)
    q = cam.project(P, a); d = cam.depth(P, a)
    near = np.hypot(q[:, 0] - u, q[:, 1] - v) < rad
    if near.sum() == 0:
        if verbose:
            print(f'f{i} ({u},{v}): no KLT points'); return None
    dn = d[near]; sel = np.flatnonzero(near)[dn > dn.max() - depth_band]
    s, th, r = cam.obj_to_tube(P[sel])
    thm = (math.degrees(math.atan2(np.median(np.sin(np.radians(th))), np.median(np.cos(np.radians(th))))) % 360)
    out = dict(s=round(float(np.median(s)), 1), theta=round(thm, 1), r=round(float(np.median(r)), 1), n=int(len(sel)),
               sd_s=round(float(np.std(s)), 1), sd_r=round(float(np.std(r)), 1),
               sd_th=round(float(np.std(((th - thm + 180) % 360) - 180)), 1))
    if verbose:
        print(f'f{i} ({u},{v}):', out)
    return out


def triangulate(clicks, cam=None):
    """clicks: [(frame, u, v), ...] of the same point in >= 2 gold frames -> (s, theta, r), rms px."""
    cam = cam or Camera()
    p, rms = fit_point(cam, [(angle_of(i), u, v) for i, u, v in clicks])
    s, th, r = cam.obj_to_tube(p)
    return dict(s=round(float(s[0]), 1), theta=round(float(th[0]), 1), r=round(float(r[0]), 1), rms_px=round(rms, 2))


def track_click(i, u, v, half=10, span=25, min_ncc=0.75, cam=None):
    """Template-track a clicked point (gold frame i) forward/backward and fit the 3D point."""
    cam = cam or Camera()
    obs = [(angle_of(i), float(u), float(v))]
    for step in (1, -1):
        cu, cv_ = float(u), float(v); prev = load_gray(i)
        for k in range(1, span):
            j = i + step * k
            if j < GOLD[0] or j > GOLD[-1]:
                break
            g = load_gray(j)
            T = prev[int(cv_) - half:int(cv_) + half + 1, int(cu) - half:int(cu) + half + 1]
            x0, y0 = int(cu) - 3 * half, int(cv_) - 3 * half
            S = g[max(y0, 0):y0 + 6 * half + 1, max(x0, 0):x0 + 6 * half + 1]
            if T.shape != (2 * half + 1,) * 2 or S.shape[0] <= T.shape[0] or S.shape[1] <= T.shape[1]:
                break
            R = cv2.matchTemplate(S, T, cv2.TM_CCOEFF_NORMED)
            _, mx, _, loc = cv2.minMaxLoc(R)
            if mx < min_ncc:
                break
            cu = max(x0, 0) + loc[0] + half + (cu - int(cu)); cv_ = max(y0, 0) + loc[1] + half + (cv_ - int(cv_))
            obs.append((angle_of(j), cu, cv_)); prev = g
    p, rms = fit_point(cam, obs)
    s, th, r = cam.obj_to_tube(p)
    return dict(s=round(float(s[0]), 1), theta=round(float(th[0]), 1), r=round(float(r[0]), 1),
                rms_px=round(rms, 2), n=len(obs))


def strip(frames, x0, y0, x1, y1, cols=3, name=None, step=10, scale=1.0):
    """Contact sheet of the same crop in several frames, with a px grid (absolute coords) -> png path."""
    tiles = []
    for i in frames:
        img = cv2.imread(str(FRAMES / f'f_{i:03d}.png'))[y0:y1, x0:x1].copy()
        if scale != 1.0:
            img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        for x in range(((x0 + step - 1) // step) * step, x1, step):
            X = int((x - x0) * scale)
            cv2.line(img, (X, 0), (X, img.shape[0]), (0, 200, 200) if x % 50 == 0 else (0, 70, 70), 1)
            if x % 50 == 0:
                cv2.putText(img, str(x), (X + 2, 10), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 255, 255), 1)
        for y in range(((y0 + step - 1) // step) * step, y1, step):
            Y = int((y - y0) * scale)
            cv2.line(img, (0, Y), (img.shape[1], Y), (0, 200, 200) if y % 50 == 0 else (0, 70, 70), 1)
            if y % 50 == 0:
                cv2.putText(img, str(y), (2, Y - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 255, 255), 1)
        cv2.putText(img, f'f{i} {angle_of(i):.0f}deg', (4, img.shape[0] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                    (255, 255, 255), 1)
        tiles.append(img)
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]))
    rows = [np.hstack(tiles[k:k + cols]) for k in range(0, len(tiles), cols)]
    p = OUT / (name or f'strip_{frames[0]}_{x0}_{y0}.png')
    cv2.imwrite(str(p), np.vstack(rows))
    return p


def fit_rod(s0, s1, th, dth, r0, r1, cam=None, verbose=True):
    """Straight rod through the KLT points in the window s0..s1, theta th+-dth, r0..r1 (tube frame).
    -> dict(s0, theta0, r0, s1, theta1, r1, n, rms_mm) at the window ends (PCA line, 2 robust passes)."""
    global _KLT
    if _KLT is None:
        _KLT = np.load(OUT / 'klt_points.npy')
    s, t, r = _KLT[:, 3], _KLT[:, 4], _KLT[:, 5]
    k = (s >= s0) & (s <= s1) & (np.abs(((t - th + 180) % 360) - 180) <= dth) & (r >= r0) & (r <= r1)
    X = np.c_[s, r * np.sin(np.radians(t)), r * np.cos(np.radians(t))][k]
    if len(X) < 4:
        if verbose:
            print('fit_rod: too few points', len(X))
        return None
    keep = np.ones(len(X), bool)
    for _ in range(3):
        c = X[keep].mean(0); u = np.linalg.svd(X[keep] - c)[2][0]; u = u if u[0] > 0 else -u
        d = np.linalg.norm(np.cross(X - c, u), axis=1)
        keep = d < max(1.0, 2.5 * np.median(d[keep]))
    sp = (X[keep] - c) @ u
    ends = [c + u * sp.min(), c + u * sp.max()]
    out = {}
    for j, p in enumerate(ends):
        out[f's{j}'] = round(float(p[0]), 1)
        out[f'theta{j}'] = round(float(np.degrees(np.arctan2(p[1], p[2])) % 360), 1)
        out[f'r{j}'] = round(float(np.hypot(p[1], p[2])), 1)
    out['n'] = int(keep.sum()); out['rms_mm'] = round(float(np.sqrt(np.mean(d[keep] ** 2))), 2)
    if verbose:
        print(out)
    return out
