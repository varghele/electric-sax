"""Group builder: side_keys_guards (own procedural geometry, no YAS-derived input).

    cd cad && .venv/bin/python tools/emeo_detailed/groups/build_side_keys_guards.py

Builds the RH side keys P1/P2/P3 (spatulas), the long sandblasted lever LB, the high F# plate + lever, the high F#
cup with its perforated guard, the three upper side cups (side Bb / side C / high E) with their arms and hinges,
rod_c / rod_e1 / rod_e2 with posts and hinge tubes.

Sources (precedence measured > photo > video > assumed):
  photo  photomeasure/check_sidekeys/values_checked.json (spatulas P1-P3, LB, F# plate end)
         photomeasure/check_guard/values_checked.json, check_guard/rim_233457.json, rim_233338.json,
         photomeasure/guard/values.json (guard rim trace, hole, windows, feet)
  video  emeo_model.yaml resolved values / transplant/spec/emeo_keys.json (rods, posts' theta/r, cups)
  assumed generic sax-craft proportions (said where)
Writes build/emeo_scan/own/groups/side_keys_guards/{brass,pearl,black}.stl + parts.json.
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
import manifold3d as m3d

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kit  # noqa

GROUP = 'side_keys_guards'
CATALL = kit.data('own/catalogue.json')['parts']
CAT = {e['id']: e for e in CATALL if e['group'] == GROUP}
PHOTO = kit.SCAN / 'photomeasure'

# ------------------------------------------------------------------------------------------------ generic (assumed)
ROD_D = 2.2          # assumed: steel hinge rod inside the tubes (sax standard ~2.0-2.4)
TUBE_D = 3.7         # video: the visible rod/tube diameter of the yaml rods (3.73, labelled assumed there)
POST_D = 3.26        # catalogue (assumed: yaml default)
BALL_D = 4.89        # catalogue (assumed: ball 1.5 d)
GAP = 0.25           # assumed: clearance between a hinge tube end and a post ball
PLATE_T = 1.6        # assumed: spatula / lever plate thickness

# own photo measurements (kit.pm_own, refined registration, full-res px) for the low rod_c posts
OWN_PHOTO = {
    # p_c2 ball centre: 231624 (899,1050), 231820 (817,1022.5), 233425 (1544,1361), 233338 (1469,1620);
    # triangulated rms 3.2 px, max ray angle 114 deg, sd (0.06, 0.09, 0.09) mm -> (s, theta, r)
    'p_c2': (91.82, 293.833, 45.533),
    # p_c1 ball: 231624 (241,1057) and 231820 on the low rod line -> s 17.3-18.7; ball partly hidden by the ring
    'p_c1_s': 18.5,
    # ball silhouette diameter (px x depth / f): 231624 7.8, 231820 7.7, 233425 6.9, 233338 7.5 mm (highlights
    # spread the outline) -> 7.0 (photo, +-0.6); the same size in 231624 for the p_c1 ball (~7-8 mm)
    'p_c_ball_d': 7.0,
}
# low rod_c line: (s, theta, r) video point at the catalogue p_c1 anchor + photo (own) p_c2 ball. Also in build_bottom.py.
ROD_C_LOW = ((28.797, 296.03, 47.542), OWN_PHOTO['p_c2'])
ARM_W, ARM_T = 3.2, 1.6   # assumed: key arm section

# guard shape knobs (assumed amplitudes, chosen by a photo + video silhouette sweep, see build_guard)
GUARD_BAND_H = 18.0       # band depth below the rim in domain units (Lref 20 = down to the feet); sweep: 15.5 -> 18 photo IoU +0.003, video +0.0016; 20 identical
GUARD_BULGE = 2.6         # sphere-like bulge at mid-depth, mm
GUARD_LOBE = 0.0          # extra outward bulge of the two window lobes either side of the spoke, mm

# side link rods (long rods under the spatula row, s 222-336)
LINK_A = dict(th=297.0, r=30.5, s0=218.0, s1=333.0)
# second parallel tube, below rod A in 233524 (tube centre v ~1098 at u 1600): own two-view family 233524 x 233453
# (theta 259-298 / r 25-43 depending on the matched line), chosen by a photo + video silhouette sweep over that
# family: theta 281, r 30.9 (region video IoU 0.8514 -> 0.8540, photo 0.829 -> 0.833). Low post ball 233524
# (1150, 1110) on that line -> s ~215 (single view along the triangulated line); high end assumed like rod A.
LINK_B = dict(th=281.0, r=30.9, s0=215.0, s1=333.0, prov={
    'line': 'photo own: 233524 (1600,1098) x 233453 epipolar family; theta 281 r 30.9 picked by a photo+video silhouette '
            'sweep over the family (+-2 deg / +-1.5 mm)',
    'extent': 'low post s 215 photo (233524 ball at u 1150 on the line, +-1.5); high post s 333 assumed (like rod A)',
    'd': f'tube d 3.7 / rod 2.2 assumed like rod A', 'posts': 'shaft/ball assumed'})


def U(v):
    return kit._unit(v)


def P(s, th, r):
    return np.asarray(kit.tube_pt(s, th, r), float)


def lerp(a, b, t):
    return np.asarray(a, float) * (1 - t) + np.asarray(b, float) * t


def rod_pt(ends, s):
    """point on a straight rod (two tube-frame xyz ends) at axial coordinate s."""
    a, b = ends
    t = (s - a[0]) / (b[0] - a[0])
    return lerp(a, b, t)


def hull(ms):
    return m3d.Manifold.batch_hull([m for m in ms if m is not None])


def tube_between(ends, s0, s1, d=TUBE_D):
    return kit.hinge_tube(rod_pt(ends, s0), rod_pt(ends, s1), d)


# ------------------------------------------------------------------------------------------------ spatula plates
def edge_plate(s0, s1, hi, lo, t=PLATE_T, corner_r=3.2, dish=0.35, round_top=0.55, extra=None):
    """flat plate whose TOP face spans the two photo edges hi=(theta, r) / lo=(theta, r) from s0 to s1.
    -> (Manifold, frame T, local width w, outward normal)."""
    H0, L0 = P(s0, *hi), P(s0, *lo)
    yv = U(H0 - L0)
    n = np.cross(kit.AXIS, yv)
    mid = 0.5 * (H0 + L0)
    if n @ np.array([0, mid[1], mid[2]]) < 0:
        n = -n
    T = kit.frame(L0, n, kit.AXIS)
    y_loc = T[:3, 1]
    w = float((H0 - L0) @ y_loc)          # signed width in local y
    L = s1 - s0
    y0, y1 = (0.0, w) if w > 0 else (w, 0.0)
    outline = [(0, y0), (L, y0), (L, y1), (0, y1)]
    M = kit.plate(outline, t, round_top=round_top, dish=dish, corner_r=corner_r)
    return kit.place(M, T), T, w, n


def web(plate_T, x0, x1, y_mid, depth, ends, s0, s1, w_strip=3.0, d=TUBE_D):
    """solid web (hull) from a strip on the plate's back (local x0..x1 at y_mid, z = -depth) to a hinge-tube segment."""
    strip = kit.place(kit.box([0.5 * (x0 + x1), y_mid, -depth + 0.3], [x1 - x0, w_strip, 0.6]), plate_T)
    seg = kit.cyl(rod_pt(ends, s0), rod_pt(ends, s1), d * 0.9, 24)
    return hull([strip, seg])


# ------------------------------------------------------------------------------------------------ guard (photo)
def _rim_points():
    """photo rim trace of the high F# guard: values.json rim outline (with the 4 rejected low-s points replaced by the
    re-triangulated ones from check_guard) + the dense rim_233457 / rim_233338 traces (rms <= 2 px)."""
    gv = kit.data('photomeasure/guard/values.json')['guard']['rim_outline']['points_s_theta_r']
    cg = kit.data('photomeasure/check_guard/values_checked.json')['guard']
    fixed = cg['rim_low_s_end_points_0_3']['value_s_theta_r']
    pts = [list(p) for p in fixed] + [list(p) for p in gv[4:]]
    for f in ('rim_233457.json', 'rim_233338.json'):
        for q in kit.data(f'photomeasure/check_guard/{f}'):
            if q['rms'] <= 2.0:
                pts.append(q['str'])
    A = np.array(pts, float)
    return A


def fit_circle3d(X):
    c0 = X.mean(0)
    _, _, Vt = np.linalg.svd(X - c0)
    n = Vt[2]
    e1 = Vt[0]; e2 = np.cross(n, e1)
    uv = np.c_[(X - c0) @ e1, (X - c0) @ e2]
    A = np.c_[2 * uv, np.ones(len(uv))]
    sol = np.linalg.lstsq(A, (uv ** 2).sum(1), rcond=None)[0]
    cu, cv = sol[:2]; R = math.sqrt(sol[2] + cu ** 2 + cv ** 2)
    C = c0 + cu * e1 + cv * e2
    res = np.abs(np.linalg.norm(uv - [cu, cv], axis=1) - R)
    return C, n, R, float(np.sqrt((res ** 2).mean())), float(np.sqrt((((X - c0) @ n) ** 2).mean()))


def build_guard(prov):
    cg = kit.data('photomeasure/check_guard/values_checked.json')['guard']
    gv = kit.data('photomeasure/guard/values.json')['guard']
    X = kit.tube_pt(*_rim_points().T)
    X = X[X[:, 0] >= 150.0]                     # s >= 150: the confirmed part (low-s end +-0.7 handled by the arc)
    Cc, nr, Rr, rms_r, rms_p = fit_circle3d(X)
    if nr[2] < 0:
        nr = -nr                                 # plane normal toward +z_tube (theta 0), as photo says
    # photo: rim circle centre s 163.0 +-0.5, R 19.2 +-0.4 (check_guard); our fit is reported, the confirmed values win
    Cc = Cc + kit.AXIS * (163.0 - Cc[0])
    Rr = 19.2
    e1 = U(kit.AXIS - nr * (nr @ kit.AXIS))      # in-plane, +s
    e2 = np.cross(nr, e1)
    if e2[1] < 0:
        e2 = -e2                                 # apex toward +y (the +theta side of the cup)
    lip_out = 0.5                                # assumed: rolled lip makes the outer silhouette ~0.5 above the fit
    rim = lambda ph: Cc + Rr * (math.sin(ph) * e1 + math.cos(ph) * e2)
    # bottom targets (photo): feet low s 140.5 theta 45 r 21.5; high tip s 185.1 theta 50 r 21.4; leg outer edges at
    # the body s 141.5 / 181.5; middle bottom on the body at theta ~48 (assumed between the feet thetas)
    foot_lo = cg['low_s_foot']; foot_hi = cg['high_s_foot_tip']
    leg_lo_s, leg_hi_s = 141.5, cg['high_s_leg_outer_edge']['value_s']
    r_bot = 21.0                                 # sink ~1 mm into the body (rtube 22.1-22.6 there)

    def bot(ph):
        f = (ph + math.pi / 2) / math.pi
        s = lerp(leg_lo_s + 1.0, leg_hi_s - 1.0, f)          # leg centre = outer edge + half leg width
        th = lerp(foot_lo['value_theta'], foot_hi['value_theta'], f)
        return P(float(s), float(th), r_bot)

    # sphere-like bulge (photo: rim + hole fit a sphere R 19.9; a straight ruling would cut it by ~2.9 mm)
    Csph = P(161.9, 16.1, 35.4)

    def S(ph, v):
        a, b = rim(ph), bot(ph)
        p = lerp(a, b, v)
        ruling = U(b - a)
        out = p - Csph; out = U(out - ruling * (out @ ruling))
        k = math.cos(ph) ** 2
        lobe = GUARD_LOBE * math.sin(2 * ph) ** 2          # peaks at phi +-45 deg: the two window lobes
        return p + out * ((GUARD_BULGE * k + lobe) * math.sin(math.pi * v))

    def S_norm(ph, v, e=1e-3):
        du = (S(ph + e, v) - S(ph - e, v)); dv = (S(ph, min(v + e, 1)) - S(ph, max(v - e, 0)))
        n = U(np.cross(du, dv))
        p = S(ph, v)
        if n @ (p - Csph) < 0:
            n = -n
        return n

    # parameter domain in mm: x = arc length along the rim (phi from -90 to +90 deg), y = fraction of the ruling*Lref
    Lx = math.pi * Rr
    Lref = 20.0                                   # domain units for v in [0, 1]
    to_ph = lambda x: x / Rr - math.pi / 2
    # locate photo features in the domain (nearest surface sample)
    phs = np.linspace(-math.pi / 2, math.pi / 2, 181); vs = np.linspace(0, 1, 101)
    G = np.array([[S(p, v) for v in vs] for p in phs])

    def locate(pt):
        d = np.linalg.norm(G - pt, axis=2); i, j = np.unravel_index(np.argmin(d), d.shape)
        return (phs[i] + math.pi / 2) * Rr, vs[j] * Lref, float(d[i, j])

    hole = cg['hole_centre']['value_s_theta_r']; hole_d = cg['hole_diameter']['value']
    hx, hy, hd_err = locate(P(*hole))
    win = gv['windows']
    wlo_top = locate(P(win['low_s_window']['top']['s'], win['low_s_window']['top']['theta'], win['low_s_window']['top']['r']))
    whi_top = locate(P(win['high_s_window']['top']['s'], win['high_s_window']['top']['theta'], win['high_s_window']['top']['r']))
    xs_of = lambda s: locate(P(s, 44.5, 36.8))[0]           # s -> x at the window-top height
    from shapely.geometry import Polygon, Point, box as sbox
    from shapely.ops import unary_union
    leg_w = 4.0                                    # assumed (photo 231648: legs ~3.5-4.5 mm wide)
    band_h = GUARD_BAND_H                          # assumed: band depth below the rim (window bottoms hidden behind the cup)
    dom = unary_union([sbox(0, 0, Lx, band_h), sbox(0, 0, leg_w, Lref), sbox(Lx - leg_w, 0, Lx, Lref)])
    dom = dom.buffer(-1.2, join_style=1).buffer(1.2, join_style=1)
    # windows: photo s ranges low 146-160, high 164.9-179.3 (+-2), central spoke s 160-164.5 (width 4.5), tops photo;
    # bottom assumed 2.4 mm above the band's lower edge. D/kidney shape: rounded top, flatter bottom.
    def window(x0, x1, ytop):
        ybot = band_h - 2.4
        r = min(3.0, 0.45 * (ybot - ytop))
        return sbox(x0, ytop, x1, ybot).buffer(-r, join_style=1).buffer(r, join_style=1, quad_segs=12)
    xl0, xl1 = max(xs_of(146.0), leg_w + 1.2), xs_of(160.0)
    xh0, xh1 = xs_of(164.9), min(xs_of(179.3), Lx - leg_w - 1.2)
    dom = dom.difference(window(xl0, xl1, wlo_top[1])).difference(window(xh0, xh1, whi_top[1]))
    # the hole (photo d 5.6 +-0.2 measured along s; across, in domain units, scaled by the local ruling length)
    hole_geom = Point(hx, hy).buffer(hole_d / 2, quad_segs=24)
    dom = dom.difference(hole_geom)
    polys = [np.asarray(dom.exterior.coords)[:-1]] + [np.asarray(i.coords)[:-1] for i in dom.interiors]
    cs = m3d.CrossSection([p.tolist() for p in polys], m3d.FillRule.EvenOdd)
    t = 0.9                                         # assumed sheet thickness
    flat = m3d.Manifold.extrude(cs, t, 2).refine_to_length(0.7)

    def warp(v):
        x, y, z = v
        ph = to_ph(x); vv = min(max(y / Lref, 0.0), 1.0)
        p = S(ph, vv); n = S_norm(ph, vv)
        q = p + n * lip_out - n * z
        return [float(q[0]), float(q[1]), float(q[2])]
    shield = flat.warp(warp)
    if shield.volume() < 0:                         # the (x, y, z) -> surface map is mirror-handed: re-orient
        mm = shield.to_mesh()
        shield = kit.from_mesh(np.asarray(mm.vert_properties[:, :3], float), np.asarray(mm.tri_verts)[:, ::-1])
    # rolled lip along the rim (assumed d 1.5), from leg to leg
    lip_path = np.array([S(to_ph(x), 0.0) + S_norm(to_ph(x), 0.0) * (lip_out - 0.35) for x in np.linspace(0.6, Lx - 0.6, 160)])
    lip = kit.tube_sweep(lip_path, 1.5, n=24)
    # feet: triangular lugs with a screw hole, apex pointing away from the guard along s (photos 233319 / 231555 /
    # 233457: pierced triangular feet at both leg ends). Apex = photo foot extremes (low s 140.5, high tip 185.1);
    # triangle 7.0 long x 7.0 wide, hole d 1.8, t 1.3 (assumed).
    feet = []
    F_L, F_W, F_HOLE = 7.0, 7.0, 1.8
    for apex_s, fth, sgn in ((foot_lo['value_s'], foot_lo['value_theta'], -1), (foot_hi['value_s'], foot_hi['value_theta'], +1)):
        base_s = apex_s - sgn * F_L
        r0 = float(kit.rtube(0.5 * (apex_s + base_s))) - 0.4
        tri = [(0.0, -F_W / 2), (sgn * F_L, 0.0), (0.0, F_W / 2)]          # local x from the base toward the apex
        flat_pad = kit.extrude(tri, 1.3, round_top=0.45, corner_r=1.3)
        lug = kit.bend_to_tube(flat_pad, base_s, fth, r0)
        hs = base_s + sgn * F_L * 0.40
        foot_hole = kit.cyl(P(hs, fth, r0 - 1.5), P(hs, fth, r0 + 3.0), F_HOLE, 24)
        feet.append(lug - foot_hole)
    guard = kit.union([shield, lip] + feet)
    prov.update({
        'rim': f'photo: own fit to the photo rim traces (values.json rim_outline with the check_guard-corrected low-s '
               f'points + rim_233457/rim_233338, rms<=2 px; {len(X)} pts s>=150): fit radius {Rr:.2f}, radial rms '
               f'{rms_r:.2f}, plane rms {rms_p:.2f}; centre s and R set to the confirmed photo values 163.0 +-0.5 / 19.2 +-0.4',
        'rim_plane_normal': f'photo fit {np.round(nr, 3).tolist()} (tube frame; photo: ~tube z)',
        'max_height': 'photo r 42.0 +-0.5 (rim + assumed 0.5 rolled-lip offset)',
        'hole': f'photo centre {hole} (s 0.3, theta 1.2 deg, r 0.4), d {hole_d} +-0.2; surface miss {hd_err:.2f} mm',
        'windows': 'photo s ranges low 146-160, high 164.9-179.3 (+-2), tops photo (s 153.3/171.4, r 36.9/36.6); '
                   'bottom edges hidden in every photo -> assumed 2.4 mm above the band edge',
        'legs_feet': f"photo feet low s {foot_lo['value_s']} theta {foot_lo['value_theta']}, high tip s "
                     f"{foot_hi['value_s']} theta {foot_hi['value_theta']}, leg outer edges 141.5 / {leg_hi_s}; "
                     'leg width 4.0 assumed (photo 231648 ~3.5-4.5); feet: triangular lugs with a hole (shape photo '
                     f'233319/231555, apex at the photo foot extremes; size {F_L} x {F_W}, hole d {F_HOLE}, t 1.3 assumed)',
        'surface': 'ruled rim->foot surface with a sphere-like bulge (photo sphere fit centre s161.9 th16.1 r35.4, R 19.9: '
                   f'bulge {GUARD_BULGE} mm at mid-depth + {GUARD_LOBE} mm on the two window lobes (video 264: lobed dome); '
                   'amplitudes assumed, picked by a photo+video silhouette sweep); sheet 0.9 mm + rolled lip d 1.5 (assumed)',
        'band_depth': f'assumed {GUARD_BAND_H} (domain units of 20 = rim to feet; lower edge hidden behind the cup)'})
    return guard


# ------------------------------------------------------------------------------------------------ build
def build():
    G = kit.Group(GROUP)
    sk = kit.data('photomeasure/check_sidekeys/values_checked.json')

    # ---------------- rods (video lines from the yaml; rod_c shifted 2.0 mm behind the photo spatula planes)
    rc = CAT['rod_c']['best']['ends']; re1 = CAT['rod_e1']['best']['ends']; re2 = CAT['rod_e2']['best']['ends']
    RC = [P(e['s'], e['theta'], e['r']) for e in rc]
    n_sp = U(kit.radial(276.0))                       # photo plate normal theta 275-277 (P1/P2)
    shift_c = -2.0 * n_sp
    RC_video = list(RC)
    RC = [p + shift_c for p in RC]
    RE1 = [P(e['s'], e['theta'], e['r']) for e in re1]
    RE2 = [P(e['s'], e['theta'], e['r']) for e in re2]

    def add_rod(rid, ends, posts, extra_prov, s_range=None, cat_id=None):
        """posts: [(post id, s, s provenance)]; the rod runs from 3.2 beyond the first/last post (or s_range)."""
        ps = []
        for pid, s, sprov, *ball in posts:
            q = rod_pt(ends, s); st = kit.str_of(q)[0]
            bd = ball[0] if ball else BALL_D
            ps.append((pid, s, kit.post(s, st[1], st[2], d=POST_D, ball=bd), sprov, bd))
        s_lo, s_hi = s_range if s_range else (min(ends[0][0], ps[0][1] - 3.2), max(ends[1][0], ps[-1][1] + 3.2))
        r = kit.rod(rod_pt(ends, s_lo - 1.0), rod_pt(ends, s_hi + 1.0), ROD_D, ends=('slot', 'round'))
        G.add(rid, {'brass': r}, catalogue_id=cat_id or rid, kind='rod', provenance=dict({
            'line': 'video (yaml rod line, KLT fit +-1-2 mm)', 'd': f'assumed {ROD_D} (steel rod inside the tubes)',
            'extent': f's {s_lo - 1:.1f}-{s_hi + 1:.1f}',
            'ends': 'slot screw head at the low end, round at the high end (assumed)'}, **extra_prov))
        for pid, s, M, sprov, bd in ps:
            G.add(pid, {'brass': M}, catalogue_id=pid if pid in CAT else 'rod_c', kind='post', provenance={
                's': sprov, 'theta_r': 'video (on the rod line)', 'shaft_d': f'assumed {POST_D}',
                'ball': (f'assumed {BALL_D}' if bd == BALL_D else f'photo (own) {bd} +-0.6 (silhouette in 4 views)'), 'flange': 'assumed 2.1 d x 0.8, clipped to the tube (kit.post)'})
        return [(p[0], p[1]) for p in ps]

    A_ = 'assumed (yaml post s)'
    # rod_c is TWO rods on the video line: the video silhouettes (frames 12/259, view theta 35-44, silhouette direction
    # theta ~305-314) reach r 46-48 at s 20-100 but only 36-39 at s 100-140, then 44-50 again over the spatulas.
    # The low rod's line runs through the video point at s 28.8 (catalogue p_c1 anchor, on the yaml rod line) and our own
    # photo triangulation of the p_c2 ball (OWN_PHOTO['p_c2']); the bottom group's sleeves use the same line (ROD_C_LOW
    # in build_bottom.py). p_c1 sits at s 18.5 on that line (own photo: ball just above the gold ring).
    RC_low = [P(*ROD_C_LOW[0]), P(*ROD_C_LOW[1])]
    pc_low = add_rod('rod_c_low', RC_low, [
        ('p_c1', OWN_PHOTO['p_c1_s'], 'photo (own): ball centre on the rod line in 231624 (241,1057) / 231820 '
                                      '(~148,1021) -> s 18.5 +-1.5 (two near-parallel views; yaml s 28.8 was assumed)',
         OWN_PHOTO['p_c_ball_d']),
        ('p_c2', ROD_C_LOW[1][0], 'photo (own): ball triangulated in 231624 / 231820 / 233425 / 233338, rms 3.2 px '
                                  '-> 91.82 / 293.83 / 45.53 (sd 0.1 mm); replaces the video guess s 100.5',
         OWN_PHOTO['p_c_ball_d'])],
        {'line': 'video point (28.80, 296.03, 47.54) (yaml rod_c line) + photo (own) p_c2 ball centre (91.82, 293.83, '
                 '45.53); the video line passed 5.5 mm off the photo ball at s 92',
         'note': 'low part of rod_c: hinge for the low C/Eb/pinky-table sleeves of the bottom group (bottom owns the '
                 'sleeves, this group the rod and the posts)'}, cat_id='rod_c')
    pc = add_rod('rod_c', RC, [('p_c2b', 141.0, 'assumed: just below the P1 tube (P1 photo s_start 143.9); video silhouette '
                                                'reaches r 44 again from s ~140'),
                               ('p_c3', CAT['p_c3']['best']['anchor']['s'], A_)],
                 {'shift': 'line moved 2.0 mm along -normal(theta 276) so it runs behind the photo-measured spatula faces '
                           '(the video line lies 1.3-2.4 mm behind the faces: the KLT fit tracked the spatula row)',
                  'low end': 'starts 3.2 below p_c2b (it used to run down to s 25, a second rod alongside rod_c_low '
                             'through the bottom group sleeves; photo 231624 / 231820 show nothing on the line past the '
                             'p_c2 ball)'},
                 s_range=(141.0 - 3.2, max(RC[1][0], CAT['p_c3']['best']['anchor']['s'] + 3.2)))
    pe1 = add_rod('rod_e1', RE1, [(k, CAT[k]['best']['anchor']['s'], A_) for k in ('p_e1_1', 'p_e1_2')],
                  {'check': 'p_e1_2 ball projects onto the ball in photo 231820 (~5 px)'})
    pe2 = add_rod('rod_e2', RE2, [(k, CAT[k]['best']['anchor']['s'], A_) for k in ('p_e2_1', 'p_e2_2')], {})
    s_pc2, s_pc3 = pc[0][1], pc[1][1]
    s_pe11, s_pe12 = pe1[0][1], pe1[1][1]
    s_pe21, s_pe22 = pe2[0][1], pe2[1][1]
    bh = BALL_D / 2 + GAP

    # ---------------- spatulas P1, P2 on rod_c tubes; P3 on rod_e2
    spat = {}
    for key, cid in (('P1', 'side_key_P1'), ('P2', 'side_key_P2'), ('P3', 'side_key_P3')):
        b = CAT[cid]['best']
        s0, s1 = b['s_start']['value'], b['s_end']['value']
        hi = (b['edge_high'][0]['theta'], b['edge_high'][0]['r']); lo = (b['edge_low'][0]['theta'], b['edge_low'][0]['r'])
        cr = 3.6 if key != 'P3' else 3.0
        M, T, w, n = edge_plate(s0, s1, hi, lo, corner_r=cr)
        spat[key] = dict(M=M, T=T, w=w, n=n, s0=s0, s1=s1, hi=hi, lo=lo)
    # tubes on rod_c (assumed split: one tube per key, 0.6 mm gaps)
    tubes_c = {'P1': (s_pc2 + bh, 164.4), 'P2': (165.0, 187.0), 'LB': (187.6, 199.0)}
    for key in ('P1', 'P2'):
        sp = spat[key]
        a, b = tubes_c[key]
        tube = tube_between(RC, a, b)
        L = sp['s1'] - sp['s0']
        wb = web(sp['T'], 2.5, L - 2.5, sp['w'] * 0.42, PLATE_T, RC, a + 1.5, b - 1.5, w_strip=3.4)
        cid = 'side_key_P1' if key == 'P1' else 'side_key_P2'
        e = CAT[cid]['best']
        G.add(f'spatula_{key}', {'brass': kit.union([sp['M'], wb, tube])}, catalogue_id=cid, kind='touch_plate', provenance={
            's_start': f"photo {e['s_start']['value']} ({e['s_start']['unc']})", 's_end': f"photo {e['s_end']['value']}",
            'edges': f"photo high {sp['hi']} low {sp['lo']} (theta deg, r mm; r 0.4/1.0, theta 0.6/1.0)",
            'width': f"photo {e['width']['value']} (edge-to-edge)", 'normal': 'photo (plane through the edges, ~theta 275-277)',
            'thickness': f'assumed {PLATE_T}', 'corners': 'assumed r 3.6 (photo: rounded ends)', 'dish': 'assumed 0.35 concave',
            'hinge': f'assumed: web to its own hinge tube on rod_c s {a:.1f}-{b:.1f} (tube d {TUBE_D} video/assumed)'})
    # P3 (high E): plate + stem to a rod_e2 tube + curled end (photo: curls down at s 209-212)
    sp = spat['P3']
    a3, b3 = s_pe21 + bh, s_pe22 - bh
    tube3 = tube_between(RE2, a3, b3)
    L3 = sp['s1'] - sp['s0']
    wb3 = web(sp['T'], 3.0, L3 - 4.0, sp['w'] * 0.80, PLATE_T, RE2, a3 + 1.0, min(b3, sp['s1']) - 1.0, w_strip=2.6)
    # curl: from the plate end (mid width, under the top face) down toward lower theta, ending in a knuckle with felt
    T = sp['T']
    loc = lambda x, y, z: (T @ np.array([x, y, z, 1.0]))[:3]
    c0 = loc(L3 - 4.0, sp['w'] * 0.55, -0.8)
    c1 = loc(L3 + 0.5, sp['w'] * 0.75, 0.2)
    c2 = loc(L3 + 3.5, sp['w'] * 0.85, -0.6)
    c3 = loc(L3 + 5.5, sp['w'] * 0.55, -3.5)
    c4 = loc(L3 + 5.0, sp['w'] * 0.15, -7.0)
    curl_path = kit.spline([c0, c1, c2, c3, c4], step=0.3)
    curl = kit.sweep(curl_path, kit.sec_rrect(5.0, 1.8, 0.8), up=lambda p: sp['n'], up_mode='follow',
                     scale=np.c_[np.linspace(1.0, 0.7, len(curl_path)), np.ones(len(curl_path))], ends=('flat', 'round'))
    felt = kit.cyl(c4 - sp['n'] * 0.2, c4 - sp['n'] * 1.6, 3.2, 32)
    e = CAT['side_key_P3']['best']
    G.add('spatula_P3', {'brass': kit.union([sp['M'], wb3, tube3, curl]), 'black': felt}, catalogue_id='side_key_P3',
          kind='touch_plate', provenance={
              's_start': f"photo {e['s_start']['value']} ({e['s_start']['unc']})", 's_end': f"photo {e['s_end']['value']} +-2",
              'edges': f"photo high {sp['hi']} low {sp['lo']}", 'width': f"photo {e['width']['value']}",
              'normal': 'photo (~theta 263)', 'thickness': f'assumed {PLATE_T}',
              'curl': 'photo: plate curls down at s ~209-212 (231820, 233422, 233524); video silhouettes (frames 12/259/318) '
                      'reach r ~49-50 at s 205-220 -> the curl first rises over the high edge, then hooks down; '
                      'curl radius/section assumed, '
                      'felt bumper d 3.2 assumed',
              'hinge': f'assumed: web to a hinge tube on rod_e2 s {a3:.1f}-{b3:.1f} (rod_e2 runs ~6 mm behind the high edge)'})

    # ---------------- LB: long sandblasted lever (photo) on its own rod_c tube
    e = CAT['side_key_LB']['best']
    hi = (e['edge_high'][0]['theta'], e['edge_high'][0]['r']); lo = (e['edge_low'][0]['theta'], e['edge_low'][0]['r'])
    LBM, LBT, LBw, LBn = edge_plate(e['s_start']['value'], e['s_end']['value'], hi, lo, t=1.5, corner_r=3.0, dish=0.0,
                                    round_top=0.5)
    a, b = tubes_c['LB']
    tubeLB = tube_between(RC, a, b)
    p_lb0 = (LBT @ np.array([e['s_end']['value'] - e['s_start']['value'] - 3.0, LBw * 0.5, -0.7, 1.0]))[:3]
    hinge_pt = rod_pt(RC, a + 2.5)
    st0 = kit.str_of(p_lb0)[0]; st1 = kit.str_of(hinge_pt)[0]
    mid = P(0.5 * (st0[0] + st1[0]) + 0.5, 0.5 * (st0[1] + st1[1]), 0.5 * (st0[2] + st1[2]) + 1.5)
    armLB = kit.arm([p_lb0, mid, hinge_pt], w=ARM_W, t=ARM_T)
    G.add('lever_LB', {'brass': kit.union([LBM, tubeLB, armLB])}, catalogue_id='side_key_LB', kind='lever', provenance={
        's_start': f"photo {e['s_start']['value']} +-1.5", 's_end': f"photo {e['s_end']['value']} +-2",
        'edges': f'photo high {hi} low {lo} (r 0.8, theta 1.5; confirmed low)', 'width': f"photo {e['width']['value']} +-1.0",
        'thickness': 'assumed 1.5', 'top': 'sandblasted (brass material)', 'corners': 'assumed r 3.0 (photo: rounded end)',
        'hinge': f'assumed: arm from the high end to its own tube on rod_c s {a:.1f}-{b:.1f} (identity unresolved in the photos)',
        'arm': f'assumed section {ARM_W} x {ARM_T}'})

    # ---------------- high F# cup (+ chimney), lever on rod_e1, F# plate
    e = CAT['cup_high_Fsharp']['best']
    cup_s = 163.0
    cup_th, cup_r, cup_d = e['anchor']['theta'], e['anchor']['r'], e['d']['value']
    cup_h = 4.2
    cupM = kit.cup(cup_d, cup_h, wall=0.8, top_t=1.0, dome=0.8, edge_r=1.2, lip=0.4, lip_h=1.0)
    Tc = kit.frame_tube(cup_s, cup_th, cup_r)
    cupM = kit.place_all(cupM, Tc)
    rt = float(kit.rtube(cup_s))
    rim_r = cup_r - cup_h
    chim = kit.place(kit.revolve([(0, -0.5), (cup_d / 2 - 2.2, -0.5), (cup_d / 2 - 2.2, rim_r - rt - 0.45),
                                  (cup_d / 2 - 2.9, rim_r - rt - 0.45), (cup_d / 2 - 2.9, rim_r - rt - 1.2), (0, rim_r - rt - 1.2)]),
                     kit.frame_tube(cup_s, cup_th, rt - 0.6))
    # lever: crown centre -> over the cup edge -> down to the rod_e1 tube (photo 231648: the arm crosses the cup face)
    hinge_s = 166.0
    a1, b1 = s_pe11 + bh, s_pe12 - bh
    tubeF = tube_between(RE1, a1, b1)
    crown = P(cup_s, cup_th, cup_r + 0.35)
    edge_pt = P(cup_s + 0.6, cup_th - 34.0, cup_r + 1.2)
    down = P(cup_s + 2.0, 337.0, 31.5)
    hp = rod_pt(RE1, hinge_s)
    armF = kit.arm([crown, P(cup_s + 0.2, cup_th - 16, cup_r + 1.6), edge_pt, down, hp], w=3.0, t=1.7,
                   taper=(1.25, 0.9))
    foot = kit.place(kit.revolve([(0, 0.0), (4.2, 0.0), (3.6, 1.2), (0, 1.6)]), kit.frame_tube(cup_s, cup_th, cup_r - 0.9))
    # F# plate (photo end s 135.0 +-1.5 at theta 283, r 36 +-3; start hidden by band A; length/width assumed)
    ef = CAT['touch_high_Fsharp']['best']['end']
    fs_end, fs_th, fs_r = ef['s'], ef['theta'], ef['r']
    fs_len, fs_w = 15.0, 10.0
    TF = kit.frame_tube(fs_end, fs_th, fs_r)
    yF = TF[:3, 1]
    flat = kit.plate([(-fs_len, -fs_w / 2), (0, -fs_w / 2), (0, fs_w / 2), (-fs_len, fs_w / 2)], PLATE_T, round_top=0.55,
                     dish=0.35, corner_r=4.0)
    fplate = kit.place(flat, TF)
    q0 = (TF @ np.array([-3.5, 0.0, -1.0, 1.0]))[:3]
    hp0 = rod_pt(RE1, a1 + 1.5)
    stq = kit.str_of(q0)[0]; sth = kit.str_of(hp0)[0]
    dth = ((sth[1] - stq[1] + 180) % 360) - 180
    pathF = [q0, P(stq[0] + 0.8, stq[1] + dth * 0.35, stq[2] + 2.0), P(sth[0] - 0.6, stq[1] + dth * 0.75, sth[2] + 1.4), hp0]
    armFP = kit.arm(pathF, w=ARM_W, t=ARM_T)
    G.add('cup_high_Fsharp', {'brass': kit.union([cupM['brass'], chim, foot]), 'black': cupM['black']},
          catalogue_id='cup_high_Fsharp', kind='cup', provenance={
              's': 'photo-derived 163.0 +-2: centred under the guard (photo rim circle centre s 163.0, hole s 162.4; '
                   'photos 231648/231820 show the cup concentric with the guard); video 168.7 is ~4-8 high as noted',
              'theta': f'video {cup_th:.1f}', 'r_face': f'video {cup_r:.1f}', 'd': f'video {cup_d:.1f}',
              'h': 'assumed 4.2 (photo 231648: tall wall)', 'profile': 'assumed (kit.cup: dome 0.8, rim bead)',
              'chimney': 'assumed tone-hole chimney d = cup d - 4.4, from the body to 0.45 under the rim'})
    G.add('lever_high_Fsharp', {'brass': kit.union([armF, tubeF, armFP, fplate])}, catalogue_id='touch_high_Fsharp',
          kind='lever', provenance={
              'plate_end': f'photo s {fs_end} +-1.5, theta {fs_th} +-5, r {fs_r} +-3', 'plate_start': 'not visible (band A); '
              f'length {fs_len} assumed', 'plate_width': f'assumed {fs_w} (like P1/P2 photo 10.4)', 'plate_normal': 'assumed radial',
              'hinge_tube': f'on rod_e1 between the posts s {a1:.1f}-{b1:.1f} (video rod, assumed tube split)',
              'cup_arm': f'photo 231648: arm crosses the cup face to the rod_e1 ball; path assumed, hinge s {hinge_s} assumed '
                         '(spec 169.6 video, minus ~4 like the other video s values)',
              'plate_arm': 'assumed path around the body at r ~36-38'})

    # ---------------- guard
    gprov = {}
    guard = build_guard(gprov)
    G.add('guard_high_Fsharp', {'brass': guard}, catalogue_id='guard_high_Fsharp', kind='guard', provenance=gprov)

    # ---------------- upper side cups (video) with needle arms to short hinge rods
    def side_cup(cid, hinge, rod_s, rod_th, rod_r, own_rod=True):
        e = CAT[cid]; spec = e['sources']['spec']; b = e['best']
        s, th, r = b['anchor']['s'], b['anchor']['theta'], b['anchor']['r']; d = b['d']['value']
        nrm = np.array(spec['normal'], float)
        h = 3.8
        T = kit.frame(P(s, th, r), nrm, kit.AXIS)
        cm = kit.place_all(kit.cup(d, h, wall=0.75, top_t=0.9, dome=0.6, edge_r=1.0), T)
        # chimney from the body up to under the pad
        cen_body = np.array([s, 0, 0]) + kit.radial(th) * (float(kit.rtube(s)) - 0.6)
        top = P(s, th, r) - nrm * (h + 0.75)
        chim = kit.cyl(cen_body, top, d - 4.4, 96)
        parts = [cm['brass'], chim]
        prov = {'position': f'video ({s:.1f}, {th:.1f}, {r:.1f})', 'd': f'video {d:.1f}', 'normal': f'video {spec["normal"]}',
                'h': 'assumed 3.8', 'chimney': 'assumed d - 4.4'}
        hp = P(*hinge)
        if own_rod:
            s_a, s_b = rod_s
            ra, rb = P(s_a, rod_th, rod_r), P(s_b, rod_th, rod_r)
            for k, sp_ in enumerate((s_a, s_b)):
                parts.append(kit.post(sp_, rod_th, rod_r, d=POST_D, ball=BALL_D))
            parts.append(kit.rod(P(s_a - 3.4, rod_th, rod_r), P(s_b + 3.4, rod_th, rod_r), ROD_D, ends=('slot', 'round')))
            parts.append(kit.hinge_tube(P(s_a + bh, rod_th, rod_r), P(s_b - bh, rod_th, rod_r), TUBE_D))
            hp = P(hinge[0], rod_th, rod_r)
            prov['hinge'] = (f'short hinge rod s {s_a}-{s_b} theta {rod_th} r {rod_r}: spec/recon video (hinge theta and s); '
                             f'r raised to {rod_r} so a post fits (assumed)')
        else:
            parts.append(kit.hinge_tube(hp - kit.AXIS * 4.5, hp + kit.AXIS * 4.5, TUBE_D))
            prov['hinge'] = f'video spec hinge point {hinge} on rod_top_long (lh_stack); own 9 mm tube there (assumed)'
        # needle arm: from the cup wall toward the hinge (key foot under the crown), smooth
        cpt = P(s, th, r) - nrm * 1.2
        dirh = U(hp - cpt); dirh_t = U(dirh - nrm * (dirh @ nrm))
        p0 = cpt
        p1 = cpt + dirh_t * (d / 2 + 2.0)
        p2 = lerp(p1, hp, 0.55) + nrm * 0.6
        parts.append(kit.arm([p0, p1, p2, hp], w=3.0, t=1.6, taper=(1.3, 0.9)))
        prov['arm'] = 'assumed needle arm (spec: flat arm toward the hinge), w 3.0 x 1.6'
        G.add(cid, {'brass': kit.union(parts), 'black': cm['black']}, catalogue_id=cid, kind='cup', provenance=prov)

    def seesaw_cup(cid, tc, tb, ta, tn):
        e = CAT[cid]; spec = e['sources']['spec']; b = e['best']
        s = tc['str'][0]
        th, r, d = b['anchor']['theta'], b['anchor']['r'], tc.get('d', b['d']['value'])
        nrm = np.array(spec['normal'], float)
        h = 3.8
        cen = P(s, th, r)
        cm = kit.place_all(kit.cup(d, h, wall=0.75, top_t=0.9, dome=0.6, edge_r=1.0), kit.frame(cen, nrm, kit.AXIS))
        cen_body = np.array([s, 0, 0]) + kit.radial(th) * (float(kit.rtube(s)) - 0.6)
        chim = kit.cyl(cen_body, cen - nrm * (h + 0.75), d - 4.4, 96)
        parts = [cm['brass'], chim]
        # tangential hinge: posts with their balls at the two triangulated ball centres, rod chord between them
        sh = 0.5 * (ta['str'][0] + tb['str'][0])
        pA = P(sh, ta['str'][1], ta['str'][2]); pB = P(sh, tb['str'][1], tb['str'][2])
        for q in (pA, pB):
            st = kit.str_of(q)[0]
            parts.append(kit.post(sh, st[1], st[2], d=POST_D, ball=BALL_D))
        u = U(pA - pB)
        parts.append(kit.rod(pB, pA, ROD_D, ends=('round', 'round')))
        parts.append(kit.hinge_tube(pB + u * bh, pA - u * bh, TUBE_D))
        # crossing: point on the chord at the arm's theta (between the needle tip and the cup)
        th_arm = tn['str'][1] + 0.35 * (((th - tn['str'][1] + 180) % 360) - 180)
        ts = np.linspace(0, 1, 400); C = pB[None] + (pA - pB)[None] * ts[:, None]
        k = int(np.argmin(np.abs(((kit.str_of(C)[:, 1] - th_arm + 180) % 360) - 180)))
        xc = C[k]; stc = kit.str_of(xc)[0]
        over = P(sh, stc[1], stc[2] + TUBE_D / 2 + 0.5)
        tip = P(*tn['str'])
        crown = cen + nrm * 0.55                       # the needle lies ON the cup face (photo 233453/233520)
        dt = tip - cen; dt = U(dt - nrm * (dt @ nrm))
        foot = cen + nrm * 0.2 + dt * (d / 2 + 0.3)
        path = [tip, lerp(tip, over, 0.5) + kit.radial(stc[1]) * 0.6, over, lerp(over, foot, 0.5) + kit.radial(th) * 0.8,
                foot, crown]
        parts.append(kit.arm(path, w=3.2, t=1.6, taper=(1.15, 0.18)))   # photo: needle, wide at the tip end, sharp point at the cup centre
        parts.append(kit.cyl(xc, over, 2.6, 24))      # arm clamp onto the hinge tube
        G.add(cid, {'brass': kit.union(parts), 'black': cm['black']}, catalogue_id=cid, kind='cup', provenance={
            's_cup': f"photo own triangulation s {s} ({tc['views']}, rms {tc['rms']} px; s good to ~+-1) - "
                     f"video {b['anchor']['s']:.1f} was ~5-8 high",
            'theta_r_normal': f'video (theta {th}, r {r}, normal {spec["normal"]}); photo theta/r of the cup picks are '
                              'weak (13-40 deg baselines)',
            'd': (f"photo {d} (rim s-extremes, {tc.get('note', '')})" if 'd' in tc else f'video {d:.1f}'),
            'hinge': f"photo own triangulation of the two ball centres {ta['str']} / {tb['str']} (rms {ta['rms']}/{tb['rms']} px); "
                     f"tangential chord at s {sh:.1f}; posts radial (assumed), shaft/ball assumed",
            'arm': f"photo: needle/arm end {tn['str']} (rms {tn['rms']}), over the hinge tube, to the cup crown; "
                   'needle shape from photos 233453/233520 (wide end at the push point, sharp point over the cup centre); width 3.7 -> 0.6, t 1.6 assumed',
            'h': 'assumed 3.8', 'chimney': 'assumed d - 4.4'})

    # long side-key link rod (catalogue side_key_arms, 'largest unexplained area'): own photo measurement - epipolar
    # intersection of the bright long rod in 233524 (v 1032 at u 1750 / 1950) with 233453 (v 1770): (268.5, 301.6,
    # 36.2) and (286.3, 297.3, 32.0); mean theta 299.5, r 34 (+-3); checked in a third view (233343: lands on a rod,
    # with the knurled adjustment screw at s ~300). Extent: the video silhouettes (frames 12/259/318) stay at r ~33-35
    # (projected) from s 240 to ~335 then drop -> rod s 222-336 (ends +-5).
    # refined within that +-3 by a silhouette sweep against the owner photos + video masks (fast frames; theta
    # 295-304 x r 30.5-36): theta 297, r 30.5 fits best (photo region IoU 0.826 -> 0.832, edge 3.6 -> 3.2 px)
    thA, rA = LINK_A['th'], LINK_A['r']
    sA0, sA1 = LINK_A['s0'], LINK_A['s1']
    lp = [kit.post(sA0, thA, rA, d=POST_D, ball=BALL_D), kit.post(sA1, thA, rA, d=POST_D, ball=BALL_D)]
    lr = kit.rod(P(sA0 - 3.4, thA, rA), P(sA1 + 3.4, thA, rA), ROD_D, ends=('slot', 'round'))
    lt = kit.hinge_tube(P(sA0 + bh, thA, rA), P(sA1 - bh, thA, rA), TUBE_D)
    # knurled adjustment screw seen at s ~300 (233343, 233524): small cone on the tube, assumed size
    ks = P(300.0, thA, rA)
    knurl = kit.place(kit.revolve([(0, 0), (2.4, 0), (2.4, 2.5), (1.6, 6.0), (0.9, 7.0), (0, 7.2)]),
                      kit.frame(ks, kit.radial(thA + 12.0), kit.AXIS))
    G.add('side_link_rod_A', {'brass': kit.union(lp + [lr, lt, knurl])}, catalogue_id='side_key_arms', kind='rod',
          provenance={'line': 'photo own epipolar triangulation 233524 x 233453 (theta 299.5, r 34, +-3; r 36.2 at s 268, 32.0 at s 286), '
                              '3rd view 233343; refined to theta 297, r 30.5 by a photo+video silhouette sweep (+-1.5); '
                              're-checked: 233524 (1600,1042) x 233453 v 1735 -> theta 295.8, r 32.3',
                      'extent': f'video silhouettes: s ~222-336 (+-5); low post moved to s {sA0} (was 224.5, assumed) so '
                                'the photo needle guide at s 220.6-228.5 (233524) sits on the tube',
                      'posts': 'at the ends (assumed)',
                      'tube': f'hinge tube d {TUBE_D} (assumed like the other tubes)',
                      'screw': 'photo: knurled adjustment screw at s ~300 (233343, 233524); shape/size assumed'})

    # needle guides: closed rectangular frames rising from the link-rod-A tube to the needle tips of the two seesaw
    # cups (the rod rotation lifts the needles). Photo 233524 (z crop): the s~225 frame spans u 1215-1305 = s
    # 220.6-228.5 and the projected own needle tip D (225.09, 327.56, 24.78) lands exactly on its top bar; the second
    # frame sits at the side-C arm end H (286.1, 341.25, 22.93) (233524 / 233520, u ~2017 -> s ~283-290).
    # Frame width 7.9 along s (photo), bar 2.2 x 1.5 (photo ~25 px at 0.089 mm/px = 2.2; thickness assumed);
    # top bar 1.9 mm under the needle tip + a 0.6 mm felt (assumed).
    def needle_guide(gid, tip_str, s_c, width=7.9, why=''):
        tip = P(*tip_str)
        base = P(s_c, thA, rA)
        dv = tip - base; dv = U(dv - kit.AXIS * (dv @ kit.AXIS))
        npl = U(np.cross(kit.AXIS, dv))                    # frame-plane normal (thickness direction)
        top = P(s_c, *tip_str[1:]) - dv * 1.9
        hw = width / 2 - 1.1
        lo0, lo1 = base - kit.AXIS * hw, base + kit.AXIS * hw
        t0, t1 = top - kit.AXIS * hw, top + kit.AXIS * hw
        up = lambda p, n=npl: n
        bars = [kit.arm([lo0 - dv * 0.6, t0], w=2.2, t=1.5, up=up, smooth=False),
                kit.arm([lo1 - dv * 0.6, t1], w=2.2, t=1.5, up=up, smooth=False),
                kit.arm([t0 - kit.AXIS * 0.4, t1 + kit.AXIS * 0.4], w=2.2, t=1.5, up=up, smooth=False),
                kit.hinge_tube(lo0 - kit.AXIS * 0.8, lo1 + kit.AXIS * 0.8, TUBE_D + 1.0)]   # clamp collar
        felt = kit.box([0, 0, 0], [width - 2.6, 1.4, 0.6])
        felt = kit.place(felt, kit.frame(top + dv * 1.05, dv, kit.AXIS))
        G.add(gid, {'brass': kit.union(bars), 'black': felt}, catalogue_id='side_key_arms', kind='arm', provenance={
            'position': why, 'top': f'1.9 under the photo (own) needle point {tip_str} (assumed clearance)',
            'width': f'photo 233524: {width} along s', 'bars': 'w 2.2 photo (233524 ~25 px), t 1.5 assumed',
            'collar': f'assumed clamp collar d {TUBE_D + 1.0} on the link-rod-A tube', 'felt': 'assumed 0.6 mm'})

    needle_guide('needle_guide_225', TRI['D_ua_needle_tip']['str'], 224.55,
                 why='photo 233524: frame s 220.6-228.5 around the own needle tip D (s 225.09); on the link-rod-A tube')
    needle_guide('needle_guide_286', TRI['H_ub_arm_end']['str'], TRI['H_ub_arm_end']['str'][0],
                 why='at the own side-C arm end H (s 286.1); photo 233524 shows a frame there (u ~2017)')

    if LINK_B:
        thB, rB, sB0, sB1 = LINK_B['th'], LINK_B['r'], LINK_B['s0'], LINK_B['s1']
        lpB = [kit.post(sB0, thB, rB, d=POST_D, ball=BALL_D), kit.post(sB1, thB, rB, d=POST_D, ball=BALL_D)]
        lrB = kit.rod(P(sB0 - 3.4, thB, rB), P(sB1 + 3.4, thB, rB), ROD_D, ends=('slot', 'round'))
        ltB = kit.hinge_tube(P(sB0 + bh, thB, rB), P(sB1 - bh, thB, rB), TUBE_D)
        G.add('side_link_rod_B', {'brass': kit.union(lpB + [lrB, ltB])}, catalogue_id='side_key_arms', kind='rod',
              provenance=LINK_B.get('prov', {}))

    # side Bb / side C: own photo triangulation (pm_own, 3 views 233520/233524/233453, picks on gridded crops; see
    # TRI below): each cup key is a SEESAW on a short TANGENTIAL hinge rod (two posts, balls at both rod ends); the
    # arm runs along s from a needle tip (pushed by the side-key mechanism) over the hinge to the cup.
    seesaw_cup('cup_side_Bb', TRI['C_ua_cup'], TRI['B_ua_post_bot'], TRI['A_ua_post_top'], TRI['D_ua_needle_tip'])
    seesaw_cup('cup_side_C', TRI['G_ub_cup'], TRI['F_ub_post_bot'], TRI['E_ub_post_top'], TRI['H_ub_arm_end'])
    side_cup('cup_high_E', (413.89, 257.3, 33.28), None, None, None, own_rod=False)

    doc = G.save()
    return doc


# own photo triangulations (kit.pm_own().triangulate; picks by eye on 0.9x gridded crops, rms 2-14 px -> the s values
# are good to ~+-0.5 mm, theta/r to ~+-1-2 mm; the cup-centre picks are poor in theta/r, video wins there)
TRI = {
    'A_ua_post_top': dict(str=(239.14, 353.99, 29.38), rms=7.7, views='233520 233524 233453'),
    'B_ua_post_bot': dict(str=(238.60, 297.70, 24.78), rms=6.6, views='233520 233524 233453'),
    'C_ua_cup': dict(str=(270.26, 332.4, 24.5), rms=6.1, views='233453 233524', d=24.4,
                     note='centre/d from the triangulated rim s-extremes 258.06 / 282.46 (rms 6.0/6.2 px); '
                          'centre pick (269.33, 326.9, 18.8) rms 14 rejected for theta/r'),
    'D_ua_needle_tip': dict(str=(225.09, 327.56, 24.78), rms=12.1, views='233520 233524 233453'),
    # E: the same post as thumb_strap's former back_post_s306; its 5-view triangulation (rms 6.2 px, leave-one-out
    # s 301.7-302.1) replaces our 3-view pick (300.74, 11.22, 26.53; rms 12.0). The post is built here only.
    'E_ub_post_top': dict(str=(301.9, 8.9, 27.45), rms=6.2, views='233453 233520 231555 231803 233319 (thumb_strap triangulation)'),
    'F_ub_post_bot': dict(str=(300.56, 307.52, 23.00), rms=11.0, views='233520 233524 233453'),
    'G_ub_cup': dict(str=(321.34, 330.25, 17.95), rms=2.2, views='233520 233524'),
    'H_ub_arm_end': dict(str=(286.10, 341.25, 22.93), rms=9.3, views='233520 233524 233453'),
}


if __name__ == '__main__':
    doc = build()
    print(json.dumps(doc['materials'], indent=1))
    for p in doc['parts']:
        bad = {m: v for m, v in p['materials'].items() if v['n_components'] != 1 or not v['watertight']}
        if bad:
            print('NOTE', p['id'], {m: (v['n_components'], v['watertight']) for m, v in bad.items()})
