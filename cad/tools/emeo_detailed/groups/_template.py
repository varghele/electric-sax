"""TEMPLATE for a group builder: copy to groups/build_<group>.py and fill in.

    cd cad && .venv/bin/python tools/emeo_detailed/groups/build_<group>.py

Reads catalogue entries of the group, builds own procedural parts with kit, writes
build/emeo_scan/own/groups/<group>/{brass,pearl,black}.stl + parts.json (per-part provenance).
Every number below must carry its source: measured | photo | video | assumed (with a short reason).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kit  # noqa

GROUP = 'thumb_strap'                       # <- your group
CAT = {e['id']: e for e in json.loads((kit.OWN / 'catalogue.json').read_text())['parts'] if e['group'] == GROUP}


def anchor(pid, key='anchor'):
    b = CAT[pid]['best'][key]
    return b['s'], b['theta'], b['r'], b['source']


def build():
    G = kit.Group(GROUP)
    # example: the strap ring (catalogue strap_ring: photo centre_s 253.0, top_r 34.2, outer 15.6, wire 2.8)
    e = CAT['strap_ring']
    ph = e['sources']['photo']
    s = ph['check_guard/strap_ring/centre_s']['value']                  # photo 253.0 +-0.4
    top_r = ph['check_guard/strap_ring/top_r']['value']                 # photo 34.2 +-0.5
    d_out = ph['check_guard/strap_ring/outer_diameter']['value']        # photo 15.6 +-0.3
    wire = ph['check_guard/strap_ring/wire']['value']                   # photo 2.8 +-0.2
    theta = 20.0                                                        # photo orientation: radial at theta ~20 (+-5)
    c = kit.tube_pt(s, theta, top_r - d_out / 2)
    ring = kit.strap_ring(c, kit.tangential(theta), d_out, wire)        # plane contains the axis and the radial
    G.add('strap_ring', {'brass': ring}, catalogue_id='strap_ring', kind='strap_ring', provenance={
        's': 'photo 253.0 +-0.4 (check_guard)', 'top_r': 'photo 34.2 +-0.5', 'd_out': 'photo 15.6 +-0.3',
        'wire': 'photo 2.8 +-0.2', 'theta': 'photo ~20 +-5 (orientation)', 'shape': 'torus (kit.strap_ring)'})
    return G.save()


if __name__ == '__main__':
    doc = build()
    print(json.dumps(doc['materials'], indent=1))
