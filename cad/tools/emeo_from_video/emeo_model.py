"""Simplified EMEO MK1 model from primitives, driven only by cad/components/emeo_model.yaml.

    cd cad && python -m tools.emeo_from_video.emeo_model            # -> build/emeo_scan/emeo_simple*.stl
    cd cad && python -m tools.emeo_from_video.emeo_model --validate # + IoU / precision / recall, hull check,
                                                                    #   side-by-side renders (diag/simple_vs_frame_*)
    cd cad && python -m tools.emeo_from_video.emeo_model --scale length   # override scale.active

A turned body (lathe profile) plus discs (key cups, pearl touches), rods, posts and boxes. Positions are
in the tube frame of primitives.py: s along the axis from the bottom face, theta = calib angle at which the
point faces the camera, r = distance from the tube axis. Lengths in the yaml are mm at the reference scale
(scale.reference_mm_per_px); everything except entries with confidence `measured` is multiplied by
k = active mm_per_px / reference, so ONE number (scale.active) rescales the model.

Outputs (global frame: Y up along the EMEO, tube axis at x = z = 0, bottom face at frame.y_bottom, rotation
about Y as emeo_hull.stl):
  emeo_simple.stl        union of everything (watertight)
  emeo_simple_brass.stl / _pearl.stl / _black.stl   per material, for the viewer
"""
import argparse, json, math
from pathlib import Path

import numpy as np
import manifold3d as m3d
import trimesh
import yaml

from .common import SCAN, DIAG

CAD = Path(__file__).resolve().parents[2]
YAML = CAD / 'components' / 'emeo_model.yaml'
MATERIALS = ('brass', 'pearl', 'black')
SEG = 48


# ------------------------------------------------------------------------------------- parameters
def load(path=YAML):
    return yaml.safe_load(Path(path).read_text())


def scale_factor(P, active=None):
    """-> (k, mm_per_px, label). k multiplies every non-measured length."""
    sc = P['scale']; ref = float(sc['reference_mm_per_px'])
    name = active or sc['active']; v = sc['variants'][name]
    if v.get('mm_per_px'):
        mpp = float(v['mm_per_px'])
    elif v.get('body_length_mm'):
        mpp = ref * float(v['body_length_mm']) / float(sc['body_length_ref_mm'])
    else:
        raise SystemExit(f'scale variant {name!r} has neither mm_per_px nor body_length_mm')
    return mpp / ref, mpp, name


def L(e, key, k, default=None):
    """length value of a yaml entry, scaled unless the entry is a caliper value."""
    v = e.get(key, default)
    if v is None:
        return None
    f = 1.0 if e.get('confidence') == 'measured' else k
    return np.asarray(v, float) * f if isinstance(v, (list, tuple)) else float(v) * f


# ------------------------------------------------------------------------------------- geometry helpers
def radial(th):
    t = math.radians(th); return np.array([0.0, math.sin(t), math.cos(t)])


def tangential(th):     # direction of increasing theta
    t = math.radians(th); return np.array([0.0, math.cos(t), -math.sin(t)])


AX = np.array([1.0, 0, 0])


def pt(s, th, r):
    return np.array([s, 0, 0]) + r * radial(th)


def frame_at(e):
    """outward normal n, axis-ish direction a (in the face plane), tangent b, from theta/tilt/tilt_s."""
    th = float(e['theta'])
    n = radial(th); tg = tangential(th)
    t1 = math.radians(e.get('tilt', 0.0))      # rotate the normal toward +theta
    n = math.cos(t1) * n + math.sin(t1) * tg
    tg = np.cross(n, AX); tg /= np.linalg.norm(tg); tg = -tg if tg @ tangential(th) < 0 else tg
    t2 = math.radians(e.get('tilt_s', 0.0))    # rotate the normal toward +s
    a = np.cross(tg, n); a /= np.linalg.norm(a)
    n2 = math.cos(t2) * n + math.sin(t2) * a
    a2 = np.cross(tg, n2); a2 /= np.linalg.norm(a2)
    return n2, a2, tg


def place(M, origin, x, y):
    x = np.asarray(x, float); x /= np.linalg.norm(x)
    y = np.asarray(y, float); y = y - x * (x @ y); y /= np.linalg.norm(y)
    z = np.cross(x, y)
    return M.transform(np.c_[x, y, z, origin].tolist())


def cyl_between(p0, p1, r, seg=SEG):
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    d = p1 - p0; h = float(np.linalg.norm(d))
    if h < 1e-6 or r <= 0:
        return m3d.Manifold()
    z = d / h; x = np.cross(z, [1, 0, 0] if abs(z[0]) < 0.9 else [0, 1, 0]); x /= np.linalg.norm(x)
    y = np.cross(z, x)
    C = m3d.Manifold.cylinder(h, r, r, seg, False)
    return C.transform(np.c_[x, y, z, p0].tolist())


def sphere(p, r):
    return m3d.Manifold.sphere(r, 24).translate(list(map(float, p)))


def lathe(prof, seg=128):
    """prof: [(s, r)] with s increasing, closed onto the axis at both ends -> Manifold about +X."""
    pts = [(max(float(r), 0.0), float(s)) for s, r in prof]
    if pts[0][0] > 0:
        pts.insert(0, (0.0, pts[0][1]))
    if pts[-1][0] > 0:
        pts.append((0.0, pts[-1][1]))
    # revolve_ expects a polygon in (x=r, y=z_along); make CCW
    poly = m3d.CrossSection([pts])
    M = m3d.Manifold.revolve(poly, seg)                 # about +Z, profile y -> Z
    return M.transform([[0, 0, 1, 0], [1, 0, 0, 0], [0, 1, 0, 0]])   # Z -> X


def body_radius(P, k):
    prof = P['body']['profile']
    S = np.array([L(p, 's', k) for p in prof]); R = np.array([L(p, 'r', k) for p in prof])
    return lambda s: float(np.interp(s, S, R))


# ------------------------------------------------------------------------------------- features
def _depth_to_tube(p, d, rtube, step=0.25, tmax=80.0):
    """distance along unit d from p until the point is 1 mm inside the tube surface (0 if already inside)."""
    for t in np.arange(0.0, tmax, step):
        q = p + d * t
        if math.hypot(q[1], q[2]) <= rtube(q[0]) - 1.0:
            return float(t)
    return float(tmax)


def build_feature(e, k, rtube):
    t = e['type']
    if t == 'disc':          # key cup / pearl touch / flat plate: outer face centre at (s, theta, r)
        s, r, d, h = L(e, 's', k), L(e, 'r', k), L(e, 'd', k), L(e, 'h', k)
        n, a, b = frame_at(e)
        c = pt(s, e['theta'], r)
        out = {e.get('material', 'brass'): cyl_between(c - n * h, c, d / 2)}
        if e.get('under'):    # brass cup under a pearl: list of [d, h] stacked below the disc
            parts = m3d.Manifold(); z = h
            for du, hu in e['under']:
                du, hu = du * (1 if e.get('confidence') == 'measured' else k), hu * (1 if e.get('confidence') == 'measured' else k)
                parts += cyl_between(c - n * (z + hu), c - n * (z - 0.2), du / 2); z += hu   # 0.2 overlap: one solid
            out['brass'] = out.get('brass', m3d.Manifold()) + parts
        if e.get('stem'):     # chimney / arm down to the tube surface, along -normal
            sd = L(e['stem'], 'd', k) if isinstance(e['stem'], dict) else 0.7 * d
            base = c - n * h
            # chimney / tone hole: along -normal until 1 mm inside the tube surface (works for tilted cups too)
            depth = _depth_to_tube(base, -n, rtube)
            out['brass'] = out.get('brass', m3d.Manifold()) + cyl_between(base - n * depth, base + n * 0.01, sd / 2)
        return out
    if t == 'rod':
        p0 = pt(L(e, 's0', k), e['theta0'], L(e, 'r0', k)); p1 = pt(L(e, 's1', k), e['theta1'], L(e, 'r1', k))
        rr = L(e, 'd', k) / 2
        M = cyl_between(p0, p1, rr, 20)
        if e.get('balls', True):
            M += sphere(p0, rr * 1.15) + sphere(p1, rr * 1.15)
        # posts carrying the rod: radial from inside the tube to the rod axis at the given s (yaml mm, scaled like s).
        # `auto` = 3 mm inside both ends, plus mid-span when the rod is longer than 120 mm.
        ps = e.get('posts')
        if ps:
            sa, sb = p0[0], p1[0]
            if ps == 'auto':
                ps = [sa + 3, sb - 3] + ([0.5 * (sa + sb)] if abs(sb - sa) > 120 else [])
            else:
                ps = [v * (1.0 if e.get('confidence') == 'measured' else k) for v in ps]
            pd = L(e, 'post_d', k, 3.5)
            for sp in ps:
                u = 0.0 if abs(sb - sa) < 1e-6 else (sp - sa) / (sb - sa)
                q = p0 + (p1 - p0) * u
                rq = math.hypot(q[1], q[2]); dirq = np.array([0.0, q[1], q[2]]) / rq
                foot = np.array([q[0], 0, 0]) + dirq * (rtube(q[0]) - 1.0)
                M += cyl_between(foot, q, pd / 2, 16) + sphere(q, pd * 0.75)
        return {e.get('material', 'brass'): M}
    if t == 'post':          # from inside the tube surface radially out to r, with a ball
        s, r, d = L(e, 's', k), L(e, 'r', k), L(e, 'd', k)
        th = e['theta']; r0 = rtube(s) - 1.0
        M = cyl_between(pt(s, th, r0), pt(s, th, r), d / 2, 20)
        if e.get('ball'):
            M += sphere(pt(s, th, r), L(e, 'ball', k) / 2)
        return {e.get('material', 'brass'): M}
    if t == 'box':           # centre (s, theta, r); size [along a, along b, along n]; rot about n (deg)
        s, r = L(e, 's', k), L(e, 'r', k); sz = L(e, 'size', k)
        n, a, b = frame_at(e)
        rot = math.radians(e.get('rot', 0.0))
        a2 = math.cos(rot) * a + math.sin(rot) * b
        B = m3d.Manifold.cube(list(map(float, sz)), True)
        return {e.get('material', 'brass'): place(B, pt(s, e['theta'], r), a2, np.cross(n, a2))}
    if t == 'ring':          # wire ring (strap ring): centre (s, theta, r), ring diameter d, wire w; plane = axis + radial
        s, r, d, w = L(e, 's', k), L(e, 'r', k), L(e, 'd', k), L(e, 'w', k)
        circ = m3d.CrossSection.circle(w / 2, 16).translate([d / 2 - w / 2, 0])
        R = m3d.Manifold.revolve(circ, 32)                        # torus about local z
        n, a, b = frame_at(e)
        return {e.get('material', 'brass'): place(R, pt(s, e['theta'], r), a, n)}   # local z = a x n = tangential
    if t == 'lathe':
        prof = [(L(p, 's', k) if isinstance(p, dict) else p[0] * k, L(p, 'r', k) if isinstance(p, dict) else p[1] * k)
                for p in e['profile']]
        return {e.get('material', 'brass'): lathe(prof)}
    raise ValueError(f"unknown feature type {t} ({e.get('id')})")


def build_tube_frame(P, k=1.0):
    """-> {material: Manifold} in the tube frame (X = s, r sin/cos theta in Y/Z), scaled by k."""
    rtube = body_radius(P, k)
    prof = [(L(p, 's', k), L(p, 'r', k)) for p in P['body']['profile']]
    out = {m: m3d.Manifold() for m in MATERIALS}
    out[P['body'].get('material', 'brass')] += lathe(prof, 160)
    for e in P['features']:
        if e.get('skip'):
            continue
        for mat, M in build_feature(e, k, rtube).items():
            out[mat] += M
    # materials must not overlap for the viewer meshes: pearl wins over brass, black over brass
    out['brass'] = out['brass'] - out['pearl'] - out['black']
    # drop zero-volume slivers the booleans leave where surfaces just graze (a few triangles, < 1 mm3)
    for m in out:
        out[m] = m3d.Manifold.compose([c for c in out[m].decompose() if c.volume() > 1.0]) if not out[m].is_empty() else out[m]
    return out


def to_trimesh(M):
    mm = M.to_mesh()
    return trimesh.Trimesh(mm.vert_properties[:, :3], mm.tri_verts, process=False)


def tube_to_global(P, k):
    """4x4 tube frame -> global (reconstruct.obj_to_global without the axis shift: the tube axis IS x=z=0)."""
    from .reconstruct import obj_to_global
    f = P['frame']
    return obj_to_global(f['key_ref_angle_deg'], f['key_side_phi_deg'], f['y_bottom'])


def build(P, active=None, out_dir=SCAN):
    k, mpp, name = scale_factor(P, active)
    parts = build_tube_frame(P, k)
    T = tube_to_global(P, k)
    allM = parts['brass'] + parts['pearl'] + parts['black']
    res = dict(scale=name, k=round(k, 5), mm_per_px=round(mpp, 5))
    for nm, M in [('', allM)] + [(f'_{m}', parts[m]) for m in MATERIALS]:
        if M.is_empty():
            continue
        tm = to_trimesh(M); tm.apply_transform(T)
        tm.export(out_dir / f'emeo_simple{nm}.stl')
        res[f'emeo_simple{nm}'] = dict(status=str(M.status()), volume_cm3=round(M.volume() / 1000, 1),
                                       faces=len(tm.faces), bbox=[np.round(tm.bounds[0], 1).tolist(),
                                                                 np.round(tm.bounds[1], 1).tolist()])
    return res, parts


# ------------------------------------------------------------------------------------- validation
def _obj_mesh(P):
    """reference-scale mesh in the calib OBJECT frame (tube frame + tube-axis offset) and per material."""
    from .primitives import Camera
    cam = Camera()
    parts = build_tube_frame(P, 1.0)
    allM = parts['brass'] + parts['pearl'] + parts['black']
    def obj(M):
        tm = to_trimesh(M); tm.vertices = tm.vertices + cam.ax; return tm
    return cam, obj(allM), {m: obj(parts[m]) for m in MATERIALS if not parts[m].is_empty()}


def silhouette(cam, tm, ang, shape=(480, 2048)):
    import cv2
    q = cam.project(tm.vertices, ang)[tm.faces]
    img = np.zeros(shape, np.uint8)
    for t in np.round(q * 16).astype(np.int32):
        cv2.fillConvexPoly(img, t, 1, lineType=cv2.LINE_8, shift=4)
    return img.astype(bool)


def render(cam, meshes, ang, shape=(480, 2048)):
    """flat-shaded z-buffered (painter's) render of {material: trimesh} from the calib camera."""
    import cv2
    col = dict(brass=np.array([75, 160, 200]), pearl=np.array([225, 228, 230]), black=np.array([40, 40, 44]))
    img = np.full(shape + (3,), 27, np.uint8)
    tris, cols, depth = [], [], []
    t = math.radians(ang)
    light = np.array([0.3, 0.6, 0.75]); light /= np.linalg.norm(light)
    for m, tm in meshes.items():
        V = tm.vertices
        W = np.c_[V[:, 0], math.cos(t) * V[:, 1] - math.sin(t) * V[:, 2], math.sin(t) * V[:, 1] + math.cos(t) * V[:, 2]]
        fn = np.cross(W[tm.faces[:, 1]] - W[tm.faces[:, 0]], W[tm.faces[:, 2]] - W[tm.faces[:, 0]])
        fn /= np.linalg.norm(fn, axis=1, keepdims=True) + 1e-12
        vis = fn[:, 2] > -0.05
        sh = np.clip(0.25 + 0.75 * np.abs(fn @ light), 0, 1)
        q = cam.project(V, ang)[tm.faces]
        tris.append(q[vis]); depth.append(W[tm.faces][vis][:, :, 2].mean(1))
        cols.append((sh[vis, None] * col[m][None, :]).astype(np.uint8))
    tris = np.concatenate(tris); cols = np.concatenate(cols); depth = np.concatenate(depth)
    for i in np.argsort(depth):
        cv2.fillConvexPoly(img, np.round(tris[i] * 16).astype(np.int32), cols[i].tolist(), lineType=cv2.LINE_AA, shift=4)
    return img


def validate(P, out=None):
    import cv2
    from .primitives import GOLD, angle_of, load_mask, FRAMES
    cam, tm, mats = _obj_mesh(P)
    per = {}
    for i in GOLD:
        a = angle_of(i)
        r = silhouette(cam, tm, a); m = load_mask(i)
        inter = (r & m).sum()
        per[i] = dict(iou=round(float(inter / max(1, (r | m).sum())), 4),
                      precision=round(float(inter / max(1, r.sum())), 4), recall=round(float(inter / max(1, m.sum())), 4))
    v = {k2: np.array([p[k2] for p in per.values()]) for k2 in ('iou', 'precision', 'recall')}
    summ = {k2: dict(mean=round(float(x.mean()), 4), min=round(float(x.min()), 4),
                     worst_frame=int(list(per)[int(x.argmin())])) for k2, x in v.items()}
    # side-by-side renders at the 8 angles (gold frame nearest; 0 deg only exists in the crossfade/satin)
    DIAG.mkdir(parents=True, exist_ok=True); tiles = []
    for A in range(0, 360, 45):
        cand = [i for i in GOLD]
        i = min(cand, key=lambda j: abs(((angle_of(j) - A + 180) % 360) - 180))
        a = angle_of(i)
        fr = cv2.imread(str(FRAMES / f'f_{i:03d}.png'))
        rd = render(cam, mats, a)
        sil = silhouette(cam, tm, a); msk = load_mask(i)
        ov = fr.copy()
        cnt, _ = cv2.findContours(sil.astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(ov, cnt, -1, (0, 0, 255), 1)
        lab = lambda im, txt: cv2.putText(im, txt, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        lab(fr, f'video f{i} ({a:.0f} deg)'); lab(rd, f'simple model ({a:.0f} deg)'); lab(ov, 'model outline (red) on video')
        sheet = np.vstack([fr, rd, ov])
        cv2.imwrite(str(DIAG / f'simple_vs_frame_{A:03d}.png'), sheet)
        tiles.append(cv2.resize(np.vstack([fr, rd]), None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA))
    cs = np.vstack([np.hstack(tiles[j:j + 2]) for j in range(0, 8, 2)])
    cv2.imwrite(str(DIAG / 'simple_vs_frame_contact.jpg'), cs, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return dict(n_frames=len(per), summary=summ, per_frame=per)


def outside_hull(P, res_mm=1.0):
    """volume of the simple model (reference scale, global frame) outside emeo_hull.stl, and where."""
    hull = trimesh.load(SCAN / 'emeo_hull.stl')
    H = m3d.Manifold(m3d.Mesh(vert_properties=np.asarray(hull.vertices, np.float32),
                              tri_verts=np.asarray(hull.faces, np.uint32)))
    parts = build_tube_frame(P, 1.0)
    allM = parts['brass'] + parts['pearl'] + parts['black']
    T = tube_to_global(P, 1.0)
    G = allM.transform(T[:3, :].tolist())
    X = G - H
    out = dict(model_cm3=round(G.volume() / 1000, 2), outside_cm3=round(X.volume() / 1000, 3),
               outside_frac=round(X.volume() / max(G.volume(), 1e-9), 4))
    # where: per feature
    rtube = body_radius(P, 1.0); per = []
    for e in P['features']:
        if e.get('skip'):
            continue
        Mf = m3d.Manifold()
        for M in build_feature(e, 1.0, rtube).values():
            Mf += M
        v = (Mf.transform(T[:3, :].tolist()) - H).volume()
        if v > 5:
            per.append((e['id'], round(v, 1), round(v / max(Mf.volume(), 1e-9), 3)))
    body = lathe([(p['s'], p['r']) for p in P['body']['profile']], 160).transform(T[:3, :].tolist())
    vb = (body - H).volume()
    per.append(('body', round(vb, 1), round(vb / body.volume(), 4)))
    out['by_feature_mm3'] = sorted(per, key=lambda x: -x[1])
    return out


def components(P):
    """connected components of the union (reference scale): -> (count, [feature ids not attached to the body])."""
    parts = build_tube_frame(P, 1.0)
    allM = parts['brass'] + parts['pearl'] + parts['black']
    n = len([c for c in allM.decompose() if c.volume() > 1.0])
    rtube = body_radius(P, 1.0)
    core = lathe([(p['s'], p['r']) for p in P['body']['profile']], 160)
    for e in P['features']:
        if e.get('type') == 'lathe':
            core += build_feature(e, 1.0, rtube)[e.get('material', 'brass')]
    loose = []
    if n > 1:      # attach features to the body one by one; whatever never touches the growing body is loose
        feats = [(e['id'], sum(build_feature(e, 1.0, rtube).values(), m3d.Manifold())) for e in P['features']
                 if not e.get('skip') and e.get('type') != 'lathe']
        changed = True
        while changed:
            changed = False
            for fid, M in list(feats):
                if (core ^ M).volume() > 1e-3:
                    core += M; feats.remove((fid, M)); changed = True
        loose = [f for f, _ in feats]
    return n, loose


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--yaml', default=str(YAML))
    ap.add_argument('--scale', default=None, help='override scale.active (diameter | length | caliper)')
    ap.add_argument('--validate', action='store_true')
    a = ap.parse_args()
    P = load(a.yaml)
    res, _ = build(P, a.scale)
    print(json.dumps(res, indent=1))
    rep = dict(build=res)
    for v in P['scale']['variants']:
        try:
            k, mpp, _ = scale_factor(P, v)
            rep.setdefault('variants', {})[v] = dict(k=round(k, 4), mm_per_px=round(mpp, 4),
                                                    body_length_mm=round(P['scale']['body_length_ref_mm'] * k, 1))
        except SystemExit:
            pass
    if a.validate:
        rep['reprojection'] = validate(P)
        print(json.dumps(rep['reprojection']['summary'], indent=1))
        rep['outside_hull'] = outside_hull(P)
        print(json.dumps(rep['outside_hull'], indent=1))
        nc, loose = components(P)
        rep['connected_components'] = dict(count=nc, not_attached=loose)
        print('connected components:', nc, 'not attached:', loose)
    n = {}
    for e in P['features']:
        n[e.get('kind', e['type'])] = n.get(e.get('kind', e['type']), 0) + 1
    rep['feature_count'] = n
    (SCAN / 'emeo_simple_report.json').write_text(json.dumps(rep, indent=1))


if __name__ == '__main__':
    main()


def overlay(frames, x0=100, x1=1950, y0=40, y1=440, scale=1.0, name='ov.png', P=None):
    """debug: model render blended onto gold frames (crop), stacked -> build/emeo_scan/simple/<name>."""
    import cv2
    from .primitives import angle_of, FRAMES, OUT
    P = P or load()
    cam, tm, mats = _obj_mesh(P)
    rows = []
    for i in frames:
        a = angle_of(i)
        fr = cv2.imread(str(FRAMES / f'f_{i:03d}.png'))
        rd = render(cam, mats, a)
        sil = silhouette(cam, tm, a)
        ov = fr.copy(); ov[sil] = (0.45 * fr[sil] + 0.55 * rd[sil]).astype(np.uint8)
        cnt, _ = cv2.findContours(sil.astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(ov, cnt, -1, (0, 0, 255), 1)
        for x in range((x0 // 50) * 50, x1, 50):
            cv2.line(ov, (x, y0), (x, y0 + 8), (0, 255, 255), 1)
            if x % 100 == 0:
                cv2.putText(ov, str(x), (x + 2, y0 + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 255), 1)
        for y in range((y0 // 50) * 50, y1, 50):
            cv2.line(ov, (x0, y), (x0 + 8, y), (0, 255, 255), 1)
            cv2.putText(ov, str(y), (x0 + 10, y + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 255), 1)
        c = ov[y0:y1, x0:x1]
        cv2.putText(c, f'f{i} {a:.0f}deg', (4, c.shape[0] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        if scale != 1:
            c = cv2.resize(c, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        rows.append(c)
    p = OUT / name; cv2.imwrite(str(p), np.vstack(rows)); return p
