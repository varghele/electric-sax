"""Evaluation harness for the detailed EMEO model: video (all 320 frames, video + exact masks, edge distance) and the
owner photos (refined registration), overall and per catalogue group region.

    cd cad
    .venv/bin/python tools/emeo_detailed/evaluate.py --reference            # -> own/eval_reference.json (targets)
    .venv/bin/python tools/emeo_detailed/evaluate.py                         # own groups present -> own/eval_own.json
    .venv/bin/python tools/emeo_detailed/evaluate.py --groups thumb_strap --context simple --frames fast
    .venv/bin/python tools/emeo_detailed/evaluate.py --mesh some.stl --out x.json   # any global-frame mesh set

Mesh sets
  own        tk.load_body() + own/groups/<g>/{brass,pearl,black}.stl for every group present (or --groups).
             --context simple: groups that are NOT present are filled with the yaml parametric stand-ins
             (tk.model_meshes(), own data) so a single group can be judged in a complete scene.
             --assembly: use own/assembly/emeo_own.stl instead of the group files.
  reference  build/emeo_scan/photomeasure/update/emeo_transplant.stl (YAS-derived; loaded ONLY to score it here).
  simple     tk.load_body() + every yaml parametric feature (the floor to beat).

Regions: per group, the union of proxy hulls around the catalogue anchors (`region` of every non-absent entry,
own data only), dilated 15 px in the video frames and 8 px in the photos. Identical for every mesh set, so the
region numbers are directly comparable (they are NOT comparable with the older eval.json regions).

Metrics (higher IoU / lower edge is better)
  video:  iou_v / iou_x = IoU vs the video / exact masks, edge_px / edge_mm = symmetric contour distance (video masks),
          per finish (all/satin/black/gold) for the overall score; 'all' for the regions.
  photo:  whole-model photo_score (iou, edge_px at 1000 px photo width, img_edge_px, n_photos) and per region:
          iou / edge_px inside the dilated region (own implementation on photo_score's segmentations).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault('NUMBA_NUM_THREADS', '8')
import numpy as np
import trimesh

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kit  # noqa

OWN = kit.OWN
CATALOGUE = OWN / 'catalogue.json'
REF_STL = kit.SCAN / 'photomeasure/update/emeo_transplant.stl'      # scoring only (YAS-derived, never as input)
REG_REFINED = kit.SCAN / 'photomeasure/tk/registration_refined.json'
GROUPS = ('bottom', 'rh_stack', 'lh_stack', 'palm_octave_top', 'side_keys_guards', 'thumb_strap')


# ------------------------------------------------------------------------------------------------ inputs
def catalogue():
    return json.loads(CATALOGUE.read_text())


def region_proxy(group, cat=None, pad=1.5):
    """GLOBAL trimesh: union of convex hulls of spheres (radius = entry radius + pad) at the anchors of every non-absent
    entry of the group; rods: capsules between consecutive points."""
    import manifold3d as m3d
    cat = cat or catalogue()
    ms = []
    for e in cat['parts']:
        if e['group'] != group or e['status'] == 'absent' or not e.get('region'):
            continue
        pts = np.array(e['region']['points'], float); rad = float(e['region']['radius']) + pad
        Q = kit.tube_pt(pts[:, 0], pts[:, 1], pts[:, 2])
        if e['kind'] in ('rod', 'guard_rod'):
            for a, b in zip(Q[:-1], Q[1:]):
                ms.append(m3d.Manifold.batch_hull([kit.sphere(a, 2 * rad, 16), kit.sphere(b, 2 * rad, 16)]))
        else:
            ms.append(m3d.Manifold.batch_hull([kit.sphere(q, 2 * rad, 16) for q in Q]))
    if not ms:
        return None
    return kit.to_trimesh(kit.to_global(kit.union(ms)))


def load_group(g, root=None):
    d = Path(root or OWN / 'groups') / g
    out = {}
    for m in kit.MATERIALS:
        f = d / f'{m}.stl'
        if f.exists():
            out[m] = trimesh.load(str(f), process=False)
    return out


def own_set(groups=None, context=None, assembly=False):
    """{name: trimesh (global)} of the own model + {'_present': [...]}."""
    tk = kit.tk()
    if assembly:
        f = OWN / 'assembly/emeo_own.stl'
        return {'own_assembly': trimesh.load(str(f), process=False)}, ['assembly']
    scene = {'body': tk.load_body()}
    present = []
    for g in (groups or GROUPS):
        mats = load_group(g)
        if mats:
            present.append(g)
            for m, tm in mats.items():
                scene[f'{g}:{m}'] = tm
    if context == 'simple':
        cat = catalogue(); MM = tk.model_meshes()
        for e in cat['parts']:
            y = e.get('yaml')
            if e['group'] in present or not y or y not in MM:
                continue
            scene.setdefault(f'ctx:{y}', MM[y])
    return scene, present


def simple_set():
    tk = kit.tk()
    MM = tk.model_meshes()
    scene = {'body': tk.load_body()}
    for k, v in MM.items():
        if k in ('bottom_cap', 'usb_c_housing'):
            continue
        scene[k] = v
    return scene


def reference_set():
    return {'reference': trimesh.load(str(REF_STL), process=False)}


# ------------------------------------------------------------------------------------------------ video
def video_scores(sets, frames='all', groups=GROUPS, log=print):
    tk = kit.tk()
    out = {nm: {'overall': None, 'regions': {}} for nm in sets}
    for nm, sc in sets.items():
        t0 = time.time()
        r = tk.score(list(sc.values()), frames)
        out[nm]['overall'] = {k: r[k] for k in ('all', 'satin', 'black', 'gold') if k in r}
        log(f'[video] {nm}: IoU v {r["all"]["video"]["iou"]:.4f} x {r["all"]["exact"]["iou"]:.4f} '
            f'edge {r["all"]["edge_video"]["mm"]:.2f} mm ({time.time() - t0:.0f} s)')
    cat = catalogue()
    for g in groups:
        prox = region_proxy(g, cat)
        if prox is None:
            continue
        R = tk.region_masks(prox, frames, dilate=15)
        for nm, sc in sets.items():
            r = tk.score(list(sc.values()), frames, region=R)['all']
            out[nm]['regions'][g] = dict(iou_v=r['video']['iou'], iou_x=r['exact']['iou'], precision_v=r['video']['precision'],
                                         recall_v=r['video']['recall'], edge_px=r['edge_video']['px'],
                                         edge_mm=r['edge_video']['mm'], n=r['n'])
            log(f'[video] {g:17s} {nm:12s} {out[nm]["regions"][g]}')
        del R
    return out


# ------------------------------------------------------------------------------------------------ photos
def _photo_setup():
    tk = kit.tk()
    tk.photo_score({'x': trimesh.creation.box((1, 1, 1))}, ids=['x'], context='given')   # loads _PS
    S = tk._PS._setup()
    reg = json.loads(REG_REFINED.read_text())
    S['A'] = np.asarray(reg['A'], float); S['t'] = np.asarray(reg['t'], float)
    return S


def _vf_tube(meshes):
    tk = kit.tk()
    V, F, n = [], [], 0
    for m in meshes:
        v = np.asarray(m.vertices, float); f = np.asarray(m.faces, np.int64)
        V.append(tk.global_to_tube(v)); F.append(f + n); n += len(v)
    return np.vstack(V), np.vstack(F)


def photo_region_scores(sets, groups=GROUPS, dilate=8, trunc=15.0, min_px=200, log=print):
    """per group region: mean over photos of IoU(scene silhouette, segmentation) inside region & valid, and the median
    truncated distance of the scene's silhouette contour (near segmented background) to the segmentation edge."""
    import cv2
    S = _photo_setup()
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * dilate + 1, 2 * dilate + 1))
    cat = catalogue()
    prox = {g: region_proxy(g, cat) for g in groups}
    prox = {g: _vf_tube([p]) for g, p in prox.items() if p is not None}
    scenes = {nm: _vf_tube(list(sc.values())) for nm, sc in sets.items()}
    acc = {nm: {g: dict(iou=[], edge=[], photos=[]) for g in prox} for nm in sets}
    for v in S['views']:
        H, W = v['seg'].shape
        regs = {}
        for g, (V, F) in prox.items():
            q, z = S['project'](V @ S['A'].T + S['t'], v['R'], v['t'])
            ids, _ = S['raster'](q, z, F, np.zeros(len(F), np.int32), H, W)
            reg = cv2.dilate((ids >= 0).astype(np.uint8), ker) > 0
            if (reg & v['valid']).sum() >= min_px:
                regs[g] = reg & v['valid']
        if not regs:
            continue
        for nm, (V, F) in scenes.items():
            q, z = S['project'](V @ S['A'].T + S['t'], v['R'], v['t'])
            ids, _ = S['raster'](q, z, F, np.zeros(len(F), np.int32), H, W)
            sil = ids >= 0
            cont = sil & (cv2.dilate((~sil).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0) & v['bgnear'] & v['valid']
            for g, reg in regs.items():
                a = sil & reg; b = v['fg'] & reg; u = (a | b).sum()
                acc[nm][g]['iou'].append(float((a & b).sum() / u) if u else 0.0)
                c = cont & reg
                acc[nm][g]['edge'].append(float(np.median(np.minimum(v['dt'][c], trunc))) if c.sum() >= 5 else np.nan)
                acc[nm][g]['photos'].append(v['key'])
    out = {}
    for nm in sets:
        out[nm] = {}
        for g, d in acc[nm].items():
            e = np.array(d['edge'], float)
            out[nm][g] = dict(iou=round(float(np.mean(d['iou'])), 4) if d['iou'] else None,
                              edge_px=round(float(np.nanmean(e)), 2) if np.isfinite(e).any() else None,
                              n_photos=len(d['iou']))
            log(f'[photo] {g:17s} {nm:12s} {out[nm][g]}')
    return out


def photo_whole(sets, log=print):
    tk = kit.tk()
    _photo_setup()
    out = {}
    for nm, sc in sets.items():
        whole = trimesh.util.concatenate(list(sc.values()))
        out[nm] = tk.photo_score({'whole': whole}, ids=['whole'], context='given')['whole']
        log(f'[photo] whole {nm}: {out[nm]}')
    return out


# ------------------------------------------------------------------------------------------------ main
def evaluate(sets, frames='all', groups=GROUPS, photos=True, log=print):
    t0 = time.time()
    res = dict(meta=dict(frames=frames if isinstance(frames, str) else list(frames), groups=list(groups),
                         region='catalogue proxies (evaluate.region_proxy), dilated 15 px video / 8 px photo',
                         registration='photomeasure/tk/registration_refined.json', date=time.strftime('%Y-%m-%d %H:%M'),
                         sets={nm: sorted(sc) for nm, sc in sets.items()}))
    res['video'] = video_scores(sets, frames, groups, log)
    if photos:
        res['photo_whole'] = photo_whole(sets, log)
        res['photo_regions'] = photo_region_scores(sets, groups, log=log)
    res['meta']['seconds'] = round(time.time() - t0, 1)
    res['summary'] = summarize(res)
    return res


def summarize(res):
    out = {}
    for nm, v in res['video'].items():
        o = v['overall']['all']
        d = dict(video_iou=o['video']['iou'], exact_iou=o['exact']['iou'], edge_mm=o['edge_video']['mm'])
        if 'photo_whole' in res:
            pw = res['photo_whole'][nm]; d.update(photo_iou=pw['iou'], photo_edge_px=pw['edge_px'])
        d['regions'] = {g: dict(iou_v=r['iou_v'], iou_x=r['iou_x'], edge_px=r['edge_px'],
                                photo_iou=res.get('photo_regions', {}).get(nm, {}).get(g, {}).get('iou'),
                                photo_edge_px=res.get('photo_regions', {}).get(nm, {}).get(g, {}).get('edge_px'))
                        for g, r in v['regions'].items()}
        out[nm] = d
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--reference', action='store_true', help='score the reference transplant + the yaml simple model')
    ap.add_argument('--groups', nargs='*', default=None, help='own groups to load (default: all present)')
    ap.add_argument('--context', choices=['simple'], default=None)
    ap.add_argument('--assembly', action='store_true')
    ap.add_argument('--mesh', nargs='*', default=None, help='score these global-frame mesh files as one set')
    ap.add_argument('--frames', default='all')
    ap.add_argument('--no-photos', action='store_true')
    ap.add_argument('--with-reference', action='store_true', help='also score the reference in the same run')
    ap.add_argument('--out', default=None)
    a = ap.parse_args()
    regions = GROUPS
    if a.reference:
        sets = {'reference': reference_set(), 'simple': simple_set()}
        out = Path(a.out or OWN / 'eval_reference.json')
    elif a.mesh:
        sets = {'mesh': {str(Path(f)): trimesh.load(f, process=False) for f in a.mesh}}   # full path: brass.stl of several groups must not collide
        out = Path(a.out or OWN / 'eval_mesh.json')
    else:
        sc, present = own_set(a.groups, a.context, a.assembly)
        sets = {'own': sc}
        if a.groups and not a.assembly:
            regions = [g for g in a.groups if g in GROUPS]
        print('own groups present:', present)
        out = Path(a.out or OWN / ('eval_own.json' if not a.groups else f'eval_own_{"_".join(a.groups)}.json'))
    if a.with_reference and not a.reference:
        sets['reference'] = reference_set()
    res = evaluate(sets, a.frames, regions, photos=not a.no_photos)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1, default=float))
    print(json.dumps(res['summary'], indent=1, default=float))
    print('->', out)


if __name__ == '__main__':
    main()
