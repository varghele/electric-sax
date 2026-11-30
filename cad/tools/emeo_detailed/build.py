"""Reproducible build of the detailed EMEO model (our own procedural keywork) from repo data only.

    cd cad
    .venv/bin/python -m tools.emeo_detailed.build                 # -> build/emeo_detailed/
    .venv/bin/python -m tools.emeo_detailed.build --check DIR     # + compare the meshes with an earlier build in DIR
    .venv/bin/python -m tools.emeo_detailed.build --capture       # development: refresh components/emeo_detailed.json

Inputs (all committed):
  components/emeo_model.yaml        body lathe, bottom cap, USB-C block, the tube -> global frame (emeo_model.py)
  components/emeo_detailed.json     per-part anchors, sizes and outlines with provenance (catalogue entries, photo
                                    measurement values) that the group scripts read through kit.data()
  tools/emeo_detailed/groups/build_<group>.py   the procedural builders (own photo triangulations inline, with picks)

Output (build/emeo_detailed/, never committed):
  groups/<group>/{brass,pearl,black}.stl + parts.json (per-part provenance)
  emeo_own_{brass,pearl,black}.stl, emeo_own.stl, emeo_own_view.ply, report.json   (global frame, watertight)

--capture runs the group scripts against the original files under build/emeo_scan (catalogue.json, photomeasure
values, rh_stack measurements.json), records exactly which fields they read and writes only those into
components/emeo_detailed.json. Rerun it after changing the catalogue or a photo measurement.
No input of this build comes from the YAS-280 model or anything derived from it (see README.md).
"""
from __future__ import annotations

import argparse
import json
import os
import runpy
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kit  # noqa: E402  (same module object the group scripts import)
import assemble  # noqa: E402

GROUPS = assemble.GROUPS
OUT = kit.CAD / 'build/emeo_detailed'


def run_groups(groups=GROUPS, log=print):
    for g in groups:
        script = HERE / 'groups' / f'build_{g}.py'
        t0 = time.time()
        argv = sys.argv
        sys.argv = [str(script)]
        try:
            runpy.run_path(str(script), run_name='__main__')
        finally:
            sys.argv = argv
        log(f'[build] {g}: {time.time() - t0:.1f} s')


def capture(groups=GROUPS):
    kit.DATA_SOURCE = 'build'
    kit.start_capture()
    tmp = kit.CAD / 'build/emeo_detailed/_capture_groups'
    kit.GROUPS_OUT = tmp
    run_groups(groups)
    inputs = kit.captured()
    doc = dict(
        meta=dict(
            what='Build inputs of the detailed EMEO keywork (tools/emeo_detailed). Read by the group scripts through '
                 'kit.data(<path>); <path> is the original file under cad/build/emeo_scan it was captured from. '
                 'Only the fields the builders read are kept.',
            frame='tube frame: s mm from the start of the gold bottom ring (real mm, owner ruler / caliper scale), '
                  'theta deg (0 = player/back side, counter-clockwise seen from the bottom end), r mm from the tube '
                  'axis. Output STLs are converted to the global frame (Y up along the EMEO, tube axis x = z = 0).',
            sources='measured = owner (components/emeo_model.yaml); photo = owner photo triangulations '
                    '(photomeasure check_* values_checked.json, measurements_for_yaml.json, own kit.pm_own() fits); '
                    'video = spin-video fit / spec (yaml video values, emeo_keys.json built from yaml + video + recon); '
                    'assumed = generic sax-craft proportions. Every entry carries its own source / unc fields.',
            provenance_rule='No value here comes from the YAS-280 model or anything derived from it (transplant / '
                            'photomeasure-update meshes, placements_all transforms).',
            captured=time.strftime('%Y-%m-%d %H:%M'),
            files=sorted(inputs)),
        inputs=inputs)
    kit.DATA_FILE.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + '\n')
    print('->', kit.DATA_FILE, f'{kit.DATA_FILE.stat().st_size / 1024:.0f} KiB', sorted(inputs))


def compare(dir_a, dir_b, names=None):
    """{file: identical?} for the mesh files present in dir_a (exact vertex + face arrays)."""
    import numpy as np
    import trimesh
    res = {}
    for f in sorted(Path(dir_a).glob('*.stl')) if names is None else [Path(dir_a) / n for n in names]:
        g = Path(dir_b) / f.name
        if not g.exists():
            res[f.name] = 'missing'
            continue
        a, b = trimesh.load(str(f), process=False), trimesh.load(str(g), process=False)
        same = a.vertices.shape == b.vertices.shape and a.faces.shape == b.faces.shape and \
            bool(np.array_equal(a.vertices, b.vertices)) and bool(np.array_equal(a.faces, b.faces))
        res[f.name] = 'identical' if same else \
            f'DIFFERENT (V {a.vertices.shape[0]} vs {b.vertices.shape[0]}, vol {a.volume:.2f} vs {b.volume:.2f})'
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--capture', action='store_true', help='refresh components/emeo_detailed.json from build/emeo_scan')
    ap.add_argument('--out', default=str(OUT))
    ap.add_argument('--check', default=None, help='folder with emeo_own_*.stl to compare against')
    a = ap.parse_args()
    if a.capture:
        capture()
        return
    if not kit.DATA_FILE.exists():
        raise SystemExit(f'{kit.DATA_FILE} missing')
    kit.DATA_SOURCE = 'repo'
    out = Path(a.out)
    kit.GROUPS_OUT = out / 'groups'
    run_groups()
    rep = assemble.assemble(groups_root=out / 'groups', out=out)
    print(json.dumps({k: rep[k] for k in ('groups_present', 'problems', 'brass_components', 'floating_brass')},
                     default=float))
    print('all:', rep['all'])
    if a.check:
        cmp = compare(a.check, out)
        print(json.dumps(cmp, indent=1))
        if any(v != 'identical' for v in cmp.values()):
            raise SystemExit('meshes differ from ' + a.check)
    print('->', out)


if __name__ == '__main__':
    main()
