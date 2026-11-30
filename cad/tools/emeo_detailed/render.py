"""Side-by-side close-up sheets per group: OURS vs REFERENCE (rendered for visual comparison only) vs the real
video frame and the owner photos.

    cd cad
    .venv/bin/python tools/emeo_detailed/render.py thumb_strap            # -> own/sheets/thumb_strap.jpg
    .venv/bin/python tools/emeo_detailed/render.py all --no-reference
    .venv/bin/python tools/emeo_detailed/render.py rh_stack --angles -40 0 40 --photos 4

Sheet layout (one row per view angle):
  ours (virtual close-up, orthographic, 3 materials) | reference (same view) | video frame crop at that spin angle |
  video crop with OUR silhouette outline (red) and the video mask outline (green)
then one row of owner-photo crops with OUR silhouette outline (red; body + present groups).
View angles are relative to the group's mean theta (catalogue anchors); image right = +s (toward the neck).
The reference (YAS-derived) is only rasterised into the picture; nothing from it is written or reused.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

os.environ.setdefault('NUMBA_NUM_THREADS', '8')
import cv2
import numpy as np
import trimesh

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kit  # noqa
import evaluate as EV  # noqa

COL = dict(brass=(196, 160, 82), pearl=(236, 230, 214), black=(48, 48, 50), body=(186, 152, 78))
REF_MATS = {m: kit.SCAN / f'photomeasure/update/emeo_transplant_{m}.stl' for m in kit.MATERIALS}


# ------------------------------------------------------------------------------------------------ scenes
def own_scene(groups=None):
    tk = kit.tk()
    sc = [(tk.load_body(), COL['body'])]
    for g in (groups or EV.GROUPS):
        for m, tm in EV.load_group(g).items():
            sc.append((tm, COL[m]))
    return sc


def ref_scene():
    return [(trimesh.load(str(f), process=False), COL[m]) for m, f in REF_MATS.items() if f.exists()]


def group_anchors(group, cat=None):
    cat = cat or EV.catalogue()
    pts = []
    for e in cat['parts']:
        if e['group'] == group and e['status'] != 'absent' and e.get('region'):
            pts += e['region']['points']
    return np.array(pts, float)


# ------------------------------------------------------------------------------------------------ virtual camera
def _shade(n, d, base, light):
    flip = (n * d).sum(1) > 0; n[flip] = -n[flip]
    Ld = np.asarray(light, float); Ld /= np.linalg.norm(Ld)
    lam = np.clip(-(n @ Ld), 0, 1); hv = np.clip(-(n * d).sum(1), 0, 1)
    rr = 2 * (n @ -Ld)[:, None] * n + Ld
    spec = np.clip(-(rr * d).sum(1), 0, 1) ** 24
    return np.clip((base * (0.22 + 0.62 * lam + 0.25 * hv ** 3)[:, None] + 0.35 * spec[:, None]) * 255, 0, 255)


def render_ortho(scene, center_g, view_dir_g, up_g, mm_w, W=900, H=520, bg=27, light=(0.3, -0.6, -0.75)):
    """orthographic shaded render of [(trimesh, rgb)] (GLOBAL). view_dir = from the camera toward the centre."""
    tk = kit.tk()
    d = kit._unit(view_dir_g); up = kit._unit(np.asarray(up_g, float) - d * (d @ up_g)); right = np.cross(d, up)
    right = -right   # image x to the right with y down
    px = W / mm_w
    V, F, L, cols, n = [], [], [], [], 0
    for j, (tm, c) in enumerate(scene):
        V.append(np.asarray(tm.vertices, float)); F.append(np.asarray(tm.faces, np.int64) + n)
        L.append(np.full(len(tm.faces), j)); cols.append(c); n += len(tm.vertices)
    V = np.vstack(V); F = np.vstack(F); L = np.concatenate(L); cols = np.array(cols, float) / 255
    P = V - center_g
    u = P @ right * px + W / 2; v = -(P @ up) * px + H / 2; z = P @ d + 1e4
    depth = np.full((1, H, W), np.inf); fid = np.full((1, H, W), -1, np.int32)
    tk._raster(np.c_[u, v][None], z[None], np.ascontiguousarray(F), depth, fid)
    fid = fid[0]; hit = fid >= 0
    img = np.full((H, W, 3), bg, np.uint8)
    if not hit.any():
        return img
    Vc = np.c_[u, v, z]
    fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]); fn /= np.linalg.norm(fn, axis=1, keepdims=True) + 1e-20
    vn = np.zeros_like(V); np.add.at(vn, F.ravel(), np.repeat(fn, 3, axis=0)); vn /= np.linalg.norm(vn, axis=1, keepdims=True) + 1e-20
    ys, xs = np.nonzero(hit); t = fid[ys, xs]
    a, b, c = Vc[F[t, 0], :2], Vc[F[t, 1], :2], Vc[F[t, 2], :2]
    p = np.c_[xs, ys].astype(float)
    den = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1]); den = np.where(np.abs(den) < 1e-12, 1e-12, den)
    w1 = ((p[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (p[:, 1] - a[:, 1])) / den
    w2 = ((b[:, 0] - a[:, 0]) * (p[:, 1] - a[:, 1]) - (p[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])) / den
    nrm = (1 - w1 - w2)[:, None] * vn[F[t, 0]] + w1[:, None] * vn[F[t, 1]] + w2[:, None] * vn[F[t, 2]]
    bad = (nrm * fn[t]).sum(1) < 0.5 * np.linalg.norm(nrm, axis=1); nrm[bad] = fn[t][bad]
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-20
    # light in view coordinates -> world
    Lw = light[0] * right + light[1] * (-up) + light[2] * d
    img[ys, xs] = _shade(nrm, np.repeat(d[None], len(xs), 0), cols[L[t]], Lw).astype(np.uint8)
    return img


def label(img, txt, s=0.6):
    img = img.copy()
    cv2.putText(img, txt, (8, int(26 * s / 0.6)), cv2.FONT_HERSHEY_SIMPLEX, s, (0, 0, 0), 4)
    cv2.putText(img, txt, (8, int(26 * s / 0.6)), cv2.FONT_HERSHEY_SIMPLEX, s, (255, 255, 255), 1)
    return img


def fit_tile(img, W, H):
    h, w = img.shape[:2]; sc = min(W / w, H / h)
    im = cv2.resize(img, (max(1, int(w * sc)), max(1, int(h * sc))), interpolation=cv2.INTER_CUBIC if sc > 1 else cv2.INTER_AREA)
    out = np.full((H, W, 3), 27, np.uint8); y0 = (H - im.shape[0]) // 2; x0 = (W - im.shape[1]) // 2
    out[y0:y0 + im.shape[0], x0:x0 + im.shape[1]] = im
    return out


# ------------------------------------------------------------------------------------------------ video / photo crops
def video_tiles(scene_own, anchors_g, angle, W, H, pad=50):
    tk = kit.tk()
    f = tk.frame_at_angle(angle % 360, 'gold')
    uv = tk.project_global(anchors_g, f)
    x0, y0 = np.floor(uv.min(0) - pad).astype(int); x1, y1 = np.ceil(uv.max(0) + pad).astype(int)
    x0, y0 = max(0, x0), max(0, y0); x1, y1 = min(tk.W, x1), min(tk.H, y1)
    vid = tk.load_frame(f)
    meshes = [(tm, c) for tm, c in scene_own]
    rimg, lab, _ = tk.render(meshes, f, return_ids=True)
    ov = tk.overlay(vid, rimg, alpha=0.0, frame=f, model_sil=lab >= 0)
    a = label(fit_tile(np.ascontiguousarray(vid[y0:y1, x0:x1]), W, H), f'video f{f} (spin {angle % 360:.0f})')
    b = label(fit_tile(np.ascontiguousarray(ov[y0:y1, x0:x1]), W, H), 'video + OUR outline (red), mask (green)')
    return a, b


def best_photos(anchors_tube, k=3):
    sys.path.insert(0, str(kit.SCAN / 'photomeasure/tk'))
    import pm
    res = []
    for key, c in pm.cams(include_weak=False).items():
        uv, z = pm.project(key, anchors_tube, frame='tube')
        if (z <= 0).any():
            continue
        inf = pm.in_frame(uv, 50).mean()
        if inf < 0.9:
            continue
        C = pm.world_to_tube(c.C[None])[0]
        th = np.radians(kit.str_of(anchors_tube)[:, 1])
        nrm = np.c_[np.zeros(len(th)), np.sin(th), np.cos(th)]
        v = C - anchors_tube; v /= np.linalg.norm(v, axis=1, keepdims=True)
        facing = float(np.mean((nrm * v).sum(1)))
        span = float(np.ptp(uv, axis=0).max())
        res.append((facing + 0.0002 * span + (0.1 if c.quality == 'ba' else 0), key, uv))
    res.sort(reverse=True)
    return pm, res[:k]


def photo_tile(pm, key, uv_anchor, scene_own, W, H, pad=140):
    img = pm.load(key)
    x0, y0 = np.floor(uv_anchor.min(0) - pad).astype(int); x1, y1 = np.ceil(uv_anchor.max(0) + pad).astype(int)
    x0, y0 = max(0, x0), max(0, y0); x1, y1 = min(img.shape[1], x1), min(img.shape[0], y1)
    crop = np.ascontiguousarray(img[y0:y1, x0:x1, ::-1])
    sc = min(W / (x1 - x0), H / (y1 - y0)); cw, ch = int((x1 - x0) * sc), int((y1 - y0) * sc)
    crop = cv2.resize(crop, (cw, ch), interpolation=cv2.INTER_AREA)
    V = np.vstack([tm.vertices for tm, _ in scene_own]); F, n = [], 0
    for tm, _ in scene_own:
        F.append(np.asarray(tm.faces, np.int64) + n); n += len(tm.vertices)
    F = np.vstack(F)
    uv, z = pm.project(key, V, frame='global')
    UV = (uv - [x0, y0]) * sc
    depth = np.full((1, ch, cw), np.inf); fid = np.full((1, ch, cw), -1, np.int32)
    kit.tk()._raster(UV[None], z[None], np.ascontiguousarray(F), depth, fid)
    sil = fid[0] >= 0
    e = cv2.morphologyEx(sil.astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0
    crop[e] = (255, 40, 40)
    return label(fit_tile(crop, W, H), f'photo {key} + OUR outline')


# ------------------------------------------------------------------------------------------------ sheet
def group_sheet(group, out=None, angles=(-45, 0, 45), with_reference=True, n_photos=3, W=760, H=440, cat=None):
    cat = cat or EV.catalogue()
    A = group_anchors(group, cat)
    if len(A) == 0:
        raise SystemExit(f'no anchors for {group}')
    At = kit.tube_pt(A[:, 0], A[:, 1], A[:, 2]); Ag = kit.tk().tube_to_global(At)
    th_c = math.degrees(math.atan2(np.sin(np.radians(A[:, 1])).mean(), np.cos(np.radians(A[:, 1])).mean())) % 360
    s0, s1 = A[:, 0].min(), A[:, 0].max(); smid = 0.5 * (s0 + s1)
    mm_w = max(70.0, (s1 - s0) + 40.0)
    centre_t = np.array([smid, 0, 0]) + kit.radial(th_c) * float(np.median(A[:, 2])) * 0.6
    centre_g = kit.tk().tube_to_global(centre_t[None])[0]
    up_g = kit.tube_dir_to_global([1.0, 0, 0])          # +s
    own = own_scene()
    ref = ref_scene() if with_reference else None
    rows = []
    for da in angles:
        th = th_c + da
        vd = kit.tube_dir_to_global(-kit.radial(th))
        # image right = +s: render with 'up' = tangential so that s runs horizontally
        tang = kit.tube_dir_to_global(kit.tangential(th))
        a = render_ortho(own, centre_g, vd, -tang, mm_w, W, H)
        a = label(a, f'OURS {group} theta {th % 360:.0f}')
        tiles = [a]
        if ref is not None:
            tiles.append(label(render_ortho(ref, centre_g, vd, -tang, mm_w, W, H), 'reference (local only)'))
        tiles += list(video_tiles(own, Ag, th, W, H))
        rows.append(np.hstack(tiles))
    if n_photos:
        pm, ph = best_photos(At, n_photos)
        tiles = [photo_tile(pm, key, uv, own, W, H) for _, key, uv in ph]
        ncol = rows[0].shape[1] // W
        tiles = (tiles + [np.full((H, W, 3), 27, np.uint8)] * ncol)[:ncol]
        rows.append(np.hstack(tiles))
    S = np.vstack([np.pad(r, ((0, 4), (0, 0), (0, 0)), constant_values=255) for r in rows])
    out = Path(out or kit.OWN / 'sheets' / f'{group}.jpg'); out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), S[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 88])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('group', help='group name or all')
    ap.add_argument('--angles', nargs='*', type=float, default=[-45, 0, 45])
    ap.add_argument('--no-reference', action='store_true')
    ap.add_argument('--photos', type=int, default=3)
    ap.add_argument('--out', default=None)
    a = ap.parse_args()
    gs = EV.GROUPS if a.group == 'all' else [a.group]
    for g in gs:
        print('->', group_sheet(g, a.out if len(gs) == 1 else None, a.angles, not a.no_reference, a.photos))


if __name__ == '__main__':
    main()
