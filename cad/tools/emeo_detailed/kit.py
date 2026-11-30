"""Procedural part kit for the detailed EMEO model (our own keywork geometry, manifold3d, watertight).

    import sys; sys.path.insert(0, '<cad>/tools/emeo_detailed'); import kit

Every builder works in the **TUBE frame** (mm): X = s along the tube axis from the start of the gold bottom ring
(= the yaml's "bottom face of the metal ring"; photo values are real mm in this frame), Y = r sin(theta),
Z = r cos(theta); theta in degrees, 0 = player/back side (thumb rest ~20), increasing counter-clockwise seen from the
bottom end. `kit.to_global(M)` converts to the GLOBAL CAD frame (Y up along the EMEO, tube axis x = z = 0), which is
the frame of every output STL. The conversion is emeo_model.tube_to_global (kit.T_TG, == tk.T_TG), the same transform
the photo toolkit (pm.tube_to_global) uses.

Local part frames: every part generator builds its part in a LOCAL frame and returns a manifold3d.Manifold (or a
{material: Manifold} dict). Conventions:
  * disc-like parts (cup, pearl_touch, plate): origin = centre of the OUTER face, local +z = outward normal, the
    part extends toward -z (same as the yaml `disc`: (s, theta, r) = centre of the outer face).
  * axial parts (rod, hinge_tube, roller): built between two points p0 -> p1 directly in the caller's frame.
  * post: built directly in the tube frame from (s, theta, r_axis).
Place a local part with `kit.place(M, kit.frame_tube(s, theta, r, normal=..., x_dir=...))`.

Dimensions in this file are GENERIC sax-craft proportions, labelled `assumed` in the docstrings; builders must pass
the EMEO's own measured / photo / video values where they exist and record the source in parts.json.

PROVENANCE: nothing in this kit reads any YAS-280-derived mesh. Do not add code that does (see README.md).
"""
from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path

import numpy as np
import manifold3d as m3d
import trimesh

CAD = Path(__file__).resolve().parents[2]
SCAN = CAD / 'build/emeo_scan'
OWN = SCAN / 'own'
HARNESS = SCAN / 'transplant/harness'
MATERIALS = ('brass', 'pearl', 'black')
# Build inputs (anchors, sizes, outlines + provenance) for the group scripts: committed data file.
DATA_FILE = CAD / 'components/emeo_detailed.json'
# Where kit.Group writes <group>/{brass,pearl,black}.stl + parts.json. The reproducible entry point
# (python -m tools.emeo_detailed.build) points this at cad/build/emeo_detailed/groups.
GROUPS_OUT = Path(os.environ.get('EMEO_DETAILED_GROUPS_OUT', str(OWN / 'groups')))
# 'repo' (default): kit.data() reads components/emeo_detailed.json only. 'build': it reads the original files under
# cad/build/emeo_scan (development; build.py --capture records what was read and rewrites the data file).
DATA_SOURCE = os.environ.get('EMEO_DETAILED_SOURCE', 'repo')

# ------------------------------------------------------------------------------------------------ tessellation
SEG_CUP = 96        # around cups, pearls, bezels, strap ring
SEG_ROD = 48        # around rods, hinge tubes, posts, rollers, spring wire
SEG_BALL = 48       # post balls


def nseg(r, lo=24, hi=96, chord=0.35):
    """circular segments for radius r so that the chord sagitta stays ~chord*0.1 mm; clamped to [lo, hi]."""
    if r <= 0:
        return lo
    n = int(math.ceil(2 * math.pi * r / chord))
    return int(min(hi, max(lo, n + (n % 2))))


# ------------------------------------------------------------------------------------------------ frames
_TK = None


def tk():
    """the harness toolkit (lazy import: loads emeo_model, the video cameras, ...)."""
    global _TK
    if _TK is None:
        sys.path.insert(0, str(HARNESS))
        import tk as _t  # noqa
        _TK = _t
    return _TK


_EMX = None


def em():
    """(emeo_model module, yaml P, scale k, T_TG, Ctx) straight from the repo (tools/emeo_from_video/emeo_model.py +
    components/emeo_model.yaml). Identical to tk.EM / tk.P / tk.K_SCALE / tk.T_TG / tk.CTX, without importing the
    harness in cad/build/."""
    global _EMX
    if _EMX is None:
        if str(CAD) not in sys.path:
            sys.path.insert(0, str(CAD))
        from tools.emeo_from_video import emeo_model as EM  # noqa
        P = EM.load()
        k = EM.scale_factor(P)[0]
        _EMX = (EM, P, k, np.asarray(EM.tube_to_global(P, k), float), EM.Ctx(P, k))
    return _EMX


def T_TG():
    """4x4 tube -> global (emeo_model.tube_to_global, same as tk.T_TG / pm.tube_to_global)."""
    return em()[3]


def body_parts(body_smax=486.0):
    """{name: trimesh (GLOBAL)} of the kept body from the repo yaml only: lathe clipped at the measured length 486
    (brass) + bottom_cap + usb_c_housing (black). Same construction as tk.build_body_parts / load_body(parts=True)
    without the recon brackets (the bottom group builds its own)."""
    EM, P, k, T, C = em()
    lathe = EM.lathe(C.profile, 160)
    lathe = lathe ^ m3d.Manifold.cube([body_smax + 50, 200, 200]).translate([-50, -100, -100])
    parts = {'lathe': lathe}
    for e in P['features']:
        if e['id'] in ('bottom_cap', 'usb_c_housing') and not e.get('skip'):
            M = m3d.Manifold()
            for X in EM.build_feature(e, C).values():
                M += X
            parts[e['id']] = M
    out = {}
    for nm, M in parts.items():
        tm = EM.to_trimesh(M); tm.apply_transform(T); out[nm] = tm
    return out


# ------------------------------------------------------------------------------------------------ build data
_DATA = None
_CAPTURE = None          # {relpath: usage tree} while build.py --capture runs


class _TD(dict):
    """dict that records which keys were read (for --capture pruning)."""

    def __init__(self, raw, node):
        super().__init__(raw)
        self._node = node

    def _w(self, k):
        v = dict.__getitem__(self, k)
        return _track(v, self._node, k)

    def __getitem__(self, k):
        return self._w(k)

    def get(self, k, default=None):
        return self._w(k) if dict.__contains__(self, k) else default

    def __contains__(self, k):
        if dict.__contains__(self, k):
            self._node[k] = True
            return True
        return False

    def __iter__(self):
        for k in dict.keys(self):
            self._node.setdefault(k, {})
            yield k

    def keys(self):
        return list(iter(self))

    def items(self):
        return [(k, self._w(k)) for k in dict.keys(self)]

    def values(self):
        return [self._w(k) for k in dict.keys(self)]


class _TL(list):
    """list of dicts that records per-element reads."""

    def __init__(self, raw, node):
        super().__init__(raw)
        self._node = node

    def _w(self, i):
        return _track(list.__getitem__(self, i), self._node, i % len(self))

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self._w(j) for j in range(len(self))[i]]
        return self._w(i)

    def __iter__(self):
        for i in range(len(self)):
            yield self._w(i)


def _track(v, parent, k):
    if isinstance(v, dict):
        node = parent.get(k)
        if node is True:
            return v
        if not isinstance(node, dict):
            node = parent[k] = {}
        return _TD(v, node)
    if isinstance(v, list) and any(isinstance(x, dict) for x in v):
        node = parent.get(k)
        if node is True:
            return v
        if not isinstance(node, dict):
            node = parent[k] = {}
        return _TL(v, node)
    parent[k] = True              # scalars and numeric (nested) lists are kept whole
    return v


def _prune(v, node):
    if node is True:
        return v
    if isinstance(v, dict):
        return {k: _prune(v[k], node[k]) for k in v if k in node}
    if isinstance(v, list):
        if not any(isinstance(x, dict) for x in v):
            return v
        return [_prune(x, node.get(i, {})) for i, x in enumerate(v)]
    return v


def data(rel, default=None):
    """build input `rel` (path relative to cad/build/emeo_scan, e.g. 'own/catalogue.json').
    DATA_SOURCE 'repo': from components/emeo_detailed.json (inputs[rel]); 'build': the original file."""
    global _DATA
    rel = str(rel)
    if DATA_SOURCE == 'repo':
        if _DATA is None:
            _DATA = json.loads(DATA_FILE.read_text())
        if rel not in _DATA['inputs']:
            if default is not None:
                return default
            raise KeyError(f'{rel} is not in {DATA_FILE.name}; run python -m tools.emeo_detailed.build --capture')
        return _DATA['inputs'][rel]
    f = SCAN / rel
    if not f.exists():
        if default is not None:
            return default
        raise FileNotFoundError(f)
    raw = json.loads(f.read_text())
    if _CAPTURE is None:
        return raw
    holder = _CAPTURE.setdefault('__root__', {})
    return _track(raw, holder, rel)


def start_capture():
    global _CAPTURE
    _CAPTURE = {}


def captured():
    """{rel: pruned json} of everything kit.data() handed out since start_capture()."""
    out = {}
    for rel, node in sorted(_CAPTURE.get('__root__', {}).items()):
        raw = json.loads((SCAN / rel).read_text())
        out[rel] = _prune(raw, node)
    return out


def tube_pt(s, theta, r):
    """tube-frame xyz from (s, theta deg, r); broadcasts -> (..., 3)."""
    t = np.radians(theta)
    return np.stack(np.broadcast_arrays(np.asarray(s, float), r * np.sin(t), r * np.cos(t)), -1)


def str_of(P):
    """tube xyz (n,3) -> (n,3) array of (s, theta deg [0,360), r)."""
    P = np.atleast_2d(np.asarray(P, float))
    return np.c_[P[:, 0], np.degrees(np.arctan2(P[:, 1], P[:, 2])) % 360, np.hypot(P[:, 1], P[:, 2])]


def radial(theta):
    t = math.radians(theta); return np.array([0.0, math.sin(t), math.cos(t)])


def tangential(theta):
    """direction of increasing theta."""
    t = math.radians(theta); return np.array([0.0, math.cos(t), -math.sin(t)])


AXIS = np.array([1.0, 0.0, 0.0])   # +s


def rtube(s):
    """radius of the KEPT body lathe at s (tk.rtube: yaml profile incl. the measured caliper stations).
    Parts that sit on the tube must start at or below this radius."""
    C = em()[4]
    return np.interp(s, C._S, C._R)


def surf_pt(s, theta, h=0.0):
    """tube point at height h above the body surface."""
    return tube_pt(s, theta, float(rtube(s)) + h)


def _unit(v):
    v = np.asarray(v, float); n = np.linalg.norm(v)
    if n < 1e-12:
        raise ValueError('zero vector')
    return v / n


def frame(origin, z, x_hint=None):
    """4x4 local -> parent: local z = z, local x = x_hint projected perpendicular to z (default: any)."""
    z = _unit(z)
    if x_hint is None:
        x_hint = np.array([1.0, 0, 0]) if abs(z[0]) < 0.9 else np.array([0, 1.0, 0])
    x = np.asarray(x_hint, float) - z * (z @ x_hint)
    if np.linalg.norm(x) < 1e-9:
        x = np.array([0, 1.0, 0]) - z * z[1]
    x = _unit(x); y = np.cross(z, x)
    T = np.eye(4); T[:3, 0], T[:3, 1], T[:3, 2], T[:3, 3] = x, y, z, np.asarray(origin, float)
    return T


def frame_tube(s, theta, r, normal=None, x_dir=None, tilt=0.0, tilt_s=0.0):
    """4x4 local -> TUBE at (s, theta, r). local z = outward normal (radial(theta) by default, turned by `tilt`
    deg toward +theta and `tilt_s` deg toward +s as in the yaml disc), local x = x_dir (default +s) projected."""
    if normal is None:
        n = radial(theta); a = AXIS.copy(); b = tangential(theta)
        if tilt:
            t = math.radians(tilt); n, b = math.cos(t) * n + math.sin(t) * b, -math.sin(t) * n + math.cos(t) * b
        if tilt_s:
            t = math.radians(tilt_s); n, a = math.cos(t) * n + math.sin(t) * a, -math.sin(t) * n + math.cos(t) * a
        normal = n
        x_dir = a if x_dir is None else x_dir
    return frame(tube_pt(s, theta, r), normal, AXIS if x_dir is None else x_dir)


def frame_axis(p0, p1, x_hint=None):
    """4x4 with origin p0 and local z along p0 -> p1 (length = |p1 - p0|)."""
    return frame(p0, np.asarray(p1, float) - np.asarray(p0, float), x_hint)


def place(M, T):
    """Manifold transformed by 4x4 T (local -> parent)."""
    T = np.asarray(T, float)
    return M.transform(T[:3, :].tolist())


def place_all(parts, T):
    """{material: Manifold} placed by T."""
    return {k: place(v, T) for k, v in parts.items()}


def to_global(M):
    """tube-frame Manifold (or dict) -> GLOBAL frame."""
    if isinstance(M, dict):
        return {k: to_global(v) for k, v in M.items()}
    return place(M, T_TG())


def tube_dir_to_global(d):
    return np.asarray(d, float) @ T_TG()[:3, :3].T


_PM = None


def pm_own(occluder=None):
    """the photo toolkit (photomeasure/tk/pm.py) made PROVENANCE-SAFE: pm.visible / find_views / crops (green-red
    marks) / surface_point normally z-buffer the YAS-derived transplant mesh. This swaps that occluder for OUR data:
    `occluder` = (V, F) in the tube frame; default = the kept body only (tk.load_body); 'model' = body + the yaml
    parametric features (they can hide the very part you measure: a point inside a stand-in reads 'occluded'),
    and switches to an uncached copy of the refined registration so no cached transplant z-buffer is read.
    Call it instead of `import pm`. (Triangulation, projection, refine*, fit_* never touched the mesh.)"""
    global _PM
    sys.path.insert(0, str(SCAN / 'photomeasure/tk'))
    import pm  # noqa
    if occluder is None or occluder == 'model':
        t = tk()
        ms = [t.global_to_tube(t.load_body())]
        if occluder == 'model':
            ms += [t.global_to_tube(m) for k, m in t.model_meshes().items()]
        V, F, n = [], [], 0
        for m in ms:
            V.append(np.asarray(m.vertices, float)); F.append(np.asarray(m.faces, np.int64) + n); n += len(m.vertices)
        occluder = (np.vstack(V), np.vstack(F))
    V, F = occluder
    pm._mesh_tube = lambda: (np.asarray(V, float), np.asarray(F, np.int64))
    A, tt = pm.set_registration('refined')
    pm.set_registration(dict(A=A, t=tt, name='refined_own_occluder'))    # name != refined -> no disk z-buffer cache
    _PM = pm
    return pm


# ------------------------------------------------------------------------------------------------ mesh <-> manifold
def from_mesh(V, F):
    """(V, F) -> Manifold; raises if the mesh is not a closed 2-manifold."""
    M = m3d.Manifold(m3d.Mesh(vert_properties=np.ascontiguousarray(V, np.float32),
                               tri_verts=np.ascontiguousarray(F, np.uint32)))
    if M.status() != m3d.Error.NoError:
        raise ValueError(f'mesh is not manifold: {M.status()}')
    return M


def to_trimesh(M):
    mm = M.to_mesh()
    return trimesh.Trimesh(np.asarray(mm.vert_properties[:, :3], float), np.asarray(mm.tri_verts, np.int64), process=False)


def from_trimesh(tm):
    tm = trimesh.Trimesh(tm.vertices, tm.faces, process=True)
    return from_mesh(tm.vertices, tm.faces)


def _closed_rings(rings, cap0='fan', cap1='fan', apex0=None, apex1=None):
    """rings (K, M, 3), each ring a closed loop with consistent winding -> (V, F) closed surface.
    cap: 'fan' (centroid vertex) or None with apex (point) given -> cone to the apex."""
    K, Mn, _ = rings.shape
    V = [rings.reshape(-1, 3)]
    F = []
    idx = np.arange(K * Mn).reshape(K, Mn)
    for k in range(K - 1):
        a, b = idx[k], idx[k + 1]
        a1, b1 = np.roll(a, -1), np.roll(b, -1)
        F.append(np.c_[a, a1, b1]); F.append(np.c_[a, b1, b])
    n = K * Mn
    c0 = rings[0].mean(0) if apex0 is None else np.asarray(apex0, float)
    c1 = rings[-1].mean(0) if apex1 is None else np.asarray(apex1, float)
    V.append(c0[None]); V.append(c1[None])
    a = idx[0]; F.append(np.c_[np.full(Mn, n), np.roll(a, -1), a])
    b = idx[-1]; F.append(np.c_[np.full(Mn, n + 1), b, np.roll(b, -1)])
    V = np.vstack(V); F = np.vstack(F)
    # orientation: outward (positive signed volume)
    vol = np.einsum('ij,ij->i', V[F[:, 0]], np.cross(V[F[:, 1]], V[F[:, 2]])).sum() / 6
    if vol < 0:
        F = F[:, ::-1]
    return V, F


# ------------------------------------------------------------------------------------------------ 2D sections
def sec_circle(r, n=SEG_ROD):
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return np.c_[r * np.cos(t), r * np.sin(t)]


def sec_ellipse(a, b, n=SEG_ROD):
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return np.c_[a * np.cos(t), b * np.sin(t)]


def sec_rrect(w, h, rr=None, n_corner=8):
    """rounded rectangle w (local u) x h (local v), corner radius rr (default min(w,h)*0.35), CCW."""
    rr = min(w, h) * 0.35 if rr is None else min(rr, w / 2 - 1e-3, h / 2 - 1e-3)
    pts = []
    for cx, cy, a0 in ((w / 2 - rr, h / 2 - rr, 0), (-w / 2 + rr, h / 2 - rr, 90), (-w / 2 + rr, -h / 2 + rr, 180),
                       (w / 2 - rr, -h / 2 + rr, 270)):
        for t in np.linspace(a0, a0 + 90, n_corner + 1)[:-1] if rr > 0 else [a0]:
            pts.append((cx + rr * math.cos(math.radians(t)), cy + rr * math.sin(math.radians(t))))
        if rr > 0:
            t = a0 + 90; pts.append((cx + rr * math.cos(math.radians(t)), cy + rr * math.sin(math.radians(t))))
    P = np.array(pts)
    keep = np.r_[True, np.linalg.norm(np.diff(P, axis=0), axis=1) > 1e-6]
    return P[keep]


def sec_dshape(w, h, n=SEG_ROD):
    """half-round bar (flat side down, v = 0 .. h), width w: typical key-arm / guard-wire section."""
    t = np.linspace(0, np.pi, n // 2 + 1)
    top = np.c_[w / 2 * np.cos(t), h * np.sin(t)]
    return top[::1] if False else np.r_[top, [[-w / 2, 0.0]], [[w / 2, 0.0]]][:-1]


def resample_closed(P, n):
    """closed 2D polyline -> n points evenly spaced by arc length (CCW kept)."""
    P = np.asarray(P, float); Q = np.r_[P, P[:1]]
    L = np.r_[0, np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))]
    t = np.linspace(0, L[-1], n, endpoint=False)
    return np.c_[np.interp(t, L, Q[:, 0]), np.interp(t, L, Q[:, 1])]


def _ccw(P):
    P = np.asarray(P, float)
    a = np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])
    return P if a > 0 else P[::-1]


# ------------------------------------------------------------------------------------------------ paths
def spline(ctrl, step=0.5, n=None, k=3):
    """smooth 3D path through the control points (chord-length cubic B-spline interpolation) -> (N, 3)."""
    from scipy.interpolate import make_interp_spline
    C = np.asarray(ctrl, float)
    keep = np.r_[True, np.linalg.norm(np.diff(C, axis=0), axis=1) > 1e-9]; C = C[keep]
    if len(C) < 2:
        raise ValueError('spline needs >= 2 distinct points')
    u = np.r_[0, np.cumsum(np.linalg.norm(np.diff(C, axis=0), axis=1))]
    kk = min(k, len(C) - 1)
    f = make_interp_spline(u, C, k=kk, bc_type=None if kk < 3 else 'natural')
    if n is None:
        n = max(2, int(math.ceil(u[-1] / step)) + 1)
    return f(np.linspace(0, u[-1], n))


def arc_pts(center, r, a0, a1, n=32, plane=((1, 0, 0), (0, 1, 0))):
    """circular arc in the plane spanned by the two (orthonormal) vectors, angles in degrees."""
    e1, e2 = (np.asarray(v, float) for v in plane)
    t = np.radians(np.linspace(a0, a1, n))
    return np.asarray(center, float) + r * (np.cos(t)[:, None] * e1 + np.sin(t)[:, None] * e2)


def tube_path(st_r, step=0.5, smooth=True):
    """path given in tube coordinates [(s, theta, r) ...] -> tube xyz, interpolated smoothly in (s, theta, r) so it
    follows the tube's curvature (e.g. a guard wire at constant height)."""
    A = np.asarray(st_r, float)
    if smooth and len(A) >= 3:
        Q = spline(A, step=step * 0.5)
    else:
        L = np.r_[0, np.cumsum(np.linalg.norm(np.diff(tube_pt(A[:, 0], A[:, 1], A[:, 2]), axis=0), axis=1))]
        t = np.linspace(0, L[-1], max(2, int(L[-1] / step) + 1))
        Q = np.c_[[np.interp(t, L, A[:, j]) for j in range(3)]].T
    return tube_pt(Q[:, 0], Q[:, 1], Q[:, 2])


# ------------------------------------------------------------------------------------------------ sweep
def _frames_rmf(P, up=None):
    """rotation-minimising frames (double reflection) along P; first normal from `up` (vector) projected."""
    T = np.gradient(P, axis=0); T /= np.linalg.norm(T, axis=1, keepdims=True)
    N = np.zeros_like(P)
    u0 = np.asarray(up if up is not None else ([0, 0, 1.0] if abs(T[0][2]) < 0.9 else [1.0, 0, 0]), float)
    n0 = u0 - T[0] * (T[0] @ u0)
    if np.linalg.norm(n0) < 1e-9:
        n0 = np.cross(T[0], [1.0, 0, 0]) if abs(T[0][0]) < 0.9 else np.cross(T[0], [0, 1.0, 0])
    N[0] = _unit(n0)
    for i in range(len(P) - 1):
        v1 = P[i + 1] - P[i]; c1 = v1 @ v1
        if c1 < 1e-18:
            N[i + 1] = N[i]; continue
        rL = N[i] - (2 / c1) * (v1 @ N[i]) * v1; tL = T[i] - (2 / c1) * (v1 @ T[i]) * v1
        v2 = T[i + 1] - tL; c2 = v2 @ v2
        N[i + 1] = rL - (2 / c2) * (v2 @ rL) * v2 if c2 > 1e-18 else rL
        N[i + 1] = _unit(N[i + 1] - T[i + 1] * (T[i + 1] @ N[i + 1]))
    return T, N, np.cross(T, N)


def _frames_up(P, upf):
    """frames with the section's v axis following up(p) (callable or (N,3) array), projected per point."""
    T = np.gradient(P, axis=0); T /= np.linalg.norm(T, axis=1, keepdims=True)
    U = np.array([upf(p) for p in P]) if callable(upf) else np.asarray(upf, float)
    if U.ndim == 1:
        U = np.repeat(U[None], len(P), 0)
    B = U - T * np.einsum('ij,ij->i', U, T)[:, None]
    B /= np.linalg.norm(B, axis=1, keepdims=True)
    N = np.cross(B, T)
    return T, N, B


def sweep(path, section, up=None, up_mode='rmf', scale=None, ends='round', end_len=None, end_rings=8):
    """sweep a 2D section along a 3D polyline -> Manifold (watertight).

    path:    (N, 3) points (use spline() / tube_path() for smooth curves; >= 2 points).
    section: (M, 2) polygon (u, v) around its centroid, star-shaped (circle, ellipse, rounded rect, D-shape).
             Local section axes: u = N (frame normal), v = B (binormal). For `up_mode='follow'`, v follows `up`.
    up:      vector (initial normal for 'rmf') or, for up_mode='follow', a vector / callable p -> vector / (N,3)
             array that the section's v axis follows (e.g. lambda p: radial at p, to keep a flat bar's thickness radial).
    scale:   None, (N,) or (N, 2) per-point scale of the section (taper).
    ends:    'round' (dome caps, length end_len = half the section size by default), 'flat', or a pair.
    Keep the bend radius > the section half-width, or the sweep self-intersects."""
    P = np.asarray(path, float)
    keep = np.r_[True, np.linalg.norm(np.diff(P, axis=0), axis=1) > 1e-7]; P = P[keep]
    if len(P) < 2:
        raise ValueError('sweep path needs >= 2 distinct points')
    S2 = _ccw(np.asarray(section, float))
    if up_mode == 'follow':
        T, N, B = _frames_up(P, up)
    else:
        T, N, B = _frames_rmf(P, up)
    sc = np.ones((len(P), 2))
    if scale is not None:
        s_ = np.asarray(scale, float)
        sc = np.c_[s_, s_] if s_.ndim == 1 else s_
        sc = sc[keep] if len(sc) == len(keep) else sc
    rings = P[:, None, :] + (S2[None, :, 0:1] * sc[:, None, 0:1]) * N[:, None, :] + (S2[None, :, 1:2] * sc[:, None, 1:2]) * B[:, None, :]
    e0, e1 = (ends, ends) if isinstance(ends, str) else ends
    half = 0.5 * float(np.max(np.ptp(S2, axis=0)))
    pre, post = [], []
    apex0 = apex1 = None
    if e0 == 'round':
        L = end_len if end_len is not None else half * sc[0].max()
        for j in range(end_rings - 1, 0, -1):
            a = j / end_rings * np.pi / 2
            pre.append(P[0] - T[0] * L * math.sin(a) + math.cos(a) * ((S2[:, 0:1] * sc[0, 0]) * N[0] + (S2[:, 1:2] * sc[0, 1]) * B[0]))
        apex0 = P[0] - T[0] * L
    if e1 == 'round':
        L = end_len if end_len is not None else half * sc[-1].max()
        for j in range(1, end_rings):
            a = j / end_rings * np.pi / 2
            post.append(P[-1] + T[-1] * L * math.sin(a) + math.cos(a) * ((S2[:, 0:1] * sc[-1, 0]) * N[-1] + (S2[:, 1:2] * sc[-1, 1]) * B[-1]))
        apex1 = P[-1] + T[-1] * L
    R = np.concatenate([np.array(pre).reshape(-1, len(S2), 3), rings, np.array(post).reshape(-1, len(S2), 3)], 0)
    V, F = _closed_rings(R, apex0=apex0, apex1=apex1)
    return from_mesh(V, F)


def tube_sweep(path, d, n=SEG_ROD, ends='round', **kw):
    """round wire / rod along a path (circle section of diameter d)."""
    return sweep(path, sec_circle(d / 2, n), ends=ends, **kw)


# ------------------------------------------------------------------------------------------------ revolve / extrude
def revolve(profile, n=SEG_CUP, degrees=360.0):
    """revolve a closed (rho, z) polygon (rho >= 0) about the local z axis -> Manifold. Points on rho = 0 are fine."""
    P = np.asarray(profile, float)
    P[:, 0] = np.maximum(P[:, 0], 0.0)
    cs = m3d.CrossSection([_ccw(P).tolist()])
    return m3d.Manifold.revolve(cs, int(n), float(degrees))


def round_profile(pts, radii, n=6):
    """fillet the corners of a closed 2D polygon: radii = scalar or per-vertex list (0 = sharp) -> polygon."""
    P = np.asarray(pts, float); m = len(P)
    rr = np.broadcast_to(np.asarray(radii, float), (m,))
    out = []
    for i in range(m):
        p, a, b = P[i], P[i - 1], P[(i + 1) % m]
        r = rr[i]
        if r <= 0:
            out.append(p); continue
        u, v = _unit(a - p), _unit(b - p)
        ang = math.acos(np.clip(u @ v, -1, 1))
        if ang < 1e-3 or abs(ang - math.pi) < 1e-3:
            out.append(p); continue
        t = r / math.tan(ang / 2)
        t = min(t, 0.49 * np.linalg.norm(a - p), 0.49 * np.linalg.norm(b - p)); r = t * math.tan(ang / 2)
        p1, p2 = p + u * t, p + v * t
        c = p + _unit(u + v) * (r / math.sin(ang / 2))
        a1, a2 = math.atan2(*(p1 - c)[::-1]), math.atan2(*(p2 - c)[::-1])
        da = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
        for t_ in np.linspace(0, 1, n + 1):
            out.append(c + r * np.array([math.cos(a1 + da * t_), math.sin(a1 + da * t_)]))
    return np.array(out)


def _outline_normals(P):
    """outward unit normals at the vertices of a CCW closed polygon (averaged edge normals)."""
    e = np.roll(P, -1, 0) - P
    en = np.c_[e[:, 1], -e[:, 0]]; en /= np.linalg.norm(en, axis=1, keepdims=True) + 1e-12
    vn = en + np.roll(en, 1, 0); vn /= np.linalg.norm(vn, axis=1, keepdims=True) + 1e-12
    return vn


def extrude(outline, h, round_top=0.0, round_bottom=0.0, dish=0.0, dish_r=None, corner_r=None, n_pts=None, layers=6):
    """extrude a 2D outline (x, y) along +z from 0 to h, with rounded top / bottom edges (quarter-round, radius
    round_top / round_bottom) and an optional dished (concave, dish > 0) or domed (dish < 0) top of depth |dish|
    (spherical, radius dish_r or fitted to the outline). The outline corners are first filleted with corner_r
    (default max(round_top, round_bottom) * 1.05 so the edge inset stays valid). -> Manifold, local frame,
    bottom at z = 0. Touch plates, spatulas, thumb plate, tabs."""
    from shapely.geometry import Polygon
    P = _ccw(np.asarray(outline, float))
    rr = max(round_top, round_bottom)
    cr = corner_r if corner_r is not None else (rr * 1.05 if rr > 0 else 0.0)
    if cr > 0:
        poly = Polygon(P).buffer(-cr, join_style=1).buffer(cr, join_style=1, quad_segs=16)
        if poly.is_empty or poly.geom_type != 'Polygon':
            raise ValueError('outline too thin for corner_r')
        P = _ccw(np.asarray(poly.exterior.coords)[:-1])
    per = np.sum(np.linalg.norm(np.diff(np.r_[P, P[:1]], axis=0), axis=1))
    P = resample_closed(P, n_pts or int(np.clip(per / 0.4, 48, 600)))
    Nn = _outline_normals(P)
    zs, ins = [], []
    if round_bottom > 0:
        for a in np.linspace(-np.pi / 2, 0, layers + 1):
            zs.append(round_bottom + round_bottom * math.sin(a)); ins.append(round_bottom * (1 - math.cos(a)))
    else:
        zs.append(0.0); ins.append(0.0)
    if round_top > 0:
        for a in np.linspace(0, np.pi / 2, layers + 1):
            zs.append(h - round_top + round_top * math.sin(a)); ins.append(round_top * (1 - math.cos(a)))
    else:
        zs.append(h); ins.append(0.0)
    zs, ins = np.array(zs), np.array(ins)
    o = np.r_[True, np.diff(zs) > 1e-6]; zs, ins = zs[o], ins[o]
    rings = np.array([np.c_[P - Nn * i, np.full(len(P), z)] for z, i in zip(zs, ins)])
    V, F = _closed_rings(rings)
    M = from_mesh(V, F)
    if dish:
        R2 = P - P.mean(0); half = float(np.max(np.linalg.norm(R2, axis=1)))
        Rs = dish_r or (half ** 2 + dish ** 2) / (2 * abs(dish))
        c = P.mean(0)
        if dish > 0:   # concave: subtract a sphere whose bottom is dish below the top
            S = m3d.Manifold.sphere(Rs, nseg(Rs, 96, 192)).translate([c[0], c[1], h - dish + Rs])
            M = M - S
        else:          # domed: intersect with a sphere through the top edge
            S = m3d.Manifold.sphere(Rs, nseg(Rs, 96, 192)).translate([c[0], c[1], h + abs(dish) - Rs])
            M = M ^ (S + m3d.Manifold.cube([1e3, 1e3, h - 0.3]).translate([-500, -500, 0]))
    return M


def bend_to_tube(M, s0, theta0, r0, refine=0.6):
    """wrap a FLAT local part onto the tube: local x -> +s (s = s0 + x), local y -> arc length along +theta at
    radius r0 (theta = theta0 + y / r0 rad), local z -> radial offset (r = r0 + z). -> tube-frame Manifold.
    Use for plates that hug the body (thumb-rest plate, flanges, bracket straps)."""
    M = M.refine_to_length(refine)

    def f(v):
        x, y, z = v[0], v[1], v[2]
        th = math.radians(theta0) + y / r0
        r = r0 + z
        return [s0 + x, r * math.sin(th), r * math.cos(th)]
    return M.warp(f)


# ------------------------------------------------------------------------------------------------ primitives
def cyl(p0, p1, d, n=SEG_ROD):
    """plain cylinder between two points."""
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float); L = np.linalg.norm(p1 - p0)
    C = m3d.Manifold.cylinder(L, d / 2, d / 2, n)
    return place(C, frame_axis(p0, p1))


def sphere(c, d, n=SEG_BALL):
    return m3d.Manifold.sphere(d / 2, n).translate(list(map(float, c)))


def box(center, size, T=None):
    B = m3d.Manifold.cube(list(map(float, size)), True).translate(list(map(float, center)))
    return place(B, T) if T is not None else B


def torus(R, w, n=SEG_CUP, nw=24):
    """torus about local z: ring radius R (to the wire centre), wire diameter w."""
    return m3d.Manifold.revolve(m3d.CrossSection.circle(w / 2, nw).translate([R, 0]), n)


# ------------------------------------------------------------------------------------------------ sax parts
def cup(d, h, wall=0.7, top_t=0.9, dome=0.6, edge_r=0.8, lip=0.35, lip_h=0.9, pad=True, pad_proud=0.35,
        resonator=False, res_d=None, n=SEG_CUP):
    """key cup (local: origin = centre of the outer top face, +z out, cup extends to z = -h).
    d = outer diameter, h = total height of the brass cup (top to rim). assumed proportions: wall 0.7, top 0.9,
    dome 0.6 (top crown rise above its edge), edge fillet 0.8, rim bead 0.35 x 0.9, pad proud of the rim 0.35.
    Returns {'brass': cup shell, 'black': pad (fills the cavity, flush to the shell)}; resonator=True adds a
    brass resonator disc (res_d, default 0.45 d) on the pad face."""
    R = d / 2
    er = min(edge_r, R * 0.3, h * 0.4)
    # outer profile from the top centre, down the wall to the rim bead, then the inner wall and cavity ceiling
    top = []
    for x in np.linspace(0, R - er, 16):
        top.append((x, -dome * (x / max(R - er, 1e-6)) ** 2))
    z_e = -dome
    arc = [(R - er + er * math.sin(a), z_e - er + er * math.cos(a)) for a in np.linspace(0, np.pi / 2, 9)[1:]]
    zb = -h
    bead = [(R, zb + lip_h), (R + lip, zb + lip_h * 0.55), (R + lip * 0.6, zb + 0.08), (R - 0.1, zb)]
    ri = R - wall
    inner = [(ri, zb), (ri, -dome - top_t), (0, -dome * 0.6 - top_t)]
    prof = [(0.0, 0.0)] + top[1:] + arc + bead + inner
    shell = revolve(prof, n)
    out = {'brass': shell}
    if pad:
        zc = -dome * 0.6 - top_t
        pr = [(0, zc + 0.05), (ri + 0.02, -dome - top_t + 0.05), (ri + 0.02, zb + 0.2), (ri - 0.25, zb - pad_proud),
              (0, zb - pad_proud)]
        out['black'] = revolve(pr, n)
        if resonator:
            rd = res_d or 0.45 * d
            out['brass'] = out['brass'] + revolve([(0, zb - pad_proud + 0.05), (rd / 2, zb - pad_proud + 0.05),
                                                   (rd / 2 - 0.2, zb - pad_proud - 0.35), (0, zb - pad_proud - 0.4)], n)
    return out


def cup_arm_stub(d, h, angle, length, w=3.0, t=1.6, z_off=None):
    """flat key-foot / arm root leaving a cup (same local frame as cup()): direction `angle` deg in the local xy plane
    (0 = local +x), from inside the wall to `length` beyond it, at depth z_off (default just under the crown).
    assumed: w 3.0, t 1.6."""
    R = d / 2; zc = -(z_off if z_off is not None else min(1.6, h * 0.4))
    a = math.radians(angle); u = np.array([math.cos(a), math.sin(a), 0.0])
    P = np.array([u * (R - 1.5) + [0, 0, zc], u * (R + length) + [0, 0, zc]])
    return sweep(P, sec_rrect(t, w, t * 0.45), up=[0, 0, 1.0], ends=('flat', 'round'))


def pearl_touch(d_pearl, d_bezel=None, bezel_h=1.2, riser_h=4.0, d_riser=None, dome=0.35, recess=0.15, n=SEG_CUP):
    """pearl key touch (local: origin = centre of the pearl's top face, +z out).
    d_pearl = visible white face diameter; d_bezel = brass bezel outer d (default d_pearl + 2.0, assumed);
    bezel_h = height of the bezel wall around the pearl; riser_h = brass cup/riser below the bezel down to the key
    arm (photo RH riser 4.0 +-0.8 from pearl rim to bezel bottom). dome: pearl face crown (+ convex, assumed 0.35);
    recess: pearl edge below the bezel top (assumed 0.15).
    -> {'pearl': face, 'brass': bezel + riser}."""
    Rp = d_pearl / 2; Rb = (d_bezel or d_pearl + 2.0) / 2; Rr = (d_riser or 2 * Rb * 0.72) / 2
    face = [(0, 0.0)] + [(x, -dome * (x / Rp) ** 2) for x in np.linspace(0, Rp, 12)[1:]] + [(Rp, -dome - 0.9), (0, -dome - 0.9)]
    pearl = revolve(face, n)
    zt = -dome + recess
    bz = [(Rp - 0.05, zt), (Rb - 0.35, zt), (Rb, zt - 0.35), (Rb, zt - bezel_h), (Rb - 0.6, zt - bezel_h - 0.5),
          (Rr, zt - bezel_h - 0.9), (Rr, zt - riser_h), (0, zt - riser_h), (0, -dome - 0.8), (Rp - 0.05, -dome - 0.8)]
    brass = revolve(bz, n)
    return {'pearl': pearl, 'brass': brass}


def post(s, theta, r_axis, d=3.2, ball=4.6, flange_d=None, flange_t=0.8, r_surf=None, normal=None,
         rod_dir=None, hole_d=None, neck=True, n=SEG_ROD):
    """pillar (post) built in the TUBE frame: flange foot hugging the tube, shaft, ball top whose centre is the rod
    axis point (s, theta, r_axis). assumed: shaft d 3.2, ball 4.6 (1.45 d), flange d 2.1 d x 0.8, neck collar.
    r_surf: tube surface radius at s (default rtube(s)); normal: post direction (tube frame, default radial).
    rod_dir + hole_d: drill a rod hole through the ball (only for separate prints; the rod usually fills it)."""
    r_surf = float(rtube(s)) if r_surf is None else r_surf
    fd = flange_d or 2.1 * d
    n_dir = radial(theta) if normal is None else _unit(normal)
    axis_pt = tube_pt(s, theta, r_axis)
    base = np.array([s, 0, 0]) + radial(theta) * (r_surf - 1.6)
    # local frame: z along the post, origin at the post foot below the surface
    L = float((axis_pt - base) @ n_dir)
    T = frame(base, n_dir, AXIS)
    loc = []
    loc.append(m3d.Manifold.cylinder(L, d / 2, d / 2, n))
    if neck:
        zn = L - ball * 0.42
        loc.append(revolve([(0, zn - 0.9), (d / 2 + 0.25, zn - 0.6), (d / 2 + 0.35, zn - 0.2), (d / 2, zn + 0.25), (0, zn + 0.25)], n))
    fl = revolve([(0, 0), (fd / 2, 0), (fd / 2, 1.6 + flange_t), (fd / 2 - 0.5, 1.6 + flange_t + 0.35),
                  (d / 2 + 0.6, 1.6 + flange_t + 0.55), (d / 2, 1.6 + flange_t + 1.4), (0, 1.6 + flange_t + 1.4)], n)
    M = place(m3d.Manifold.batch_boolean(loc, m3d.OpType.Add), T)
    flg = place(fl, T)
    # flange top follows the tube: clip it to the tube cylinder r_surf + flange_t (coaxial, local tube approximation)
    clip = m3d.Manifold.cylinder(4 * fd + 10, r_surf + flange_t, r_surf + flange_t, nseg(r_surf, 96, 256), True)
    clip = place(clip, frame([s, 0, 0], AXIS))
    collar = flg ^ place(m3d.Manifold.cylinder(1.6 + flange_t + 1.4, d / 2 + 0.6, d / 2 + 0.6, n), T)
    M = M + (flg ^ clip) + collar
    M = M + sphere(axis_pt, ball, SEG_BALL)
    if rod_dir is not None and hole_d:
        rd = _unit(rod_dir)
        M = M - cyl(axis_pt - rd * ball, axis_pt + rd * ball, hole_d, 32)
    return M


def rod(p0, p1, d=2.2, ends=('slot', 'round'), head_d=None, n=SEG_ROD):
    """hinge rod / screw between p0 and p1 (any frame). ends per side: 'flat', 'round' (hemisphere), 'slot' (domed
    screw head head_d = 1.35 d with a screw slot, assumed), 'point' (cone tip, length 1.2 d), 'ball' (1.3 d)."""
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    L = float(np.linalg.norm(p1 - p0)); T = frame_axis(p0, p1)
    M = m3d.Manifold.cylinder(L, d / 2, d / 2, n)
    hd = head_d or 1.35 * d
    for side, e in ((0, ends[0]), (1, ends[1])):
        z, sgn = (0.0, -1.0) if side == 0 else (L, 1.0)
        if e == 'round':
            M = M + m3d.Manifold.sphere(d / 2, n).translate([0, 0, z])
        elif e == 'ball':
            M = M + m3d.Manifold.sphere(0.65 * d, n).translate([0, 0, z])
        elif e == 'point':
            c = m3d.Manifold.cylinder(1.2 * d, d / 2, 0.08, n)
            M = M + (c if side == 1 else c.mirror([0, 0, 1])).translate([0, 0, z])
        elif e == 'slot':
            hh = 0.55 * hd
            prof = [(0, 0), (hd / 2, 0), (hd / 2, hh * 0.35), (hd / 2 * 0.75, hh * 0.85), (0, hh)]
            head = revolve(prof, n)
            head = head - m3d.Manifold.cube([hd * 1.2, 0.22 * hd, hh * 0.7], True).translate([0, 0, hh * 0.85])
            if side == 0:
                head = head.mirror([0, 0, 1])
            M = M + head.translate([0, 0, z])
    return place(M, T)


def hinge_tube(p0, p1, d=3.6, chamfer=0.35, d_in=None, n=SEG_ROD):
    """key hinge tube (sleeve around a rod) from p0 to p1, chamfered ends (assumed 0.35). d_in: hollow (for a
    separate print); default solid since the rod runs inside."""
    L = float(np.linalg.norm(np.asarray(p1, float) - np.asarray(p0, float))); R = d / 2; c = min(chamfer, L / 4, R / 3)
    ri = d_in / 2 if d_in else 0.0
    prof = [(ri, 0), (R - c, 0), (R, c), (R, L - c), (R - c, L), (ri, L)]
    return place(revolve(prof, n), frame_axis(p0, p1))


def roller(p0, p1, d=4.0, end_r=None, axle_d=None, n=SEG_ROD):
    """pinky-table roller from p0 to p1: black barrel (slight crown, rounded ends; assumed end round 0.4 d),
    optional brass axle stubs (axle_d) protruding 0.6 mm at both ends. -> {'black': ..., 'brass': ...}."""
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    L = float(np.linalg.norm(p1 - p0)); R = d / 2; er = end_r or min(0.4 * d, L / 3)
    prof = [(0, 0), (R - er, 0)]
    prof += [(R - er + er * math.sin(a), er - er * math.cos(a)) for a in np.linspace(0, np.pi / 2, 7)[1:]]
    prof += [(R * 1.02, L / 2)]
    prof += [(R - er + er * math.sin(a), L - er + er * math.cos(a)) for a in np.linspace(np.pi / 2, 0, 7)[:-1]]
    prof += [(R - er, L), (0, L)]
    out = {'black': place(revolve(prof, n), frame_axis(p0, p1))}
    if axle_d:
        u = (p1 - p0) / L
        out['brass'] = cyl(p0 - u * 0.6, p1 + u * 0.6, axle_d, 32)
    return out


def spring_wire(path, d=0.7, n=24):
    """needle / flat spring wire along a path (assumed d 0.7, blue steel -> 'black' or brass by the caller)."""
    return tube_sweep(path, d, n=n, ends='round')


def strap_ring(center, axis, d_out=15.6, wire=2.8, n=SEG_CUP):
    """strap ring (torus): centre, torus axis (normal of the ring plane), outer diameter, wire diameter
    (photo defaults: outer 15.6, inner 10.0, wire 2.8)."""
    R = d_out / 2 - wire / 2
    return place(torus(R, wire, n, 32), frame(center, axis))


def guard_wire(st_r_points, d=1.6, step=0.4, n=24):
    """guard wire / bumper bar at given tube coordinates [(s, theta, r), ...] (smooth through them), round ends."""
    return tube_sweep(tube_path(st_r_points, step=step), d, n=n, ends='round')


def arm(points, w=3.0, t=1.6, up=None, taper=None, ends='round', step=0.4, smooth=True):
    """flat key arm through 3D points (tube frame): rounded-rect section w (across) x t (thickness).
    up: direction the THICKNESS follows (callable p -> vec, default radial at each point -> the flat side faces
    outward like a real key arm). taper: (start_scale, end_scale) of the width. assumed: w 3.0, t 1.6."""
    P = spline(points, step=step) if (smooth and len(points) > 2) else _poly_resample(points, step)
    if up is None:
        def up(p):
            v = np.array([0.0, p[1], p[2]]); nv = np.linalg.norm(v)
            return v / nv if nv > 1e-9 else np.array([0, 0, 1.0])
    sc = None
    if taper is not None:
        sw = np.linspace(taper[0], taper[1], len(P)); sc = np.c_[sw, np.ones(len(P))]
    return sweep(P, sec_rrect(w, t, t * 0.45), up=up, up_mode='follow', scale=sc, ends=ends, end_len=t / 2)


def _poly_resample(points, step):
    P = np.asarray(points, float)
    L = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    t = np.unique(np.r_[np.linspace(0, L[-1], max(2, int(L[-1] / step) + 1)), L])
    return np.c_[[np.interp(t, L, P[:, j]) for j in range(3)]].T


def plate(outline, t=1.2, round_top=0.5, dish=0.0, round_bottom=0.0, corner_r=None):
    """flat touch plate / spatula / tab: outline (x, y) in its local plane, thickness t along +z (bottom at
    z = -t, top face at z = 0, so (0, 0, 0) is on the outer face like a yaml disc). dish > 0 = finger dish."""
    M = extrude(outline, t, round_top=round_top, round_bottom=round_bottom, dish=dish, corner_r=corner_r)
    return M.translate([0, 0, -t])


# ------------------------------------------------------------------------------------------------ union / clean / io
def union(ms):
    ms = [m for m in ms if m is not None and not m.is_empty()]
    if not ms:
        return m3d.Manifold()
    return m3d.Manifold.batch_boolean(ms, m3d.OpType.Add)


def clean(M, min_vol=0.05):
    """drop components below min_vol mm3 (boolean slivers)."""
    if M.is_empty():
        return M
    comps = [c for c in M.decompose() if c.volume() > min_vol]
    return m3d.Manifold.compose(comps) if comps else m3d.Manifold()


def check(M):
    """-> dict(status, watertight, volume_mm3, n_components, genus, tri)."""
    tm = to_trimesh(M) if not M.is_empty() else None
    return dict(status=str(M.status()), watertight=bool(tm is not None and tm.is_watertight),
                volume_mm3=round(float(M.volume()), 3), n_components=len(M.decompose()) if not M.is_empty() else 0,
                genus=int(M.genus()), tri=int(M.num_tri()))


def export(M, path, frame='tube'):
    """write a Manifold as STL (global frame unless frame='global' says it already is; frame='tube' converts)."""
    if frame == 'tube':
        M = to_global(M)
    tm = to_trimesh(M)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tm.export(str(path))
    return tm


def materials_disjoint(mats):
    """{material: Manifold} -> brass minus pearl minus black (pearl/black win where they overlap brass)."""
    out = dict(mats)
    if 'brass' in out:
        for m in ('pearl', 'black'):
            if m in out and not out[m].is_empty():
                out['brass'] = out['brass'] - out[m]
        out['brass'] = clean(out['brass'])
    return out


class Group:
    """collect the parts of one group and write own/groups/<group>/{brass,pearl,black}.stl + parts.json.

        G = kit.Group('thumb_strap')
        G.add('thumb_hook', {'brass': M}, provenance={'s': 'measured 138.5 (owner ruler)', 'width': 'photo 17.0 +-1.5'},
              catalogue_id='thumb_hook', notes='...')
        G.save()            # global-frame STLs, parts.json with per-part provenance and checks
    Parts are given in the TUBE frame."""

    def __init__(self, name, out_root=None):
        self.name = name
        self.out = Path(out_root or GROUPS_OUT) / name
        self.parts = []
        self.mats = {m: [] for m in MATERIALS}

    def add(self, pid, mats, provenance, catalogue_id=None, notes='', kind=None):
        if isinstance(mats, m3d.Manifold):
            mats = {'brass': mats}
        info = dict(id=pid, catalogue_id=catalogue_id or pid, kind=kind, provenance=provenance, notes=notes,
                    materials={})
        for m, M in mats.items():
            if m not in MATERIALS:
                raise ValueError(m)
            if M is None or M.is_empty():
                continue
            self.mats[m].append(M)
            info['materials'][m] = check(M)
        self.parts.append(info)
        return info

    def save(self):
        self.out.mkdir(parents=True, exist_ok=True)
        U = {m: clean(union(v)) for m, v in self.mats.items() if v}
        U = materials_disjoint(U)
        summary = {}
        for m, M in U.items():
            if M.is_empty():
                continue
            tm = export(M, self.out / f'{m}.stl')
            summary[m] = dict(check(M), watertight_stl=bool(tm.is_watertight))
        doc = dict(group=self.name, frame='STL: GLOBAL (Y up along the EMEO, tube axis x=z=0); parts built in the '
                                         'tube frame (s from the gold ring start, real mm)',
                   provenance_rule='own procedural geometry only; no YAS-280-derived input', materials=summary,
                   parts=self.parts)
        (self.out / 'parts.json').write_text(json.dumps(doc, indent=1, default=float))
        return doc


# ------------------------------------------------------------------------------------------------ self-test
def selftest(out_dir=None, verbose=True):
    """build one of each part, check that each is a watertight 2-manifold; optionally export them (tube frame
    placements near the thumb hook) to out_dir/selftest.stl. -> {name: check dict}."""
    res = {}
    parts = {}
    c = cup(30.0, 5.5, resonator=True)
    parts['cup.brass'], parts['cup.black'] = c['brass'], c['black']
    parts['cup_arm_stub'] = cup_arm_stub(30.0, 5.5, 90, 8)
    p = pearl_touch(15.0, 17.1)
    parts['pearl.pearl'], parts['pearl.brass'] = p['pearl'], p['brass']
    parts['post'] = post(60.0, 180.0, 30.0, rod_dir=[1, 0, 0], hole_d=2.2)
    parts['rod_slot_point'] = rod([0, 0, 0], [0, 0, 60], 2.2, ends=('slot', 'point'))
    parts['rod_round_ball'] = rod([0, 0, 0], [10, 5, 60], 2.2, ends=('round', 'ball'))
    parts['hinge_tube'] = hinge_tube([0, 0, 0], [40, 0, 0], 3.6)
    r = roller([0, 0, 0], [0, 15, 0], 4.0, axle_d=1.4)
    parts['roller.black'], parts['roller.brass'] = r['black'], r['brass']
    parts['spring_wire'] = spring_wire(spline([[0, 0, 0], [10, 3, 1], [20, 0, 4]]), 0.7)
    parts['strap_ring'] = strap_ring([0, 0, 0], [0, 1, 0])
    parts['revolve'] = revolve([(0, 0), (5, 0), (5, 2), (3, 4), (0, 4)])
    parts['sweep_rrect'] = sweep(spline([[0, 0, 0], [20, 10, 0], [40, 0, 5]]), sec_rrect(4, 1.6), ends='round')
    parts['sweep_taper_flat'] = sweep(np.array([[0, 0, 0.0], [0, 0, 20]]), sec_ellipse(3, 1.5), scale=[1.0, 0.5], ends='flat')
    parts['extrude_dish'] = extrude([(0, 0), (20, 0), (22, 8), (2, 10)], 1.5, round_top=0.5, dish=0.4)
    parts['plate_domed'] = plate([(0, 0), (12, 0), (12, 8), (0, 8)], 1.2, dish=-0.3)
    parts['arm_tube'] = arm([surf_pt(80, 200, 3), surf_pt(90, 215, 6), surf_pt(100, 225, 10)], 3.0, 1.6)
    parts['guard_wire'] = guard_wire([(100, 100, 30), (120, 110, 31), (140, 100, 30)], 1.6)
    flat = extrude([(-10, -8), (10, -8), (10, 8), (-10, 8)], 1.0, round_top=0.4)
    parts['bend_to_tube'] = bend_to_tube(flat, 120.0, 20.0, 22.5)
    for k, M in parts.items():
        res[k] = check(M)
        ok = res[k]['status'] == 'Error.NoError' and res[k]['watertight'] and res[k]['volume_mm3'] > 0
        res[k]['ok'] = ok
        if verbose:
            print(f"{k:18s} {'OK ' if ok else 'BAD'} {res[k]}")
    if out_dir:
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        allm = [M.translate([0, 0, 0]) for M in parts.values()]
        tm = trimesh.util.concatenate([to_trimesh(M) for M in allm])
        tm.export(str(Path(out_dir) / 'selftest_parts.stl'))
    return res


if __name__ == '__main__':
    r = selftest(OWN / 'selftest')
    bad = [k for k, v in r.items() if not v['ok']]
    print('selftest:', 'all OK' if not bad else f'FAILED {bad}')
    sys.exit(1 if bad else 0)
