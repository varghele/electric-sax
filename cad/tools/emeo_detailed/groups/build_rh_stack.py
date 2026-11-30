"""Group builder: rh_stack (RH D/E/F/F# cups, pearls, cup arms, rod_a, rod_b (T3), T1, T2, their posts, B4,
hinge tubes, tone-hole chimneys). Own procedural geometry only.

    cd cad && .venv/bin/python tools/emeo_detailed/groups/build_rh_stack.py

Writes build/emeo_scan/own/groups/rh_stack/{brass,pearl,black}.stl + parts.json (per-part provenance).

Sources (README precedence measured > photo > video > assumed):
  * photo: photomeasure/check_rhrods (T1/T2/T3 lines, rod d 3.8, B1, B2, B4, free span), check_sidekeys (pearls D/F
    centre, d, normal, riser/bezel), and OWN photo measurements made for this group with kit.pm_own()
    (tools/emeo_detailed/groups/measure_rh_stack.py -> own/groups/rh_stack/measurements.json):
      - the 4 RH cups as 3D discs fitted to by-eye outline picks in 2 BA photos each,
      - the lower-end post of T1 (ball triangulated in 233414 + 233442),
      - the cup-arm blade height above the cup face (visual, 233438 / 233442).
  * video: emeo_keys.json spec (rod_a line, hinge assignment cup -> rod_a, E pearl), yaml video values.
  * assumed: generic sax-craft proportions (said where).
No YAS-280-derived input of any kind.
"""
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kit  # noqa

GROUP = 'rh_stack'
CAT = {e['id']: e for e in kit.data('own/catalogue.json')['parts'] if e['group'] == GROUP}
MEAS_FILE = kit.OWN / 'groups' / GROUP / 'measurements.json'


def _u(v):
    v = np.asarray(v, float); return v / np.linalg.norm(v)


# ================================================================================================ input values
# --- own photo measurement (measure_rh_stack.py): cups as discs, fitted outline = top face circle and the circle
#     H = 5 mm below it (silhouette hull). d = OUTER diameter incl. the rim bead. normal = radial(dir) turned by
#     tilt_s toward +s. (sd from the fit covariance; the F# bottom edge is hidden by the T rods: fitted on the
#     top / side edges only.)
CUPS_PHOTO = {
    'D':  dict(s=81.27, theta=220.44, r=34.18, dir=216.52, tilt_s=3.62, d=36.00,
               sd='s 0.4, theta 1.2, r 0.9, dir 3, tilt_s 4.7, d 0.6; rms 0.73 mm', photos='233414 233442'),
    'E':  dict(s=131.34, theta=218.24, r=32.19, dir=202.75, tilt_s=-5.90, d=31.93,
               sd='s 0.3, theta 0.5, r 0.6, dir 2.4, tilt_s 2.5, d 0.4; rms 0.37 mm (left half under band A)',
               photos='233442 233417'),
    'F':  dict(s=164.62, theta=221.71, r=29.18, dir=206.38, tilt_s=-2.61, d=29.67,
               sd='s 0.2, theta 0.4, r 0.4, dir 2.2, tilt_s 2.3, d 0.25; rms 0.36 mm', photos='233442 233435'),
    'Fs': dict(s=200.83, theta=201.48, r=25.19, dir=204.17, tilt_s=-4.71, d=32.27,
               sd='s 0.2, theta 0.8, r 0.5, dir 3.3, tilt_s 2.3, d 0.4; rms 0.39 mm (bottom edge hidden by T1-T3)',
               photos='233442 233438'),
}
CUP_CAT = {'D': 'cup_RH_D', 'E': 'cup_RH_E', 'F': 'cup_RH_F', 'Fs': 'cup_RH_Fsharp'}
CHIM_CAT = {'D': 'chimney_RH_D', 'E': 'chimney_RH_E', 'F': 'chimney_RH_F', 'Fs': 'chimney_RH_Fsharp'}
CUP_H = 4.66            # yaml std_rh cup height (assumed in the yaml: one height for the RH stack)
CUP_LIP = 0.35          # kit rim bead (assumed)

# --- pearls (check_sidekeys photo): centre of the white face, d 15.3 (white), bezel outside d 16.0, pearl rim to
#     bezel bottom 4.0, face normal direction theta 212 (no s tilt measured -> 0).
PEARLS = {
    'D': dict(s=96.8, theta=236.3, r=39.9, dir=212.0, src='photo (check_sidekeys RH_D: s 0.4, theta 0.7, r 0.4)'),
    'F': dict(s=156.85, theta=236.3, r=38.6, dir=212.0, src='photo (check_sidekeys RH_F: s 0.4, theta 0.6, r 0.4)'),
}
# RH E pearl: hidden by band A in all photos. Video (spec 126.0 / 234.4 / 39.7) corrected by the mean
# photo - video offset of the 6 RH elements that have both (cups D/E/F/F#: -5.6/-3.9/-5.1/-3.9, pearls D/F:
# -6.6/-3.7 -> s -4.8 +-1.1; pearls r -1.6) -> s 121.2, r 38.1; theta video; normal dir as D/F (assumed same).
PEARLS['E'] = dict(s=126.0 - 4.8, theta=234.4, r=39.7 - 1.6, dir=212.0,
                   src='video (spec pearl_rh2 126.0/234.4/39.7) corrected by the mean RH photo-video offset '
                       '(s -4.8 +-1.1, r -1.6 +-0.5); theta video +-2; hidden by band A')
PEARL_D, BEZEL_D, RISER_H = 15.3, 16.0, 4.0           # photo (check_sidekeys)
BEZEL_H = 1.2                                          # assumed (kit default; the turned lip above the riser)
STEM_D = 6.0                                           # assumed: soldered post under the riser down to the cup crown

# --- rods (check_rhrods photo lines, d 3.8 +-0.5)
ROD_D = 3.8
T1_PTS = [(150, 189.1, 44.5), (190, 188.7, 43.3), (226, 188.3, 42.2)]       # photo, unc 0.8
T2_PTS = [(59.7, 180.1, 47.5), (150, 180.5, 45.2), (190, 180.0, 43.9), (226, 179.5, 42.8)]   # photo, unc 1.0
T3_PTS = [(21.9, 171.6, 49.1), (150, 171.5, 44.9), (190, 171.1, 44.0), (226, 170.7, 43.2)]   # photo, unc 1.2
T1_LOW_POST = (99.7, 188.8, 44.9)     # OWN photo: ball triangulated 233414 (2137,1632) + 233442 (1092,1250), 5.6 px rms
T_UPPER_END = 267.0                   # photo (own read, 231727 + 233442 with projected rod-line s ticks): T1/T2 carry
                                      #   hinge barrels up to s ~266 and then pass under the G# lever (end hidden, +-3)
# upper hinge barrels on T1-T3 above the s 243 strap (own photo read: barrel ends against the projected rod-line s
# ticks in 231727 (17 px/mm along s) and 233442; +-0.7). d: photo visual, barrels of neighbouring rods (centre
# spacing 6.5 mm) leave a ~8 px (1.5 mm) dark gap -> 5.0 +-0.4.
UP_BARRELS = [(247.5, 253.5), (257.0, 262.3), (262.7, 266.2)]
UP_BARREL_T1_MID = (253.8, 256.7)     # photo: T1 is sleeved through the strap s 255 (no gap seen at T1 in 231727)
UP_BARREL_D = 5.0
# strap at s 255 (own photo): flat strap leaving the T1 barrel, passing OUTSIDE T2 and T3 (it hides them in 231727 /
# 233442 / 233417) and running on down toward the LH pinky table. s: own triangulation 231727 + 233442 (epipolar
# crossing), checked in 233417: (254.3, 173.8, 45.9) on the T3 crossing and (255.35, 168.2, 50.8) below it. The
# epipolar lines run almost along the strap, so only s is well fixed (+-1); theta/r of the path are +-2.
STRAP_S = 255.0
STRAP_LOW = (255.35, 168.2, 50.8)
FREE_SPAN = (139.0, 240.0)            # photo: bare rods between the sleeves
SLEEVE_D = 4.6                        # photo visual: 233442 sleeve ~40-45 px x 0.104 = 4.2-4.7 at s 85 vs ~3.5 in the free span
HOOP_S = (137.0, 243.0)              # photo: rings around the bundle (own visual s 135.5 +-1.5; high ring: own read
                                      #   243 +-1 in 231727 + 233417 against projected s ticks on T2; check_rhrods said 235-241)
HOOP_W, HOOP_T = 2.6, 1.3             # photo visual width; thickness assumed
# lower end of the s 243 ring where it meets the LH-table plate (own photo triangulation: 231710 (2203,1385) +
# 233417 (1617,1885) -> 244.1/162.0/50.0, rms 5.3 px; + 233438 (993,1640) -> 245.0/161.4/50.4; mean, +-1 s, +-1.5 th/r)
HOOP_HIGH_FOOT = (244.5, 161.6, 50.0)
# high-theta end of the s 243 ring: it used to run down to the body at theta 205 (assumed), straight through the
# photo-triangulated G# cup (lh_stack, centre 243.9 / 205.8). It now stops on the G# arm foot (lh_stack, assumed
# (242.2, 196.2, 42.9)), like hoop_low stops above T1 - assumed, the photos show no body foot under the G# cup.
HOOP_HIGH_HEAD = (242.6, 196.3, 43.0)
STRAP_W = 3.8                         # photo visual: the s ~250-255 bracket is ~49 px wide at 0.077 mm/px in 233438
B4 = (223.6, 198.7, 42.8)             # photo post B4 (s 0.8, r 0.9, theta 1)
POST_BALL_T = 4.5                     # photo visual: ball of the T1 low post 45 px x 0.095-0.11 mm/px ~ 4.3-4.9
POST_D = 3.26                         # yaml (assumed)
# rod_b (= T3) upper part: yaml video line end 298.31 / 170.319 / 41.113; posts p_b2 s 162.34, p_b3 s 295.51 (assumed s)

# --- rod_a (video, spec / yaml): line (73.06, 171.5, 36.81) -> (189.09, 170.1, 34.67), d 3.728 assumed.
RA0, RA1 = np.array([73.06, 171.5, 36.81]), np.array([189.09, 170.1, 34.67])
RA_D = 3.73
RA_POST1_S = 74.55                    # yaml p_a1 (assumed s)
RA_POST2_S = 212.0                    # assumed: past the F# hinge (the F# blade runs behind T1 like D/E/F, so it is
                                      #   hinged on the inner rod; the video points end at 189 because T1-T3 hide it)
HINGE_D = 5.0                         # assumed: key hinge tube on rod_a
BLADE_T = 1.8                         # photo visual: blade 1.5-2.5 mm thick seen edge-on (233438, 233442)
BLADE_H = 4.5                         # photo visual: blade top above the cup face at the cup edge 4-6 mm (233438)


def ra_line(s):
    t = (s - RA0[0]) / (RA1[0] - RA0[0]); return RA0 + t * (RA1 - RA0)


def poly_line(pts, s):
    """(s, theta, r) on the polyline through pts (linear in s, extrapolated at the ends)."""
    P = np.asarray(pts, float)
    if s <= P[0, 0]:
        a, b = P[0], P[1]
    elif s >= P[-1, 0]:
        a, b = P[-2], P[-1]
    else:
        i = int(np.searchsorted(P[:, 0], s)) - 1; a, b = P[i], P[i + 1]
    t = (s - a[0]) / (b[0] - a[0]); return a + t * (b - a)


def tp(str_):
    return kit.tube_pt(*str_)


# ================================================================================================ helpers
def cup_frame(c):
    n = kit.radial(c['dir']) * math.cos(math.radians(c['tilt_s'])) + kit.AXIS * math.sin(math.radians(c['tilt_s']))
    return kit.frame(tp((c['s'], c['theta'], c['r'])), n, kit.AXIS), _u(n)


def post_at(s, theta, r_axis, ball, d=POST_D):
    return kit.post(s, theta, r_axis, d=d, ball=ball)


def rod_path(pts, s0, s1, step=2.0):
    ss = np.arange(s0, s1, step).tolist() + [s1]
    return np.array([tp(poly_line(pts, s)) for s in ss])


def rod_along(pts, s0, s1, d, ends=('round', 'round')):
    P = rod_path(pts, s0, s1)
    e = tuple('round' if x == 'round' else 'flat' for x in ends)
    return kit.tube_sweep(P, d, ends=e)


def sleeve_along(pts, s0, s1, d):
    """hinge sleeve following the rod line, chamfered ends (kit.hinge_tube on a straight chord is enough: the
    photo lines bend < 0.3 deg over a sleeve)."""
    return kit.hinge_tube(tp(poly_line(pts, s0)), tp(poly_line(pts, s1)), d=d)


def blade(cup, c_frame, n, hinge_pt, start_u, top_edge=BLADE_H, thick=BLADE_T, hinge_h=5.5):
    """key arm of a cup: a thin blade standing on the cup crown (local v = cup normal) from start_u (in cup radii,
    along the in-plane direction to the hinge) past the rim, then dropping to the hinge tube.
    Built as a 2D profile (u along the arm, v along the cup normal) extruded by `thick`."""
    O = c_frame[:3, 3]
    R = cup['d'] / 2 - CUP_LIP
    v_h = float((hinge_pt - O) @ n)                       # hinge depth below the face (negative)
    w = (hinge_pt - O) - v_h * n
    u_h = float(np.linalg.norm(w)); udir = w / u_h
    # profile in (u, v); bottom edge sinks 0.9 into the crown (crown dome 0.6 + top 0.9 -> stays in brass)
    u0 = start_u * R
    top = []
    for t in np.linspace(0, 1, 14):
        u = u0 + t * (R + 1.5 - u0)
        top.append((u, 0.25 + (top_edge - 0.25) * (math.sin(t * math.pi / 2) ** 1.4)))
    # top edge from the rim to above the hinge: smooth fall to hinge + hinge_h/2
    for t in np.linspace(0, 1, 10)[1:]:
        u = R + 1.5 + t * (u_h - R - 1.5)
        v = top_edge + (v_h + hinge_h / 2 - top_edge) * (0.5 - 0.5 * math.cos(t * math.pi))
        top.append((u, v))
    bot = []
    for t in np.linspace(1, 0, 10):
        u = R - 2.0 + t * (u_h - R + 2.0)
        v = -1.0 + (v_h - hinge_h / 2 + 1.0) * (0.5 - 0.5 * math.cos(t * math.pi))
        bot.append((u, v))
    bot.append((u0, -1.0))
    prof = np.array(top + bot)
    M = kit.extrude(prof, thick, round_top=0.45, round_bottom=0.45, corner_r=0.5)
    M = M.translate([0, 0, -thick / 2])
    zdir = np.cross(udir, n)
    T = np.eye(4); T[:3, 0], T[:3, 1], T[:3, 2], T[:3, 3] = udir, n, zdir, O
    return kit.place(M, T), dict(u_hinge=round(u_h, 2), v_hinge=round(v_h, 2))


def pearl_touch_rh(dome=0.35, recess=0.15):
    """RH pearl touch: white face d 15.3 (photo) set in a turned brass bezel d 16.0 (photo) whose wall runs 4.0
    (photo) below the pearl rim, with two turned grooves (photo/video visual: stacked rings under the pearls in
    233425 / video f300; groove depth 0.3 and spacing assumed). Local frame as kit.pearl_touch."""
    Rp, Rb = PEARL_D / 2, BEZEL_D / 2
    face = [(0, 0.0)] + [(x, -dome * (x / Rp) ** 2) for x in np.linspace(0, Rp, 12)[1:]] + [(Rp, -dome - 0.9), (0, -dome - 0.9)]
    pearl = kit.revolve(face)
    zt = -dome + recess
    zb = -dome - RISER_H
    prof = [(Rp - 0.05, zt), (Rb - 0.3, zt), (Rb, zt - 0.3)]
    for zc in (zt - 1.5, zt - 2.7):
        prof += [(Rb, zc + 0.35), (Rb - 0.3, zc), (Rb, zc - 0.35)]
    prof += [(Rb, zb + 0.4), (Rb - 0.4, zb), (0, zb), (0, -dome - 0.8), (Rp - 0.05, -dome - 0.8)]
    return {'pearl': pearl, 'brass': kit.revolve(prof)}


def chimney(c, n, d_cup):
    """tone-hole chimney under a cup: tube along the cup normal from inside the body to 1.2 mm below the pad
    (assumed opening), OD = cup d - 5 (assumed: pad overlaps the rim ~2.5 mm), wall 0.9, rolled rim."""
    O = tp((c['s'], c['theta'], c['r']))
    top = O - n * (CUP_H + 0.35 + 1.2)
    # walk down the normal until the point is 2 mm inside the body
    k = 0.0
    while True:
        p = top - n * k
        st = kit.str_of(p[None])[0]
        if st[2] < float(kit.rtube(st[0])) - 2.0 or k > 40:
            break
        k += 0.25
    L = k
    Ro = (d_cup - 5.0) / 2; Ri = Ro - 0.9
    prof = [(Ri, 0), (Ro, 0), (Ro, L - 0.6), (Ro + 0.35, L - 0.3), (Ro, L), (Ri, L)]
    M = kit.revolve(prof)
    T = kit.frame(top - n * L, n, kit.AXIS)
    return kit.place(M, T), round(L, 2)


# ================================================================================================ build
def build(verbose=True):
    G = kit.Group(GROUP)
    meas = kit.data(f'own/groups/{GROUP}/measurements.json', default={})
    for k, cid in (('D', 'cup_rh1'), ('E', 'cup_rh2'), ('F', 'cup_rh3'), ('Fs', 'cup_rh4')):
        if cid in meas and abs(meas[cid]['s'] - CUPS_PHOTO[k]['s']) > 0.05:
            print(f'WARNING: {cid} measurements.json s {meas[cid]["s"]:.2f} != builder {CUPS_PHOTO[k]["s"]}')
    diag = {}

    # ---------------------------------------------------------------- rod_a + posts + hinge sleeves
    ra_s0, ra_s1 = RA_POST1_S - 1.5, RA_POST2_S + 1.5
    ra = kit.rod(tp(ra_line(ra_s0)), tp(ra_line(ra_s1)), d=RA_D, ends=('round', 'round'))
    ball_a = 4.89     # yaml p_a ball (assumed)
    pa1 = post_at(RA_POST1_S, *ra_line(RA_POST1_S)[1:], ball=ball_a)
    pa2 = post_at(RA_POST2_S, *ra_line(RA_POST2_S)[1:], ball=ball_a)
    G.add('rod_a', {'brass': ra}, catalogue_id='rod_a', kind='rod', provenance={
        'line': 'video (spec rod_a ends 73.06/171.5/36.81 -> 189.09/170.1/34.67), extended linearly to s 213.5',
        'd': 'assumed 3.73 (yaml)', 'ends': 'round, 1.5 past the post balls (assumed)'},
        notes='inner rod, hidden behind T1-T3 in every photo (check_rhrods not_measured)')
    G.add('p_a1', {'brass': pa1}, catalogue_id='p_a1', kind='post', provenance={
        's': 'assumed 74.55 (yaml)', 'theta/r': 'video (on the rod_a line)', 'd': 'assumed 3.26 (yaml)',
        'ball': 'assumed 4.89 (yaml)', 'flange': 'kit assumed 2.1 d, sunk 1.6 into the tube'})
    G.add('p_a2', {'brass': pa2}, catalogue_id='p_a2', kind='post', provenance={
        's': 'assumed 212 (yaml 186.4 moved past the F# hinge, see notes)', 'theta/r': 'video (rod_a line extended)',
        'd': 'assumed 3.26', 'ball': 'assumed 4.89'},
        notes='the F# blade runs behind T1 like D/E/F (233442, 233438), so F# is put on rod_a, which then needs '
              'its upper post past s 210')

    # key split along rod_a (assumed: each key's sleeve runs half-way to the neighbour's hinge point)
    hinge_s = {k: CUPS_PHOTO[k]['s'] for k in CUPS_PHOTO}
    order = ['D', 'E', 'F', 'Fs']
    bounds = [RA_POST1_S + 2.6]
    for a, b in zip(order[:-1], order[1:]):
        bounds.append(0.5 * (hinge_s[a] + hinge_s[b]))
    bounds.append(RA_POST2_S - 2.6)
    sleeves = {}
    for i, k in enumerate(order):
        s0 = bounds[i] + (0.25 if i > 0 else 0); s1 = bounds[i + 1] - (0.25 if i < len(order) - 1 else 0)
        sleeves[k] = (s0, s1)
    for k, (s0, s1) in sleeves.items():
        ht = kit.hinge_tube(tp(ra_line(s0)), tp(ra_line(s1)), d=HINGE_D)
        G.add(f'hinge_rod_a_{k}', {'brass': ht}, catalogue_id='hinge_tubes_rod_a', kind='hinge_tube', provenance={
            'axis': 'video (rod_a line)', 'span': f'assumed: s {s0:.1f}-{s1:.1f}, split half-way between the cup '
                    'centres (photo) and 2.6 from the post balls', 'd': 'assumed 5.0 (hinge tube over a 3.7 rod)'})

    # ---------------------------------------------------------------- cups, chimneys, blades
    for k, c in CUPS_PHOTO.items():
        T, n = cup_frame(c)
        parts = kit.place_all(kit.cup(c['d'] - 2 * CUP_LIP, CUP_H, lip=CUP_LIP), T)
        G.add(CUP_CAT[k], parts, catalogue_id=CUP_CAT[k], kind='cup', provenance={
            's/theta/r (face centre)': f"photo (own disc fit, {c['photos']}): {c['s']}/{c['theta']}/{c['r']}",
            'normal': f"photo (own fit) dir {c['dir']}, tilt_s {c['tilt_s']}",
            'd': f"photo (own fit) outer {c['d']}", 'unc': c['sd'],
            'h': 'assumed 4.66 (yaml std_rh)', 'profile': 'kit.cup assumed proportions (crown 0.6, wall 0.7, rim bead 0.35)'},
            notes='video values (spec) were s +3.9..+5.6 high, as the README warns')
        ch, L = chimney(c, n, c['d'] - 2 * CUP_LIP)
        G.add(CHIM_CAT[k], {'brass': ch}, catalogue_id=CHIM_CAT[k], kind='chimney', provenance={
            'axis': 'photo (cup normal through the cup centre, own fit)', 'od': 'assumed cup d - 5',
            'wall': 'assumed 0.9', 'top': 'assumed 1.2 mm below the pad (open key)', 'length': f'derived {L} to 2 mm inside the body'},
            notes='not visible in the photos (under the cups); generic tone-hole chimney')
        # blade / key arm to the rod_a hinge sleeve at the cup's s
        s_h = float(np.clip(c['s'], *sleeves[k]))
        hp = tp(ra_line(s_h))
        start = -0.95 if k == 'Fs' else -0.05
        bl, info = blade(c, T, n, hp, start_u=start)
        diag[k] = info
        G.add(f'arm_cup_{k}', {'brass': bl}, catalogue_id=CUP_CAT[k], kind='arm', provenance={
            'path': 'photo (cup centre and normal, own fit) -> video (rod_a hinge point at the cup s, spec hinge_rod rod_a)',
            'start': 'photo visual: D/E/F blades start at the cup centre (233442, 233414); F# spans the cup (233442, 233438)',
            'height': f'photo visual {BLADE_H} above the face at the rim (233438), unc 1.5',
            'thickness': f'photo visual {BLADE_T} (+-0.5)', 'drop to hinge': f"derived (hinge {info['v_hinge']} mm below the face)",
            'hinge_h': 'assumed 5.5 (arm depth at the hinge tube)'},
            notes='cup key arm seen edge-on as the tall thin blade on each cup')

    # ---------------------------------------------------------------- pearls + stems + arms to their cups
    pearl_cup = {'D': 'D', 'E': 'E', 'F': 'F'}
    for k, p in PEARLS.items():
        n_p = kit.radial(p['dir'])
        Tp = kit.frame(tp((p['s'], p['theta'], p['r'])), n_p, kit.AXIS)
        pt = pearl_touch_rh()
        parts = kit.place_all(pt, Tp)
        # stem from the riser bottom straight down (-n_p) to 0.8 below the cup crown plane
        c = CUPS_PHOTO[pearl_cup[k]]; Tc, n_c = cup_frame(c); Oc = Tc[:3, 3]
        base = tp((p['s'], p['theta'], p['r'])) - n_p * (RISER_H + 0.35 - 0.3)
        denom = float(n_p @ n_c)
        t_hit = float(((base - Oc) @ n_c) + 0.8) / denom          # distance along -n_p to the plane 0.8 below the face
        foot = base - n_p * t_hit
        off = float(np.linalg.norm((foot - Oc) - ((foot - Oc) @ n_c) * n_c))
        R = c['d'] / 2 - CUP_LIP
        stem = kit.cyl(base + n_p * 0.5, foot, STEM_D)
        brass = [parts['brass'], stem]
        if off > R - 2.0:
            # stem lands at / beyond the rim: add a flat foot (key arm) from the stem toward the cup centre, on
            # the crown, so the touch is carried by the cup (catalogue arm_RH_*; shape assumed)
            dirc = _u((Oc - foot) - ((Oc - foot) @ n_c) * n_c)
            a0 = foot + n_c * 0.2
            a1 = Oc + dirc * 0 + (foot - Oc - ((foot - Oc) @ n_c) * n_c) * 0.55 + n_c * (-0.2)
            arm = kit.arm([a0, a1], w=4.2, t=1.6, up=lambda q, nn=n_c: nn)
        else:
            arm = None
        parts['brass'] = kit.union(brass)
        diag[f'pearl_{k}'] = dict(stem_len=round(t_hit, 2), foot_off_from_cup_centre=round(off, 2), cup_R=round(R, 2))
        cid = {'D': 'pearl_RH_D', 'E': 'pearl_RH_E', 'F': 'pearl_RH_F'}[k]
        G.add(cid, parts, catalogue_id=cid, kind='pearl_touch', provenance={
            'centre': p['src'], 'd': 'photo 15.3 (white face)', 'bezel': 'photo outside d 16.0 +-0.6',
            'riser': 'photo pearl rim to bezel bottom 4.0 +-0.8', 'normal': 'photo dir theta 212 +-2 (check_sidekeys)'
            + (' (E: assumed same as D/F)' if k == 'E' else ''), 'grooves': 'photo/video visual (stacked turned rings), depth 0.3 and spacing 1.2 assumed', 'dome': 'assumed 0.35',
            'stem': f'assumed d {STEM_D}, straight down the pearl normal to the cup crown (derived length {t_hit:.1f})'})
        if arm is None:
            continue
        G.add(f'arm_RH_{k}', {'brass': arm}, catalogue_id=f'arm_RH_{k}', kind='arm',
              provenance={'from': 'pearl stem foot (derived from photo pearl + photo cup)', 'to': 'cup crown toward the centre',
                          'w/t': 'assumed 4.2 x 1.6'},
              notes='the pearl stem and foot that carry the touch on its cup (stem stored in the pearl part)')

    # ---------------------------------------------------------------- T rods (T1, T2, T3 = rod_b), posts, sleeves
    T1 = [T1_LOW_POST] + T1_PTS
    t1 = rod_along(T1, T1_LOW_POST[0] - 1.0, T_UPPER_END, ROD_D)
    t2 = rod_along(T2_PTS, T2_PTS[0][0] - 1.0, T_UPPER_END, ROD_D)
    RB_END = (298.31, 170.319, 41.113)                                 # yaml video line end
    T3 = T3_PTS + [RB_END]
    # rod_b upper end shortened from the video end s 298.3 to RB_TOP: the video line and the assumed p_b3 (s 295.5)
    # ran through the photo-confirmed LH G pearl (lh_stack, s 291.7 / theta 175 / r 39.8; assembly clash 77 + 52 mm3).
    # The LH-table sleeves of palm_octave_top use rod_b only up to s 281.
    RB_TOP = 283.4                                                     # assumed (clears the G pearl, carries the table)
    t3 = rod_along(T3, T3_PTS[0][0] - 1.0, RB_TOP, ROD_D)
    G.add('rod_rh_T1', {'brass': t1}, catalogue_id='rod_rh_T1', kind='rod', provenance={
        'line': 'photo (check_rhrods T1 s150/190/226, unc 0.8) + own photo lower-end post (99.7/188.8/44.9)',
        'd': 'photo 3.8 +-0.5', 'upper end': f'photo ~{T_UPPER_END} (barrels seen to s 266 in 231727 / 233442, end hidden under the G# lever, +-3)'})
    G.add('rod_rh_T2', {'brass': t2}, catalogue_id='rod_rh_T2', kind='rod', provenance={
        'line': 'photo (check_rhrods B2 + T2 s150/190/226, unc 1.0)', 'd': 'photo 3.8 +-0.5',
        'upper end': f'photo ~{T_UPPER_END} (+-3, as T1)'})
    G.add('rod_b', {'brass': t3}, catalogue_id='rod_b', kind='rod', provenance={
        'line': 'photo (check_rhrods B1 + T3 s150/190/226, unc 1.2) to s 226; video (yaml rod_b line toward 298.31/170.3/41.1) above',
        'upper end': 'assumed s 283.4 (shortened from the video end 298.3 so the rod and p_b3 clear the photo LH G pearl at s 291.7)',
        'd': 'photo 3.8 +-0.5'})
    # sleeves below the free span and above it (check_rhrods free_span 139-240 photo)
    for nm, pts, s_lo in (('T1', T1, T1_LOW_POST[0]), ('T2', T2_PTS, T2_PTS[0][0]), ('T3', T3, T3_PTS[0][0])):
        sl = sleeve_along(pts, s_lo + 2.7, FREE_SPAN[0], SLEEVE_D)
        su = sleeve_along(pts, FREE_SPAN[1], 247.0, SLEEVE_D)
        segs = list(UP_BARRELS) + ([UP_BARREL_T1_MID] if nm == 'T1' else [])
        ub = [sleeve_along(pts, a, b, UP_BARREL_D) for a, b in segs]
        G.add(f'sleeves_{nm}', {'brass': kit.union([sl, su] + ub)}, catalogue_id='hinge_tubes_RH_rods', kind='hinge_tube',
              provenance={'span': f'photo: sleeves below s {FREE_SPAN[0]} and s {FREE_SPAN[1]}-247 (free span, unc 4/5)',
                          'upper barrels': f'photo (own read 231727 / 233442 against projected s ticks, +-0.7): '
                                           f'{segs}, d {UP_BARREL_D} photo visual +-0.4',
                          'lower start': 'assumed 2.7 above the lower post ball', 'd': f'photo visual {SLEEVE_D} (+-0.4; 233442 s 85 vs s 160 widths)'},
              notes='upper barrels = hinge tubes of the LH-pinky-table keys carried on T1-T3 (s 247-266)')
    # posts
    pb1 = post_at(T3_PTS[0][0], T3_PTS[0][1], T3_PTS[0][2], ball=POST_BALL_T)
    G.add('p_b1', {'brass': pb1}, catalogue_id='p_b1', kind='post', provenance={
        'ball centre': 'photo 21.9/171.6/49.1 (check_rhrods B1, +-1)', 'ball': 'photo visual 4.5 (+-0.4)',
        'd': 'assumed 3.26', 'flange': 'kit assumed'})
    for pid, s in (('p_b3', 283.0),):
        st = poly_line(T3, s)
        G.add(pid, {'brass': post_at(s, st[1], st[2], ball=POST_BALL_T)}, catalogue_id=pid, kind='post', provenance={
            's': f'assumed {s} (yaml s 295.5 was assumed too; moved below the photo LH G pearl at s 291.7, just above the LH-table sleeves ending s 281)', 'theta/r': 'photo/video (on the rod_b line)', 'ball': 'photo visual 4.5', 'd': 'assumed 3.26'})
    G.add('post_B2', {'brass': post_at(*T2_PTS[0], ball=POST_BALL_T)}, catalogue_id='post_B2', kind='post', provenance={
        'ball centre': 'photo 59.7/180.1/47.5 (check_rhrods B2, +-0.6)', 'ball': 'photo visual 4.5', 'd': 'assumed 3.26'})
    G.add('post_T1_low', {'brass': post_at(*T1_LOW_POST, ball=POST_BALL_T)}, catalogue_id='rod_rh_T1', kind='post', provenance={
        'ball centre': 'photo (own triangulation 233414 + 233442, 5.6 px rms, +-1.5)', 'ball': 'photo visual 4.5', 'd': 'assumed 3.26'})
    G.add('post_B4', {'brass': post_at(*B4, ball=POST_BALL_T)}, catalogue_id='post_B4', kind='post', provenance={
        'ball centre': 'photo 223.6/198.7/42.8 (check_rhrods B4)', 'ball': 'photo visual 4.5', 'd': 'assumed 3.26'},
        notes='rod not identified (photo); post only')

    # ---------------------------------------------------------------- bundle hoops at s ~135.5 and ~238
    for nm, s0 in (('hoop_low', HOOP_S[0]), ('hoop_high', HOOP_S[1])):
        rods_r = [poly_line(T1, s0)[2], poly_line(T2_PTS, s0)[2], poly_line(T3, s0)[2]]
        r_top = max(rods_r) + SLEEVE_D / 2 + 0.6 + HOOP_T / 2
        rt = float(kit.rtube(s0))
        head = [(s0, 196.0, r_top - 3.2), (s0, 194.0, r_top - 1.0)] if nm == 'hoop_low' else \
            [(HOOP_HIGH_HEAD[0], HOOP_HIGH_HEAD[1], HOOP_HIGH_HEAD[2]), (s0, 193.0, r_top - 0.6)]
        mid = [(s0, 186.0, r_top), (s0, 180.0, r_top + 0.2), (s0, 174.0, r_top), (s0, 167.0, r_top - 0.6)]
        if nm == 'hoop_high':
            # low-theta end: photo (own triangulation, see HOOP_HIGH_FOOT) the ring runs on down past T3 into the top
            # of the LH-table plate instead of returning to the body
            fs, fth, fr = HOOP_HIGH_FOOT
            tail = [(s0 + 0.3, 164.0, r_top - 0.3), (0.5 * (s0 + fs), 0.5 * (164.0 + fth), 0.5 * (r_top + fr)), (fs, fth, fr)]
        else:
            tail = [(s0, 163.0, r_top - 5.0), (s0, 159.0, rt + 6.0), (s0, 155.0, rt - 1.0)]
        ctrl = head + mid + tail
        P = kit.tube_path(ctrl, step=0.4)
        Tg = np.gradient(P, axis=0); Tg /= np.linalg.norm(Tg, axis=1, keepdims=True)
        U = np.cross(Tg, kit.AXIS); U /= np.linalg.norm(U, axis=1, keepdims=True)
        # keep U pointing away from the bundle centre (outward)
        cb = tp((s0, 180.0, float(np.mean(rods_r))))
        U *= np.sign(((P - cb) * U).sum(1))[:, None]
        hoop = kit.sweep(P, kit.sec_rrect(HOOP_W, HOOP_T, HOOP_T * 0.45), up=U, up_mode='follow',
                         ends=('round', 'flat' if nm == 'hoop_low' else 'round'))
        G.add(nm, {'brass': hoop}, catalogue_id='hinge_tubes_RH_rods', kind='bracket', provenance={
            's': f'photo visual {s0} (projected marks on the ring s 135-139 in 233442 / 233428 / 233414 / 231727; +-1.5)'
                 if nm == 'hoop_low' else f'photo {s0} (check_rhrods free_span: ring s 235-241)',
            'shape': 'photo visual: flat strap hugging the outside of the 3 rods and looping back to the body '
                     '(233428, 233414); low hoop: upper end stops above T1 next to the E cup (233414), other end on the '
                     'body at theta 155 assumed' if nm == 'hoop_low' else
                     'photo visual: flat strap hugging the outside of the 3 rods (233438, 233417, 231710); high-theta end on '
                     'the G# arm foot ' + str(HOOP_HIGH_HEAD) + ' (assumed; was the body at theta 205, inside the G# cup); low-theta end runs past T3 into the top of the LH-table plate at '
                     f'{HOOP_HIGH_FOOT} (photo, own triangulation 231710 + 233417 + 233438, +-1 / 1.5)',
            'width/thickness': f'photo visual {HOOP_W} along s (25 px x 0.1 mm/px) x {HOOP_T} assumed',
            'clearance': 'assumed 0.6 over the sleeves'},
            notes='ring / bracket around the T1-T3 bundle (the bare free span runs between the two)')

    # ---------------------------------------------------------------- strap at s 255 from the T1 barrel over T2 / T3
    st1, st2, st3 = poly_line(T1, STRAP_S), poly_line(T2_PTS, STRAP_S), poly_line(T3, STRAP_S)
    cl = UP_BARREL_D / 2 + 0.4 + HOOP_T / 2                  # assumed 0.4 clearance over the barrels
    ctrl = [(STRAP_S, st1[1] - 1.0, st1[2] + 0.3), (STRAP_S, st1[1] - 4.0, st1[2] + cl * 0.9),
            (STRAP_S, st2[1], st2[2] + cl), (STRAP_S, st3[1], st3[2] + cl),
            (STRAP_S + 0.2, 0.5 * (st3[1] + STRAP_LOW[1]), 0.5 * (st3[2] + cl + STRAP_LOW[2])), STRAP_LOW]
    P = kit.tube_path(ctrl, step=0.4)
    Tg = np.gradient(P, axis=0); Tg /= np.linalg.norm(Tg, axis=1, keepdims=True)
    U = np.cross(Tg, kit.AXIS); U /= np.linalg.norm(U, axis=1, keepdims=True)
    cb = tp((STRAP_S, 180.0, 0.5 * (st1[2] + st3[2])))
    U *= np.sign(((P - cb) * U).sum(1) + 1e-9)[:, None]
    strap = kit.sweep(P, kit.sec_rrect(STRAP_W, HOOP_T, HOOP_T * 0.45), up=U, up_mode='follow', ends=('round', 'round'))
    G.add('strap_s255', {'brass': strap}, catalogue_id='hinge_tubes_RH_rods', kind='arm', provenance={
        's': 'photo (own triangulation 231727 + 233442 by epipolar crossing, checked in 233417): 254.3 / 255.35, +-1',
        'path': 'photo visual: leaves the T1 barrel and passes outside T2 and T3 (hides them in 231727 / 233442 / '
                '233417); lower point photo (255.35, 168.2, 50.8) theta/r +-2 (epipolar lines run along the strap)',
        'clearance': 'assumed 0.4 over the barrels', 'width/thickness': f'photo visual {STRAP_W} (233438: ~49 px x 0.077 mm/px, +-0.5) x {HOOP_T} assumed'},
        notes='key arm of a T1-carried LH-table key; continues to the table (the lower part is the palm group linkage)')

    doc = G.save()
    doc['diagnostics'] = diag
    doc['not_built'] = {
        'p_b2': 'yaml post of rod_b at s 162.3 (assumed s) NOT built: the photos show T3 bare there (check_rhrods '
                'free span 139-240; rod overlays 233428 / 231727 show no post), and on the rod_b line at s 162 its '
                'shaft would run through rod_a and the F hinge tube',
        'chimneys': 'built (generic, hidden under the cups); catalogue status uncertain'}
    (G.out / 'parts.json').write_text(json.dumps(doc, indent=1, default=float))
    if verbose:
        print(json.dumps(diag, indent=1))
    return doc


if __name__ == '__main__':
    doc = build()
    print(json.dumps(doc['materials'], indent=1))
