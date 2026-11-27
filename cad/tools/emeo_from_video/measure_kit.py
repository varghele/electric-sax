"""Measuring kit for the EMEO MK1 keywork: printable sheet + CSV, feature map, paper strips, CSV importer.

    cd cad && python -m tools.emeo_from_video.measure_kit all                 # everything below
    cd cad && python -m tools.emeo_from_video.measure_kit sheet               # sheet.pdf + sheet.csv
    cd cad && python -m tools.emeo_from_video.measure_kit map                 # feature_map.pdf (+ PNG pages)
    cd cad && python -m tools.emeo_from_video.measure_kit strip               # angle_bands.pdf: mm strips + 100 mm check bar
    cd cad && python -m tools.emeo_from_video.measure_kit targets             # photo_targets.pdf: ChArUco cards + marker bands
    cd cad && python -m tools.emeo_from_video.measure_kit bands --circ 131.5 [--s 120]   # degree band for a circumference
    cd cad && python -m tools.emeo_from_video.measure_kit import sheet.csv [--write] [--date 2026-11-20]

Output: cad/build/emeo_measure/ (gitignored: the map contains frames of EMEO's video).

The sheet has ONE ROW PER READING, ordered by session (S0 strip check ... S6 completeness), with the priority from the
yaml (1 must, 2 useful, 3 completeness). Priority-1 rows have two blind boxes (A, B) and a third (C) used only when A
and B disagree by more than the tolerance (caliper 0.2 mm, ruler 0.5 mm, strip 1 mm). sheet.csv has the same rows and
the columns value_1..value_3; `import` turns them into `measured:` values in components/emeo_model.yaml (dry run
prints a unified diff; --write applies it). Derived values (review rules R1-R7, see emeo_model.py) are not on the
sheet: they follow from the readings (posts on their rod line, one standoff per rod, one size per stack, ...).
"""
import argparse, csv, datetime, difflib, html, json, math, sys
from pathlib import Path

import numpy as np
import yaml

from . import emeo_model as EM
from .common import SCAN, FRAMES

CAD = EM.CAD
OUT = CAD / 'build' / 'emeo_measure'
CALIB = SCAN / 'calib.json'

TOL = dict(caliper=0.2, ruler=0.5, strip=1.0, tape=1.0, scale=5.0)
SESSIONS = {
    'S0': ('S0 – print check', 'Print angle_bands.pdf and photo_targets.pdf (A4 portrait; the even pages are blank '
                               'backs for double-sided printers). If the printer shrinks the page that is fine: caliper '
                               'the check bars and cards here before cutting, the readings correct for it. The photo '
                               'targets are only needed for parts you photograph instead of measuring.'),
    'S1': ('S1 – conflicts: length and diameters', 'The scale of the whole model and the tube diameter in the bottom '
                               '200 mm (video says r 20 or r 24). Body length three times, independently.'),
    'S2': ('S2 – fit test H + G, bottom cap, θ₀', 'Seat the printed collar fit test H (with clamp half G) on the EMEO. '
                               'Pen-mark on H: the thumb-rest screw line, the USB-C centre and the drain. '
                               'Then the cap readings and the two θ₀ arcs.'),
    'S3': ('S3 – leg side, s 0–200 (P1)', 'What the bell leg has to clear: rod heights, post positions, cup heights '
                               'and diameters near the bottom. Then 4 photos of the bottom 250 mm.'),
    'S4': ('S4 – weight and strap ring', ''),
    'S5': ('S5 – useful (P2)', 'Upper RH stack, side keys, thumb block, stock diameters, upper body.'),
    'S6': ('S6 – completeness (P3)', 'LH stack, upper cups, upper rods. Only if time allows.'),
}
AREAS = ['bottom end / cap / ring', 'bottom 200 mm stack', 'right hand', 'left hand', 'thumb / octave',
         'palm / side keys', 'upper body / neck socket', 'kit', 'photo targets']
AREA = {}
for i in ['bottom_cap', 'st_ring', 'st_step', 'st_H', 'usbc', 'drain', 'cap', 'fit', 'body.ring_height']:
    AREA[i] = 'bottom end / cap / ring'
for i in ['cup_bc1', 'cup_low1', 'cup_low2', 'cup_low3', 'std_low', 'd_low', 'cup_p1', 'rod_guard_low', 'rod_b', 'rod_c',
          'st_120', 'photos']:
    AREA[i] = 'bottom 200 mm stack'
for i in ['cup_rh1', 'cup_rh2', 'cup_rh3', 'cup_rh4', 'pearl_rh1', 'pearl_rh2', 'pearl_rh3', 'arm_rh1', 'arm_rh2', 'arm_rh3',
          'rod_a', 'std_rh', 'd_rh_small', 'd_pearl_big', 'theta0']:
    AREA[i] = 'right hand'
for i in ['cup_lh1', 'cup_lh2', 'cup_lh3', 'cup_lh4', 'pearl_lh1', 'pearl_lh2', 'pearl_lh3', 'pearl_lh4', 'arm_lh1',
          'arm_lh2', 'arm_lh3', 'arm_lh4', 'std_lh', 'd_lh', 'std_pearl_lh', 'd_pearl_small']:
    AREA[i] = 'left hand'
for i in ['thumb_rest', 'thumb_rest_screw', 'octave_touch', 'strap_ring', 'p_strap', 'black_box', 'cup_p2', 'weight']:
    AREA[i] = 'thumb / octave'
for i in ['fork_key', 'fork_key_arm', 'lever_lh_side', 'lever_lh_side_arm', 'rod_e1', 'rod_e2', 'd_arm']:
    AREA[i] = 'palm / side keys'
for i in ['cup_ua', 'cup_ub', 'cup_uc', 'std_palm', 'rod_top_long', 'rod_top_short', 'rod_low_upper', 'st_220', 'st_330',
          'st_socket', 'body', 'tenon', 'd_rod', 'd_post', 'd_ball']:
    AREA[i] = 'upper body / neck socket'
AREA['kit'] = 'kit'


# ------------------------------------------------------------------------------------- model state
def model(P=None):
    """-> (P, ctx at the active scale with every feature resolved)."""
    P = P or EM.load()
    k, _, _ = EM.scale_factor(P)
    ctx = EM.Ctx(P, k)
    EM.build_tube_frame(P, k, ctx)
    return P, ctx


def theta_ref(P):
    v, _ = EM.resolve(P['theta_reference']['theta_calib'], 'video')
    return float(v)


def _fmt(x, nd=1):
    return '–' if x is None else f'{x:.{nd}f}'


# ------------------------------------------------------------------------------------- reading definitions
def readings(P, ctx):
    """-> list of row dicts (one per reading), in sheet order."""
    rows = []
    res = ctx.res; k = ctx.k
    posts = {p['id']: p for p in P.get('posts', [])}
    feat = {e['id']: e for e in P['features']}
    shared = {g['id']: g for g in P.get('shared', [])}
    st = {c['id']: c for c in P.get('circumference_at_s', [])}
    tref = theta_ref(P)

    def prio(i, default=2):
        for D in (feat, posts, shared, st):
            if i in D:
                return int(D[i].get('priority', default))
        return default

    def src(i, f):
        s = ctx.log.get(i, {}).get(f, '')
        return s.split(' ')[0] if s else ''

    def add(session, target, q, what, tool, est=None, est_src='', unit='mm', apply=None, mode=None, pr=None, area=None):
        p = pr if pr is not None else prio(target)
        if mode is None:
            mode = 'pair' if p == 1 else 'single'
        a = area or AREA.get(target) or AREA.get(target.split('.')[0]) or \
            AREA.get(posts.get(target, {}).get('rod', ''), 'bottom 200 mm stack')
        rows.append(dict(row=f'{target}.{q}', session=session, priority=p, area=a, id=target, quantity=q, what=what,
                         tool=tool, unit=unit, estimate='' if est is None else (est if isinstance(est, str) else f'{est:.1f}'),
                         est_src=est_src, mode=mode, apply=apply or ['field', target, q]))

    def est_station(i):
        return 2 * ctx.rtube(float(EM.resolve(st[i]['s'], 'measured')[0]))

    # ---- S0
    add('S0', 'kit', 'check_bar', 'Strip page (angle_bands.pdf): the 100 mm check bar running DOWN the page, beside '
        'the strips (100.0 if the printer did not scale; the importer corrects strip readings by 100 / reading)',
        'caliper', 100.0, 'print', apply=['misc', 'strip_check_bar'], pr=1, mode='single', area='kit')
    add('S0', 'kit', 'check_bar_x', 'Strip page: the 100 mm bar ACROSS the page bottom (shows whether the printer '
        'squashes one direction more than the other)', 'caliper', 100.0, 'print', apply=['misc', 'strip_check_bar_x'],
        pr=2, mode='single', area='kit')
    pt = 'photo targets'
    add('S0', 'kit', 'card_w', 'Big photo card (photo_targets.pdf): width of the black-and-white pattern, 7 squares '
        '(should read 105.0)', 'caliper', 105.0, 'print', apply=['misc', 'photo_card_w'], pr=1, mode='single', area=pt)
    add('S0', 'kit', 'card_h', 'Big photo card: height of the pattern, 5 squares (should read 75.0)', 'caliper', 75.0,
        'print', apply=['misc', 'photo_card_h'], pr=1, mode='single', area=pt)
    add('S0', 'kit', 'band_check', 'Band A (photo_targets.pdf, sheet 2): its own scale from the red 0 line to the 100 '
        'mark (should read 100.0; corrects the band readings for printer scaling)', 'caliper', 100.0, 'print',
        apply=['misc', 'band_check'], pr=1, mode='single', area=pt)
    for b, where, pr, est_c in (('band_a', 'lower edge on the step just above the metal ring', 1, est_station('st_step')),
                                ('band_b', 'at a bare spot higher up (e.g. s ≈ 330), optional', 2, est_station('st_330'))):
        B = b[-1].upper()
        add('S0', b, 's_low', f'Marker band {B} taped round the tube, {where}: s of the band\'s lower edge (from the '
            's = 0 ring face)', 'ruler', None, apply=['misc', f'{b}_s_low'], pr=pr, mode='single', area=pt)
        add('S0', b, 'circ', f'Band {B}: scale reading where the red 0 line meets the band after one turn '
            '(= circumference there)', 'strip', math.pi * est_c, apply=['misc', f'{b}_circ'], pr=pr, area=pt)
        add('S0', b, 'zero', f'Band {B}: scale reading at the θ₀ line (thumb-rest screw centre); 0 if the red line sits '
            'on θ₀', 'strip', 0.0, apply=['misc', f'{b}_zero'], pr=pr, mode='single', area=pt)
    # ---- S1
    L0 = P['scale']['body_length_ref_mm']
    add('S1', 'body', 'length', 'Body length WITHOUT neck: s = 0 plane (metal ring face) → top face of the neck socket. '
        'Three independent readings (re-seat the instrument each time).', 'ruler / tape, ±0.5', L0 * k,
        f'video {L0 * k:.0f} (scale "diameter") / 483.5 (Nerd-Sniped)', apply=['scale_length'], pr=1, mode='triple')
    add('S1', 'body', 'length_cap', 'Same, but from the tip of the black cap boss', 'ruler / tape', L0 * k + 3 * k,
        'assumed', apply=['misc', 'body_length_incl_cap'], pr=1)
    add('S1', 'st_ring', 'od', 'Bottom metal ring: max OD, at 3 angles ~60° apart (one per box)', 'caliper',
        est_station('st_ring'), 'video', apply=['station_od', 'st_ring'], pr=1, mode='triple')
    add('S1', 'body', 'ring_height', 'Ring height: s = 0 plane → the step where the ring meets the tube', 'caliper depth',
        16.5 * k, 'video', apply=['misc', 'ring_height'], pr=1, area='bottom end / cap / ring')
    add('S1', 'st_step', 'od', 'Tube OD just above the ring step (s ≈ 20)', 'caliper', est_station('st_step'), 'assumed',
        apply=['station_od', 'st_step'], pr=1)
    for sid, s0 in (('st_120', '110–130'), ('st_220', '≈ 220')):
        add('S1', sid, 's', f'Station s {s0}: write the s where you measure (bare tube between keys)', 'ruler',
            float(st[sid]['s']), 'target', apply=['station_s', sid], pr=1, mode='single')
        add('S1', sid, 'od_1', 'Tube OD there, direction thumb rest ↔ pearl keys', 'caliper', est_station(sid),
            src(sid, 'r') or 'assumed', apply=['station_od_part', sid], pr=1)
        add('S1', sid, 'od_2', 'Tube OD there, 90° to the first direction', 'caliper', est_station(sid), '',
            apply=['station_od_part', sid], pr=1)
        add('S1', sid, 'circumference', 'Strip wrapped once around the tube there (slide it under the rods)', 'strip',
            math.pi * est_station(sid), '', apply=['station_circ', sid], pr=1)
    # ---- S2
    add('S2', 'fit', 'seated', 'Collar H + clamp G seat fully on the ring? (yes / no + what stops it)', 'eye', None,
        apply=['misc', 'fit_seated'], pr=1, mode='text', unit='')
    add('S2', 'fit', 'gap', 'Largest gap between H bore and the ring (feeler gauge)', 'feeler', None,
        apply=['misc', 'fit_gap'], pr=1)
    add('S2', 'fit', 'marks', 'Pen marks on H done: thumb-rest screw line (θ₀), USB-C centre, drain centre', 'pen', None,
        apply=['misc', 'fit_marks'], pr=1, mode='text', unit='✓')
    add('S2', 'st_H', 'circumference', 'Strip around H at the height of the marks (to convert the arcs below)', 'strip',
        None, apply=['station_circ', 'st_H'], pr=1)
    add('S2', 'usbc', 'theta_arc', 'Arc on H: screw mark → USB-C mark, in +θ direction (strip runs to your LEFT, '
        'neck up)', 'strip', None, apply=['arc_misc', 'usbc_theta', 'st_H'], pr=1)
    add('S2', 'usbc', 'edge', 'USB-C opening centre: radial distance from the outer edge of the metal ring', 'caliper',
        None, apply=['misc', 'usbc_edge'], pr=1)
    add('S2', 'usbc', 'w', 'USB-C opening, long side', 'caliper', None, apply=['misc', 'usbc_w'], pr=1)
    add('S2', 'usbc', 'h', 'USB-C opening, short side', 'caliper', None, apply=['misc', 'usbc_h'], pr=1)
    add('S2', 'usbc', 'orient', 'Long side of the opening runs: radial / tangential / angle', 'eye', None,
        apply=['misc', 'usbc_orient'], pr=1, mode='text', unit='')
    add('S2', 'usbc', 'depth', 'USB-C recess depth below the cap face', 'caliper depth', None,
        apply=['misc', 'usbc_depth'], pr=1)
    add('S2', 'usbc', 'plug_room', 'Room for an angled plug: free distance from the USB-C centre to the inside of H '
        '(or note what is in the way)', 'caliper', None, apply=['misc', 'usbc_plug_room'], pr=1)
    add('S2', 'drain', 'd', 'Drain hole Ø', 'caliper', None, apply=['misc', 'drain_d'], pr=1)
    add('S2', 'drain', 'edge', 'Drain centre: radial distance from the outer edge of the metal ring', 'caliper', None,
        apply=['misc', 'drain_edge'], pr=1)
    add('S2', 'drain', 'theta_arc', 'Arc on H: screw mark → drain mark, +θ direction', 'strip', None,
        apply=['arc_misc', 'drain_theta', 'st_H'], pr=1)
    add('S2', 'cap', 'protrusion', 'Black cap boss: how far it sticks out below the s = 0 plane', 'caliper depth',
        3.0 * k, 'assumed', apply=['misc', 'cap_protrusion'], pr=1)
    add('S2', 'cap', 'boss_d', 'Black cap boss Ø', 'caliper', 8.0 * k, 'assumed', apply=['misc', 'cap_boss_d'], pr=1)
    th = res['pearl_rh1']['theta']; dth = (th - tref) % 360
    add('S2', 'pearl_rh1', 'theta_arc', f'θ₀ arc: thumb-rest screw line → centre of pearl_rh1, around the tube at s ≈ 120 '
        f'(+θ = to your LEFT, neck up; ≈ {dth:.0f}° expected)', 'strip', dth / 360 * math.pi * est_station('st_120'),
        f'video {dth:.0f}°', apply=['arc', 'pearl_rh1', 'st_120'], pr=1)
    # ---- S3: leg side
    for rid in ('rod_guard_low', 'rod_a', 'rod_b', 'rod_c'):
        add('S3', rid, 'standoff', 'Rod top above the tube surface, next to its lowest post', 'caliper depth',
            res[rid]['standoff'], 'video line, assumed tube', apply=['field', rid, 'standoff'])
        for pid in res[rid]['posts']:
            add('S3', pid, 's', f'Post of {rid}: s of the post centre (from below: post {res[rid]["posts"].index(pid) + 1} '
                f'of {len(res[rid]["posts"])})', 'ruler', res[pid]['s'], 'assumed', apply=['field', pid, 's'])
    add('S3', 'cup_bc1', 'standoff', 'Cup top above the tube surface, beside the cup', 'caliper depth',
        res['cup_bc1']['standoff'], 'video/assumed')
    add('S3', 'cup_bc1', 'd', 'Cup outer Ø', 'caliper', res['cup_bc1']['d'], 'video')
    add('S3', 'std_low', 'standoff', 'Low row (cup_low1–3): cup top above the tube, measured at cup_low1', 'caliper depth',
        res['cup_low1']['standoff'], 'assumed', apply=['shared', 'std_low'])
    add('S3', 'd_low', 'd', 'Low row: cup outer Ø (cup_low1)', 'caliper', res['cup_low1']['d'], 'video',
        apply=['shared', 'd_low'])
    add('S3', 'cup_low3', 's', 'cup_low3 (top of the low row): s of the cup centre', 'ruler', res['cup_low3']['s'], 'assumed')
    add('S3', 'std_rh', 'standoff', 'RH stack: cup top above the tube, measured at cup_rh1', 'caliper depth',
        res['cup_rh1']['standoff'], 'assumed', apply=['shared', 'std_rh'])
    add('S3', 'cup_rh1', 'd', 'cup_rh1 outer Ø (the big RH cup)', 'caliper', res['cup_rh1']['d'], 'video')
    add('S3', 'pearl_rh1', 'standoff', 'Top of the pearl touch above the tube surface', 'caliper depth',
        res['pearl_rh1']['standoff'], 'video')
    add('S3', 'd_pearl_big', 'd', 'Pearl touch Ø (pearl_rh1; used for all large pearls)', 'caliper',
        res['pearl_rh1']['d'], 'video', apply=['shared', 'd_pearl_big'])
    add('S3', 'cup_p1', 's', 'Low player-side cup: s of the cup centre', 'ruler', res['cup_p1']['s'], 'video (poor)')
    add('S3', 'cup_p1', 'standoff', 'cup_p1: cup top above the tube', 'caliper depth', res['cup_p1']['standoff'], 'assumed')
    add('S3', 'cup_p1', 'd', 'cup_p1 outer Ø', 'caliper', res['cup_p1']['d'], 'video')
    sz = res['thumb_rest']['size']
    add('S3', 'thumb_rest', 'standoff', 'Thumb rest: top of the plate above the tube', 'caliper depth',
        res['thumb_rest']['standoff'], 'assumed')
    add('S3', 'thumb_rest', 'length', 'Thumb rest plate: length along the tube', 'caliper', sz[0], 'video',
        apply=['size', 'thumb_rest', 0])
    add('S3', 'thumb_rest', 'width', 'Thumb rest plate: width across', 'caliper', sz[1], 'video',
        apply=['size', 'thumb_rest', 1])
    add('S3', 'thumb_rest', 'outline', 'Outline: pencil rubbing on mm paper (write the file / sheet name)', 'paper',
        None, apply=['outline', 'thumb_rest'], mode='text', unit='')
    add('S3', 'photos', 'leg', '4 photos of the bottom 250 mm at θ 0 / 90 / 180 / 270 from ≥ 1.5 m with zoom, ruler '
        'taped along the tube side (file names)', 'camera', None, apply=['misc', 'photos_leg'], pr=1, mode='text', unit='')
    # ---- S4
    add('S4', 'weight', 'g', 'EMEO without neck, on a kitchen scale', 'scale', '≈ 1700 (docs: 1.7 kg)', 'docs',
        unit='g', apply=['misc', 'weight_g'], pr=1)
    add('S4', 'strap_ring', 's', 'Strap ring: s of the ring centre', 'ruler', res['strap_ring']['s'], 'video')
    # ---- S5 (P2)
    for i in ('pearl_rh2', 'pearl_rh3'):
        add('S5', i, 'standoff', 'Top of the pearl touch above the tube', 'caliper depth', res[i]['standoff'], 'video')
    for i in ('cup_rh2', 'cup_rh4'):
        add('S5', i, 's', 'Cup centre s (partly hidden; assumed so far)', 'ruler', res[i]['s'], 'assumed')
    add('S5', 'd_rh_small', 'd', 'Smaller RH cups (rh2–rh4): outer Ø, at cup_rh3', 'caliper', res['cup_rh3']['d'],
        'assumed', apply=['shared', 'd_rh_small'])
    add('S5', 'd_arm', 'd', 'Key arm cross-section (e.g. arm_rh1; width if flat)', 'caliper', res['arm_rh1']['d'],
        'assumed', apply=['shared', 'd_arm'])
    add('S5', 'cup_p2', 'standoff', 'Cup top above the tube', 'caliper depth', res['cup_p2']['standoff'], 'assumed')
    add('S5', 'cup_p2', 'd', 'Cup outer Ø', 'caliper', res['cup_p2']['d'], 'video')
    for rid in ('rod_e1', 'rod_e2'):
        add('S5', rid, 'standoff', 'Rod top above the tube surface, next to a post', 'caliper depth', res[rid]['standoff'],
            'video')
        for pid in res[rid]['posts']:
            add('S5', pid, 's', f'Post of {rid}: s of the post centre', 'ruler', res[pid]['s'], 'assumed',
                apply=['field', pid, 's'])
    for i, nm in (('black_box', 'Black thumb block'), ('lever_lh_side', 'Side lever touch'), ('fork_key', 'Fork key touch')):
        sz = res[i]['size']
        add('S5', i, 'standoff', f'{nm}: top above the tube surface', 'caliper depth', res[i]['standoff'], 'video')
        add('S5', i, 'length', f'{nm}: length along the tube', 'caliper', sz[0], 'video', apply=['size', i, 0])
        add('S5', i, 'width', f'{nm}: width across', 'caliper', sz[1], 'video', apply=['size', i, 1])
        if i != 'black_box':
            add('S5', i, 'outline', f'{nm}: outline (rubbing / photo on mm paper, file name)', 'paper', None,
                apply=['outline', i], mode='text', unit='')
    add('S5', 'd_rod', 'd', 'Rod stock Ø (any long rod)', 'caliper', res['rod_b']['d'], 'assumed', apply=['shared', 'd_rod'])
    add('S5', 'd_post', 'd', 'Post shaft Ø', 'caliper', res['p_b1']['d'], 'assumed', apply=['shared', 'd_post'])
    add('S5', 'd_ball', 'd', 'Post top (ball / barrel) Ø', 'caliper', res['p_b1']['ball'], 'assumed',
        apply=['shared', 'd_ball'])
    add('S5', 'st_330', 'od', 'Tube OD at s ≈ 330 (bare spot)', 'caliper', est_station('st_330'), 'video',
        apply=['station_od', 'st_330'])
    add('S5', 'st_330', 'circumference', 'Strip around the tube at s ≈ 330', 'strip', math.pi * est_station('st_330'),
        '', apply=['station_circ', 'st_330'])
    add('S5', 'st_socket', 'od', 'Neck socket receiver OD (s ≈ 495)', 'caliper', est_station('st_socket'), 'video',
        apply=['station_od', 'st_socket'])
    add('S5', 'tenon', 'od', 'Neck tenon OD (neck removed) – best single scale check', 'caliper', 96 * 0.2968 * k,
        'video 96 px', apply=['misc', 'tenon_od'])
    # ---- S6 (P3)
    add('S6', 'std_pearl_lh', 'standoff', 'LH pearl touches: top above the tube, at pearl_lh2', 'caliper depth',
        res['pearl_lh2']['standoff'], 'video', apply=['shared', 'std_pearl_lh'])
    add('S6', 'd_pearl_small', 'd', 'Small pearl touch Ø (pearl_lh3)', 'caliper', res['pearl_lh3']['d'], 'video',
        apply=['shared', 'd_pearl_small'])
    for i in ('cup_lh1', 'cup_lh2', 'cup_lh3', 'cup_lh4'):
        add('S6', i, 's', 'LH cup centre s (hidden under its pearl; assumed so far)', 'ruler', res[i]['s'], 'assumed')
    add('S6', 'std_lh', 'standoff', 'LH stack: cup top above the tube (at cup_lh1)', 'caliper depth',
        res['cup_lh1']['standoff'], 'assumed', apply=['shared', 'std_lh'])
    add('S6', 'd_lh', 'd', 'LH stack: cup outer Ø (at cup_lh1)', 'caliper', res['cup_lh1']['d'], 'assumed',
        apply=['shared', 'd_lh'])
    for i in ('cup_ua', 'cup_ub', 'cup_uc'):
        add('S6', i, 'd', 'Upper cup outer Ø (graded sizes)', 'caliper', res[i]['d'], 'video')
    add('S6', 'std_palm', 'standoff', 'Upper cups ua/ub/uc: cup top above the tube (at cup_ub)', 'caliper depth',
        res['cup_ub']['standoff'], 'assumed', apply=['shared', 'std_palm'])
    add('S6', 'octave_touch', 'standoff', 'Octave touch: top above the tube', 'caliper depth',
        res['octave_touch']['standoff'], 'video')
    add('S6', 'octave_touch', 'd', 'Octave touch Ø', 'caliper', res['octave_touch']['d'], 'video')
    for rid in ('rod_top_long', 'rod_top_short', 'rod_low_upper'):
        add('S6', rid, 'standoff', 'Rod top above the tube surface, next to a post', 'caliper depth', res[rid]['standoff'],
            'video')
        for pid in res[rid]['posts']:
            add('S6', pid, 's', f'Post of {rid}: s of the post centre', 'ruler', res[pid]['s'], 'assumed',
                apply=['field', pid, 's'])
    add('S6', 'p_strap', 'standoff', 'Strap-ring lug: top above the tube (if visible)', 'caliper depth',
        res['p_strap']['standoff'], 'assumed')
    add('S6', 'thumb_rest_screw', 'd', 'Thumb-rest screw head Ø', 'caliper', res['thumb_rest_screw']['d'], 'assumed')
    so = list(SESSIONS)
    rows.sort(key=lambda r: (so.index(r['session']), AREAS.index(r['area'])))     # stable: keeps the order inside an area
    return rows


def readings_count(rows):
    """number of readings: boxes that count (pair = 2, triple = 3, single/text = 1)."""
    n = lambda r: dict(pair=2, triple=3).get(r['mode'], 1)
    by_p, by_s = {}, {}
    for r in rows:
        by_p[r['priority']] = by_p.get(r['priority'], 0) + 1
        by_s[r['session']] = by_s.get(r['session'], 0) + 1
    return dict(rows=len(rows), boxes=sum(n(r) for r in rows), rows_by_priority=dict(sorted(by_p.items())),
                rows_by_session=dict(sorted(by_s.items())),
                numeric_rows=sum(1 for r in rows if r['mode'] != 'text'))


# ------------------------------------------------------------------------------------- CSV + sheet
CSV_COLS = ['row', 'session', 'priority', 'area', 'id', 'quantity', 'what', 'tool', 'unit', 'estimate', 'mode',
            'value_1', 'value_2', 'value_3', 'notes', 'measured_on']


def write_csv(rows, path):
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, CSV_COLS, extrasaction='ignore')
        w.writeheader()
        for r in rows:
            w.writerow({**r, 'value_1': '', 'value_2': '', 'value_3': '', 'notes': '', 'measured_on': ''})


CSS = """
@page { size: A4; margin: 11mm 10mm 12mm 10mm; }
body { font-family: 'DejaVu Sans', sans-serif; font-size: 8.2pt; color: #111; }
.intro p, .intro li { line-height: 1.27; }
h1 { font-size: 15pt; margin: 0 0 2mm 0; } h2 { font-size: 11pt; margin: 4mm 0 1.5mm 0; }
h3 { font-size: 9.5pt; margin: 3mm 0 1mm 0; }
p, li { line-height: 1.32; margin: 0.6mm 0; } ul { margin: 0.5mm 0 0.5mm 4mm; padding-left: 3mm; }
.grey { color: #888; } .small { font-size: 7.4pt; }
table.r { border-collapse: collapse; width: 100%; page-break-inside: auto; }
table.r tr { page-break-inside: avoid; }
table.r th { font-size: 7.2pt; text-align: left; border-bottom: 1px solid #333; padding: 0.8mm 1mm; }
table.r td { border-bottom: 0.5px solid #bbb; padding: 1.1mm 1mm; vertical-align: top; }
td.id { font-family: 'DejaVu Sans Mono', monospace; font-size: 7.6pt; white-space: nowrap; }
td.p { text-align: center; font-weight: bold; }
.box { display: inline-block; width: 15mm; height: 6.2mm; border: 1px solid #333; margin-right: 1.2mm; position: relative; }
.box.c { border-style: dashed; border-color: #999; }
.box span { position: absolute; left: 0.5mm; top: -0.3mm; font-size: 5.5pt; color: #999; }
.box.wide { width: 33mm; }
td.notes { width: 26mm; border-left: 0.5px solid #ddd; }
tr.area td { background: #eee; font-weight: bold; font-size: 7.8pt; padding: 0.8mm 1mm; }
.sess h2 { break-after: avoid; } .first { page-break-before: always; }
.intro { font-size: 7.9pt; }
.est { font-size: 7pt; color: #888; }
.kv td { padding: 0.4mm 2mm 0.4mm 0; vertical-align: top; }
.fig { border: 1px solid #ccc; padding: 2mm; margin: 2mm 0; }
"""


def sheet_html(P, ctx, rows):
    tref = theta_ref(P)
    k, mpp, scl = EM.scale_factor(P)
    cnt = readings_count(rows)
    e = html.escape
    H = [f'<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>']
    H.append('<div class="intro"><h1>EMEO MK1 keywork – measurement sheet</h1>')
    H.append(f'<p class="small grey">Generated {datetime.date.today()} from cad/components/emeo_model.yaml by '
             f'measure_kit.py. {cnt["rows"]} rows / {cnt["boxes"]} boxes. Grey numbers = current model estimate at scale '
             f'"{scl}" ({mpp:.4f} mm/px) – may be ~7 % too large; they are hints, not targets. Feature IDs: see feature_map.pdf.</p>')
    H.append("""
<h2>1. Zero for s (height along the tube)</h2>
<p><b>s = 0 is the plane that touches the gold metal ring at the bottom from below</b> – the lowest points of the metal ring,
where it meets the black cap. This is exactly the model's s = 0 (emeo_model.yaml: body profile starts at s = 0 with the
ring's chamfer; the black cap and its boss stick out below, to s ≈ −3). s runs up the tube to the neck socket
(top face of the socket ≈ 520 in the model). s of a feature = height of its <b>centre</b> above that plane, measured
parallel to the tube axis.</p>
<ul>
<li><b>How:</b> lay the EMEO on its side on a table. Push a flat block (book, square) against the bottom, with two equal
spacers (e.g. two identical coins or 10 mm blocks) between block and metal ring so the black cap boss hangs free.
s = ruler reading from the block face minus the spacer thickness. Or stand the EMEO on the two spacers and read heights.</li>
<li>Use a steel ruler or tape laid along the tube; read square to the axis (use a set square against the ruler).
s up to ~150 mm: caliper depth rod from the block is better.</li>
<li>Check once: the top face of the neck socket gives the body length (S1).</li>
</ul>
<h2>2. Zero for θ (angle around the tube)</h2>""")
    H.append(f"""<p><b>θ<sub>meas</sub> = 0 is the centre of the thumb-rest screw head</b> (feature thumb_rest_screw; calib angle
θ = {tref:.1f}° in the video convention, i.e. near the player side, the side the camera sees at frame 0). It is easy to find
again and sits on the flat thumb-rest plate. Carry it along the tube as a straight pencil / tape line: lay a steel ruler on
the tube through the screw centre so it touches the tube along its length (it then lies along the axis direction) and
draw along it. On the printed collar H, mark the same line (S2).</p>
<ul>
<li><b>+θ direction:</b> counterclockwise seen from the bottom end looking up the axis. With the EMEO upright (neck up) and the
thumb rest facing you, <b>+θ runs to your LEFT</b>: from the thumb rest you reach the low-key guard rod (rod_guard_low,
≈ +86°) after about a quarter turn, the right-hand pearl touches (≈ +214°) after more than half a turn; the upper cups
cup_ua/ub (≈ −45°) are to the right. <b>Check this on the instrument first</b>; if it is the other way round, write
"mirrored" in the notes of row pearl_rh1.theta_arc and stop measuring arcs.</li>
<li>Arcs: put the strip's 0 on the θ₀ line, wrap it in the +θ direction (to your left) and read at the centre of the
feature. The importer converts arc → θ with the circumference measured on the same strip at that height
(θ = θ₀ + 360° · arc / circumference). Only the θ₀ arcs are on this sheet: the video gives θ to about ±1 mm of arc, the
strip ±1 mm – no better.</li>
</ul>
<h2>3. Standoff and heights with the caliper depth rod</h2>
<ul>
<li><b>Standoff</b> = how far the TOP of a feature (post ball, rod, cup top, touch, plate) stands above the tube surface
right beside it, measured radially (square to the tube).</li>
<li>Close the caliper, open the depth rod a little. Rest the end of the caliper beam on the top of the feature, hold the
caliper square to the tube (radial: it points at the tube axis) and push the depth rod down until it touches the bare tube
surface right next to the feature. Read. Repeat once blind (P1 rows have two boxes A and B).</li>
<li>Rods: next to the lowest post. Cups: beside the cup, at the cup centre's height. Diameters (Ø): outer jaws, the
largest reading.</li>
<li>P1 rows: fill A, cover it, take B independently. If A and B differ by more than 0.2 mm (caliper), 0.5 mm (ruler) or
1 mm (strip), take a third reading C. The importer takes the agreeing pair.</li>
</ul>
<h2>4. Outlines and photos</h2>
<ul>
<li><b>Flat parts</b> (thumb-rest plate, side touches): lay thin mm grid paper on the part and rub with a soft pencil, or trace
around it. Mark on the paper: an arrow toward the neck (+s), "+θ" on the left side when seen from outside, and the point
you used as its s/θ centre. Write the file / sheet name into the row; the outline is typed into the yaml later as
outline: [[x, y], …] (x toward the neck, y toward +θ, seen from outside).</li>
<li><b>Photos of the instrument:</b> tape a ruler along the tube side <i>at the depth of the tube axis</i> (on the side
facing the camera, along the axis). Do NOT put grid paper behind the instrument: it is 25–50 mm behind the silhouette
and gives a wrong scale. Shoot from ≥ 1.5 m with zoom, square to the tube (S3: 4 photos at θ 0 / 90 / 180 / 270).</li>
</ul>
<h2>5. After measuring</h2>
<p>Type the readings into <span class="id">sheet.csv</span> (columns value_1 / value_2 / value_3 = boxes A / B / C,
notes, measured_on), then <span class="id">cd cad && python -m tools.emeo_from_video.measure_kit import
build/emeo_measure/sheet.csv</span> (dry run, prints the yaml diff) and again with <span class="id">--write</span>.
Rebuild and validate: <span class="id">python -m tools.emeo_from_video.emeo_model --validate --sources</span>.</p>
<h3>Readings per session (rows / priority)</h3><table class="kv">""")
    for s, (t, _) in SESSIONS.items():
        rs = [r for r in rows if r['session'] == s]
        if rs:
            pp = {p: sum(1 for r in rs if r['priority'] == p) for p in (1, 2, 3)}
            H.append(f'<tr><td>{e(t)}</td><td>{len(rs)} rows</td><td>P1 {pp[1]} · P2 {pp[2]} · P3 {pp[3]}</td></tr>')
    H.append('</table>')
    H.append('<p class="small grey">Tools: digital caliper with depth rod (150 mm), steel ruler 500–600 mm or tape, set '
             'square, the printed strip (S0), feeler gauges, pencil, masking tape, kitchen scale, camera.</p></div>')
    # sessions
    for s, (t, desc) in SESSIONS.items():
        rs = [r for r in rows if r['session'] == s]
        if not rs:
            continue
        H.append(f'<div class="sess{" first" if s == "S0" else ""}"><h2>{e(t)}</h2>' + (f'<p>{e(desc)}</p>' if desc else ''))
        H.append('<table class="r"><tr><th>#</th><th>P</th><th>ID</th><th>what to measure · tool · '
                 '<span class="grey">estimate</span></th><th>reading (mm unless noted)</th><th>notes</th></tr>')
        area = None
        for r in rs:
            if r['area'] != area:
                area = r['area']
                H.append(f'<tr class="area"><td colspan="6">{e(area)}</td></tr>')
            n = rows.index(r) + 1
            est = r['estimate']
            est_t = f'≈ {e(est)} {e(r["unit"]) if est and r["unit"] not in ("", "✓") and not est.startswith("≈") else ""}'
            est_t = (est_t + (f' ({e(r["est_src"])})' if r['est_src'] else '')) if est else ''
            if r['mode'] == 'text':
                boxes = '<span class="box wide"></span>'
            elif r['mode'] == 'pair':
                boxes = '<span class="box"><span>A</span></span><span class="box"><span>B</span></span>' \
                        '<span class="box c"><span>C if A≠B</span></span>'
            elif r['mode'] == 'triple':
                boxes = '<span class="box"><span>1</span></span><span class="box"><span>2</span></span>' \
                        '<span class="box"><span>3</span></span>'
            else:
                boxes = '<span class="box"></span>'
            H.append(f'<tr><td class="small grey">{n}</td><td class="p">{r["priority"]}</td>'
                     f'<td class="id">{e(r["id"])}<br><span class="grey">{e(r["quantity"])}</span></td>'
                     f'<td>{e(r["what"])} <span class="small">· {e(r["tool"])}</span><br><span class="est">{est_t}</span></td>'
                     f'<td style="white-space:nowrap">{boxes}</td><td class="notes"></td></tr>')
        H.append('</table></div>')
    H.append('</body></html>')
    return '\n'.join(H)


def html_to_pdf(html_path, pdf_path, landscape=False):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.goto(Path(html_path).resolve().as_uri())
        pg.pdf(path=str(pdf_path), prefer_css_page_size=True, print_background=True, landscape=landscape)
        b.close()
    # Chromium rounds A4 to 594.96 × 841.92 pt; some print drivers then treat it as "not A4" and fit it to the
    # page. Write the exact A4 box (same string length, so the xref offsets stay valid).
    raw = Path(pdf_path).read_bytes()
    for a_, b_ in ((b'594.95996 841.91998', b'595.27559 841.88977'), (b'841.91998 594.95996', b'841.88977 595.27559')):
        raw = raw.replace(b'/MediaBox [0 0 ' + a_ + b']', b'/MediaBox [0 0 ' + b_ + b']')
    Path(pdf_path).write_bytes(raw)


def cmd_sheet(a):
    OUT.mkdir(parents=True, exist_ok=True)
    P, ctx = model()
    rows = readings(P, ctx)
    write_csv(rows, OUT / 'sheet.csv')
    (OUT / 'sheet.html').write_text(sheet_html(P, ctx, rows))
    html_to_pdf(OUT / 'sheet.html', OUT / 'sheet.pdf')
    cnt = readings_count(rows)
    (OUT / 'sheet_counts.json').write_text(json.dumps(cnt, indent=1))
    print(OUT / 'sheet.pdf', OUT / 'sheet.csv'); print(json.dumps(cnt))


# ------------------------------------------------------------------------------------- strips / bands
# Print layout: portrait A4 at exactly 210 × 297 mm, each printed page followed by a blank page (duplex printers
# then leave the backs empty, so cutting never cuts through anything), 8+ mm gaps between parts, and everything
# long running down the page. Printers that always fit to page shrink the print a little, possibly differently in
# x and y: every long part runs in y and each page carries a 100 mm bar in y (plus one in x), so the caliper
# reading of the bar gives the correction (the importer divides strip readings by it).
PRINT_CSS = """
@page { size: 210mm 297mm; margin: 0; }
body { margin: 0; font-family: 'DejaVu Sans', sans-serif; }
.page { width: 210mm; height: 297mm; position: relative; page-break-after: always; overflow: hidden; }
.t { position: absolute; left: 18mm; top: 14mm; font-size: 7.6pt; width: 174mm; line-height: 1.3; }
.back { position: absolute; left: 0; width: 210mm; top: 145mm; text-align: center; font-size: 7pt; color: #bbb; }
svg { position: absolute; left: 0; top: 0; }
"""
PAGE_TOP = 50.0             # content starts below the title block
PAGE_BOTTOM = 283.0


def _scale_strip(x0, y0, L, h, start=0.0, label=None, deg=None):
    """svg group: a strip of length L mm at (x0, y0) mm, mm ticks (or degree ticks when deg = circumference)."""
    g = [f'<rect x="{x0}" y="{y0}" width="{L}" height="{h}" fill="none" stroke="#000" stroke-width="0.15"/>']
    if deg is None:
        for i in range(int(round(L)) + 1):
            v = start + i
            x = x0 + i
            tl = 5 if v % 10 == 0 else 3.5 if v % 5 == 0 else 2
            g.append(f'<line x1="{x:.3f}" y1="{y0}" x2="{x:.3f}" y2="{y0 + tl}" stroke="#000" stroke-width="0.12"/>')
            if v % 10 == 0:
                g.append(f'<text x="{x:.3f}" y="{y0 + 8.2}" font-size="2.6" text-anchor="middle">{int(v)}</text>')
    else:
        C = deg
        mm_deg = C / 360.0
        step = 1 if mm_deg >= 0.6 else 2                    # minor tick spacing (deg), >= 0.6 mm apart
        lab = 10 if 10 * mm_deg >= 7.5 else 30               # label spacing so labels never touch
        v = math.ceil((start - 1e-9) / step) * step
        while True:
            x = x0 + (v - start) * mm_deg
            if x > x0 + L + 1e-6:
                break
            tl = 6 if v % lab == 0 else 4.5 if v % 10 == 0 else 3.2 if v % 5 == 0 else 2
            g.append(f'<line x1="{x:.3f}" y1="{y0}" x2="{x:.3f}" y2="{y0 + tl}" stroke="#000" stroke-width="0.12"/>')
            if v % lab == 0:
                g.append(f'<text x="{x:.3f}" y="{y0 + 9.0}" font-size="2.6" text-anchor="middle">{int(v) % 360}°</text>')
            v += step
    if label:
        g.append(f'<text x="{x0 + 1}" y="{y0 + h - 0.9}" font-size="2.0" fill="#555">{html.escape(label)}</text>')
    return '\n'.join(g)

def check_bars(x=18.0, y=PAGE_TOP, label='this page'):
    """100 mm bar running down the page at x (the one the readings use) + a 100 mm bar across the page bottom."""
    v = (f'<rect x="{x}" y="{y}" width="4" height="100" fill="#000"/>'
         f'<line x1="{x - 2}" y1="{y}" x2="{x + 6}" y2="{y}" stroke="#000" stroke-width="0.2"/>'
         f'<line x1="{x - 2}" y1="{y + 100}" x2="{x + 6}" y2="{y + 100}" stroke="#000" stroke-width="0.2"/>'
         f'<text transform="translate({x + 8.5},{y}) rotate(90)" font-size="2.8">↕ 100.0 mm check bar ({label}, '
         f'along the strips): caliper it, enter it in S0</text>')
    yb = PAGE_BOTTOM + 3
    h = (f'<rect x="18" y="{yb}" width="100" height="3" fill="#000"/>'
         f'<line x1="18" y1="{yb - 1.5}" x2="18" y2="{yb + 4.5}" stroke="#000" stroke-width="0.2"/>'
         f'<line x1="118" y1="{yb - 1.5}" x2="118" y2="{yb + 4.5}" stroke="#000" stroke-width="0.2"/>'
         f'<text x="121" y="{yb + 2.6}" font-size="2.6">↔ 100.0 mm across (only to see whether the printer squashes)</text>')
    return v + h


def _vertical(x, y, inner, w):
    """place a group drawn along +x (0..L, 0..w) so that it runs down the page from (x, y), w mm wide."""
    return f'<g transform="translate({x + w},{y}) rotate(90)">{inner}</g>'


def _vstrips(L, h, label, deg=None, x0=34.0, n_max=7):
    """vertical strips of total length L, side by side; split in 2 parts with an overlap mark when too long."""
    room = PAGE_BOTTOM - PAGE_TOP
    parts = [(0.0, L)] if L <= room else [(0.0, L / 2 + 10), (L / 2 - 10, L)]
    pitch = h + 9.0
    n = max(1, int((192 - x0 - h) // pitch) + 1)
    n = min(n, n_max) // len(parts) * len(parts)
    g, x = [], x0
    for j in range(n // len(parts)):
        for pi, (a, b) in enumerate(parts):
            lab = f'{label} – part {pi + 1}/{len(parts)}' if len(parts) > 1 else label
            start = a if deg is None else a / deg * 360.0
            inner = _scale_strip(0, 0, b - a, h, start, lab, deg=deg)
            if len(parts) > 1:      # overlap mark: glue part 2 so its mark lies on part 1's mark
                xm = (L / 2) if pi == 0 else 10.0
                inner += (f'<path d="M{xm:.2f},{h} l-1.5,2.5 l3,0 z" fill="#c00"/>'
                          f'<text x="{xm + 2:.2f}" y="{h + 2.5}" font-size="2.2" fill="#c00">overlap mark</text>')
            g.append(_vertical(x, PAGE_TOP, inner, h))
            x += pitch
    return '\n'.join(g)


# The owner's university printer always fits the page to its printable area: a 200 mm band came out 192 mm
# (2026-11-27). The print is pre-scaled by 1 / PRINTER_SCALE about the page centre so it comes out at true size
# there; --printer-scale 1 gives an unscaled print. The check bars / card readings still correct any residual.
PRINTER_SCALE = [0.96, 0.96]        # measured [x, y] print size / nominal; x assumed = y until measured


def print_html(pages, backs=True):
    """pages: [(title html, svg in mm on a 210 × 297 page)]; a blank back page after each page."""
    H = [f'<!doctype html><html><head><meta charset="utf-8"><style>{PRINT_CSS}</style></head><body>']
    kx, ky = 1 / PRINTER_SCALE[0], 1 / PRINTER_SCALE[1]
    tf = f'translate(105,148.5) scale({kx:.5f},{ky:.5f}) translate(-105,-148.5)'
    note = ('' if (kx, ky) == (1, 1) else
            f'<text x="105" y="8" font-size="2.3" fill="#888" text-anchor="middle">pre-scaled × {kx:.4f} / {ky:.4f} '
            f'(x / y) for a printer that prints at {PRINTER_SCALE[0] * 100:.1f} / {PRINTER_SCALE[1] * 100:.1f} %; on a '
            f'printer at true 100 % this page comes out too large</text>')
    for i, (title, svg) in enumerate(pages):
        H.append(f'<div class="page"><div class="t">{title}</div>'
                 f'<svg width="210mm" height="297mm" viewBox="0 0 210 297" xmlns="http://www.w3.org/2000/svg">'
                 f'<g transform="{tf}">{svg}</g>{note}</svg></div>')
        if backs:
            H.append(f'<div class="page"><div class="back">back of sheet {i + 1} – intentionally blank</div></div>')
    H.append('</body></html>')
    return '\n'.join(H)


def print_pdf(name, pages):
    (OUT / f'{name}.html').write_text(print_html(pages))
    html_to_pdf(OUT / f'{name}.html', OUT / f'{name}.pdf')
    print(OUT / f'{name}.pdf')


PRINT_NOTE = ('Made for a printer that shrinks the page to fit (see the grey note at the top); any remaining '
              'difference is fine, the check bars measure it. '
              'Odd pages carry the print; the even pages are blank backs for double-sided printers.')


def cmd_strip(a):
    OUT.mkdir(parents=True, exist_ok=True)
    title = ('<b>EMEO measuring strips: plain mm scale 0–200.</b> ' + PRINT_NOTE + ' Caliper the vertical 100 mm '
             'bar (sheet row kit.check_bar). Cut along the outer lines. Use: circumference = wrap once around the '
             'tube at a height s, read where the 0 meets the scale; arc = 0 on the θ₀ line (thumb-rest screw), wrap in '
             '+θ direction (to your LEFT, neck up), read at the feature centre. Note s of the wrap.')
    OUT.joinpath('angle_bands.html').unlink(missing_ok=True)
    print_pdf('angle_bands', [(title, check_bars(label='strip page') + _vstrips(200.0, 14.0, 'EMEO strip 0–200 mm'))])


def cmd_bands(a):
    OUT.mkdir(parents=True, exist_ok=True)
    C = float(a.circ)
    lab = f'EMEO degree band, circumference {C:.1f} mm' + (f' at s = {a.s:g}' if a.s is not None else '')
    title = (f'<b>{html.escape(lab)}.</b> 0° on the θ₀ line (thumb-rest screw), wrap in +θ direction (to your LEFT, neck '
             f'up). Degrees are θ<sub>meas</sub> (θ<sub>calib</sub> = θ<sub>meas</sub> + θ₀). Valid only at the height where '
             f'the circumference was measured. ' + PRINT_NOTE + ' If the bar does not read 100.0 ± 0.3, the degrees '
             f'are off by the same factor: tell Claude the reading and it makes a corrected band.')
    print_pdf(f'angle_band_{C:.1f}'.replace('.', '_'), [(title, check_bars(label='band page') + _vstrips(C, 14.0, lab, deg=C))])


# ------------------------------------------------------------------------------------- photo targets
# ArUco/ChArUco targets for photo measurements. Geometry in mm; band frame: u along the band from its 0 line,
# v up from the band's lower edge (band worn with the scale edge toward the neck). Kept here so the photo
# analysis reads the same numbers (photo_targets.json is written next to the PDF).
ARUCO_DICT = 'DICT_4X4_250'
TARGETS = dict(
    card=dict(kind='charuco', squares=[7, 5], square=15.0, marker=11.0, ids=list(range(0, 17))),
    mini_1=dict(kind='charuco', squares=[5, 4], square=8.0, marker=6.0, ids=list(range(40, 50))),
    mini_2=dict(kind='charuco', squares=[5, 4], square=8.0, marker=6.0, ids=list(range(50, 60))),
    mini_3=dict(kind='charuco', squares=[5, 4], square=8.0, marker=6.0, ids=list(range(60, 70))),
    band_a=dict(kind='band', length=200.0, height=22.5, marker=10.0, u=[8.0 + 14 * i for i in range(14)],
                v=[2.0, 12.0], ids=list(range(100, 114))),
    band_b=dict(kind='band', length=200.0, height=22.5, marker=10.0, u=[8.0 + 14 * i for i in range(14)],
                v=[2.0, 12.0], ids=list(range(120, 134))),
)
PX_MM = 24          # raster for the ChArUco boards: 11 mm and 6 mm markers -> whole pixels per bit


def _aruco():
    import cv2
    return cv2, cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, ARUCO_DICT))


def _charuco_svg(t, x0, y0, title, short=False):
    import base64
    cv2, d = _aruco()
    nx, ny = t['squares']
    b = cv2.aruco.CharucoBoard((nx, ny), t['square'], t['marker'], d, np.array(t['ids']))
    w, h = nx * t['square'], ny * t['square']
    img = b.generateImage((int(w * PX_MM), int(h * PX_MM)), marginSize=0, borderBits=1)
    png = base64.b64encode(cv2.imencode('.png', img)[1].tobytes()).decode()
    m = 4.0
    ids = f'ids {t["ids"][0]}–{t["ids"][-1]}'
    l1 = f'{html.escape(title)} · {ids}' if short else f'{html.escape(title)}: {nx} × {ny} squares of {t["square"]:.1f} mm, {ids}'
    return (f'<rect x="{x0 - m}" y="{y0 - m}" width="{w + 2 * m}" height="{h + 2 * m}" fill="none" stroke="#999" '
            f'stroke-width="0.15" stroke-dasharray="1.5 1"/>'
            f'<image x="{x0}" y="{y0}" width="{w}" height="{h}" preserveAspectRatio="none" style="image-rendering:pixelated" '
            f'href="data:image/png;base64,{png}"/>'
            f'<text x="{x0}" y="{y0 + h + m + 3.4}" font-size="2.5">{l1}</text>'
            f'<text x="{x0}" y="{y0 + h + m + 6.8}" font-size="2.5"><tspan font-weight="bold">{w:.1f} × {h:.1f} mm</tspan>'
            f'{"" if short else " (caliper check)"}</text>')


def _band_inner(t):
    """band drawn along +x at the origin (band frame: u = x, v = H - y)."""
    cv2, d = _aruco()
    L, H, ms = t['length'], t['height'], t['marker']
    g = [_scale_strip(0, 0, L, H)]
    g.append(f'<rect x="-0.3" y="0" width="0.8" height="{H}" fill="#c00"/>'
             f'<text x="-1.5" y="{H / 2 + 1}" font-size="2.6" fill="#c00" text-anchor="end">θ₀</text>')
    for u, i in zip(t['u'], t['ids']):
        bits = cv2.aruco.generateImageMarker(d, int(i), 6)
        c = ms / 6
        mx, my = u - ms / 2, H - t['v'][1]          # svg y grows down; v grows up from the lower edge
        for r in range(6):
            for k in range(6):
                if bits[r, k] < 128:
                    g.append(f'<rect x="{mx + k * c:.3f}" y="{my + r * c:.3f}" width="{c + 0.02:.3f}" height="{c + 0.02:.3f}"/>')
    return '\n'.join(g)


def cmd_targets(a):
    OUT.mkdir(parents=True, exist_ok=True)
    T = TARGETS
    t1 = ('<b>EMEO photo targets, sheet 1: reference cards.</b> ' + PRINT_NOTE + ' Caliper the big card\'s pattern '
          '(nominal 105.0 × 75.0 mm) and enter both readings in S0: they give the true size even if the printer '
          'squashed it. Glue the cards flat onto stiff card or foam board, then cut along the dashed lines. A bent '
          'card gives wrong numbers. Big card: camera calibration (≈ 10 photos from different angles, card filling '
          '⅓–½ of the frame) and scale in close-ups. Mini cards: close-ups between the keys.')
    p1 = [_charuco_svg(T['card'], 18, PAGE_TOP, 'Card'), _charuco_svg(T['card'], 18, PAGE_TOP + 98, 'Card (spare)')]
    for j, k in enumerate(('mini_1', 'mini_2', 'mini_3')):
        p1.append(_charuco_svg(T[k], 18 + j * 58, PAGE_TOP + 196, k.replace('_', ' ').capitalize(), short=True))
    t2 = ('<b>EMEO photo targets, sheet 2: marker bands.</b> ' + PRINT_NOTE + ' Caliper band A\'s own scale from the '
          'red 0 line to the 100 mark (row kit.band_check). Cut out along the outer lines. Band A: lower edge (marker '
          'side) on the step just above the metal ring, scale edge toward the neck, red 0 line on θ₀ (thumb-rest screw '
          'centre), wrap in +θ direction (to your LEFT, neck up). Read where the 0 line meets the scale after one turn '
          '(= circumference), cut the tail ~10 mm past it and tape it down flat. Band B (optional): the same at a bare '
          'spot higher up (e.g. s ≈ 330). Enter s, circumference and θ₀ reading in S0.')
    p2 = []
    pitch = T['band_a']['height'] + 14.0
    for j, (k, lab) in enumerate((('band_a', 'Band A'), ('band_b', 'Band B'), ('band_a', 'A spare'),
                                  ('band_b', 'B spare'))):
        x = 34 + j * pitch; t = T[k]
        p2.append(_vertical(x, PAGE_TOP, _band_inner(t), t['height']))
        yl = PAGE_TOP + t['length'] + 6
        p2.append(f'<text x="{x}" y="{yl}" font-size="3" font-weight="bold">{lab}</text>'
                  f'<text x="{x}" y="{yl + 4}" font-size="2.3">ids {t["ids"][0]}–{t["ids"][-1]}</text>'
                  f'<text x="{x}" y="{yl + 7.5}" font-size="2.3">scale edge → neck</text>')
    p2.append(check_bars(x=172, label='band page'))
    print_pdf('photo_targets', [(t1, '\n'.join(p1)), (t2, '\n'.join(p2))])
    (OUT / 'photo_targets.json').write_text(json.dumps(dict(dict=ARUCO_DICT, targets=T), indent=1))


# ------------------------------------------------------------------------------------- importer
def _num(x):
    try:
        return float(str(x).replace(',', '.').strip())
    except ValueError:
        return None


def accept(row, values):
    """-> (value, status). pair: A/B within tol (else the agreeing pair of A/B/C); triple: mean; single: value."""
    tol = TOL.get(row['tool'].split(' ')[0].split('/')[0].strip(), 0.5)
    if row['mode'] == 'text':
        t = ' / '.join(v for v in values if v.strip())
        return (t, 'ok') if t else (None, 'empty')
    nums = [_num(v) for v in values if str(v).strip()]
    if any(n is None for n in nums):
        return None, f'not a number: {values}'
    if not nums:
        return None, 'empty'
    if row['mode'] == 'pair':
        if len(nums) == 1:
            return nums[0], 'single reading (P1 wants two)'
        a, b = nums[0], nums[1]
        if abs(a - b) <= tol:
            return (a + b) / 2, 'ok'
        if len(nums) >= 3:
            c = nums[2]
            pairs = [(abs(x - y), (x + y) / 2) for x, y in ((a, c), (b, c)) if abs(x - y) <= tol]
            if pairs:
                return min(pairs)[1], 'ok (C)'
        return None, f'A/B/C disagree by more than {tol} mm: {nums}'
    if row['mode'] == 'triple':
        sp = max(nums) - min(nums)
        return sum(nums) / len(nums), 'ok' if sp <= 2 * tol else f'spread {sp:.2f} mm (> {2 * tol})'
    return nums[0], 'ok'


def _set_measured(entry, key, value, raw=None):
    old = entry.get(key)
    if EM.is_srcdict(old):
        new = dict(old)
    elif old is None:
        new = {}
    else:
        new = {EM.entry_source(entry): old}
    new['measured'] = round(float(value), 2) if isinstance(value, (int, float)) else value
    if raw:
        new['raw'] = raw
    entry[key] = new


def _set_measured_elem(entry, key, idx, value):
    old = entry.get(key)
    if not EM.is_srcdict(old):
        old = {EM.entry_source(entry): old}
    old = dict(old)
    n = max(len(v) for s, v in old.items() if s in EM.SRC and v is not None)
    m = list(old.get('measured') or [None] * n)
    m[idx] = round(float(value), 2)
    old['measured'] = m
    entry[key] = old


def import_csv(csv_path, P, date=None, allow_est_circ=False):
    """apply a filled sheet.csv to the yaml dict P (in place) -> list of (row, status, message)."""
    date = date or str(datetime.date.today())
    rows_def = {r['row']: r for r in readings(*model(P))}
    with open(csv_path, newline='') as f:
        rows = list(csv.DictReader(f))
    find = {}
    for D in (P['features'], P.get('posts', []), P.get('shared', []), P.get('circumference_at_s', [])):
        for e in D:
            find[e['id']] = e
    misc = P.setdefault('misc_measured', {}) or {}
    P['misc_measured'] = misc
    log = []
    got = {}
    for r in rows:
        d = rows_def.get(r['row'])
        if d is None:
            log.append((r['row'], 'skip', 'unknown row (sheet regenerated?)')); continue
        v, status = accept(d, [r.get('value_1', ''), r.get('value_2', ''), r.get('value_3', '')])
        if v is None:
            if status != 'empty':
                log.append((r['row'], 'REJECT', status))
            continue
        got[r['row']] = (d, v, status, r.get('measured_on') or date, r.get('notes', ''))
    # strip correction from the check bar
    f_strip = 1.0
    if 'kit.check_bar' in got:
        f_strip = 100.0 / got['kit.check_bar'][1]
        log.append(('kit.check_bar', 'ok', f'strip readings x {f_strip:.4f}'))
    f_band = 1.0                    # marker bands are on another page: their own scale is checked separately
    if 'kit.band_check' in got:
        f_band = 100.0 / got['kit.band_check'][1]
        log.append(('kit.band_check', 'ok', f'band readings x {f_band:.4f}'))

    def stamp(e, when):
        if isinstance(e, dict) and 'measured_on' in e or isinstance(e, dict) and e.get('id'):
            e['measured_on'] = when

    def circ_of(sid):
        st = find[sid]
        v, s = EM.resolve(st.get('circumference'), 'assumed')
        if s == 'measured':
            return float(v)
        v, s = EM.resolve(st.get('od'), 'assumed')
        if s == 'measured':
            return math.pi * float(v)
        if allow_est_circ and v is not None:
            return math.pi * float(v)
        return None

    od_parts = {}
    order = sorted(got, key=lambda x: 0 if got[x][0]['apply'][0] in ('station_circ', 'station_od', 'station_od_part',
                                                                      'station_s') else 1)
    for rid in order:
        d, v, status, when, notes = got[rid]
        ap = d['apply']; kind = ap[0]
        raw = None
        if d['tool'] == 'strip' and isinstance(v, float):
            f_ = f_band if d['id'].startswith('band_') else f_strip
            raw = f'{v:g} mm on the strip' + (f' x {f_:.4f}' if f_ != 1 else '')
            v = v * f_
        msg = f'{v:.2f}' if isinstance(v, float) else str(v)
        if kind == 'field':
            e = find[ap[1]]
            _set_measured(e, ap[2], v, raw); stamp(e, when)
        elif kind == 'shared':
            e = find[ap[1]]; _set_measured(e, 'value', v, raw); e['measured_on'] = when
        elif kind == 'size':
            e = find[ap[1]]; _set_measured_elem(e, 'size', ap[2], v); stamp(e, when)
        elif kind == 'station_s':
            find[ap[1]]['s'] = round(v, 1)
        elif kind == 'station_od':
            e = find[ap[1]]; _set_measured(e, 'od', v); e['measured_on'] = when
        elif kind == 'station_od_part':
            od_parts.setdefault(ap[1], []).append(v)
            e = find[ap[1]]; _set_measured(e, 'od', sum(od_parts[ap[1]]) / len(od_parts[ap[1]]),
                                          f'mean of {len(od_parts[ap[1]])} directions'); e['measured_on'] = when
        elif kind == 'station_circ':
            e = find[ap[1]]; _set_measured(e, 'circumference', v, raw); e['measured_on'] = when
        elif kind == 'scale_length':
            P['scale']['variants']['caliper']['body_length_mm'] = round(v, 1)
            misc['body_length'] = dict(value=round(v, 2), measured_on=when)
            msg += ' -> scale.variants.caliper (set scale.active: caliper to use it)'
        elif kind in ('arc', 'arc_misc'):
            C = circ_of(ap[2])
            if C is None:
                log.append((rid, 'REJECT', f'no measured circumference for {ap[2]} (needed for arc -> theta)')); continue
            th = (theta_ref(P) + 360.0 * v / C) % 360
            r2 = f'arc {v:.1f} mm from theta0 on C {C:.1f} ({ap[2]})' + (f'; {raw}' if raw else '')
            if kind == 'arc':
                e = find[ap[1]]; _set_measured(e, 'theta', round(th, 1), r2); stamp(e, when)
            else:
                misc[ap[1]] = dict(value=round(th, 1), raw=r2, measured_on=when)
            msg = f'theta {th:.1f} ({r2})'
        elif kind == 'misc':
            misc[ap[1]] = dict(value=round(v, 2) if isinstance(v, float) else v, measured_on=when,
                               **({'raw': raw} if raw else {}), **({'note': notes} if notes else {}))
        elif kind == 'outline':
            e = find[ap[1]]; e['outline_photo'] = v; stamp(e, when)
        else:
            log.append((rid, 'REJECT', f'no importer for {kind}')); continue
        if notes and kind not in ('misc',):
            tgt = find.get(ap[1]) if len(ap) > 1 else None
            if isinstance(tgt, dict):
                tgt.setdefault('notes', ''); tgt['notes'] = (tgt['notes'] + ' | ' if tgt['notes'] else '') + f'{rid}: {notes}'
        log.append((rid, status, msg))
    if not misc:
        P['misc_measured'] = {}
    return log


def cmd_import(a):
    path = Path(a.yaml)
    old = path.read_text()
    P = yaml.safe_load(old)
    log = import_csv(a.csv, P, a.date, a.allow_estimated_circ)
    new = EM.dumps(P, EM.header_of(path))
    for rid, st, msg in log:
        print(f'  {rid:28s} {st:10s} {msg}')
    diff = list(difflib.unified_diff(old.splitlines(), new.splitlines(), str(path), str(path) + ' (new)', lineterm='', n=1))
    print('\n'.join(diff) if diff else '(no changes)')
    n_ok = sum(1 for _, s, _ in log if s.startswith('ok') or s.startswith('single') or s.startswith('spread'))
    print(f'{n_ok} readings applied, {sum(1 for _, s, _ in log if s == "REJECT")} rejected')
    if a.write and diff:
        path.write_text(new)
        print('written', path)
    elif diff:
        print('dry run – add --write to apply')


# ------------------------------------------------------------------------------------- feature map
KIND_RGB = dict(body=(200, 200, 200), post=(225, 110, 20), rod=(30, 100, 215), cup=(190, 150, 50), touch=(215, 80, 170),
                arm=(40, 160, 80), plate=(130, 70, 190), block=(90, 90, 90), ring=(0, 150, 150), cap=(55, 55, 55))
KIND_TXT = dict(post=(170, 70, 0), rod=(20, 70, 170), cup=(130, 95, 10), touch=(160, 30, 120), arm=(20, 110, 50),
                plate=(100, 40, 150), block=(40, 40, 40), ring=(0, 100, 100), cap=(30, 30, 30))
VIEWS = [0, 60, 120, 180, 240, 300]
SEGS = [(-8, 195), (185, 300), (290, 528)]     # boundaries between key groups (LH stack 318-373 stays whole)


def _feature_meshes(P, ctx, cam):
    import manifold3d as m3d
    meshes, kinds = {}, {}
    body = EM.lathe(ctx.profile, 160)
    meshes['body'] = body; kinds['body'] = 'body'
    for fid, kd, parts in EM.iter_parts(P, ctx):
        meshes[fid] = sum(parts.values(), m3d.Manifold()); kinds[fid] = kd
    out = {}
    for fid, M in meshes.items():
        tm = EM.to_trimesh(M); tm.vertices = tm.vertices + cam.ax
        out[fid] = tm
    return out, kinds


def _id_buffer(cam, meshes, ang, shape, scale, offset):
    """painter's id image (index+1 into the mesh list, 0 = background)."""
    import cv2
    t = math.radians(ang)
    names = list(meshes)
    img = np.zeros(shape, np.int32)
    tris, ids, depth = [], [], []
    for j, (m, tm) in enumerate(meshes.items()):
        V = tm.vertices
        W = np.c_[V[:, 0], math.cos(t) * V[:, 1] - math.sin(t) * V[:, 2], math.sin(t) * V[:, 1] + math.cos(t) * V[:, 2]]
        q = ((cam.project(V, ang) - np.asarray(offset)) * scale)[tm.faces]
        tris.append(q); depth.append(W[tm.faces][:, :, 2].mean(1)); ids.append(np.full(len(q), j + 1))
    tris = np.concatenate(tris); ids = np.concatenate(ids); depth = np.concatenate(depth)
    for i in np.argsort(depth):
        cv2.fillConvexPoly(img, np.round(tris[i] * 16).astype(np.int32), int(ids[i]), lineType=cv2.LINE_8, shift=4)
    return img, names


def _place_labels(items, x0, x1, y_band, up, char_w, row_h, n_rows=4):
    """items: [(x_anchor, text)] -> [(x_label_centre, y_label)] greedy in rows, sorted by x."""
    order = sorted(range(len(items)), key=lambda i: items[i][0])
    rows_end = [-1e9] * n_rows
    out = [None] * len(items)
    gap = char_w * 1.2
    for i in order:
        x, t = items[i]; w = len(t) * char_w + gap
        best = None
        for r in range(n_rows):
            xl = max(x - w / 2, rows_end[r] + gap, x0)
            xl = min(xl, x1 - w)
            if xl >= rows_end[r] + gap - 1e-6 and abs(xl + w / 2 - x) < 6 * w:
                best = (r, xl); break
        if best is None:
            r = int(np.argmin(rows_end)); best = (r, min(max(rows_end[r] + gap, x0), x1 - w))
        r, xl = best
        rows_end[r] = xl + w
        y = y_band - (r + 0.5) * row_h if up else y_band + (r + 0.5) * row_h
        out[i] = (xl + w / 2, y)
    return out


def cmd_map(a):
    import cv2
    import matplotlib; matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    from .primitives import Camera, GOLD, angle_of
    OUT.mkdir(parents=True, exist_ok=True)
    P = EM.load()
    ctx = EM.Ctx(P, 1.0)                         # reference scale = the video's pixels
    EM.build_tube_frame(P, 1.0, ctx)
    cam = Camera()
    meshes, kinds = _feature_meshes(P, ctx, cam)
    tref = theta_ref(P)
    SC = 2.0
    H, W = 480, 2048
    shape = (int(H * SC), int(W * SC))
    # per view: render, id buffer, visible pixels per feature
    views = {}
    for A in VIEWS:
        i = min(GOLD, key=lambda j: abs(((angle_of(j) - A + 180) % 360) - 180)); ang = angle_of(i)
        cols = {f: tuple(int(c) for c in KIND_RGB.get(kinds[f], (180, 180, 180))[::-1]) for f in meshes}
        img = EM.render(cam, meshes, ang, shape=shape, colors=cols, bg=250, scale=SC)
        idb, names = _id_buffer(cam, meshes, ang, shape, SC, (0, 0))
        views[A] = dict(frame=i, ang=ang, img=img[:, :, ::-1], idb=idb, names=names)
    # assign each labelled feature to its best view: visible pixels x facing factor
    labelled = [f for f in meshes if f != 'body']
    assign = {}
    for f in labelled:
        best = None
        th = ctx.res[f]['anchor'][1]
        for A, v in views.items():
            j = v['names'].index(f) + 1
            ys, xs = np.nonzero(v['idb'] == j)
            if len(xs) < 6:
                continue
            fac = max(math.cos(math.radians(((th - v['ang'] + 180) % 360) - 180)), 0.15)
            sc = len(xs) ** 0.5 * fac
            if best is None or sc > best[0]:
                s_, th_, r_ = ctx.res[f]['anchor']
                q = cam.project(cam.tube_to_obj(np.array([s_]), th_, r_), v['ang'])[0] * SC
                kk = np.argmin((xs - q[0]) ** 2 + (ys - q[1]) ** 2)
                best = (sc, A, (float(xs[kk]), float(ys[kk])))
        if best:
            assign[f] = best[1:]
    missing = [f for f in labelled if f not in assign]
    # segment x ranges in calib px
    def x_of_s(s, ang):
        return cam.project(cam.tube_to_obj(np.array([float(s)]), 0.0, 0.0), ang)[0][0]
    pages = []
    with PdfPages(OUT / 'feature_map.pdf') as pdf:
        _map_cover(pdf, plt, P, ctx, kinds, assign, tref)
        for A in VIEWS:
            v = views[A]
            for si, (sa, sb) in enumerate(SEGS):
                xa, xb = x_of_s(sa, v['ang']) * SC, x_of_s(sb, v['ang']) * SC
                feats = [f for f, (AA, (x, y)) in assign.items() if AA == A and xa <= x < xb]
                if not feats:
                    continue
                pages.append(_map_page(pdf, plt, cv2, v, A, si, (xa, xb), feats, assign, kinds, ctx, SC, tref))
        _map_bottom(pdf, plt, cv2, P, ctx, meshes, kinds, cam, tref)
        _map_index(pdf, plt, assign, kinds, pages, missing)
    print(OUT / 'feature_map.pdf', len(pages) + 3, 'pages; not labelled (never visible):', missing)


def _map_cover(pdf, plt, P, ctx, kinds, assign, tref):
    fig = plt.figure(figsize=(11.69, 8.27))
    fig.text(0.05, 0.92, 'EMEO MK1 – feature map for the measurement sheet', fontsize=18, weight='bold')
    n = {}
    for f, kd in kinds.items():
        if f != 'body':
            n[kd] = n.get(kd, 0) + 1
    txt = [
        'Each page: LEFT the video frame (gold revolution, EMEO promo spin – for recognising the real part), RIGHT the simple',
        'model from the same camera and angle, coloured by kind, every feature labelled with its ID (the ID used on the sheet).',
        'Views: calib angle 0° (player side, thumb rest facing you), 60°, 120°, 180°, 240° (pearl keys), 300°; each split into',
        'three close-ups along the tube (s −8…195, 185…300, 290…528 mm). The bottom end is on the LEFT in every view.',
        'A feature is labelled once, in the view where most of it is visible. Last pages: the bottom end seen from below',
        f'(θ scale, θ₀ = thumb-rest screw at θ_calib {tref:.1f}°) and an index of all IDs.',
        '',
        'Counts: ' + ', '.join(f'{k} {v}' for k, v in sorted(n.items())),
        '',
        'The model is a look-alike from the video (estimates!). Where it disagrees with the instrument, trust the instrument',
        'and write what you see in the notes column.',
    ]
    for i, t in enumerate(txt):
        fig.text(0.05, 0.84 - i * 0.04, t, fontsize=11)
    y = 0.30
    fig.text(0.05, y + 0.04, 'Colours:', fontsize=11, weight='bold')
    for i, (kd, c) in enumerate([(k, v) for k, v in KIND_RGB.items()]):
        x = 0.05 + (i % 5) * 0.18; yy = y - (i // 5) * 0.05
        fig.patches.append(plt.Rectangle((x, yy), 0.02, 0.025, transform=fig.transFigure, color=np.array(c) / 255))
        fig.text(x + 0.03, yy + 0.005, kd, fontsize=11)
    pdf.savefig(fig); plt.close(fig)


def _map_page(pdf, plt, cv2, v, A, si, xr, feats, assign, kinds, ctx, SC, tref):
    xa, xb = int(max(xr[0], 0)), int(min(xr[1], v['img'].shape[1]))
    y0, y1 = int(45 * SC), int(435 * SC)
    rend = v['img'][y0:y1, xa:xb]
    fr = cv2.imread(str(FRAMES / f"f_{v['frame']:03d}.png"))[:, :, ::-1]
    frc = fr[int(y0 / SC):int(y1 / SC), int(xa / SC):int(xb / SC)]
    fig = plt.figure(figsize=(11.69, 8.27))
    seg = SEGS[si]
    fig.text(0.03, 0.955, f'View {A}°  (gold frame {v["frame"]}, calib angle {v["ang"]:.1f}°)  –  close-up {si + 1}/3: '
                          f's ≈ {seg[0]}…{seg[1]} mm   (bottom end ←, neck →)', fontsize=12, weight='bold')
    fig.text(0.03, 0.93, 'Left: video frame (same crop).  Right: simple model, labels = IDs on the measurement sheet. '
                         'Leader line ends on the part.', fontsize=9, color='#444')
    axv = fig.add_axes([0.01, 0.22, 0.38, 0.56]); axv.imshow(frc); axv.set_axis_off()
    axv.set_title('video', fontsize=9)
    h, w = rend.shape[:2]
    band = 0.55 * h
    ax = fig.add_axes([0.40, 0.03, 0.59, 0.88])
    ax.imshow(rend, extent=(0, w, h, 0))
    ax.set_xlim(0, w); ax.set_ylim(h + band, -band); ax.set_axis_off()
    # axis line y in this crop
    items_up, items_dn = [], []
    for f in feats:
        _, (x, y) = assign[f]
        x -= xa; y -= y0
        (items_up if y < h / 2 else items_dn).append((x, y, f))
    ax_pt = ax.get_position().width * fig.get_figwidth() * 72      # axes width in points
    char_w = w / ax_pt * 0.62 * 8.5 * 1.08                          # data px per monospace char at 8.5 pt (+ box pad)
    row_h = band / 5.2
    for items, up in ((items_up, True), (items_dn, False)):
        if not items:
            continue
        lab = _place_labels([(x, f) for x, y, f in items], 0, w, 0 if up else h, up, char_w, row_h, n_rows=5)
        for (x, y, f), (lx, ly) in zip(items, lab):
            c = np.array(KIND_TXT.get(kinds[f], (0, 0, 0))) / 255
            ax.plot([x, lx], [y, ly + (row_h * 0.32 if up else -row_h * 0.32)], color=c, lw=0.6)
            ax.plot([x], [y], 'o', ms=2.2, color=c)
            ax.text(lx, ly, f, fontsize=8.5, color=c, ha='center', va='center', family='DejaVu Sans Mono',
                    bbox=dict(boxstyle='round,pad=0.12', fc='white', ec=c, lw=0.5))
    pdf.savefig(fig, dpi=200)
    png = OUT / 'map_pages' / f'view{A:03d}_seg{si + 1}.png'
    png.parent.mkdir(exist_ok=True)
    fig.savefig(png, dpi=110)
    plt.close(fig)
    return (A, si + 1, feats)


def _map_bottom(pdf, plt, cv2, P, ctx, meshes, kinds, cam, tref):
    """bottom end seen from below (looking up the axis): orthographic, theta ticks, labels for s < 200."""
    from matplotlib.collections import PolyCollection
    fig = plt.figure(figsize=(11.69, 8.27))
    fig.text(0.03, 0.955, 'Bottom end, seen from BELOW (looking up the axis from the bottom end)', fontsize=12, weight='bold')
    fig.text(0.03, 0.91, f'θ₀ (thumb-rest screw, θ_calib {tref:.1f}°) drawn at 6 o\'clock; +θ = counterclockwise in this '
                          'view = to your LEFT when the EMEO stands upright, thumb rest facing you.\nBold outer numbers: '
                          'θ_meas (from θ₀); small grey numbers: θ_calib (video convention). Features with s < 200 labelled.',
             fontsize=9, color='#444')
    ax = fig.add_axes([0.02, 0.02, 0.62, 0.88]); ax.set_aspect('equal'); ax.set_axis_off()
    rot = -90.0 - tref
    def proj(V):        # tube-frame vertices (minus cam.ax) -> 2D
        Q = V - cam.ax
        th = np.degrees(np.arctan2(Q[:, 1], Q[:, 2])); r = np.hypot(Q[:, 1], Q[:, 2])
        ph = np.radians(th + rot)
        return np.c_[r * np.cos(ph), r * np.sin(ph)], Q[:, 0]
    polys, cols, dep = [], [], []
    light = np.array([0.3, 0.5, 0.8])
    for f, tm in meshes.items():
        q, s = proj(tm.vertices)
        T = q[tm.faces]; ds = s[tm.faces].mean(1)
        fn = tm.face_normals
        sh = np.clip(0.35 + 0.65 * np.abs(fn @ (light / np.linalg.norm(light))), 0, 1)
        base = np.array(KIND_RGB.get(kinds[f], (180, 180, 180))) / 255
        vis = fn[:, 0] < 0.05        # facing the viewer below (-s)
        polys.append(T[vis]); cols.append(sh[vis, None] * base[None, :]); dep.append(ds[vis])
    polys = np.concatenate(polys); cols = np.concatenate(cols); dep = np.concatenate(dep)
    o = np.argsort(-dep)
    ax.add_collection(PolyCollection(polys[o], facecolors=cols[o], edgecolors='none'))
    R = 72
    for tm_ in range(0, 360, 10):              # ticks at theta_meas multiples of 10; grey numbers = theta_calib
        t = tm_ + tref
        ph = math.radians(t + rot)
        r0 = R - (3 if tm_ % 30 else 6)
        ax.plot([r0 * math.cos(ph), R * math.cos(ph)], [r0 * math.sin(ph), R * math.sin(ph)], 'k-', lw=0.6)
        if tm_ % 30 == 0:
            ax.text((R + 6) * math.cos(ph), (R + 6) * math.sin(ph), f'{tm_}°', ha='center', va='center',
                    fontsize=8, weight='bold')
            ax.text((R - 11) * math.cos(ph), (R - 11) * math.sin(ph), f'{t % 360:.0f}', ha='center', va='center',
                    fontsize=6.5, color='#666')
    ph0 = math.radians(tref + rot)
    ax.plot([0, (R + 2) * math.cos(ph0)], [0, (R + 2) * math.sin(ph0)], color='#c00', lw=1)
    ax.text(0, -R - 14, 'θ₀ = thumb-rest screw', color='#c00', ha='center', fontsize=9)
    ax.annotate('', xy=(R * math.cos(ph0 + 0.5), R * math.sin(ph0 + 0.5)), xytext=(R * math.cos(ph0 + 0.2), R * math.sin(ph0 + 0.2)),
                arrowprops=dict(arrowstyle='->', color='#c00', lw=1.4))
    ax.text((R - 18) * math.cos(ph0 + 0.4), (R - 18) * math.sin(ph0 + 0.4), '+θ', color='#c00', fontsize=11, weight='bold')
    lab = []
    for f, kd in kinds.items():
        if f == 'body':
            continue
        s, th, r = ctx.res[f]['anchor']
        if s < 200 and kd != 'cap':
            lab.append((th, r, f))
    lab.sort()
    # labels in two columns (left / right of the disc), spaced in y so they never overlap
    gap = 6.2
    for side in (-1, 1):
        L = []
        for th, r, f in lab:
            ph = math.radians(th + rot); x, y = r * math.cos(ph), r * math.sin(ph)
            if (x < 0) == (side < 0):
                L.append([y, x, y, f])
        L.sort(key=lambda q: -q[0])
        ys = [q[0] for q in L]
        for _ in range(500):                      # 1D relaxation: keep order, enforce the gap
            ok = True
            for j2 in range(1, len(ys)):
                if ys[j2 - 1] - ys[j2] < gap:
                    d = (gap - (ys[j2 - 1] - ys[j2])) / 2; ys[j2 - 1] += d; ys[j2] -= d; ok = False
            if ok:
                break
        for (y0_, x, y, f), ly in zip(L, ys):
            lx = side * 112
            c = np.array(KIND_TXT.get(kinds[f], (0, 0, 0))) / 255
            ax.plot([x, side * 95, lx], [y, ly, ly], color=c, lw=0.5); ax.plot([x], [y], 'o', ms=2, color=c)
            ax.text(lx + side * 2, ly, f, fontsize=7.5, color=c, ha='left' if side > 0 else 'right', va='center',
                    family='DejaVu Sans Mono')
    ax.set_xlim(-160, 160); ax.set_ylim(-125, 118)
    # video: bottom-end crops at 0 and 180 (no end-on view in the video)
    from .primitives import GOLD, angle_of
    for k2, A in enumerate((0, 180)):
        i = min(GOLD, key=lambda j: abs(((angle_of(j) - A + 180) % 360) - 180))
        fr = cv2.imread(str(FRAMES / f'f_{i:03d}.png'))[:, :, ::-1][60:420, 60:560]
        axv = fig.add_axes([0.66, 0.52 - k2 * 0.42, 0.32, 0.36]); axv.imshow(fr); axv.set_axis_off()
        axv.set_title(f'video f{i} ({angle_of(i):.0f}°), bottom end – no end-on view exists', fontsize=8)
    pdf.savefig(fig, dpi=200)
    fig.savefig(OUT / 'map_pages' / 'bottom.png', dpi=110)
    plt.close(fig)


def _map_index(pdf, plt, assign, kinds, pages, missing):
    where = {}
    for A, si, feats in pages:
        for f in feats:
            where[f] = f'{A}° / {si}'
    items = sorted(where.items(), key=lambda x: (kinds[x[0]], x[0]))
    fig = plt.figure(figsize=(11.69, 8.27))
    fig.text(0.03, 0.955, 'Index: ID → kind → view / close-up', fontsize=12, weight='bold')
    per_col = 33
    for j, (f, w) in enumerate(items):
        c, r = divmod(j, per_col)
        fig.text(0.03 + c * 0.24, 0.91 - r * 0.026, f'{f:18s} {kinds[f]:6s} {w}', fontsize=8, family='DejaVu Sans Mono',
                 color=np.array(KIND_TXT.get(kinds[f], (0, 0, 0))) / 255)
    if missing:
        fig.text(0.03, 0.03, 'Not visible in any view (hidden): ' + ', '.join(missing), fontsize=8)
    pdf.savefig(fig); plt.close(fig)


# ------------------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    sp.add_parser('sheet'); sp.add_parser('map')
    pr_help = ('measured print size / nominal of the printer, e.g. 0.96 (one value, or x and y); the print is '
               f'pre-scaled by its inverse. Default {PRINTER_SCALE}; 1 = no pre-scaling')
    for n in ('strip', 'targets', 'all', 'bands'):
        q = sp.add_parser(n); q.add_argument('--printer-scale', type=float, nargs='+', help=pr_help)
        if n == 'bands':
            b = q
    b.add_argument('--circ', required=True, type=float); b.add_argument('--s', type=float)
    im = sp.add_parser('import'); im.add_argument('csv'); im.add_argument('--yaml', default=str(EM.YAML))
    im.add_argument('--write', action='store_true'); im.add_argument('--date')
    im.add_argument('--allow-estimated-circ', action='store_true',
                    help='convert arcs with the model circumference when none was measured (not recommended)')
    a = ap.parse_args()
    if getattr(a, 'printer_scale', None):
        ps = a.printer_scale
        PRINTER_SCALE[:] = [ps[0], ps[-1]]
    if a.cmd == 'all':
        cmd_sheet(a); cmd_strip(a); cmd_targets(a); cmd_map(a)
    else:
        dict(sheet=cmd_sheet, map=cmd_map, strip=cmd_strip, targets=cmd_targets, bands=cmd_bands, **{'import': cmd_import})[a.cmd](a)


if __name__ == '__main__':
    main()
