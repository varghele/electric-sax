"""Assemble the detailed EMEO from the kept body + every group present in own/groups/<group>/{brass,pearl,black}.stl.

    cd cad && .venv/bin/python tools/emeo_detailed/assemble.py [--keep-recon-brackets]

Writes build/emeo_scan/own/assembly/
  emeo_own_brass.stl, emeo_own_pearl.stl, emeo_own_black.stl   per material, unioned, materials disjoint
  emeo_own.stl                                                 everything unioned (one watertight solid set)
  emeo_own_view.ply                                            vertex-coloured view mesh (brass / pearl / black)
  report.json                                                  watertightness, volumes, components, floating brass

Body: kit.body_parts() (repo yaml only): lathe (brass) + bottom cap and USB-C block (black, as in the yaml). The two
recon brackets (tk.load_body, cad/build) are used only when the bottom group has no own brackets or with
--keep-recon-brackets. The recon brackets are DROPPED when the bottom group's parts.json lists bracket_ring_back /
bracket_ring_front (its clean procedural brackets replace them), unless --keep-recon-brackets.
Connectivity: every brass component that does not touch the body is listed in report.json (floating_brass) with its
volume and tube position; a group builder must attach such parts (posts, arms, feet) where they are physically
connected on the instrument.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import trimesh

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kit  # noqa

GROUPS = ('bottom', 'rh_stack', 'lh_stack', 'palm_octave_top', 'side_keys_guards', 'thumb_strap')
OUT = kit.OWN / 'assembly'
VIEW_COL = dict(brass=(196, 160, 82, 255), pearl=(236, 230, 214, 255), black=(40, 40, 42, 255))


def to_m(tm, name):
    """trimesh -> Manifold; repairs simple issues (merge, normals) and raises with the name if still not manifold."""
    try:
        return kit.from_trimesh(tm)
    except ValueError:
        t2 = trimesh.Trimesh(tm.vertices, tm.faces, process=True, validate=True)
        trimesh.repair.fix_normals(t2); trimesh.repair.fill_holes(t2)
        try:
            return kit.from_trimesh(t2)
        except ValueError as e:
            raise ValueError(f'{name}: not a closed 2-manifold ({e})')


def group_bracket_ids(g='bottom', groups_root=None):
    f = Path(groups_root or kit.GROUPS_OUT) / g / 'parts.json'
    if not f.exists():
        return set()
    d = json.loads(f.read_text())
    return {p.get('catalogue_id') or p.get('id') for p in d.get('parts', [])}


def assemble(keep_recon_brackets=False, groups=GROUPS, groups_root=None, out=None):
    """groups_root: folder with <group>/{brass,pearl,black}.stl (default kit.GROUPS_OUT); out: output folder.
    The body comes from the repo yaml (kit.body_parts); only --keep-recon-brackets needs the harness (cad/build)."""
    groups_root = Path(groups_root or kit.GROUPS_OUT)
    OUT = Path(out) if out else globals()['OUT']
    own_brackets = {'bracket_ring_back', 'bracket_ring_front'} <= group_bracket_ids(groups_root=groups_root)
    bp = kit.tk().load_body(parts=True) if (keep_recon_brackets or not own_brackets) else kit.body_parts()
    body_brass = ['lathe'] + ([] if (own_brackets and not keep_recon_brackets) else ['bracket_a', 'bracket_b'])
    mats = {m: [] for m in kit.MATERIALS}
    body = []
    for nm in body_brass:
        if nm in bp:
            M = to_m(bp[nm], f'body:{nm}'); mats['brass'].append(M)
            if nm == 'lathe':
                body.append(M)
    for nm in ('bottom_cap', 'usb_c_housing'):
        if nm in bp:
            mats['black'].append(to_m(bp[nm], f'body:{nm}'))
    present, problems = [], []
    for g in groups:
        d = groups_root / g
        got = False
        for m in kit.MATERIALS:
            f = d / f'{m}.stl'
            if f.exists():
                try:
                    mats[m].append(to_m(trimesh.load(str(f), process=False), f'{g}/{m}.stl')); got = True
                except ValueError as e:
                    problems.append(str(e))
        if got:
            present.append(g)
    U = {m: kit.clean(kit.union(v), 0.01) for m, v in mats.items()}
    U = kit.materials_disjoint(U)
    # floating brass: brass components (after the union) that do not overlap the body lathe
    body_u = kit.union(body)
    floating = []
    if not U['brass'].is_empty():
        comps = U['brass'].decompose()
        for c in comps:
            if (c ^ body_u).is_empty():
                bb = c.bounding_box(); ctr = np.array([(bb[0] + bb[3]) / 2, (bb[1] + bb[4]) / 2, (bb[2] + bb[5]) / 2])
                ctr_t = (np.linalg.inv(kit.T_TG()) @ np.r_[ctr, 1.0])[:3]
                s, th, r = kit.str_of(ctr_t[None])[0]
                floating.append(dict(volume_mm3=round(float(c.volume()), 2), s=round(float(s), 1),
                                     theta=round(float(th), 1), r=round(float(r), 1)))
    OUT.mkdir(parents=True, exist_ok=True)
    rep = dict(groups_present=present, body_brass=body_brass, recon_brackets_replaced=own_brackets and not keep_recon_brackets,
               problems=problems, materials={}, floating_brass=sorted(floating, key=lambda x: -x['volume_mm3']))
    view = []
    for m, M in U.items():
        if M.is_empty():
            continue
        tm = kit.to_trimesh(M); tm.export(str(OUT / f'emeo_own_{m}.stl'))
        rep['materials'][m] = dict(kit.check(M), watertight_stl=bool(tm.is_watertight))
        v = tm.copy(); v.visual.vertex_colors = np.tile(VIEW_COL[m], (len(v.vertices), 1)); view.append(v)
    A = kit.clean(kit.union(list(U.values())), 0.01)
    ta = kit.to_trimesh(A); ta.export(str(OUT / 'emeo_own.stl'))
    rep['all'] = dict(kit.check(A), watertight_stl=bool(ta.is_watertight),
                      extents_mm=[round(float(x), 1) for x in ta.extents])
    trimesh.util.concatenate(view).export(str(OUT / 'emeo_own_view.ply'))
    rep['brass_components'] = rep['materials'].get('brass', {}).get('n_components')
    (OUT / 'report.json').write_text(json.dumps(rep, indent=1, default=float))
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--keep-recon-brackets', action='store_true')
    a = ap.parse_args()
    rep = assemble(a.keep_recon_brackets)
    print(json.dumps({k: v for k, v in rep.items() if k != 'floating_brass'}, indent=1, default=float))
    print('floating brass components:', len(rep['floating_brass']), rep['floating_brass'][:10])
    print('->', OUT)


if __name__ == '__main__':
    main()
