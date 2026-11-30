"""Own photo measurements for the rh_stack group (provenance-safe: kit.pm_own(), no transplant / YAS input).

    cd cad && .venv/bin/python tools/emeo_detailed/groups/measure_rh_stack.py

-> build/emeo_scan/own/groups/rh_stack/measurements.json (+ fit overlays in .../rh_stack/measure/)

1. RH cups D / E / F / F# as 3D discs. By-eye outline picks (full-res px, read from gridded pm crops) in two BA
   photos per cup. Model: the cup silhouette = convex hull of the projected face circle (radius R) and the circle
   H = 5 mm below it (cup wall incl. rim bead; H assumed). Unknowns: centre (s, theta, r), normal (direction angle in
   the cross-section + tilt toward +s), R. Weak priors (they only regularise the poorly observed normal): normal
   direction = video tone-hole axis (10 deg ~ 1 mm), tilt_s = 0 (10 deg ~ 1 mm), r = video r (3 mm ~ 1 mm). Start
   point = video spec values shifted -5 mm in s. The F# bottom edge is hidden behind T1-T3: only its top / side edges
   were picked.
2. Lower-end post of T1: ball centre picked in 233414 and 233442 and triangulated (pm.triangulate).
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial import ConvexHull

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kit  # noqa

OUT = kit.OWN / 'groups' / 'rh_stack'
H = 5.0
PICKS = {
    'cup_rh1': {'233414': [(1689, 1499), (1736, 1406), (1882, 1336), (2086, 1499), (2083, 1530), (1895, 1652), (1745, 1612)],
                '233442': [(753, 1037), (787, 944), (912, 897), (1127, 1050), (1075, 1181), (944, 1228)]},
    'cup_rh2': {'233442': [(1581, 1046), (1412, 906), (1425, 1203), (1537, 946), (1537, 1159), (1366, 915)],
                '233417': [(452, 1484), (588, 1612), (377, 1494), (539, 1700), (577, 1656)]},
    'cup_rh3': {'233442': [(1742, 905), (1874, 1037), (1736, 1172), (1595, 1050), (1636, 1125), (1842, 1125), (1842, 944)],
                '233435': [(112, 1420), (359, 1596), (150, 1752), (287, 1727), (256, 1440)]},
    'cup_rh4': {'233442': [(2069, 970), (1919, 1112), (2206, 1112), (1969, 1011), (2169, 1011), (1928, 1060), (2200, 1060)],
                '233438': [(400, 1053), (206, 1212), (625, 1194), (562, 1087), (256, 1106), (212, 1160), (615, 1140)]},
}
T1_BALL = {'233414': (2137, 1632), '233442': (1092, 1250)}


def circle_pts(c, n, R, k=90):
    n = n / np.linalg.norm(n); a = np.cross(n, [1, 0, 0])
    if np.linalg.norm(a) < 1e-6:
        a = np.cross(n, [0, 1, 0])
    a /= np.linalg.norm(a); b = np.cross(n, a)
    t = np.linspace(0, 2 * np.pi, k, endpoint=False)
    return c + R * (np.cos(t)[:, None] * a + np.sin(t)[:, None] * b)


def normal_of(a, b):
    return kit.radial(a) * np.cos(np.radians(b)) + kit.AXIS * np.sin(np.radians(b))


def seg_dist(p, poly):
    A = poly; B = np.roll(poly, -1, 0); AB = B - A
    t = np.clip(((p - A) * AB).sum(1) / (AB * AB).sum(1), 0, 1)
    return np.min(np.linalg.norm(A + t[:, None] * AB - p, axis=1))


def main():
    pm = kit.pm_own()
    els = json.loads((kit.SCAN / 'transplant/spec/emeo_keys.json').read_text())['elements']
    sp = {e['param_id']: e for e in (els.values() if isinstance(els, dict) else els)}
    (OUT / 'measure').mkdir(parents=True, exist_ok=True)

    def outline(key, x):
        s, th, r, a, b, R = x
        c = kit.tube_pt(s, th, r); n = normal_of(a, b)
        uv, _ = pm.project(key, np.vstack([circle_pts(c, n, R), circle_pts(c - H * n, n, R)]), 'tube')
        return uv[ConvexHull(uv).vertices]

    res = {}
    for cid, pk in PICKS.items():
        e = sp[cid]; a0 = e['tone_hole_axis']['theta_dir_tilt_s'][0]
        x0 = np.array([e['s'] - 5, e['theta'], e['r'], a0, 0.0, e['d'] / 2])

        def fun(x):
            out = []
            for key, pts in pk.items():
                poly = outline(key, x)
                mmpp = float(np.mean(pm.mm_per_px(key, kit.tube_pt(x[0], x[1], x[2])[None])))
                out += [seg_dist(np.array(p, float), poly) * mmpp for p in pts]
            out += [(x[3] - a0) / 10.0, x[4] / 10.0, (x[2] - e['r']) / 3.0]
            return np.array(out)
        r = least_squares(fun, x0, x_scale=[1, 1, 1, 5, 5, 1])
        cov = np.linalg.pinv(r.jac.T @ r.jac) * max(1e-6, (r.fun[:-3] ** 2).mean())
        sd = np.sqrt(np.diag(cov))
        res[cid] = dict(s=r.x[0], theta=r.x[1], r=r.x[2], normal_dir_theta=r.x[3], normal_tilt_s=r.x[4], d_outer=2 * r.x[5],
                        sd=dict(s=sd[0], theta=sd[1], r=sd[2], dir=sd[3], tilt_s=sd[4], d=2 * sd[5]),
                        rms_mm=float(np.sqrt((r.fun[:-3] ** 2).mean())), photos=list(pk), picks=pk,
                        video_start=dict(s=e['s'], theta=e['theta'], r=e['r'], d=e['d'], dir=a0), confidence='photo')
        for key, pts in pk.items():
            c = kit.tube_pt(*r.x[:3]); n = normal_of(r.x[3], r.x[4])
            uv1, _ = pm.project(key, circle_pts(c, n, r.x[5]), 'tube'); uv2, _ = pm.project(key, circle_pts(c - H * n, n, r.x[5]), 'tube')
            cr = pm.crops(key, center=uv1.mean(0), half=float(np.abs(uv1 - uv1.mean(0)).max() + 80), zoom=1.0,
                          uv_points={str(i): p for i, p in enumerate(pts)}, show_vis=False)
            img = cr['img']
            for q, col in ((uv1, (0, 255, 255)), (uv2, (255, 0, 255))):
                q = (q - [cr['x0'], cr['y0']] + 0.5) * cr['zoom'] - 0.5
                cv2.polylines(img, [np.round(q).astype(np.int32)], True, col, 1, cv2.LINE_AA)
            cv2.imwrite(str(OUT / 'measure' / f'fit_{cid}_{key}.jpg'), img)
        print(cid, np.round(r.x, 2), 'rms mm', round(res[cid]['rms_mm'], 2))
    t = pm.triangulate(T1_BALL)
    res['post_T1_low'] = dict(s_theta_r=list(map(float, t['s_theta_r'])), rms_px=float(t['rms_px']), err_px=t['err_px'],
                              sd_str=list(map(float, t['sd_str'])), picks=T1_BALL, confidence='photo',
                              note='ball on the extrapolated T1 line at the lower end of T1 (rod overlays 233414 / 233442)')
    print('T1 low post', np.round(t['s_theta_r'], 2), 'rms px', round(float(t['rms_px']), 1))
    (OUT / 'measurements.json').write_text(json.dumps(res, indent=1, default=float))


if __name__ == '__main__':
    main()
