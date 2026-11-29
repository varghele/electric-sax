"""Simplified EMEO MK1 model from primitives, driven only by cad/components/emeo_model.yaml.

    cd cad && python -m tools.emeo_from_video.emeo_model            # -> build/emeo_scan/emeo_simple*.stl
    cd cad && python -m tools.emeo_from_video.emeo_model --validate # + IoU / precision / recall, hull check,
                                                                    #   side-by-side renders (diag/simple_vs_frame_*)
    cd cad && python -m tools.emeo_from_video.emeo_model --scale length   # override scale.active
    cd cad && python -m tools.emeo_from_video.emeo_model --sources  # which value (measured/photo/video/assumed) each field used

A turned body (lathe profile) plus discs (key cups, pearl touches), rods on posts, arms, boxes and plates. Positions
are in the tube frame of primitives.py: s along the axis from the bottom face, theta = calib angle at which the
point faces the camera, r = distance from the tube axis.

Values (schema version 2, see the yaml header): every numeric field is either a plain number (its source is the
entry's `confidence`) or a dict {measured: x, photo: p, video: y, assumed: z} (optionally `raw:` / `note:` for the
reading it came from, `unc:` / `photos:` for the photo value). The builder takes `measured` if present, else `photo`,
else `video`, else `assumed`, element by element for lists, and logs per feature which one it used (`--sources`,
emeo_simple_report.json -> sources). Lengths that are `video` or `assumed` are mm at the reference scale and get
multiplied by k = active mm_per_px / reference, so ONE number (scale.active) rescales the model; `measured` and
`photo` lengths are real mm and are taken as they are (REAL).

Derived values (measuring-kit review, rules R1-R7):
  R1 a post with `rod:` and no own theta/r sits on that rod's video line at its s.
  R2 a rod's `standoff` (top of the rod above the tube) sets r_rod(s) = r_tube(s) + standoff - d/2 along the rod.
  R3/R4/R6 `shared:` groups: one measured value of a field (d, standoff, ...) used by every member that has no
     own measured value (one Ø per cup stack, pearl sizes, rod / post / ball stock).
  R5 arms run between points that may reference other features (`from:` / `to:` {ref, ds, dtheta, dr}), so they
     follow when the referenced cup or touch is measured.
  R7 measured stations in `circumference_at_s` (caliper OD, else strip circumference) correct the body profile; the video/assumed
     profile shape is kept between them (correction interpolated, faded to 0 20 mm outside the outermost station).
Box extras: `s_low` (s of the face toward the bottom end, centre = s_low + size[0]/2) and `top_r` (r of the outer
face, centre r = top_r - size[2]/2) replace s / r / standoff when their source ranks at least as high.
Disc extra: `under_from: face` stacks the `under` cylinders from the outer face instead of below the disc.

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
SRC = ('measured', 'photo', 'video', 'assumed')     # precedence, highest first
REAL = ('measured', 'photo')              # real mm, not rescaled by k
SRC_EXTRA = ('raw', 'note', 'unc', 'photos')   # allowed bookkeeping keys inside a value dict


def is_real(src):
    return str(src).split(' ')[0] in REAL


def rank(src):
    """precedence index of a source label (lists: best element; unknown / None: after assumed)."""
    if isinstance(src, list):
        return min((rank(s) for s in src if s), default=len(SRC))
    s = str(src or '').split(' ')[0]
    return SRC.index(s) if s in SRC else len(SRC)


# ------------------------------------------------------------------------------------- parameters
def load(path=YAML):
    return yaml.safe_load(Path(path).read_text())


def scale_factor(P, active=None):
    """-> (k, mm_per_px, label). k multiplies every video / assumed length."""
    sc = P['scale']; ref = float(sc['reference_mm_per_px'])
    name = active or sc['active']; v = sc['variants'][name]
    if v.get('mm_per_px'):
        mpp = float(v['mm_per_px'])
    elif v.get('body_length_mm'):
        mpp = ref * float(v['body_length_mm']) / float(sc['body_length_ref_mm'])
    else:
        raise SystemExit(f'scale variant {name!r} has neither mm_per_px nor body_length_mm')
    return mpp / ref, mpp, name


def entry_source(e, default='assumed'):
    """source of the plain numbers of an entry, from its `confidence` ('video (position), assumed (r)' -> video)."""
    c = str((e or {}).get('confidence', default)).strip().lower()
    for s in SRC:
        if c.startswith(s):
            return s
    return default


def is_srcdict(v):
    return isinstance(v, dict) and any(k in v for k in SRC) and set(v) <= set(SRC) | set(SRC_EXTRA)


def resolve(v, fallback):
    """value spec -> (value, source). source is a str, or a list of str (one per element) for lists.
    Plain values get `fallback` as source. Lists are merged element by element (null = not given)."""
    if v is None:
        return None, None
    if not is_srcdict(v):
        return v, fallback
    cands = [(s, v[s]) for s in SRC if v.get(s) is not None]
    if not cands:
        return None, None
    if isinstance(cands[0][1], (list, tuple)):
        n = max(len(c) for _, c in cands if isinstance(c, (list, tuple)))
        out, src = [], []
        for i in range(n):
            for s, c in cands:
                if isinstance(c, (list, tuple)) and i < len(c) and c[i] is not None:
                    out.append(c[i]); src.append(s); break
            else:
                out.append(None); src.append(None)
        return out, src
    return cands[0][1], cands[0][0]


def _scaled(v, src, k):
    if v is None:
        return None
    if isinstance(src, list):
        return np.array([np.asarray(x, float) * (1.0 if is_real(s) else k) for x, s in zip(v, src)], dtype=float)
    f = 1.0 if is_real(src) else k
    return np.asarray(v, float) * f if isinstance(v, (list, tuple)) else float(v) * f


def _src_label(src):
    if isinstance(src, list):
        u = sorted(set(s for s in src if s))
        return u[0] if len(u) == 1 else 'mixed(' + ','.join(f'{s}' for s in src) + ')'
    return src


def L(e, key, k, default=None):
    """legacy helper: length value of a yaml entry, scaled unless it is a measured / photo value."""
    v, src = resolve(e.get(key, default), entry_source(e))
    return _scaled(v, src, k)


# ------------------------------------------------------------------------------------- geometry helpers
def radial(th):
    t = math.radians(th); return np.array([0.0, math.sin(t), math.cos(t)])


def tangential(th):     # direction of increasing theta
    t = math.radians(th); return np.array([0.0, math.cos(t), -math.sin(t)])


AX = np.array([1.0, 0, 0])


def pt(s, th, r):
    return np.array([s, 0, 0]) + r * radial(th)


def to_str(p):
    """tube-frame point -> (s, theta, r)."""
    return float(p[0]), math.degrees(math.atan2(p[1], p[2])) % 360, float(math.hypot(p[1], p[2]))


def frame_from(th, tilt=0.0, tilt_s=0.0):
    """outward normal n, axis-ish direction a (in the face plane), tangent b, from theta/tilt/tilt_s."""
    n = radial(th); tg = tangential(th)
    t1 = math.radians(tilt or 0.0)      # rotate the normal toward +theta
    n = math.cos(t1) * n + math.sin(t1) * tg
    tg = np.cross(n, AX); tg /= np.linalg.norm(tg); tg = -tg if tg @ tangential(th) < 0 else tg
    t2 = math.radians(tilt_s or 0.0)    # rotate the normal toward +s
    a = np.cross(tg, n); a /= np.linalg.norm(a)
    n2 = math.cos(t2) * n + math.sin(t2) * a
    a2 = np.cross(tg, n2); a2 /= np.linalg.norm(a2)
    return n2, a2, tg


def frame_at(e):
    """legacy: frame from the raw (plain) yaml values of an entry."""
    return frame_from(float(e['theta']), e.get('tilt', 0.0), e.get('tilt_s', 0.0))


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
    poly = m3d.CrossSection([pts])
    M = m3d.Manifold.revolve(poly, seg)                 # about +Z, profile y -> Z
    return M.transform([[0, 0, 1, 0], [1, 0, 0, 0], [0, 1, 0, 0]])   # Z -> X


def outline_prism(poly, t):
    """2D outline (mm, local x = along a, y = along b) extruded from z = -t to 0 (outer face at z = 0)."""
    cs = m3d.CrossSection([[(float(x), float(y)) for x, y in poly]], m3d.FillRule.Positive)
    if cs.area() < 0:
        cs = m3d.CrossSection([[(float(x), float(y)) for x, y in poly[::-1]]], m3d.FillRule.Positive)
    return m3d.Manifold.extrude(cs, float(t)).translate([0, 0, -float(t)])


def load_outline(e):
    if e.get('outline'):
        return [tuple(p) for p in e['outline']]
    if e.get('outline_file'):
        f = CAD / e['outline_file']
        rows = [l.split(',') for l in f.read_text().splitlines() if l.strip() and not l.lstrip().startswith('#')]
        return [(float(a), float(b)) for a, b, *_ in rows if a.strip().lstrip('-').replace('.', '', 1).isdigit()]
    return None


def _depth_to_tube(p, d, rtube, step=0.25, tmax=80.0):
    """distance along unit d from p until the point is 1 mm inside the tube surface (0 if already inside)."""
    for t in np.arange(0.0, tmax, step):
        q = p + d * t
        if math.hypot(q[1], q[2]) <= rtube(q[0]) - 1.0:
            return float(t)
    return float(tmax)


# ------------------------------------------------------------------------------------- context / resolution
def _members(P, sel):
    if isinstance(sel, str):
        sel = [sel]
    out = set()
    for m in sel or []:
        if m.startswith('kind:'):
            kd = m[5:]
            out |= {e['id'] for e in P.get('features', []) if e.get('kind') == kd}
            if kd == 'post':
                out |= {p['id'] for p in P.get('posts', [])}
        else:
            out.add(m)
    return out


class Ctx:
    """resolved model at scale k: body profile (incl. measured stations), posts, value sources."""

    def __init__(self, P, k=1.0):
        self.P, self.k = P, k
        self.log = {}           # id -> {field: source}
        self.res = {}           # id -> resolved geometry (anchor, standoff estimate, ...)
        self.feat = {e['id']: e for e in P.get('features', [])}
        self.posts = {p['id']: p for p in P.get('posts', []) or []}
        self.shared = []
        for g in P.get('shared', []) or []:
            self.shared.append((g, _members(P, g.get('members'))))
        self._profile()

    # ---- values
    def _log(self, fid, key, src):
        self.log.setdefault(fid, {})[key] = _src_label(src)

    def shared_measured(self, fid, key):
        for g, mem in self.shared:
            if g.get('field') == key and fid in mem:
                v, s = resolve(g.get('value'), 'assumed')
                if v is not None and s == 'measured':
                    return float(v), g['id']
        return None, None

    def raw(self, e, key, fid=None, fb=None, default=None, lab=None):
        """-> (value, src) unscaled, with shared measured groups applied (own measured > shared measured > own).
        lab: name of the field in the source log (default: key)."""
        fid = fid or e.get('id'); fb = fb or entry_source(e); lab = lab or key
        v, src = resolve(e.get(key), fb)
        if src != 'measured' and not (isinstance(src, list) and all(s == 'measured' for s in src)):
            g, gid = self.shared_measured(fid, key)
            if g is not None and not isinstance(v, list):
                v, src = g, 'measured'
                self._log(fid, lab, f'measured (shared {gid})')
                return v, src
        if v is None:
            if default is None:
                return None, None
            return default, 'default'
        self._log(fid, lab, src)
        return v, src

    def length(self, e, key, default=None, fid=None, fb=None, lab=None):
        v, src = self.raw(e, key, fid, fb, default, lab)
        return _scaled(v, 'assumed' if src == 'default' else src, self.k)

    def angle(self, e, key, default=None, fid=None, fb=None, lab=None):
        v, src = self.raw(e, key, fid, fb, default, lab)
        return None if v is None else float(v)

    def radius(self, e, s, extra=0.0, fid=None, fb=None, fallback_r=None):
        """radial position of an entry's reference point: `r` (absolute) or r_tube(s) + `standoff` + extra.
        Order: own measured r, own measured standoff, shared measured standoff, own photo r, own photo standoff,
        then r / standoff by source.
        fallback_r: (r, src) used before own video/assumed values (e.g. a post on its rod's line)."""
        fid = fid or e.get('id'); fb = fb or entry_source(e)
        r_v, r_s = resolve(e.get('r'), fb)
        o_v, o_s = resolve(e.get('standoff'), fb)
        if r_s == 'measured':
            self._log(fid, 'r', 'measured'); return float(r_v)
        if o_s == 'measured':
            self._log(fid, 'standoff', 'measured'); return self.rtube(s) + float(o_v) + extra
        g, gid = self.shared_measured(fid, 'standoff')
        if g is not None:
            self._log(fid, 'standoff', f'measured (shared {gid})'); return self.rtube(s) + g + extra
        if r_s == 'photo':
            self._log(fid, 'r', 'photo'); return float(r_v)
        if o_s == 'photo':
            self._log(fid, 'standoff', 'photo'); return self.rtube(s) + float(o_v) + extra
        if fallback_r is not None:
            self._log(fid, 'r', fallback_r[1]); return fallback_r[0]
        for src in ('video', 'assumed'):
            if r_s == src:
                self._log(fid, 'r', src); return float(r_v) * self.k
            if o_s == src:
                self._log(fid, 'standoff', src); return self.rtube(s) + float(o_v) * self.k + extra
        raise ValueError(f'{fid}: neither r nor standoff')

    # ---- body
    def _profile(self):
        P, k = self.P, self.k
        prof = P['body']['profile']
        S, R = [], []
        for p in prof:
            fb = entry_source(p, 'video')
            S.append(_scaled(*resolve(p['s'], fb), k)); R.append(_scaled(*resolve(p['r'], fb), k))
        S, R = np.array(S), np.array(R)
        meas = []
        for c in P.get('circumference_at_s', []) or []:
            if not c.get('use_for_profile', True):
                continue
            r = station_radius(c)
            if r is not None:
                s_c = float(resolve(c['s'], 'measured')[0])      # station s: real mm
                if not S[0] <= s_c <= S[-1]:
                    # a station outside the scaled body would extend the tube past its measured length
                    # (st_socket was written at the video-scale s 495 while the body ends at 486)
                    print(f'warning: station {c["id"]} s {s_c:g} outside the body s {S[0]:g}..{S[-1]:g}; clamped')
                    s_c = float(np.clip(s_c, S[0], S[-1]))
                meas.append((s_c, r, c['id']))
                self._log(c['id'], 'r', 'measured')
        if meas:
            meas.sort()
            ms = np.array([m[0] for m in meas]); dr = np.array([m[1] for m in meas]) - np.interp(ms, S, R)
            xs = np.r_[ms[0] - 20.0, ms, ms[-1] + 20.0]; ys = np.r_[0.0, dr, 0.0]
            S2 = np.unique(np.r_[S, ms])
            R2 = np.interp(S2, S, R) + np.interp(S2, xs, ys, left=0.0, right=0.0)
            S, R = S2, R2
        self.profile = list(zip(S.tolist(), R.tolist()))
        self._S, self._R = S, R

    def rtube(self, s):
        return float(np.interp(s, self._S, self._R))

    # ---- posts and rods
    def rod_line(self, rod, s):
        """R1/R2: (theta, r_axis, src) of the rod's video line at s; r from the rod standoff when measured."""
        ln, src = resolve(rod.get('line'), entry_source(rod)); src = _src_label(src)
        (s0, t0, r0), (s1, t1, r1) = ln
        k = 1.0 if is_real(src) else self.k
        p0, p1 = pt(s0 * k, t0, r0 * k), pt(s1 * k, t1, r1 * k)
        u = 0.0 if abs(p1[0] - p0[0]) < 1e-9 else (s - p0[0]) / (p1[0] - p0[0])
        q = p0 + (p1 - p0) * u
        _, th, r = to_str(q)
        d = self.length(rod, 'd')
        o_v, o_s = resolve(rod.get('standoff'), entry_source(rod))
        if not is_real(o_s):
            o_v, gid = self.shared_measured(rod['id'], 'standoff'); o_s = 'measured'
        if o_v is not None:
            return th, self.rtube(s) + float(o_v) - d / 2, f'{o_s} (rod standoff)'
        return th, r, src

    def post(self, pid):
        """-> dict(s, theta, r (axis), d, ball, foot, axis, top_standoff)."""
        p = self.posts[pid]; rod = self.feat.get(p.get('rod'))
        s = self.length(p, 's')
        d = self.length(p, 'd', 3.5)
        ball = self.length(p, 'ball')
        ball = 1.5 * d if ball is None else ball
        th_own, th_src = resolve(p.get('theta'), entry_source(p))
        line = self.rod_line(rod, s) if rod is not None and rod.get('line') is not None else None
        if th_own is not None and (is_real(th_src) or line is None):
            th = float(th_own); self._log(pid, 'theta', th_src)
        elif line is not None:
            th = line[0]; self._log(pid, 'theta', f'{_src_label(line[2])} (rod line)')
        else:
            raise ValueError(f'post {pid}: no theta and no rod line')
        r = self.radius(p, s, extra=-ball / 2, fallback_r=(line[1], f'{_src_label(line[2])} (rod line)') if line else None)
        out = dict(s=s, theta=th, r=r, d=d, ball=ball, axis=pt(s, th, r), foot=pt(s, th, self.rtube(s) - 1.0),
                   standoff=r + ball / 2 - self.rtube(s))
        self.res[pid] = dict(kind='post', anchor=(s, th, r), s=s, theta=th, standoff=out['standoff'], d=d, ball=ball,
                             rod=p.get('rod'))
        return out

    # ---- anchors for references
    def anchor(self, fid):
        """(s, theta, r) of a feature's reference point (post axis, disc face centre, box/ring centre, rod middle)."""
        if fid in self.posts:
            q = self.post(fid); return q['s'], q['theta'], q['r']
        e = self.feat[fid]
        t = e['type']
        if t in ('disc', 'box', 'ring'):
            s = self.box_s(e) if t == 'box' else self.length(e, 's'); th = self.angle(e, 'theta')
            return s, th, self._radial_of(e, s)
        if t == 'rod' and e.get('between'):
            a, b = (self.post(x)['axis'] for x in e['between'])
            return to_str(0.5 * (a + b))
        raise ValueError(f'cannot reference {fid} ({t})')

    def _radial_of(self, e, s):
        t = e['type']
        if t == 'box' and not (e.get('outline') or e.get('outline_file')):
            sz = self.length(e, 'size')
            tr = self._box_top_r(e)
            if tr is not None:
                return tr - sz[2] / 2
            return self.radius(e, s, extra=-sz[2] / 2)
        if t == 'ring':
            return self.radius(e, s, extra=-self.length(e, 'd') / 2)
        return self.radius(e, s)

    def _best(self, e, keys):
        fb = entry_source(e)
        return min((rank(resolve(e.get(k2), fb)[1]) for k2 in keys if e.get(k2) is not None), default=len(SRC) + 1)

    def box_s(self, e):
        """centre s of a box: `s`, or s_low + size[0]/2 when s_low ranks at least as high as s."""
        if e.get('s_low') is not None and self._best(e, ['s_low']) <= self._best(e, ['s']):
            return self.length(e, 's_low') + self.length(e, 'size')[0] / 2
        return self.length(e, 's')

    def _box_top_r(self, e):
        """r of a box's outer face from `top_r` when it ranks at least as high as r / standoff, else None."""
        if e.get('top_r') is not None and self._best(e, ['top_r']) <= self._best(e, ['r', 'standoff']):
            return self.length(e, 'top_r')
        return None

    def point(self, spec, fid, key, fb, d=0.0):
        """arm point spec -> tube-frame point. {ref: id, ds, dtheta, dr, r} or {s, theta, r | standoff}."""
        if 'ref' in spec:
            s, th, r = self.anchor(spec['ref'])
            ds = self.length(spec, 'ds', 0.0, fid=fid, fb=fb, lab=f'{key}.ds')
            dth = self.angle(spec, 'dtheta', 0.0, fid=fid, fb=fb, lab=f'{key}.dtheta')
            if spec.get('r') is not None:
                r = self.length(spec, 'r', fid=fid, fb=fb, lab=f'{key}.r')
            else:
                r = r + self.length(spec, 'dr', 0.0, fid=fid, fb=fb, lab=f'{key}.dr')
            return pt(s + ds, th + dth, r)
        s = self.length(spec, 's', fid=fid, fb=fb, lab=f'{key}.s'); th = self.angle(spec, 'theta', fid=fid, fb=fb, lab=f'{key}.theta')
        return pt(s, th, self.radius(spec, s, extra=-d / 2, fid=fid, fb=fb))


def station_radius(c):
    """measured tube radius of a circumference_at_s station: caliper OD (mean) if measured, else strip circumference."""
    v, s = resolve(c.get('od'), 'assumed')
    if v is not None and is_real(s):
        return float(v) / 2
    v, s = resolve(c.get('circumference'), 'assumed')
    if v is not None and is_real(s):
        return float(v) / (2 * math.pi)
    return None


def body_radius(P, k):
    return Ctx(P, k).rtube


# ------------------------------------------------------------------------------------- features
def _with_outline(ctx, e, c, n, a, b, t):
    poly = load_outline(e)
    rot = math.radians(ctx.angle(e, 'rot', 0.0))
    a2 = math.cos(rot) * a + math.sin(rot) * b
    return place(outline_prism(poly, t), c, a2, np.cross(n, a2))


def build_feature(e, ctx, rtube=None):
    """-> {material: Manifold}. `ctx` may be a Ctx or (legacy) the scale factor k with rtube."""
    if not isinstance(ctx, Ctx):
        raise TypeError('build_feature(e, ctx): pass a Ctx (emeo_model.Ctx(P, k))')
    fid = e['id']; t = e['type']; mat = e.get('material', 'brass'); k = ctx.k
    if t == 'disc':          # key cup / pearl touch / flat plate: outer face centre at (s, theta, r)
        s, d, h = ctx.length(e, 's'), ctx.length(e, 'd'), ctx.length(e, 'h')
        th = ctx.angle(e, 'theta'); r = ctx.radius(e, s)
        n, a, b = frame_from(th, ctx.angle(e, 'tilt', 0.0), ctx.angle(e, 'tilt_s', 0.0))
        c = pt(s, th, r)
        if load_outline(e):
            out = {mat: _with_outline(ctx, e, c, n, a, b, h)}
        else:
            out = {mat: cyl_between(c - n * h, c, d / 2)}
        z = h
        if e.get('under'):    # brass cup under a pearl: list of [d, h] stacked below the disc (or from the face)
            v, src = ctx.raw(e, 'under')
            if e.get('under_from') == 'face':
                z = 0.0
            parts = m3d.Manifold()
            for i, (du, hu) in enumerate(v):
                f = 1.0 if is_real(src[i] if isinstance(src, list) else src) else k
                du, hu = du * f, hu * f
                parts += cyl_between(c - n * (z + hu), c - n * max(z - 0.2, 0.1), du / 2); z += hu   # 0.2 overlap: one solid (0.1 below the face at most)
            out['brass'] = out.get('brass', m3d.Manifold()) + parts
        if e.get('stem'):     # chimney / arm down to the tube surface, along -normal
            sd = ctx.length(e['stem'], 'd', fid=fid, fb=entry_source(e), lab='stem.d') if isinstance(e['stem'], dict) else 0.7 * d
            base = c - n * h
            depth = _depth_to_tube(base, -n, ctx.rtube)
            out['brass'] = out.get('brass', m3d.Manifold()) + cyl_between(base - n * depth, base + n * 0.01, sd / 2)
        ctx.res[fid] = dict(kind=e.get('kind', t), anchor=(s, th, r), s=s, theta=th, d=d, h=h,
                            standoff=r - ctx.rtube(s), back=to_str(c - n * z))
        return out
    if t == 'rod' and e.get('between'):     # rod through the axis points of two posts, extended to `ends`
        A, B = (ctx.post(p)['axis'] for p in e['between'])
        u = (B - A) / np.linalg.norm(B - A)
        ends = ctx.length(e, 'ends')
        if ends is None:
            ln, src = resolve(e.get('line'), entry_source(e)); src = _src_label(src)
            ends = [ln[0][0] * (1 if is_real(src) else k), ln[1][0] * (1 if is_real(src) else k)]
        if abs(u[0]) > 1e-3:
            p0 = A + u * ((ends[0] - A[0]) / u[0]); p1 = A + u * ((ends[1] - A[0]) / u[0])
        else:
            p0, p1 = A, B
        rr = ctx.length(e, 'd') / 2
        M = cyl_between(p0, p1, rr, 20)
        if e.get('balls', True):
            M += sphere(p0, rr * 1.15) + sphere(p1, rr * 1.15)
        mid = to_str(0.5 * (p0 + p1))
        ctx.res[fid] = dict(kind=e.get('kind', 'rod'), anchor=mid, ends=(to_str(p0), to_str(p1)), d=2 * rr,
                            standoff=float(np.mean([to_str(q)[2] - ctx.rtube(q[0]) for q in (A, B)])) + rr,
                            posts=[p['id'] for p in ctx.P.get('posts', []) if p.get('rod') == fid])
        return {mat: M}
    if t == 'rod':           # legacy free form: ends (s0, theta0, r0) -> (s1, theta1, r1), inline posts
        p0 = pt(L(e, 's0', k), e['theta0'], L(e, 'r0', k)); p1 = pt(L(e, 's1', k), e['theta1'], L(e, 'r1', k))
        rr = L(e, 'd', k) / 2
        M = cyl_between(p0, p1, rr, 20)
        if e.get('balls', True):
            M += sphere(p0, rr * 1.15) + sphere(p1, rr * 1.15)
        ps = e.get('posts')
        if ps:
            sa, sb = p0[0], p1[0]
            if ps == 'auto':
                ps = [sa + 3, sb - 3] + ([0.5 * (sa + sb)] if abs(sb - sa) > 120 else [])
            else:
                ps = [v * (1.0 if entry_source(e) in REAL else k) for v in ps]
            pd = L(e, 'post_d', k, 3.5)
            for sp in ps:
                u = 0.0 if abs(sb - sa) < 1e-6 else (sp - sa) / (sb - sa)
                q = p0 + (p1 - p0) * u
                rq = math.hypot(q[1], q[2]); dirq = np.array([0.0, q[1], q[2]]) / rq
                foot = np.array([q[0], 0, 0]) + dirq * (ctx.rtube(q[0]) - 1.0)
                M += cyl_between(foot, q, pd / 2, 16) + sphere(q, pd * 0.75)
        ctx.res[fid] = dict(kind=e.get('kind', 'rod'), anchor=to_str(0.5 * (p0 + p1)), d=2 * rr)
        return {mat: M}
    if t == 'arm':           # polyline from -> points -> to, round cross-section d
        fb = entry_source(e); d = ctx.length(e, 'd')
        specs = ([e['from']] if e.get('from') else []) + list(e.get('points') or []) + ([e['to']] if e.get('to') else [])
        Q = [ctx.point(sp, fid, f'p{i}', fb, d) for i, sp in enumerate(specs)]
        M = m3d.Manifold()
        for i in range(len(Q) - 1):
            M += cyl_between(Q[i], Q[i + 1], d / 2, 20)
            if 0 < i:
                M += sphere(Q[i], d / 2)
        if e.get('balls', False):
            M += sphere(Q[0], d / 2 * 1.15) + sphere(Q[-1], d / 2 * 1.15)
        ctx.res[fid] = dict(kind=e.get('kind', 'arm'), anchor=to_str(0.5 * (Q[0] + Q[-1])), d=d,
                            points=[to_str(q) for q in Q])
        return {mat: M}
    if t == 'post':          # legacy single post: from inside the tube surface radially out to r, with a ball
        s, d = ctx.length(e, 's'), ctx.length(e, 'd')
        th = ctx.angle(e, 'theta'); r = ctx.radius(e, s); r0 = ctx.rtube(s) - 1.0
        M = cyl_between(pt(s, th, r0), pt(s, th, r), d / 2, 20)
        if e.get('ball'):
            M += sphere(pt(s, th, r), ctx.length(e, 'ball') / 2)
        ctx.res[fid] = dict(kind='post', anchor=(s, th, r), s=s, theta=th, d=d, standoff=r - ctx.rtube(s))
        return {mat: M}
    if t == 'box':           # centre (s, theta, r); size [along a, along b, along n]; rot about n (deg)
        s = ctx.box_s(e); th = ctx.angle(e, 'theta'); sz = ctx.length(e, 'size')
        n, a, b = frame_from(th, ctx.angle(e, 'tilt', 0.0), ctx.angle(e, 'tilt_s', 0.0))
        r = ctx._radial_of(e, s)
        if load_outline(e):  # outline: (s, theta, r) is the point of the OUTER face where the outline's (0, 0) is
            M = _with_outline(ctx, e, pt(s, th, r), n, a, b, sz[2])
            top = r
        else:
            rot = math.radians(ctx.angle(e, 'rot', 0.0))
            a2 = math.cos(rot) * a + math.sin(rot) * b
            B = m3d.Manifold.cube(list(map(float, sz)), True)
            M = place(B, pt(s, th, r), a2, np.cross(n, a2))
            top = r + sz[2] / 2
        ctx.res[fid] = dict(kind=e.get('kind', 'box'), anchor=(s, th, r), s=s, theta=th, size=[float(x) for x in sz],
                            standoff=top - ctx.rtube(s))
        return {mat: M}
    if t == 'ring':          # wire ring (strap ring): centre (s, theta, r), ring diameter d, wire w; plane = axis + radial
        s, d, w = ctx.length(e, 's'), ctx.length(e, 'd'), ctx.length(e, 'w')
        th = ctx.angle(e, 'theta'); r = ctx._radial_of(e, s)
        circ = m3d.CrossSection.circle(w / 2, 16).translate([d / 2 - w / 2, 0])
        R = m3d.Manifold.revolve(circ, 32)                        # torus about local z
        n, a, b = frame_from(th)
        ctx.res[fid] = dict(kind=e.get('kind', 'ring'), anchor=(s, th, r), s=s, theta=th, d=d,
                            standoff=r + d / 2 - ctx.rtube(s))
        return {mat: place(R, pt(s, th, r), a, n)}   # local z = a x n = tangential
    if t == 'lathe':
        prof = [(L(p, 's', k) if isinstance(p, dict) else p[0] * k, L(p, 'r', k) if isinstance(p, dict) else p[1] * k)
                for p in e['profile']]
        ctx.res[fid] = dict(kind=e.get('kind', 'lathe'), anchor=(prof[0][0], 0.0, 0.0))
        ctx._log(fid, 'profile', entry_source(e))
        return {mat: lathe(prof)}
    raise ValueError(f"unknown feature type {t} ({fid})")


def build_post(pid, ctx):
    q = ctx.post(pid)
    M = cyl_between(q['foot'], q['axis'], q['d'] / 2, 16)
    if q['ball'] > 0:
        M += sphere(q['axis'], q['ball'] / 2)
    return {ctx.posts[pid].get('material', 'brass'): M}


def iter_parts(P, ctx):
    """(id, kind, {material: Manifold}) for every post and feature (skip: true left out)."""
    for p in P.get('posts', []) or []:
        if not p.get('skip'):
            yield p['id'], 'post', build_post(p['id'], ctx)
    for e in P['features']:
        if not e.get('skip'):
            yield e['id'], e.get('kind', e['type']), build_feature(e, ctx)


def build_tube_frame(P, k=1.0, ctx=None):
    """-> {material: Manifold} in the tube frame (X = s, r sin/cos theta in Y/Z), scaled by k."""
    ctx = ctx or Ctx(P, k)
    out = {m: m3d.Manifold() for m in MATERIALS}
    out[P['body'].get('material', 'brass')] += lathe(ctx.profile, 160)
    for _, _, parts in iter_parts(P, ctx):
        for mat, M in parts.items():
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


def source_summary(ctx):
    """-> ({id: {field: source}}, {id: 'measured n / photo n / video n / assumed n'})"""
    summ = {}
    for fid, d in ctx.log.items():
        c = {}
        for s in d.values():
            key = next((k2 for k2 in SRC[:-1] + ('mixed',) if str(s).startswith(k2)), 'assumed')
            c[key] = c.get(key, 0) + 1
        summ[fid] = ', '.join(f'{k2} {v}' for k2, v in sorted(c.items()))
    return ctx.log, summ


def build(P, active=None, out_dir=SCAN):
    k, mpp, name = scale_factor(P, active)
    ctx = Ctx(P, k)
    parts = build_tube_frame(P, k, ctx)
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
    res['_ctx'] = ctx
    return res, parts


# ------------------------------------------------------------------------------------- validation
def ref_parts(P):
    """-> (ctx, {material: Manifold}, f): the model built at the active scale (real mm, measured / photo values as
    they are), then shrunk by f = 1/k to the reference (video px) scale the camera, masks and hull live in."""
    k = scale_factor(P)[0]
    ctx = Ctx(P, k)
    f = 1.0 / k
    return ctx, {m: M.scale([f, f, f]) for m, M in build_tube_frame(P, k, ctx).items()}, f


def _obj_mesh(P):
    """reference-scale mesh in the calib OBJECT frame (tube frame + tube-axis offset) and per material."""
    from .primitives import Camera
    cam = Camera()
    _, parts, _ = ref_parts(P)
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


def render(cam, meshes, ang, shape=(480, 2048), colors=None, bg=27, scale=1.0, offset=(0.0, 0.0)):
    """flat-shaded z-buffered (painter's) render of {name: trimesh} from the calib camera.
    colors: {name: BGR} (default: the three materials); pixel = (calib px - offset) * scale."""
    import cv2
    col = dict(brass=(75, 160, 200), pearl=(225, 228, 230), black=(40, 40, 44))
    if colors:
        col.update(colors)
    img = np.full(tuple(shape) + (3,), bg, np.uint8)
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
        q = (cam.project(V, ang) - np.asarray(offset)) * scale
        q = q[tm.faces]
        tris.append(q[vis]); depth.append(W[tm.faces][vis][:, :, 2].mean(1))
        cols.append((sh[vis, None] * np.asarray(col[m], float)[None, :]).astype(np.uint8))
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
        i = min(GOLD, key=lambda j: abs(((angle_of(j) - A + 180) % 360) - 180))
        a = angle_of(i)
        fr = cv2.imread(str(FRAMES / f'f_{i:03d}.png'))
        rd = render(cam, mats, a)
        sil = silhouette(cam, tm, a)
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
    """volume of the simple model (shrunk to the reference scale, global frame) outside emeo_hull.stl, and where."""
    hull = trimesh.load(SCAN / 'emeo_hull.stl')
    H = m3d.Manifold(m3d.Mesh(vert_properties=np.asarray(hull.vertices, np.float32),
                              tri_verts=np.asarray(hull.faces, np.uint32)))
    ctx, parts, f = ref_parts(P)
    allM = parts['brass'] + parts['pearl'] + parts['black']
    T = tube_to_global(P, 1.0)
    G = allM.transform(T[:3, :].tolist())
    X = G - H
    out = dict(model_cm3=round(G.volume() / 1000, 2), outside_cm3=round(X.volume() / 1000, 3),
               outside_frac=round(X.volume() / max(G.volume(), 1e-9), 4))
    per = []
    for fid, _, pm in iter_parts(P, ctx):
        Mf = sum(pm.values(), m3d.Manifold()).scale([f, f, f])
        v = (Mf.transform(T[:3, :].tolist()) - H).volume()
        if v > 5:
            per.append((fid, round(v, 1), round(v / max(Mf.volume(), 1e-9), 3)))
    body = lathe(ctx.profile, 160).scale([f, f, f]).transform(T[:3, :].tolist())
    vb = (body - H).volume()
    per.append(('body', round(vb, 1), round(vb / body.volume(), 4)))
    out['by_feature_mm3'] = sorted(per, key=lambda x: -x[1])
    return out


def components(P):
    """connected components of the union (active scale): -> (count, [feature ids not attached to the body])."""
    k = scale_factor(P)[0]
    ctx = Ctx(P, k)
    parts = build_tube_frame(P, k, ctx)
    allM = parts['brass'] + parts['pearl'] + parts['black']
    n = len([c for c in allM.decompose() if c.volume() > 1.0])
    core = lathe(ctx.profile, 160)
    for e in P['features']:
        if e.get('type') == 'lathe':
            core += build_feature(e, ctx)[e.get('material', 'brass')]
    loose = []
    if n > 1:      # attach features to the body one by one; whatever never touches the growing body is loose
        lathes = {e['id'] for e in P['features'] if e.get('type') == 'lathe'}
        feats = [(fid, sum(pm.values(), m3d.Manifold())) for fid, _, pm in iter_parts(P, ctx) if fid not in lathes]
        changed = True
        while changed:
            changed = False
            for fid, M in list(feats):
                if (core ^ M).volume() > 1e-3:
                    core += M; feats.remove((fid, M)); changed = True
        loose = [f for f, _ in feats]
    return n, loose


def feature_count(P):
    n = {}
    for e in P['features']:
        n[e.get('kind', e['type'])] = n.get(e.get('kind', e['type']), 0) + 1
    if P.get('posts'):
        n['post'] = n.get('post', 0) + len(P['posts'])
    return n


# ------------------------------------------------------------------------------------- yaml writer
def _flow(v):
    s = yaml.safe_dump(v, default_flow_style=True, width=10 ** 9, sort_keys=False, allow_unicode=True)
    return s[:-5] if s.endswith('\n...\n') else s.rstrip('\n')


def _emit_map(d, ind, lines, first_prefix=None):
    pad = ' ' * ind
    for i, (key, v) in enumerate(d.items()):
        pre = first_prefix if (i == 0 and first_prefix is not None) else pad
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v) and not is_srcdict(v[0]):
            lines.append(f'{pre}{key}:')
            for x in v:
                lines.append(f'{pad}- {_flow(x)}')
        elif isinstance(v, dict) and v and not is_srcdict(v) and ind == 0:
            lines.append(f'{pre}{key}:')
            _emit_map(v, ind + 2, lines)
        else:
            lines.append(f'{pre}{key}: {_flow(v)}')


def dumps(P, header=''):
    """the model as yaml text: top-level mappings in block style, list entries one key per line, values in flow
    style (round-trips through yaml.safe_load)."""
    lines = [header.rstrip('\n')] if header else []
    for key, v in P.items():
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            lines.append(f'{key}:')
            for x in v:
                _emit_map(x, 2, lines, first_prefix='- ')
        elif isinstance(v, dict) and v:
            lines.append(f'{key}:')
            _emit_map(v, 2, lines)
        else:
            lines.append(f'{key}: {_flow(v)}')
    text = '\n'.join(lines) + '\n'
    assert yaml.safe_load(text) == P, 'yaml writer does not round-trip'
    return text


def header_of(path=YAML):
    out = []
    for l in Path(path).read_text().splitlines():
        if l.startswith('#') or not l.strip():
            out.append(l)
        else:
            break
    return '\n'.join(out) + '\n'


# ------------------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--yaml', default=str(YAML))
    ap.add_argument('--scale', default=None, help='override scale.active (diameter | length | caliper)')
    ap.add_argument('--validate', action='store_true')
    ap.add_argument('--sources', action='store_true', help='print the value source of every field')
    a = ap.parse_args()
    P = load(a.yaml)
    res, _ = build(P, a.scale)
    ctx = res.pop('_ctx')
    print(json.dumps(res, indent=1))
    rep = dict(build=res)
    for v in P['scale']['variants']:
        try:
            k, mpp, _ = scale_factor(P, v)
            rep.setdefault('variants', {})[v] = dict(k=round(k, 4), mm_per_px=round(mpp, 4),
                                                    body_length_mm=round(P['scale']['body_length_ref_mm'] * k, 1))
        except SystemExit:
            pass
    log, summ = source_summary(ctx)
    rep['sources'] = log; rep['source_summary'] = summ
    nmeas = sorted(f for f, d in log.items() if any(str(s).startswith('measured') for s in d.values()))
    nphoto = sorted(f for f, d in log.items() if any('photo' in str(s) for s in d.values()))
    print(f'value sources: {len(log)} entries, {len(nmeas)} with measured values' + (f': {", ".join(nmeas)}' if nmeas else ''))
    print(f'               {len(nphoto)} with photo values' + (f': {", ".join(nphoto)}' if nphoto else ''))
    if a.sources:
        for f, d in log.items():
            print(f'  {f:20s} {summ[f]:34s} ' + ' '.join(f'{k2}={v}' for k2, v in d.items()))
    if a.validate:
        rep['reprojection'] = validate(P)
        print(json.dumps(rep['reprojection']['summary'], indent=1))
        rep['outside_hull'] = outside_hull(P)
        print(json.dumps(rep['outside_hull'], indent=1))
        nc, loose = components(P)
        rep['connected_components'] = dict(count=nc, not_attached=loose)
        print('connected components:', nc, 'not attached:', loose)
    rep['feature_count'] = feature_count(P)
    print('feature count:', rep['feature_count'])
    (SCAN / 'emeo_simple_report.json').write_text(json.dumps(rep, indent=1))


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


if __name__ == '__main__':
    main()
