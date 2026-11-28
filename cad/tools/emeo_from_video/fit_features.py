"""Fit groups of EMEO model features (key cups, pearls, rods, posts, arms ...) to the spin video.

    cd cad
    PY=.venv/bin/python; M=tools.emeo_from_video.fit_features
    $PY -m $M groups                                        # group lists, checked against the yaml
    $PY -m $M score --group all --out baseline.json         # metrics per group (current yaml)
    $PY -m $M score --group rh --overrides ov.json          # ... with overrides applied in memory
    $PY -m $M optimize --group rh --params cup_rh1.s,cup_rh1.theta --method nelder-mead --out fit_rh.json
    $PY -m $M render --group rh --frames auto --out overlays/   # 4 frames: video | misfit | model render
    $PY -m $M apply --overrides fit_rh.json --out /some/copy/emeo_model.yaml   # never the original

The yaml (cad/components/emeo_model.yaml) is NEVER written by score / optimize / render. Overrides live in json and
are applied to an in-memory copy; `apply` writes them into a COPY (refuses the original path unless
--allow-original, which only the merge step should use).

OVERRIDES json: a list (or a dict with key "overrides", e.g. an optimize result) of
    {"feature_id" | "post_id" | "shared_id": ID, "path": "s" | "from.dr" | "line.0.1" | "size.2" | ..., "value": x}
  - path is dotted, integers index lists. The value is unscaled (reference-scale mm / deg, like the yaml).
  - A value dict {measured/video/assumed} gets the override in its `video` slot (`source` key of the override
    entry can say otherwise), so it wins over video/assumed but never over a measured value. A plain number is
    replaced in place. Missing keys are created as {video: x}.
  - MEASURED VALUES ARE NEVER CHANGED: an override whose target is measured (own measured value, list element
    with a measured value, plain number in an entry whose confidence is measured, or a field fed by a measured
    `shared:` group) is refused with a warning and has no effect.
  - shared_id: the override sets the group's `field` (path may be omitted or equal the field) on every member
    that has no own measured value - one diameter / stand-off for a whole stack while fitting.

SCORING (score / optimize): the model is rebuilt from primitives (emeo_model.Ctx / build_feature, reference scale
k = 1 like emeo_model.validate) and every part (body, each post, each feature) is rasterised separately with the
calibrated gold-revolution camera (primitives.Camera); the silhouette is the OR of the parts. Parts whose mesh did
not change are not rasterised again (hash cache), so one evaluation only redraws what the parameters move.
Frames: the calib.json `use` frames (gold revolution, 110 frames), every --stride'th (default 4 -> 28 frames).
Regions, both fixed when the scorer is created (so values stay comparable during an optimisation):
  window = image columns covered by the group's parts in any selected frame +- --margin px, all rows
  focus  = window AND the group's silhouette (at the start state) dilated by --focus px
Metrics per region, pooled over the frames: iou, precision, recall, and the edge term: model contour pixels ->
distance to the mask contour (m2v) and mask contour -> model contour (v2m), each truncated at --trunc px; chamfer =
mean of the two. Pixels are full-resolution video px (~0.28 mm at the axis at the caliper scale; px_mm below).
group_precision = fraction of the group's own silhouette pixels inside the mask (parts sticking out of the video).
loss (optimize) = (1 - iou) + --w-edge * chamfer_px on --objective (focus | window), + optional terms below.

OPTIONAL TERMS (reported when available, in the loss only with a weight > 0):
  3D:    cad/build/emeo_scan/overnight/recon/emeo_recon.ply -> one-sided distance from points sampled on the group's
         primitive surfaces to the recon surface, mm (mean / median / p90, per feature). The recon is taken in the
         reference OBJECT frame (recon/src/cams.py: x = s, tube axis at camera.json axis_y/axis_z, mm at 0.2968
         mm/px); a sidecar emeo_recon.json {"frame": "object" | "tube" | "global", "scale": "reference" |
         "active"} overrides that. --w3d weights the mean (real mm). Primitive surfaces hidden inside the union
         (stems in the tube, overlaps) count too: the model against its own union gives mean ~1 mm, median ~0.3 mm,
         so read the median / per-part values, not 0 as the target.
  photo: cad/build/emeo_scan/overnight/photos/photo_score.py, if present: score(meshes_by_feature, feature_ids) ->
         dict (per-feature reprojection IoU / edge distance in the owner photos). Meshes are passed in the TUBE frame
         (x = s, y = r sin theta, z = r cos theta) in real mm (active scale k) unless the module defines
         MESH_FRAME = 'tube' | 'object' | 'global' and/or MESH_SCALE = 'active' | 'reference'. Errors are caught
         and reported, never fatal. --wphoto weights (1 - mean iou) if the result has a numeric 'iou' per feature
         or at top level.

OPTIMIZE: --params id.path,... ; bounds are DELTAS from the start value: defaults by field name (s/ds +-8 mm,
theta/dtheta +-10 deg, r/standoff/dr +-5 mm, d/size +-30 %, h/w/ball +-50 %, tilt/tilt_s/rot +-20 deg, line
elements s/theta/r as s/theta/r), or --bounds "cup_rh1.s=-4:4,cup_rh1.theta=-6:6". Methods: nelder-mead (scipy,
bounded, parameters normalised to their bound width) or coord (coordinate search with step halving). Output json:
before / after metrics, best values, and `overrides` = input overrides + the fitted ones (feed it to score,
render, apply or a further optimize).

GROUPS (below) partition every post and feature of the yaml; `groups` checks that. Shared entries are listed with
the group their members are in (stock sizes rod / post / ball / arm under rods).
"""
import argparse, copy, hashlib, importlib.util, json, math, sys, time
from pathlib import Path

import cv2
import numpy as np

from . import emeo_model as E
from .common import SCAN, FRAMES, MASKS, CALIB

OVERNIGHT = SCAN / 'overnight'
RECON_PLY = OVERNIGHT / 'recon' / 'emeo_recon.ply'
PHOTO_SCORE = OVERNIGHT / 'photos' / 'photo_score.py'
CACHE = OVERNIGHT / 'harness' / 'cache'
H, W = 480, 2048

# ------------------------------------------------------------------------------------- groups
_POSTS_RODS = ['p_a1', 'p_a2', 'p_gl1', 'p_gl2', 'p_gl3', 'p_tl1', 'p_tl2', 'p_tl3', 'p_tl4', 'p_ts1', 'p_ts2',
               'p_e1_1', 'p_e1_2', 'p_e2_1', 'p_e2_2', 'p_lu1', 'p_lu2', 'p_b1', 'p_b2', 'p_b3', 'p_c1', 'p_c2', 'p_c3', 'p_ls1', 'p_ls2']
GROUPS = {
    'low': dict(features=['bottom_cap', 'cup_bc1', 'cup_low1', 'cup_low2', 'cup_low3', 'cup_p1', 'rod_guard_low',
                          'spatula_low', 'spatula_low_arm', 'tab_bc1', 'arm_low2', 'arm_low3', 'usb_c_housing'],
                posts=[], shared=['std_low', 'd_low']),
    'rh': dict(features=['pearl_rh1', 'pearl_rh2', 'pearl_rh3', 'cup_rh1', 'cup_rh2', 'cup_rh3', 'cup_rh4',
                         'arm_rh1', 'arm_rh2', 'arm_rh3', 'cup_p2', 'thumb_rest', 'thumb_rest_screw'],
               posts=[], shared=['std_rh', 'd_rh_small']),
    'lh': dict(features=['pearl_lh1', 'pearl_lh2', 'pearl_lh3', 'pearl_lh4', 'cup_lh1', 'cup_lh2', 'cup_lh3',
                         'cup_lh4', 'arm_lh1', 'arm_lh2', 'arm_lh3', 'arm_lh4', 'fork_key', 'fork_key_arm',
                         'lever_lh_side', 'lever_lh_side_arm', 'lever_lh_side2', 'lever_lh_side2_arm', 'octave_touch'],
               posts=[], shared=['std_lh', 'd_lh', 'std_pearl_lh', 'd_pearl_small']),
    'upper': dict(features=['cup_ua', 'cup_ub', 'cup_uc', 'black_box', 'strap_ring'],
                  posts=['p_strap'], shared=['std_palm']),
    'rods': dict(features=['rod_a', 'rod_b', 'rod_c', 'rod_e1', 'rod_e2', 'rod_top_long', 'rod_top_short',
                           'rod_low_upper', 'rod_lh_side'],
                 posts=_POSTS_RODS, shared=['d_rod', 'd_post', 'd_ball', 'd_arm', 'd_pearl_big']),
}


def group_parts(name):
    g = GROUPS[name]
    return list(g['features']) + list(g['posts'])


def check_groups(P):
    """-> dict(missing=[ids in GROUPS not in the yaml], unassigned=[yaml ids in no group], duplicates=[...])."""
    feats = [e['id'] for e in P.get('features', [])]
    posts = [p['id'] for p in P.get('posts', []) or []]
    shared = [g['id'] for g in P.get('shared', []) or []]
    seen = {}
    for gname, g in GROUPS.items():
        for key in ('features', 'posts', 'shared'):
            for i in g[key]:
                seen.setdefault(i, []).append(gname)
    allid = set(feats) | set(posts) | set(shared)
    return dict(missing=sorted(i for i in seen if i not in allid),
                unassigned=sorted(i for i in allid if i not in seen),
                duplicates=sorted(i for i, v in seen.items() if len(v) > 1))


# ------------------------------------------------------------------------------------- overrides
def load_overrides(src):
    """path | list | dict(overrides=[...]) | None -> normalised list of {kind, id, path, value[, source]}."""
    if src is None:
        return []
    if isinstance(src, (str, Path)):
        src = json.loads(Path(src).read_text())
    if isinstance(src, dict):
        src = src.get('overrides', [])
    out = []
    for o in src:
        for kind in ('feature', 'post', 'shared'):
            if f'{kind}_id' in o:
                out.append(dict(kind=kind, id=o[f'{kind}_id'], path=str(o.get('path') or ''), value=o['value'],
                                **({'source': o['source']} if o.get('source') else {})))
                break
        else:
            if 'id' not in o:
                raise ValueError(f'override without feature_id / post_id / shared_id: {o}')
            out.append(dict(kind=None, id=o['id'], path=str(o.get('path') or ''), value=o['value'],
                            **({'source': o['source']} if o.get('source') else {})))
    return out


def dump_overrides(ovs):
    return [{f"{o['kind']}_id": o['id'], 'path': o['path'], 'value': o['value'],
             **({'source': o['source']} if o.get('source') else {})} for o in ovs]


def merge_overrides(base, new):
    """later entries replace earlier ones with the same (id, path)."""
    d = {}
    for o in list(base) + list(new):
        d[(o['id'], o['path'])] = o
    return list(d.values())


def _index(P):
    return ({e['id']: e for e in P.get('features', [])}, {p['id']: p for p in P.get('posts', []) or []},
            {g['id']: g for g in P.get('shared', []) or []})


def _toks(path):
    return [int(t) if t.lstrip('-').isdigit() else t for t in path.split('.') if t != '']


def _measured_shared(P, eid, field):
    """id of a shared group with a measured value of `field` that has eid as a member, else None."""
    for g in P.get('shared', []) or []:
        if g.get('field') == field and eid in E._members(P, g.get('members')):
            v, s = E.resolve(g.get('value'), 'assumed')
            if v is not None and s == 'measured':
                return g['id']
    return None


def _set_path(P, entry, path, value, source='video'):
    """set `path` in yaml entry `entry` (in place). -> None on success, else the reason it was refused."""
    toks = _toks(path)
    if not toks:
        return 'empty path'
    if isinstance(toks[0], str) and len(toks) == 1:
        gid = _measured_shared(P, entry.get('id'), toks[0])
        if gid:
            return f'fed by measured shared group {gid}'
    node = entry
    for i, t in enumerate(toks):
        last = i == len(toks) - 1
        cur = node.get(t) if isinstance(node, dict) else (node[t] if isinstance(node, list) and -len(node) <= t < len(node) else None)
        if E.is_srcdict(cur):
            rest = toks[i + 1:]
            meas = cur.get('measured')
            if meas is not None:
                if not rest:
                    return 'measured value'
                if isinstance(meas, list) and isinstance(rest[0], int) and rest[0] < len(meas) and meas[rest[0]] is not None:
                    return 'measured list element'
                if not isinstance(meas, list):
                    return 'measured value'
            if not rest:
                cur[source] = value
                return None
            # effective video/assumed list (measured elements are not copied) -> edit a copy in the source slot
            eff, _ = E.resolve({k2: v2 for k2, v2 in cur.items() if k2 not in ('measured',) + E.SRC_EXTRA}, 'assumed')
            if not isinstance(eff, list):
                return 'no video/assumed list to edit'
            eff = copy.deepcopy(eff)
            tgt = eff
            for t2 in rest[:-1]:
                tgt = tgt[t2]
            tgt[rest[-1]] = value
            cur[source] = eff
            return None
        if last:
            if cur is not None and not isinstance(cur, (dict, list)) and E.entry_source(entry) == 'measured':
                return 'plain value in a measured entry'
            if isinstance(node, dict):
                node[t] = value if cur is not None else {source: value}
            else:
                node[t] = value
            return None
        if cur is None:
            if isinstance(node, dict):
                node[t] = {}
                cur = node[t]
            else:
                return f'no element {t} in {path}'
        node = cur
    return 'unreachable'


def apply_overrides(P, ovs, warn=True):
    """-> (deep copy of P with the overrides applied, list of refusals). P itself is not modified."""
    Q = copy.deepcopy(P)
    F, Po, S = _index(Q)
    bad = []
    for o in ovs:
        kind, i, path, v = o['kind'], o['id'], o['path'], o['value']
        src = o.get('source', 'video')
        if kind is None:
            kind = 'feature' if i in F else 'post' if i in Po else 'shared' if i in S else None
        if kind == 'shared':
            g = S.get(i)
            if g is None:
                bad.append((i, path, 'unknown shared id')); continue
            field = g['field']
            if path not in ('', 'value', field):
                bad.append((i, path, f'shared override path must be empty, value or {field}')); continue
            gv, gs = E.resolve(g.get('value'), 'assumed')
            if gv is not None and gs == 'measured':
                bad.append((i, path, 'shared group is measured')); continue
            for mid in sorted(E._members(Q, g.get('members'))):
                ent = F.get(mid) or Po.get(mid)
                if ent is None:
                    continue
                r = _set_path(Q, ent, field, v, src)
                if r:
                    bad.append((mid, field, r))
            continue
        ent = (F if kind == 'feature' else Po).get(i)
        if ent is None:
            bad.append((i, path, f'unknown {kind} id')); continue
        r = _set_path(Q, ent, path, v, src)
        if r:
            bad.append((i, path, r))
    if warn:
        for b in bad:
            print(f'override refused: {b[0]}.{b[1]}: {b[2]}', file=sys.stderr)
    return Q, bad


def get_value(P, ident, path):
    """effective (resolved, unscaled) value at id.path, as the builder would read it (None if absent)."""
    F, Po, S = _index(P)
    if ident in S:
        g = S[ident]
        for mid in sorted(E._members(P, g.get('members'))):
            ent = F.get(mid) or Po.get(mid)
            if ent is not None:
                v = get_value(P, mid, g['field'])
                if v is not None:
                    return v
        return None
    ent = F.get(ident) or Po.get(ident)
    if ent is None:
        raise KeyError(f'unknown id {ident}')
    node = ent
    for t in _toks(path):
        if E.is_srcdict(node):
            node, _ = E.resolve(node, 'assumed')
        if isinstance(node, dict):
            node = node.get(t)
        elif isinstance(node, list):
            node = node[t] if -len(node) <= t < len(node) else None
        else:
            return None
        if node is None:
            return None
    if E.is_srcdict(node):
        node, _ = E.resolve(node, 'assumed')
    return node


def kind_of(P, ident):
    F, Po, S = _index(P)
    return 'feature' if ident in F else 'post' if ident in Po else 'shared' if ident in S else None


# ------------------------------------------------------------------------------------- model parts
def build_parts(P):
    """-> ({part id: (V (n,3) float64 tube frame ref scale, F (m,3) int32)}, Ctx). part ids: 'body', posts, features."""
    ctx = E.Ctx(P, 1.0)
    out = {}

    def mesh(Ms):
        Vs, Fs, n = [], [], 0
        for M in Ms:
            if M.is_empty():
                continue
            mm = M.to_mesh()
            Vs.append(np.asarray(mm.vert_properties[:, :3], float)); Fs.append(np.asarray(mm.tri_verts, np.int32) + n)
            n += len(Vs[-1])
        if not Vs:
            return np.zeros((0, 3)), np.zeros((0, 3), np.int32)
        return np.vstack(Vs), np.vstack(Fs)

    out['body'] = mesh([E.lathe(ctx.profile, 160)])
    for pid, _, pm in E.iter_parts(P, ctx):
        out[pid] = mesh(pm.values())
    return out, ctx


def _hash(VF):
    V, F = VF
    h = hashlib.blake2b(digest_size=16)
    h.update(np.round(V, 4).astype(np.float32).tobytes()); h.update(F.tobytes())
    return h.hexdigest()


# ------------------------------------------------------------------------------------- video data
def use_frames(stride=1, frames=None):
    """calib `use` frames (gold revolution) every stride'th, or an explicit list (must be gold frames 244-365)."""
    from .primitives import GOLD
    if frames:
        bad = [i for i in frames if i not in range(244, 366)]
        if bad:
            raise SystemExit(f'frames {bad}: only the gold revolution (244-365) shares the primitives.Camera pose')
        return list(frames)
    c = json.loads(CALIB.read_text())
    use = [f['i'] for f in c['frames'] if f.get('use') and f['i'] in GOLD]
    return use[::max(1, int(stride))]


_MASKS = {}


def mask(i):
    if i not in _MASKS:
        _MASKS[i] = cv2.imread(str(MASKS / f'm_{i:03d}.png'), cv2.IMREAD_GRAYSCALE) > 127
    return _MASKS[i]


def _edges(b):
    """contour pixels of a bool image (pixels of b with a 4-neighbour outside b; image border counts as inside)."""
    u = b.astype(np.uint8)
    return b & (cv2.erode(u, np.ones((3, 3), np.uint8), borderType=cv2.BORDER_CONSTANT, borderValue=1) == 0)


def _dt(edge):
    return cv2.distanceTransform((~edge).astype(np.uint8), cv2.DIST_L2, 3)


# ------------------------------------------------------------------------------------- scorer
class Scorer:
    """Silhouette scorer for one group (or all of the model with group='all').

    sc = Scorer(P, 'rh', stride=4); m = sc.evaluate(overrides)  -> metrics dict; sc.loss(m) -> float
    Everything is in full-resolution video px unless ds > 1 (then masks are area-downsampled, px values are still
    reported in full-resolution px)."""

    def __init__(self, P, group, overrides=(), stride=4, frames=None, ds=1, margin=40, focus=30, trunc=30,
                 objective='focus', w_edge=0.05, w3d=0.0, wphoto=0.0, recon=RECON_PLY, photo=PHOTO_SCORE):
        from .primitives import Camera, angle_of
        self.P0 = P; self.group = group; self.base_ovs = list(overrides)
        self.ds, self.margin, self.focus_px, self.trunc = int(ds), margin, focus, trunc
        self.objective, self.w_edge, self.w3d, self.wphoto = objective, w_edge, w3d, wphoto
        self.recon_path, self.photo_path = Path(recon), Path(photo)
        self.cam = Camera(); self.angle_of = angle_of
        self.frames = use_frames(stride, frames)
        self.angles = [angle_of(i) for i in self.frames]
        self.k = E.scale_factor(P)[0]
        self.px_mm = self.cam.s * self.k          # real mm per full-res px at the axis
        self.h, self.w = H // self.ds, W // self.ds
        self.cache = {}                           # part id -> (hash, [crop per frame])
        self.n_eval = 0
        Q, self.refused0 = apply_overrides(P, self.base_ovs)
        parts, _ = build_parts(Q)
        self.members = [p for p in parts if p != 'body'] if group == 'all' else \
            [p for p in group_parts(group) if p in parts]
        missing = [] if group == 'all' else [p for p in group_parts(group) if p not in parts]
        if missing:
            print(f'group {group}: not built (absent or skip): {missing}', file=sys.stderr)
        # masks (downsampled) for the frames
        M = []
        for i in self.frames:
            m = mask(i)
            if self.ds > 1:
                m = cv2.resize(m.astype(np.float32), (self.w, self.h), interpolation=cv2.INTER_AREA) > 0.5
            M.append(m)
        # window: columns of the group's parts over all frames
        if group == 'all':
            c0, c1 = 0, self.w
        else:
            xs = []
            for a in self.angles:
                for p in self.members:
                    V = parts[p][0]
                    if len(V):
                        q = self._px(V, a)
                        xs += [q[:, 0].min(), q[:, 0].max()]
            m = self.margin / self.ds
            c0 = int(max(0, math.floor(min(xs) - m))); c1 = int(min(self.w, math.ceil(max(xs) + m)))
        self.c0, self.c1 = c0, c1
        self.masks = [m[:, c0:c1] for m in M]
        self.mask_edge = [_edges(m) for m in self.masks]
        self.mask_dt = [_dt(e) for e in self.mask_edge]
        sil, gsil = self._compose(parts)
        if group == 'all':
            self.focus = [np.ones_like(m) for m in self.masks]
        else:
            r = max(1, int(round(self.focus_px / self.ds)))
            ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
            self.focus = [cv2.dilate(g.astype(np.uint8), ker) > 0 for g in gsil]
        self._recon = None; self._photo = None

    # ---- raster
    def _px(self, V, ang):
        """tube-frame vertices -> (downsampled) pixel coords."""
        q = self.cam.project(V + self.cam.ax, ang)
        return (q + 0.5) / self.ds - 0.5 if self.ds > 1 else q

    def _raster(self, VF, ang):
        """-> (y0, x0, bool crop) in window coords, or None."""
        V, F = VF
        if not len(F):
            return None
        q = self._px(V, ang); q[:, 0] -= self.c0
        x0 = max(0, int(math.floor(q[:, 0].min())) - 1); x1 = min(self.c1 - self.c0, int(math.ceil(q[:, 0].max())) + 2)
        y0 = max(0, int(math.floor(q[:, 1].min())) - 1); y1 = min(self.h, int(math.ceil(q[:, 1].max())) + 2)
        if x1 <= x0 or y1 <= y0:
            return None
        T = q[F] - [x0, y0]
        a = (T[:, 1, 0] - T[:, 0, 0]) * (T[:, 2, 1] - T[:, 0, 1]) - (T[:, 2, 0] - T[:, 0, 0]) * (T[:, 1, 1] - T[:, 0, 1])
        T = np.round(T[a > 1e-9] * 16).astype(np.int32)        # one orientation covers a closed mesh's projection
        img = np.zeros((y1 - y0, x1 - x0), np.uint8)
        for t in T:
            cv2.fillConvexPoly(img, t, 1, lineType=cv2.LINE_8, shift=4)
        return y0, x0, img.astype(bool)

    def _crops(self, pid, VF):
        h = _hash(VF)
        c = self.cache.get(pid)
        if c is None or c[0] != h:
            c = (h, [self._raster(VF, a) for a in self.angles])
            self.cache[pid] = c
        return c[1]

    def _compose(self, parts):
        n = len(self.frames); wv = self.c1 - self.c0
        sil = [np.zeros((self.h, wv), bool) for _ in range(n)]
        gsil = [np.zeros((self.h, wv), bool) for _ in range(n)]
        mem = set(self.members)
        for pid, VF in parts.items():
            crops = self._crops(pid, VF)
            for f, c in enumerate(crops):
                if c is None:
                    continue
                y0, x0, b = c
                sil[f][y0:y0 + b.shape[0], x0:x0 + b.shape[1]] |= b
                if pid in mem:
                    gsil[f][y0:y0 + b.shape[0], x0:x0 + b.shape[1]] |= b
        return sil, gsil

    # ---- metrics
    def silhouettes(self, overrides=()):
        Q, bad = apply_overrides(self.P0, merge_overrides(self.base_ovs, overrides), warn=False)
        parts, ctx = build_parts(Q)
        sil, gsil = self._compose(parts)
        return sil, gsil, parts, Q, bad

    def _region_metrics(self, sil, regions):
        acc = dict(i=0, u=0, r=0, m=0, m2v=0.0, nm2v=0, v2m=0.0, nv2m=0)
        per = []
        for f, (s, reg) in enumerate(zip(sil, regions)):
            mk = self.masks[f]
            s_r, m_r = s & reg, mk & reg
            i, u = int((s_r & m_r).sum()), int((s_r | m_r).sum())
            se = _edges(s)
            e_s = se & reg; e_m = self.mask_edge[f] & reg
            d1 = np.minimum(self.mask_dt[f][e_s], self.trunc / self.ds)
            d2 = np.minimum(_dt(se)[e_m], self.trunc / self.ds) if e_m.any() else np.zeros(0)
            acc['i'] += i; acc['u'] += u; acc['r'] += int(s_r.sum()); acc['m'] += int(m_r.sum())
            acc['m2v'] += float(d1.sum()); acc['nm2v'] += d1.size; acc['v2m'] += float(d2.sum()); acc['nv2m'] += d2.size
            per.append(round(i / max(1, u), 4))
        m2v = acc['m2v'] / max(1, acc['nm2v']) * self.ds; v2m = acc['v2m'] / max(1, acc['nv2m']) * self.ds
        return dict(iou=round(acc['i'] / max(1, acc['u']), 4), precision=round(acc['i'] / max(1, acc['r']), 4),
                    recall=round(acc['i'] / max(1, acc['m']), 4), m2v_px=round(m2v, 3), v2m_px=round(v2m, 3),
                    chamfer_px=round(0.5 * (m2v + v2m), 3), chamfer_mm=round(0.5 * (m2v + v2m) * self.px_mm, 3),
                    pixels=acc['u'] * self.ds * self.ds), per

    def evaluate(self, overrides=(), extra=True, per_frame=False):
        """metrics for the base overrides + `overrides`. extra: also the 3D / photo terms when their inputs exist."""
        t0 = time.time(); self.n_eval += 1
        try:
            sil, gsil, parts, Q, bad = self.silhouettes(overrides)
        except Exception as ex:                                   # invalid parameters (negative size, ...)
            return dict(error=f'{type(ex).__name__}: {ex}')
        win = [np.ones_like(m) for m in self.masks]
        mw, pw = self._region_metrics(sil, win)
        out = dict(window=mw)
        if self.group != 'all':
            mf, pf = self._region_metrics(sil, self.focus)
            out['focus'] = mf
            g = sum(int(x.sum()) for x in gsil); gi = sum(int((x & m).sum()) for x, m in zip(gsil, self.masks))
            out['group_precision'] = round(gi / max(1, g), 4); out['group_px'] = g * self.ds * self.ds
        if per_frame:
            out['per_frame_iou'] = dict(zip(map(str, self.frames), (pf if self.group != 'all' else pw)))
        if bad:
            out['refused'] = [list(b) for b in bad]
        if extra and self.group != 'all':
            r3 = self.recon_term(parts)
            if r3 is not None:
                out['recon3d'] = r3
            ph = self.photo_term(Q)
            if ph is not None:
                out['photo'] = ph
        out['seconds'] = round(time.time() - t0, 3)
        return out

    def loss(self, m):
        if 'error' in m:
            return 1e3
        r = m[self.objective] if self.objective in m else m['window']
        L = (1.0 - r['iou']) + self.w_edge * r['chamfer_px']
        if self.w3d > 0 and isinstance(m.get('recon3d'), dict) and 'mean_mm' in m['recon3d']:
            L += self.w3d * m['recon3d']['mean_mm']
        if self.wphoto > 0 and isinstance(m.get('photo'), dict):
            iou = _photo_iou(m['photo'])
            if iou is not None:
                L += self.wphoto * (1.0 - iou)
        return float(L)

    # ---- optional terms
    def recon_term(self, parts, n=3000):
        if not self.recon_path.exists():
            return None
        try:
            import trimesh
            from scipy.spatial import cKDTree
            if self._recon is None:
                tm = trimesh.load(self.recon_path, force='mesh')
                side = self.recon_path.with_suffix('.json')
                meta = json.loads(side.read_text()) if side.exists() else {}
                fr, sc = meta.get('frame', 'object'), meta.get('scale', 'reference')
                if len(getattr(tm, 'faces', [])):
                    pts = np.asarray(trimesh.sample.sample_surface(tm, 400000, seed=1)[0])
                else:
                    pts = np.asarray(tm.vertices)
                if sc == 'active':
                    pts = pts / self.k
                if fr == 'object':
                    pts = pts - self.cam.ax
                elif fr == 'global':
                    T = np.linalg.inv(E.tube_to_global(self.P0, 1.0))
                    pts = pts @ T[:3, :3].T + T[:3, 3]
                self._recon = (cKDTree(pts), fr, sc)
            tree = self._recon[0]
            per, allv = {}, []
            rng = np.random.default_rng(0)
            area = {}
            for p in self.members:
                V, F = parts[p]
                if len(F):
                    tri = V[F]
                    area[p] = (tri, 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1))
            total = sum(a.sum() for _, a in area.values()) or 1.0
            for p, (tri, ar) in area.items():
                m = int(np.clip(n * ar.sum() / total, 50, 4000))        # n points over the group, >= 50 per part
                idx = rng.choice(len(tri), size=m, p=ar / ar.sum())
                u = rng.random((len(idx), 2)); flip = u.sum(1) > 1; u[flip] = 1 - u[flip]
                q = tri[idx, 0] + u[:, :1] * (tri[idx, 1] - tri[idx, 0]) + u[:, 1:] * (tri[idx, 2] - tri[idx, 0])
                d = tree.query(q)[0] * self.k
                per[p] = round(float(d.mean()), 3); allv.append(d)
            d = np.concatenate(allv) if allv else np.zeros(1)
            return dict(mean_mm=round(float(d.mean()), 3), median_mm=round(float(np.median(d)), 3),
                        p90_mm=round(float(np.percentile(d, 90)), 3), per_part_mean_mm=per,
                        frame=self._recon[1], scale=self._recon[2])
        except Exception as ex:
            return dict(error=f'{type(ex).__name__}: {ex}')

    def photo_term(self, Q):
        if not self.photo_path.exists():
            return None
        try:
            import trimesh
            if self._photo is None:
                spec = importlib.util.spec_from_file_location('photo_score', self.photo_path)
                mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
                self._photo = mod
            mod = self._photo
            fr = getattr(mod, 'MESH_FRAME', 'tube'); sc = getattr(mod, 'MESH_SCALE', 'active')
            kk = self.k if sc == 'active' else 1.0
            parts, _ = build_parts_scaled(Q, kk)
            T = E.tube_to_global(Q, kk) if fr == 'global' else None
            meshes = {}
            for p in self.members:
                V, F = parts[p]
                if not len(F):
                    continue
                V = V.copy()
                if fr == 'object':
                    V = V + self.cam.ax * kk
                elif fr == 'global':
                    V = V @ T[:3, :3].T + T[:3, 3]
                meshes[p] = trimesh.Trimesh(V, F, process=False)
            res = mod.score(meshes, list(meshes))
            return json.loads(json.dumps(res, default=lambda o: o.tolist() if hasattr(o, 'tolist') else str(o)))
        except Exception as ex:
            return dict(error=f'{type(ex).__name__}: {ex}')


def build_parts_scaled(P, k):
    """build_parts at scale k (real mm for k = active scale factor) - for the photo term."""
    ctx = E.Ctx(P, k)
    out = {}
    for pid, _, pm in E.iter_parts(P, ctx):
        Vs, Fs, n = [], [], 0
        for M in pm.values():
            if M.is_empty():
                continue
            mm = M.to_mesh()
            Vs.append(np.asarray(mm.vert_properties[:, :3], float)); Fs.append(np.asarray(mm.tri_verts, np.int32) + n)
            n += len(Vs[-1])
        out[pid] = (np.vstack(Vs), np.vstack(Fs)) if Vs else (np.zeros((0, 3)), np.zeros((0, 3), np.int32))
    return out, ctx


def _photo_iou(ph):
    if isinstance(ph.get('iou'), (int, float)):
        return float(ph['iou'])
    vals = [v['iou'] for v in ph.values() if isinstance(v, dict) and isinstance(v.get('iou'), (int, float))]
    return float(np.mean(vals)) if vals else None


# ------------------------------------------------------------------------------------- optimise
_PCT = {'d': 0.3, 'size': 0.3, 'h': 0.5, 'w': 0.5, 'ball': 0.5}
_ABS = {'s': 8, 'ds': 8, 's0': 8, 's1': 8, 'ends': 10, 'theta': 10, 'dtheta': 10, 'theta0': 10, 'theta1': 10,
        'r': 5, 'standoff': 5, 'dr': 5, 'r0': 5, 'r1': 5, 'tilt': 20, 'tilt_s': 20, 'rot': 20}


def default_bounds(P, ident, path, v0):
    toks = _toks(path)
    if kind_of(P, ident) == 'shared' and not [t for t in toks if isinstance(t, str)]:
        toks = [_index(P)[2][ident]['field']] + toks
    names = [t for t in toks if isinstance(t, str)]
    leaf = names[-1] if names else ''
    if leaf == 'line' and isinstance(toks[-1], int):
        leaf = ('s', 'theta', 'r')[toks[-1]] if toks[-1] < 3 else 's'
    if leaf == 'under' and isinstance(toks[-1], int):
        leaf = ('d', 'h')[toks[-1]] if toks[-1] < 2 else 'd'
    if leaf in _PCT:
        b = max(1.0, abs(v0) * _PCT[leaf])
    else:
        b = _ABS.get(leaf, 5.0)
    return -b, b


def parse_params(P, spec):
    out = []
    for p in [x.strip() for x in spec.split(',') if x.strip()]:
        ident, _, path = p.partition('.')
        k = kind_of(P, ident)
        if k is None:
            raise SystemExit(f'--params {p}: unknown id {ident}')
        if k == 'shared' and not path:
            path = _index(P)[2][ident]['field']
        out.append((ident, path, k))
    return out


def parse_bounds(spec):
    out = {}
    for b in [x.strip() for x in (spec or '').split(',') if x.strip()]:
        key, _, rng = b.partition('=')
        lo, _, hi = rng.rpartition(':') if rng.count(':') == 1 else (None, None, None)
        if lo is None:
            raise SystemExit(f'--bounds {b}: use id.path=lo:hi (deltas from the start value)')
        out[key.strip()] = (float(lo), float(hi))
    return out


def optimize(sc, params, bounds, method='nelder-mead', maxfev=120, log=None):
    """params [(id, path, kind)]; bounds {id.path: (dlo, dhi)} -> result dict."""
    from scipy.optimize import minimize
    Q, _ = apply_overrides(sc.P0, sc.base_ovs, warn=False)
    x0 = []
    for ident, path, k in params:
        v = get_value(Q, ident, path)
        if not isinstance(v, (int, float)):
            raise SystemExit(f'{ident}.{path}: start value {v!r} is not a number (nothing to optimise)')
        x0.append(float(v))
    x0 = np.array(x0)
    lo, hi = [], []
    for (ident, path, k), v in zip(params, x0):
        dl, dh = bounds.get(f'{ident}.{path}') or (bounds.get(ident) if k == 'shared' else None) or \
            default_bounds(Q, ident, path, v)
        lo.append(v + dl); hi.append(v + dh)
    lo, hi = np.array(lo), np.array(hi)
    span = np.maximum(hi - lo, 1e-6)

    def ovs_of(x):
        return [dict(kind=k, id=i, path=p, value=round(float(v), 4)) for (i, p, k), v in zip(params, x)]

    hist = []
    best = dict(f=np.inf, x=x0.copy(), m=None)

    def f(x):
        x = np.clip(x, lo, hi)
        m = sc.evaluate(ovs_of(x), extra=bool(sc.w3d or sc.wphoto))
        L = sc.loss(m)
        hist.append((round(L, 5), [round(float(v), 3) for v in x]))
        if L < best['f']:
            best.update(f=L, x=x.copy(), m=m)
        if log:
            print(f'eval {len(hist):4d}  loss {L:.5f}  ' + ' '.join(f'{v:.3f}' for v in x), file=log, flush=True)
        return L

    t0 = time.time()
    before = sc.evaluate([], extra=True, per_frame=True)
    L0 = f(x0)
    if method == 'nelder-mead':
        z0 = (x0 - lo) / span
        n = len(x0)
        simplex = [z0] + [z0 + np.eye(n)[j] * (0.25 if z0[j] < 0.75 else -0.25) for j in range(n)]
        minimize(lambda z: f(lo + np.clip(z, 0, 1) * span), z0, method='Nelder-Mead',
                 bounds=[(0, 1)] * n, options=dict(maxfev=maxfev, xatol=0.01, fatol=1e-4,
                                                   initial_simplex=np.array(simplex)))
    elif method == 'coord':
        step = span / 4; x = x0.copy(); fx = L0
        while len(hist) < maxfev and np.any(step > span / 64):
            improved = False
            for j in range(len(x)):
                for sgn in (1, -1):
                    if len(hist) >= maxfev:
                        break
                    y = x.copy(); y[j] = np.clip(y[j] + sgn * step[j], lo[j], hi[j])
                    if y[j] == x[j]:
                        continue
                    fy = f(y)
                    if fy < fx - 1e-6:
                        x, fx, improved = y, fy, True
                        break
            if not improved:
                step = step / 2
    else:
        raise SystemExit(f'unknown method {method}')
    after = sc.evaluate(ovs_of(best['x']), extra=True, per_frame=True)
    fitted = ovs_of(best['x'])
    return dict(group=sc.group, method=method, frames=sc.frames, objective=sc.objective, w_edge=sc.w_edge,
                w3d=sc.w3d, wphoto=sc.wphoto,
                params=[f'{i}.{p}' for i, p, _ in params], start=x0.round(4).tolist(),
                bounds=[[round(a, 4), round(b, 4)] for a, b in zip(lo, hi)],
                best=best['x'].round(4).tolist(), loss_before=round(L0, 5), loss_after=round(best['f'], 5),
                at_bound=[bool(abs(v - a) < 1e-3 * s or abs(v - b) < 1e-3 * s) for v, a, b, s in zip(best['x'], lo, hi, span)],
                n_evals=len(hist), seconds=round(time.time() - t0, 1), sec_per_eval=round((time.time() - t0) / max(1, len(hist) + 2), 3),
                before=before, after=after, history=hist,
                overrides=dump_overrides(merge_overrides(sc.base_ovs, fitted)),
                fitted_overrides=dump_overrides(fitted))


# ------------------------------------------------------------------------------------- overlays
def auto_frames(P, group, n=4):
    """n gold frames spread over the turn, the first where the group's mean theta faces the camera."""
    from .primitives import angle_of
    Q = P
    ctx = build_parts(Q)[1]
    th = [v['theta'] for pid, v in ctx.res.items() if pid in group_parts(group) and v.get('theta') is not None]
    if not th:
        th = [a[1] for pid, v in ctx.res.items() if pid in group_parts(group) for a in [v['anchor']]]
    t = math.degrees(math.atan2(np.mean(np.sin(np.radians(th))), np.mean(np.cos(np.radians(th))))) % 360 if th else 0
    use = use_frames(1)
    out = []
    for j in range(n):
        A = (t + 360.0 * j / n) % 360
        i = min(use, key=lambda f: abs(((angle_of(f) - A + 180) % 360) - 180))
        if i not in out:
            out.append(i)
    return out


def render_overlays(P, group, frames, out_dir, overrides=(), margin=40):
    """per frame one PNG: video crop (model outline red, group outline yellow) | misfit (white = both, red = model
    only, blue = video only, yellow = group outline) | shaded model render. -> list of paths."""
    sc = Scorer(P, group, overrides, frames=frames, ds=1, margin=margin)
    sil, gsil, parts, Q, _ = sc.silhouettes()
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    pm = E.build_tube_frame(Q, 1.0)
    mats = {}
    for m, M in pm.items():
        if not M.is_empty():
            tm = E.to_trimesh(M); tm.vertices = tm.vertices + sc.cam.ax; mats[m] = tm
    paths = []
    per = sc.evaluate([], extra=False, per_frame=True)
    for f, i in enumerate(sc.frames):
        a = sc.angles[f]
        fr = cv2.imread(str(FRAMES / f'f_{i:03d}.png'))[:, sc.c0:sc.c1].copy()
        s, g, m = sil[f], gsil[f], sc.masks[f]
        ov = fr.copy()
        cs, _ = cv2.findContours(s.astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        cg, _ = cv2.findContours(g.astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(ov, cs, -1, (0, 0, 255), 1); cv2.drawContours(ov, cg, -1, (0, 255, 255), 1)
        mis = np.full(fr.shape, 27, np.uint8)
        mis[s & m] = (200, 200, 200); mis[s & ~m] = (40, 40, 230); mis[~s & m] = (230, 120, 30)
        fc, _ = cv2.findContours(sc.focus[f].astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        cv2.drawContours(mis, fc, -1, (90, 90, 90), 1)
        cv2.drawContours(mis, cg, -1, (0, 255, 255), 1)
        rd = E.render(sc.cam, mats, a)[:, sc.c0:sc.c1].copy()
        lab = lambda im, txt: cv2.putText(im, txt, (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
        lab(ov, f'f{i} {a:.0f} deg  video, model outline red, group {group} yellow')
        lab(mis, f'misfit: white both, red model only, blue video only; grey = focus band; focus IoU {per["per_frame_iou"][str(i)]:.3f}')
        lab(rd, 'model render')
        sheet = np.vstack([ov, mis, rd])
        if sheet.shape[1] < 420:
            sheet = cv2.copyMakeBorder(sheet, 0, 0, 0, 420 - sheet.shape[1], cv2.BORDER_CONSTANT, value=(27, 27, 27))
        p = out_dir / f'{group}_f{i:03d}.png'
        cv2.imwrite(str(p), sheet); paths.append(p)
    return paths


# ------------------------------------------------------------------------------------- cli
def _common(ap):
    ap.add_argument('--yaml', default=str(E.YAML))
    ap.add_argument('--overrides', default=None, help='overrides json (list, or a dict with "overrides")')
    ap.add_argument('--stride', type=int, default=4, help='every n-th calib `use` frame (default 4 -> 28 frames)')
    ap.add_argument('--frames', default=None, help='explicit gold frame list "256,290,330" (overrides --stride)')
    ap.add_argument('--ds', type=int, default=1, help='downsample factor for masks / raster (default 1)')
    ap.add_argument('--margin', type=float, default=40, help='window margin, px (default 40)')
    ap.add_argument('--focus', type=float, default=30, help='focus band radius around the group, px (default 30)')
    ap.add_argument('--trunc', type=float, default=30, help='edge distance truncation, px (default 30)')


def _nudge(sc):
    """override moving the first group member that has a numeric s by 0.5 mm (timing of a real evaluation)."""
    Q, _ = apply_overrides(sc.P0, sc.base_ovs, warn=False)
    for p in sc.members:
        v = get_value(Q, p, 's')
        if isinstance(v, (int, float)):
            return [dict(kind=None, id=p, path='s', value=float(v) + 0.5)]
    return []


def _frames_arg(s):
    return [int(x) for x in s.split(',')] if s and s != 'auto' else None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    g = sub.add_parser('groups', help='print the groups and check them against the yaml')
    g.add_argument('--yaml', default=str(E.YAML))
    s = sub.add_parser('score', help='metrics for one group or all groups'); _common(s)
    s.add_argument('--group', default='all', help='group name, "all" (every group) or "model" (whole image)')
    s.add_argument('--out', default=None)
    s.add_argument('--per-frame', action='store_true')
    o = sub.add_parser('optimize', help='fit parameters of a group'); _common(o)
    o.add_argument('--group', required=True)
    o.add_argument('--params', required=True, help='comma list id.path (shared ids: just the id)')
    o.add_argument('--bounds', default=None, help='"id.path=lo:hi,..." deltas from the start value')
    o.add_argument('--method', default='nelder-mead', choices=['nelder-mead', 'coord'])
    o.add_argument('--maxfev', type=int, default=120)
    o.add_argument('--objective', default='focus', choices=['focus', 'window'])
    o.add_argument('--w-edge', type=float, default=0.05, help='weight of chamfer_px in the loss (default 0.05)')
    o.add_argument('--w3d', type=float, default=0.0, help='weight of the recon 3D mean distance (mm)')
    o.add_argument('--wphoto', type=float, default=0.0, help='weight of (1 - photo iou)')
    o.add_argument('--out', required=True)
    r = sub.add_parser('render', help='overlay PNGs for inspection'); _common(r)
    r.add_argument('--group', required=True)
    r.add_argument('--out', required=True, help='output directory')
    a = sub.add_parser('apply', help='write overrides into a COPY of the yaml')
    a.add_argument('--yaml', default=str(E.YAML))
    a.add_argument('--overrides', required=True)
    a.add_argument('--out', required=True)
    a.add_argument('--allow-original', action='store_true', help='allow --out to be the source yaml (merge step only)')
    A = ap.parse_args(argv)
    P = E.load(A.yaml)

    if A.cmd == 'groups':
        for n, gr in GROUPS.items():
            print(f'{n:6s} features: {", ".join(gr["features"])}')
            if gr['posts']:
                print(f'       posts: {", ".join(gr["posts"])}')
            print(f'       shared: {", ".join(gr["shared"])}')
        chk = check_groups(P)
        print(json.dumps(chk))
        return 0 if not any(chk.values()) else 1

    if A.cmd == 'apply':
        out = Path(A.out).resolve()
        if out == Path(A.yaml).resolve() and not A.allow_original:
            raise SystemExit('refusing to overwrite the source yaml (write a copy, or --allow-original in the merge step)')
        Q, bad = apply_overrides(P, load_overrides(A.overrides))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(E.dumps(Q, E.header_of(A.yaml)))
        print(f'wrote {out} ({len(load_overrides(A.overrides)) - len(bad)} overrides applied, {len(bad)} refused)')
        return 0

    ovs = load_overrides(A.overrides)
    kw = dict(stride=A.stride, frames=_frames_arg(A.frames), ds=A.ds, margin=A.margin, focus=A.focus, trunc=A.trunc)

    if A.cmd == 'score':
        names = list(GROUPS) if A.group == 'all' else [A.group]
        res = dict(yaml=A.yaml, overrides=A.overrides, groups={})
        chk = check_groups(P)
        if any(chk.values()):
            res['group_check'] = chk
        t0 = time.time()
        whole = Scorer(P, 'all', ovs, **kw)
        res['model'] = whole.evaluate([], per_frame=A.per_frame)
        res['frames'] = whole.frames; res['px_mm'] = round(whole.px_mm, 4)
        if A.group != 'model':
            for n in names:
                sc = Scorer(P, n, ovs, **kw)
                t1 = time.time(); m = sc.evaluate([], extra=True, per_frame=A.per_frame)
                m['window_px'] = [sc.c0 * sc.ds, sc.c1 * sc.ds]
                t2 = time.time(); sc.evaluate(_nudge(sc), extra=False)       # one parameter moved: a re-raster
                m['seconds_first'] = round(t2 - t1, 3); m['seconds_repeat'] = round(time.time() - t2, 3)
                res['groups'][n] = m
                f, w = m.get('focus', {}), m['window']
                print(f'{n:6s} focus IoU {f.get("iou")} P {f.get("precision")} R {f.get("recall")} chamfer {f.get("chamfer_px")} px | '
                      f'window IoU {w["iou"]} chamfer {w["chamfer_px"]} px | group_precision {m.get("group_precision")} '
                      f'| eval {m["seconds_repeat"]} s')
        res['seconds'] = round(time.time() - t0, 1)
        print(json.dumps(res['model']['window']))
        if A.out:
            Path(A.out).parent.mkdir(parents=True, exist_ok=True)
            Path(A.out).write_text(json.dumps(res, indent=1))
        return 0

    if A.cmd == 'optimize':
        if A.group not in GROUPS:
            raise SystemExit(f'unknown group {A.group}: {list(GROUPS)}')
        sc = Scorer(P, A.group, ovs, objective=A.objective, w_edge=A.w_edge, w3d=A.w3d, wphoto=A.wphoto, **kw)
        params = parse_params(P, A.params)
        res = optimize(sc, params, parse_bounds(A.bounds), A.method, A.maxfev, log=sys.stdout)
        Path(A.out).parent.mkdir(parents=True, exist_ok=True)
        Path(A.out).write_text(json.dumps(res, indent=1))
        b, a = res['before'], res['after']
        print(f'loss {res["loss_before"]} -> {res["loss_after"]} ({res["n_evals"]} evals, {res["seconds"]} s)')
        for reg in ('focus', 'window'):
            print(f'{reg:6s} IoU {b[reg]["iou"]} -> {a[reg]["iou"]}, chamfer {b[reg]["chamfer_px"]} -> {a[reg]["chamfer_px"]} px')
        print('best:', dict(zip(res['params'], res['best'])), 'at bound:', res['at_bound'])
        return 0

    if A.cmd == 'render':
        if A.group not in GROUPS:
            raise SystemExit(f'unknown group {A.group}: {list(GROUPS)}')
        fr = _frames_arg(A.frames) or auto_frames(apply_overrides(P, ovs)[0], A.group)
        for p in render_overlays(P, A.group, fr, A.out, ovs, margin=A.margin):
            print(p)
        return 0


if __name__ == '__main__':
    sys.exit(main())
