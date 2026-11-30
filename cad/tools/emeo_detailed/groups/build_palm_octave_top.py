"""Group builder: palm_octave_top (own procedural geometry, publishable).

    cd cad && .venv/bin/python tools/emeo_detailed/groups/build_palm_octave_top.py

Covers: LH palm keys (F / Eb / D touches, arms, hinge rod rod_lh_side + posts + hinge tubes, cups), the front F
teardrop touch, the octave thumb touch + LH thumb-rest crescent + octave rocker (pivot post with the photo screw head)
+ octave hinge rod rod_low_upper with posts and its long lever, the LH pinky table (polished-gold U / D / left plates,
bottom bar, rollers SR1 / SR2 / long roller, G# pearl) with its hinge sleeves on the rod_b line, the neck-screw lug.

Every number carries its source: measured | photo | video | assumed (with a reason).
  photo (catalogue)  = photomeasure/check_*/values_checked.json via build/emeo_scan/own/catalogue.json
  photo (own)        = triangulated by this builder's author with kit.pm_own() (pm.triangulate on picks in the
                       owner photos, two or three BA views, rms given), or back-projected single-view outlines onto
                       a plane fitted to photo-triangulated corners (photo 233417, checked by reprojection in 233442)
  video              = yaml video values / transplant/spec/emeo_keys.json (s ~4-8 mm high where photo exists)
  assumed            = generic sax-key proportions (wall, thickness, ball sizes, ...) or mechanism layout that the
                       photos do not resolve.
No input comes from the YAS-280 model or anything derived from it.
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
import manifold3d as m3d

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kit  # noqa

GROUP = 'palm_octave_top'
CAT = {e['id']: e for e in kit.data('own/catalogue.json')['parts'] if e['group'] == GROUP}
CAT_ALL = {e['id']: e for e in kit.data('own/catalogue.json')['parts']}

T = kit.tube_pt
U = kit._unit


def P3(s, th, r):
    return np.asarray(T(s, th, r), float)


def outward(p):
    v = np.array([0.0, p[1], p[2]]); return v / np.linalg.norm(v)


# ================================================================================================ measured inputs
# --- palm touches: plate tip (low s) and end (high s), photo (own): pm.triangulate 233417 + 233442 (27 deg apart)
PALM = {
    'F': dict(tip=(303.5, 145.2, 45.2), end=(326.3, 142.4, 43.0), rms='2.2 / 1.1 px', W=10.8, wide='tip',
              cat='touch_palm_F', yaml_W='video 10.81 (yaml lever_lh_side size[1])'),
    'Eb': dict(tip=(315.5, 98.7, 51.6), end=(338.7, 97.2, 48.1), rms='5.1 / 10.1 px', W=11.5, wide='end', n_th=118.0,
               cat='touch_palm_Eb', yaml_W='video 12.95 (yaml fork_key size[1]) reduced to 11.5 (photo 233417 width/length 0.5)'),
    'D': dict(tip=(336.9, 131.6, 42.6), end=(359.7, 129.8, 38.3), rms='6.4 / 7.9 px', W=9.3, wide='end',
              cat='touch_palm_D', yaml_W='video 9.32 (yaml lever_lh_side2 size[1])'),
}
# hinge rod of the palm keys (yaml rod_lh_side, video/recon line); posts at the rod ends (assumed: s of p_ls1/p_ls2
# are assumed in the yaml; real hinge rods have a post at each end)
ROD_LS = ((326.2, 144.0, 29.8), (414.7, 147.0, 24.7))


# cast key bodies of the palm cluster, photo (own): pm.triangulate 233417 + 233442 (27-29 deg apart), picks guided by
# epipolar curves; [s, theta, r]
CAST = dict(
    horn=(323.1, 132.0, 21.5),       # upper-left horn of the F/Eb casting (rms 1.9 px)
    horn2=(325.4, 134.2, 22.5),      # horn root (rms 3.4 px)
    bar_a=(339.2, 135.0, 26.7),      # cast bar along the hinge, low end (rms 0.9 px)
    bar_m=(349.6, 140.4, 27.2),      # bar middle (rms 5.1 px)
    bar_r=(370.8, 132.8, 27.2),      # bar high end (rms 7.1 px)
    fork_top=(356.3, 140.0, 30.5),   # D-key fork where it leaves the bar (rms 3.7 px)
    fork_bot=(357.9, 139.0, 40.1),   # D-key fork at the D spoon's high-s end (rms 3.8 px)
    d_join=(334.3, 140.3, 43.3),     # D spoon low-s end, upper edge (rms 1.9 px)
)
# viewing direction of photo 233417 at the F/Eb casting (tube frame; the S body is seen face-on there)
V417 = (0.264, 0.094, 0.960)
V744 = (0.395, -0.681, 0.617)   # viewing direction of photo 231744 at the casting (tube frame, pm camera)


def rod_ls(s):
    a, b = ROD_LS; t = (s - a[0]) / (b[0] - a[0])
    return P3(s, a[1] + t * (b[1] - a[1]), a[2] + t * (b[2] - a[2]))


# octave
OCT = dict(c=(350.13, 22.8, 23.19), d_top=21.07, h=2.8)                     # photo (catalogue) / h assumed (yaml)
OCT_SCREW = (350.6, 71.2, 27.8)                                              # photo (catalogue) screw head top
CRESCENT = [(351.2, 355.7, 30.7), (360.0, 6.6, 31.3)]                        # photo (own) 233326+231808, rms 1.8 / 11 px
ROD_LU = ((373.05, 52.6, 22.9), (426.3, 53.5, 22.0))                         # video (yaml rod_low_upper KLT fit)
HEXBALL = (370.45, 49.86, 22.26)                                             # photo (own) 233326+231808 rms 2.8 px
FELT = (349.84, 133.39, 32.73)                                               # photo (own) 233326+231808 rms 0.6 px

# front F teardrop: head photo (catalogue), tail photo (own, rough: rms 14 / 7.6 px, 233417 + 233438)
FRONTF = dict(head=(355.26, 199.77, 30.19), d=12.13, tail=[(365.7, 172.0, 29.2), (378.2, 165.7, 24.2)])

# cups
CUP_F430 = dict(s=429.7, th=145.5, r_top=17.1, d=18.2, n_th=148.3)           # photo (catalogue check_top)
CUP_D = dict(s=385.0, th=100.0, r_top=22.5, d=17.0)                          # video (spec candidate)
CUP_EB = dict(s=402.0, th=111.0, r_top=23.5, d=15.0)                         # video (spec candidate)
CUP_FRONT = dict(s=413.0, th=215.0, r_top=21.0, d=17.0)                      # video spec (417, 205) + photo (own) rough
                                                                             # pairs: s 409-416, theta 222-229

# LH pinky table (photo catalogue corners + own)
TAB = dict(DTL=(255.9, 142.4, 51.7), DTR=(269.85, 144.5, 49.9), UTL=(252.1, 160.9, 46.5), UTR=(266.85, 165.0, 45.2),
           D_BR=(272.7, 135.2, 59.5), D_BL=(258.05, 131.65, 61.3),          # photo (own): D_BR mean of 233417+233442
                                                                             # (rms 0.35 px) and 233442+231727 (2.4 px);
                                                                             # D_BL 233442+231727 rms 1.95 px
           L_TL=(239.9, 162.3, 50.8), L_TR=(250.2, 161.5, 48.0), L_BL=(236.7, 141.5, 65.8),   # photo (own) 8.3/3.0/2.5 px
           bar_R=(272.0, 133.0, 60.8))                                       # photo (own) 3.9 px
# U plate outline back-projected from 233417 onto the plane of the 4 catalogue corners (photo own; checked in 233442)
U_OUTLINE = [(251.9, 161.1, 46.5), (267.1, 165.3, 45.2), (269.3, 163.5, 45.2), (269.6, 160.9, 45.5),
             (268.7, 149.6, 48.1), (254.9, 147.0, 49.8), (253.0, 148.4, 49.4), (251.7, 151.4, 48.5)]
ROLL = dict(SR1=((258.1, 147.2, 49.0), (265.8, 147.2, 49.0)), SR2=((258.6, 142.9, 52.4), (267.0, 142.9, 52.4)),
            LR=((253.2, 135.8, 62.4), (248.3, 154.2, 49.8)), d_short=4.0, d_long=3.5)   # photo (catalogue)
GSHARP = dict(c=(276.7, 146.9, 48.7), a=23.4, b=10.3, n=(-0.037, 0.039, -0.999),
              long_dir=(0.208, 0.978, 0.030))                                # photo (catalogue); long axis photo (own)
# G# L lever, photo (own): pm.triangulate (kit.pm_own) of centreline picks [full-res px]:
#   left_end 233442 (2461.8, 1135.6), 231727 (2142.3, 1127), 231710 (2176, 1181)                      rms 0.9 px
#   corner   + 233438 (1157.4, 1288.4); 233442 (2681, 1157), 231727 (2342.3, 1165.5), 231710 (2364.5, 1207.8) rms 8.7 px
#   low_end  233442 (2738.7, 1358.7), 231727 (2392, 1319), 231710 (2414.5, 1373), 233438 (1315, 1561.5) rms 5.2 px
GS_LEVER = dict(left_end=(240.76, 198.04, 44.97), corner=(262.56, 194.73, 51.22), low_end=(270.73, 168.33, 52.07),
                w=4.0, t=1.8)
ROD_B = ((21.9, 171.6, 49.1), (298.31, 170.32, 41.11))                       # catalogue rod_b line (rh_stack; photo/video)

LUG = dict(head=(477.7, 137.2, 29.6), root=(478.3, 165.4, 23.3),            # photo (own) 3-view, rms 4.5 / 7.3 px
           head_d=10.5, head_t=3.0, shaft_d=4.2, ear_w=9.0, ear_t=3.5, gap=1.5)  # photo rough / assumed (see provenance)


def rod_b(s):
    a, b = ROD_B; t = (s - a[0]) / (b[0] - a[0])
    return P3(s, a[1] + t * (b[1] - a[1]), a[2] + t * (b[2] - a[2]))


# ================================================================================================ helpers
def frame_pts(origin, normal, xdir):
    return kit.frame(np.asarray(origin, float), np.asarray(normal, float), np.asarray(xdir, float))


def to_local(T4, pts):
    Ti = np.linalg.inv(T4)
    P = np.c_[np.asarray(pts, float), np.ones(len(pts))] @ Ti.T
    return P[:, :3]


def egg_outline(L, rw, rn, wide_at_start=True, n=120):
    """2D teardrop/egg from x=0 to x=L: round end radius rw at one end and rn at the other (convex hull)."""
    from shapely.geometry import Point, MultiPoint
    from shapely.ops import unary_union
    a = (rw, 0.0) if wide_at_start else (rn, 0.0)
    b = (L - rn, 0.0) if wide_at_start else (L - rw, 0.0)
    ra, rb = (rw, rn) if wide_at_start else (rn, rw)
    g = unary_union([Point(*a).buffer(ra, 64), Point(*b).buffer(rb, 64)]).convex_hull
    return np.asarray(g.exterior.coords)[:-1]


def ellipse_outline(a, b, n=128):
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return np.c_[a / 2 * np.cos(t), b / 2 * np.sin(t)]


def plate3d(outline2d, T4, t, round_top=0.6, dish=0.0, round_bottom=0.3):
    """kit.plate (top face at local z=0) placed by T4."""
    return kit.place(kit.plate(outline2d, t=t, round_top=round_top, dish=dish, round_bottom=round_bottom), T4)


def quad_plate(corners, t=1.8, rr=1.6, dome=-0.25, inset=0.0):
    """plate through 4 (or more) 3D corners (ordered around), top face on their best-fit plane, outward normal."""
    C = np.asarray(corners, float); c = C.mean(0)
    n = np.linalg.svd(C - c)[2][2]
    if n @ outward(c) < 0:
        n = -n
    T4 = frame_pts(c, n, kit.AXIS)
    L = to_local(T4, C)[:, :2]
    from shapely.geometry import Polygon
    poly = Polygon(L).buffer(-rr, join_style=1).buffer(rr, join_style=1, quad_segs=12)
    if inset:
        poly = poly.buffer(-inset)
    O = np.asarray(poly.exterior.coords)[:-1]
    return plate3d(O, T4, t, round_top=min(0.7, t * 0.4), dish=dome, round_bottom=0.3), T4, n


def spoon(L, W, t_wide, t_narrow, wide_at_start, narrow_frac=0.62):
    """bulbous cast spoon touch (local frame: x along the touch, z = outward, top at z = 0): convex hull of two
    flattened ellipsoids (wide end radius W/2 x thickness t_wide, narrow end radius W/2*narrow_frac x t_narrow).
    Origin at the centre of the top surface. Shape: photo 233417 / 233442 / 231744 (thick domed castings)."""
    rw, rn = W / 2, W / 2 * narrow_frac
    xw, xn = (-L / 2 + rw, L / 2 - rn) if wide_at_start else (L / 2 - rw, -L / 2 + rn)
    n = kit.SEG_CUP if hasattr(kit, 'SEG_CUP') else 96
    ew = m3d.Manifold.sphere(1.0, n).scale([rw, rw, t_wide / 2]).translate([xw, 0, -t_wide / 2])
    en = m3d.Manifold.sphere(1.0, n).scale([rn, rn, t_narrow / 2]).translate([xn, 0, -t_wide / 2 + (t_wide - t_narrow) * 0.15])
    return m3d.Manifold.batch_hull([ew, en])


def arm_path(pts, w=3.2, t=1.8, up=None, ends='round', taper=None):
    return kit.arm([np.asarray(p, float) for p in pts], w=w, t=t, up=up, ends=ends, taper=taper)


def round_bar(pts, d, ends='round'):
    P = kit.spline([np.asarray(p, float) for p in pts], step=0.4) if len(pts) > 2 else np.asarray(pts, float)
    return kit.tube_sweep(P, d, ends=ends)


def sink(p, depth=1.2):
    """point on the body surface at p's (s, theta), sunk `depth` below the surface."""
    s, th, _ = kit.str_of(p)[0]
    return P3(s, th, float(kit.rtube(s)) - depth)


# ================================================================================================ builders
# key bodies of the palm keys (tube coords; start = top of the touch neck on the hinge tube; assumed paths)
BODY = {'cup_palm_F': [(325.0, 142.5, 42.0), (345.0, 143.5, 38.5), (372.0, 144.5, 33.0), (400.0, 145.5, 26.5),
                       (416.0, 145.8, 21.5)],
        'cup_palm_D': [(358.0, 130.0, 38.0), (368.0, 124.0, 34.0), (378.0, 112.0, 28.0)],
        'cup_palm_Eb': [(343.5, 143.5, 33.5), (368.0, 141.0, 33.0), (388.0, 130.0, 29.5), (398.0, 118.0, 26.0)]}
# Eb: video frames 59 / 174 show no body leaving the Eb touch toward the top; its body starts at the hinge (stem top)
# (paths: start on the touch plate's high-s end (photo own), envelope declining to the cup as in video spin frames
#  12 / 24 (upper silhouette 20 mm above the tube at s ~380 falling to the cup at s ~430); intermediate points assumed)


def build_palm(G):
    rod_d, ht_d = 2.2, 3.7       # assumed: hinge rod 2.2, hinge tube 3.7 (yaml rod d 3.728 is the visible tube, assumed)
    a, b = ROD_LS
    s0, s1 = 327.6, 413.3        # assumed: posts sit at the rod ends
    pa, pb = rod_ls(s0), rod_ls(s1)
    # posts at the rod ends (ball centre on the rod axis)
    posts = []
    for s in (s0, s1):
        st = kit.str_of(rod_ls(s))[0]
        posts.append(kit.post(st[0], st[1], st[2], d=3.0, ball=4.6))
    rodM = kit.rod(rod_ls(s0 - 2.6), rod_ls(s1 + 2.6), rod_d, ends=('slot', 'round'))
    G.add('posts_palm', {'brass': kit.union(posts)}, catalogue_id='p_ls1', kind='post', provenance={
        'line': 'video/recon: yaml rod_lh_side ends (326.2, 144.0, 29.8) -> (414.7, 147.0, 24.7) (catalogue rod_palm_hinge)',
        's': 'assumed 327.6 / 413.3: a post at each rod end (yaml p_ls1/p_ls2 s are assumed too)',
        'shaft_d / ball / flange': 'assumed 3.0 / 4.6 / kit default 2.1 d (generic sax post)'},
        notes='p_ls1 + p_ls2')
    G.add('rod_palm_hinge', {'brass': rodM}, catalogue_id='rod_palm_hinge', kind='rod', provenance={
        'line': 'video/recon (yaml rod_lh_side)', 'd': 'assumed 2.2 (hinge rod inside the 3.7 hinge tubes)',
        'ends': 'assumed: slot screw head at the low end, round at the high end, 2.6 beyond the post balls'})
    # hinge tube segments (assumed split: one per key; the photos do not resolve the joints)
    segs = {'F': (330.2, 341.0), 'Eb': (341.6, 360.0), 'D': (360.6, 389.5), 'cups': (390.1, 410.7)}
    ht = [kit.hinge_tube(rod_ls(x0), rod_ls(x1), ht_d) for x0, x1 in segs.values()]
    G.add('hinge_tubes_palm', {'brass': kit.union(ht)}, catalogue_id='rod_palm_hinge', kind='hinge_tube', provenance={
        'axis': 'video/recon (rod_lh_side line)', 'd': 'assumed 3.7 (yaml rod d 3.728, assumed)',
        'split': f'assumed {segs} (one tube per palm key, joints not visible in the photos)'})

    touch_tops = {}
    # palm touches: thick cast spoons (photos 233417 / 233442 / 231744 show bulbous domed castings, not flat plates).
    # thickness at the wide end: photo (rough) from the side view 233442 (F spoon ~25 px thick over a 23 mm / 120 px
    # length -> ~4.8 mm); narrow-end thickness and taper assumed
    SP = {'F': (5.0, 3.2, 0.62), 'Eb': (4.6, 3.0, 0.58), 'D': (4.8, 3.0, 0.62)}
    for k, p in PALM.items():
        tip, end = P3(*p['tip']), P3(*p['end'])
        L = float(np.linalg.norm(end - tip)) + 1.0          # +1: picks are on the rounded ends' highlights (assumed)
        mid = 0.5 * (tip + end)
        if k == 'D':   # photo (rough): the D spoon hangs ~1.5 mm toward lower theta of the highlight picks (233417)
            mid = mid - kit.tangential(float(kit.str_of(mid)[0][1])) * 1.5
        n = kit.radial(p['n_th']) if 'n_th' in p else outward(mid)
        xd = U(end - tip)
        T4 = frame_pts(mid, n, xd)
        W = {'Eb': 11.0, 'D': 11.0}.get(k, p['W'])
        tw, tn, nf = SP[k]
        M = kit.place(spoon(L, W, tw, tn, wide_at_start=(p['wide'] == 'tip'), narrow_frac=nf), T4)
        touch_tops[k] = (T4, L, tw)
        G.add(f'touch_palm_{k}', {'brass': M}, catalogue_id=p['cat'], kind='touch_plate', provenance={
            'tip/end': f'photo (own): pm.triangulate 233417+233442, tip {p["tip"]} end {p["end"]} [s, theta, r], rms {p["rms"]}',
            'length': f'photo {L - 1.0:.1f} + 1.0 assumed (highlight picks sit inside the rounded ends)',
            'width': {'Eb': 'video 12.95 (yaml fork_key) reduced to 11.0 (photo 231744, rough: Eb spoon about as wide as F)',
                      'D': 'photo (rough) 11.0: 233417 shows the D spoon as large as F (projected 135 px tall vs 77 px at the '
                           'video yaml width 9.32), centre 1.5 mm toward lower theta of the highlight picks'}.get(k, p['yaml_W']),
            'normal': ('photo (own, rough): turned to face theta 118 so the plate reads edge-on in 233442 and ~60 deg '
                       'oblique in 233417 as photographed' if 'n_th' in p else 'assumed radial at the plate centre (spec normals are radial)'),
            'shape': f'cast spoon: hull of two flattened ellipsoids, wide end at the {p["wide"]} (photo 233417 shape); '
                     f'thickness {tw} (photo 233442, rough) / {tn} (assumed), narrow end {nf:.2f} x width (assumed)'})

    def under(k, x, z=None):
        T4, L, t = touch_tops[k]
        return (T4 @ np.r_[x, 0, -t * 0.55 if z is None else z, 1])[:3]
    arms = {}
    LF, LE, LD = PALM_L('F'), PALM_L('Eb'), PALM_L('D')
    C = {k: P3(*v) for k, v in CAST.items()}
    # F: broad neck from the spoon's high-s end onto its hinge tube at s ~331 (photo 233417: the spoon runs into the
    # casting without a thin stem)
    arms['F'] = arm_path([under('F', LF / 2 - 5.0), under('F', LF / 2 + 0.5), rod_ls(331.5) + outward(rod_ls(331.5)) * 6.0 + kit.AXIS * 0.5,
                          rod_ls(333.0)], w=6.2, t=3.4, taper=(1.0, 0.8))
    # Eb: the S casting. From the Eb spoon's high-s end (photo own) up between the F spoon end and the D spoon's
    # low end (mid of photo Fe / d_join, pushed 3 mm inward under the spoons), over the horn (photo own) to the hinge.
    # It reads ~6 mm wide (10 mm at the Eb end) both face-on in 233417 and in 231744 (0.1 / 0.19 mm/px, photo rough),
    # so a rounded cast section 6.5 x 4.6 is used; its thin axis is the 233417 view direction made perpendicular to
    # the 231744 view direction (compromise between the two photos)
    between = 0.5 * (P3(*PALM['F']['end']) + C['d_join']); between = between - outward(between) * 3.0
    sp = [under('Eb', LE / 2 - 3.5, -2.0), P3(336.5, 104.0, 47.0), P3(333.5, 120.0, 46.0), between,
          P3(328.0, 137.0, 33.0), C['horn2'], C['horn']]
    Ps = kit.spline(sp, step=0.4); nP = len(Ps)
    wlaw = np.interp(np.linspace(0, 1, nP), [0, 0.18, 0.5, 0.75, 1.0], [1.45, 1.3, 0.95, 1.0, 0.85])
    V = U(np.asarray(V417, float)); D744 = U(np.asarray(V744, float)); V = U(V - (V @ D744) * D744)
    sbody = kit.sweep(Ps, kit.sec_rrect(6.5, 4.6, 2.0), up=V, up_mode='follow', scale=np.c_[wlaw, np.ones(nP)], ends='round')
    # stem from the S casting to the Eb hinge tube (video rod line)
    stem = arm_path([P3(330.0, 137.5, 34.0), P3(338.0, 141.0, 30.5), rod_ls(343.5)], w=5.0, t=3.0)
    arms['Eb'] = kit.union([sbody, stem])
    # D: low-s end joins the S casting (photo own d_join), high-s end forks up to the cast bar (photo own fork_bot/top)
    arms['D'] = kit.union([
        arm_path([under('D', -LD / 2 + 3.5), C['d_join'] - outward(C['d_join']) * 1.6, between], w=5.0, t=3.0),
        arm_path([under('D', LD / 2 - 4.0), C['fork_bot'], C['fork_top'], C['bar_m']], w=4.6, t=3.2, taper=(1.0, 0.85))])
    # cast bar along the hinge (photo own bar_a / bar_m / bar_r), joins the D fork; section assumed 5 x 3.6
    bar = kit.sweep(kit.spline([C['bar_a'], C['bar_m'], C['bar_r']], step=0.4), kit.sec_rrect(3.6, 5.0, 1.5),
                    up=lambda q: outward(q), up_mode='follow', ends='round')
    arms['bar'] = bar
    for k, M in arms.items():
        G.add(f'arm_palm_{k}', {'brass': M}, catalogue_id=f'arm_palm_{k}' if k != 'bar' else 'rod_palm_hinge', kind='arm', provenance={
            'F': {'path': 'spoon high-s end (photo own) -> hinge tube (video rod line), smooth', 'section': 'assumed 6.2 x 3.4 tapering to 80 %'},
            'Eb': {'path': 'photo (own) Eb end, Fe / d_join midpoint (3 mm under the spoons, assumed), horn2 / horn (rms 3.4 / 1.9 px); '
                           'the two points on the theta 104-120 swing assumed, checked by reprojection in 233417 / 233442 / 231744',
                   'section': 'rounded 6.5 x 4.6 (width x 1.45 at the Eb end .. 0.85 at the horn): widths read from 233417 / 231744 '
                              'at 0.1 / 0.19 mm/px (photo, rough), thickness assumed; thin axis = 233417 view dir made '
                              'perpendicular to the 231744 view dir',
                   'stem': 'assumed 5 x 3 to the Eb hinge tube at s 343.5 (video rod line)'},
            'D': {'path': 'D spoon ends -> photo (own) d_join, fork_bot, fork_top -> bar_m', 'section': 'assumed 5.0 x 3.0 / 4.6 x 3.2'},
            'bar': {'path': 'photo (own) bar_a / bar_m / bar_r (rms 0.9 / 5.1 / 7.1 px)', 'section': 'assumed 5.0 radial x 3.6'}}[k])
    # cups of the palm keys
    cups = [('cup_palm_F', CUP_F430, 'photo (catalogue check_top: s 429.7 theta 145.5 r_top 17.1 d 18.2, normal theta 148.3)', 'cups', 412.0),
            ('cup_palm_D', CUP_D, 'video (spec candidate s 385 theta 100 r 22.5 d 17; s may be 4-8 high)', 'D', 386.0),
            ('cup_palm_Eb', CUP_EB, 'video (spec candidate s 402 theta 111 r 23.5 d 15; s may be 4-8 high)', 'Eb', 400.0)]
    for cid, c, src, seg, s_h in cups:
        h = 4.2                                               # assumed cup height (top to rim incl. pad)
        n_th = c.get('n_th', c['th'])
        Tc = kit.frame_tube(c['s'], c['th'], c['r_top'], normal=kit.radial(n_th))
        cp = kit.cup(c['d'], h, dome=0.9)
        mats = kit.place_all(cp, Tc)
        # long key body: rides above the palm hinge tube from the touch neck to the cup crown (the video spin shows
        # a continuous band of key bodies 10-16 mm above the tube from the palm touches to the top cups)
        body = kit.tube_path(BODY[cid] + [(c['s'], c['th'], c['r_top'] + 0.2)], step=0.5)
        armM = kit.arm(body, w=5.2, t=4.4, ends='round', taper=(1.0, 0.75))
        foot = kit.cyl(P3(c['s'], c['th'], c['r_top'] - 0.8), P3(c['s'], c['th'], c['r_top'] + 1.6), 7.0)
        mats['brass'] = kit.union([mats['brass'], armM, foot])
        G.add(cid, mats, catalogue_id=cid, kind='cup', provenance={
            'position/d': src, 'h': 'assumed 4.2 (crowned cup + pad)', 'crown': 'assumed dome 0.9 (photo: domed gold cup)',
            'key body': f'video shape + assumed path {BODY[cid]} [s, theta, r] -> cup crown: body 5.2 -> 3.9 wide x 4.4 deep (cast key body; video limb silhouettes show deep cast key bodies) over the '
                        'hinge tube (video spin frames 12/24/83 show long key bodies along the tube, 10-16 mm high)'},
            notes='cup identity (palm F/D/Eb) is medium-low (spec)')
    # front-F cup (front-upper body, actuated by the front F teardrop)
    c = CUP_FRONT
    Tc = kit.frame_tube(c['s'], c['th'], c['r_top'])
    mats = kit.place_all(kit.cup(c['d'], 4.2, dome=1.1), Tc)
    # its arm joins the front F teardrop's tail (front F opens this cup; path assumed)
    fa = kit.arm(kit.tube_path([(c['s'] - 0.5, c['th'] - 1.0, c['r_top'] + 0.3), (c['s'] - 6.0, c['th'] - 14.0, c['r_top'] + 3.2),
                                (395.0, 188.0, 24.5), FRONTF['tail'][1]], step=0.5), w=4.0, t=2.0)
    mats['brass'] = kit.union([mats['brass'], fa])
    G.add('cup_front_F', mats, catalogue_id='cup_palm_F', kind='cup', provenance={
        'position': 'video (spec cup_palm_F candidate s 417 theta 205 r 21) moved to s 413 theta 215 by photo (own) '
                    'pair triangulations of the dome in 233438/231727/233417 (s 409-416, theta 222-229, rms 20+ px: rough)',
        'd': 'video 17 (spec)', 'h / dome': 'assumed 4.2 / 1.1',
        'arm': 'assumed: crown -> front F tail point (378.2, 165.7, 24.2) (photo own)'}, notes='domed cup on the front-upper body, seen in 233438 / 231727')
    return touch_tops


def PALM_L(k):
    p = PALM[k]; return float(np.linalg.norm(P3(*p['end']) - P3(*p['tip']))) + 1.0


def build_front_f(G):
    hc = P3(*FRONTF['head']); n = outward(hc)
    t1, t2 = P3(*FRONTF['tail'][0]), P3(*FRONTF['tail'][1])
    xd = U(t1 - hc)
    T4 = frame_pts(hc, n, xd)
    d = FRONTF['d']
    L = float(np.linalg.norm(to_local(T4, [t1])[0][:2])) + 2.0
    O = egg_outline(L + d / 2, d / 2, 1.9, wide_at_start=True) - [d / 2, 0]
    head = plate3d(O, T4, 2.4, round_top=0.9, dish=0.55, round_bottom=0.6)     # dished spoon head (photo: concave)
    tail = arm_path([(T4 @ np.r_[L * 0.6, 0, -1.2, 1])[:3], t1 - n * 0.6, t2, rod_ls(388.5) + outward(rod_ls(388.5)) * 0.5],
                    w=3.6, t=2.0, taper=(1.0, 0.85))
    G.add('front_F_touch', {'brass': kit.union([head, tail])}, catalogue_id='front_F_touch', kind='touch_plate', provenance={
        'head': 'photo (catalogue check_top front_F_touch_head: centre (355.26, 199.77, 30.19), d 12.13)',
        'tail': 'photo (own, rough) 233417+233438: (365.7, 172.0, 29.2) rms 14 px, (378.2, 165.7, 24.2) rms 7.6 px',
        'tail end': 'assumed: runs on to the palm hinge tube at s 388.5 (front F works the high-F mechanism)',
        'dish / thickness': 'assumed 0.55 concave spoon (photo 233417 shows a dished head) / 2.4'})


def build_octave(G):
    c = P3(*OCT['c']); n = kit.radial(OCT['c'][1])
    Tt = kit.frame_tube(*OCT['c'])
    R = OCT['d_top'] / 2; Rs = 22.6 / 2; h = OCT['h']
    # disc: dished top (dish 0.5 assumed), thin lip, flared skirt to d 22.6 (assumed: photo note "outside likely 22-23")
    prof = [(0, -0.5), (R - 0.6, -0.08), (R - 0.2, 0.0), (R + 0.15, -0.25), (Rs, -h + 0.6), (Rs - 0.3, -h), (0, -h)]
    disc = kit.place(kit.revolve(prof), Tt)
    # octave hinge rod (yaml video line, shifted along s by the photo front post) + posts + hinge tube
    ds = HEXBALL[0] - ROD_LU[0][0]
    a = P3(*HEXBALL)
    b = P3(ROD_LU[1][0] + ds, ROD_LU[1][1], ROD_LU[1][2])
    ax = U(b - a)
    p1, p2 = a, b - ax * 2.8
    posts = [kit.post(*kit.str_of(p)[0], d=3.0, ball=4.6) for p in (p1, p2)]
    rodM = kit.rod(a - ax * 2.6, b + ax * 0.5, 2.2, ends=('slot', 'round'))
    ht = kit.hinge_tube(p1 + ax * 2.9, p2 - ax * 2.9, 3.7)
    G.add('posts_octave', {'brass': kit.union(posts)}, catalogue_id='p_lu1', kind='post', provenance={
        'p_lu1': 'photo (own) hex-socket ball 233326+231808: (370.45, 49.86, 22.26) rms 2.8 px',
        'p_lu2': f'video (yaml rod_low_upper far end, shifted {ds:+.1f} in s like p_lu1) 2.8 inside the rod end',
        'shaft / ball': 'assumed 3.0 / 4.6'}, notes='p_lu1 + p_lu2')
    G.add('rod_octave', {'brass': kit.union([rodM, ht])}, catalogue_id='rod_octave', kind='rod', provenance={
        'line': 'photo (own) front post + video (yaml rod_low_upper) direction/far end, s shifted to the photo',
        'rod d / hinge tube d': 'assumed 2.2 / 3.7', 'ends': 'assumed slot screw head at the front (photo shows a socket head)'})
    # octave thumb key arm: from under the touch to the hinge tube's front end (assumed path; photo 231803/233326 show
    # the touch's body continuing toward the hex-ball post)
    r0 = float(kit.rtube(OCT['c'][0]))
    base = P3(OCT['c'][0] + 3.0, OCT['c'][1] + 8.0, r0 + 2.0)
    riser = kit.union([kit.cyl(c - n * (h - 0.3), P3(OCT['c'][0] + 1.0, OCT['c'][1] + 3.0, r0 + 2.2), 7.0)])
    arm1 = arm_path([P3(OCT['c'][0] + 1.0, OCT['c'][1] + 3.0, r0 + 2.4), base, P3(362.0, 42.0, 21.0), p1 + ax * 4.0],
                    w=5.5, t=2.2)
    G.add('octave_touch', {'brass': kit.union([disc, riser])}, catalogue_id='octave_touch', kind='touch_plate', provenance={
        'centre / top d': 'photo (catalogue) (350.13, 22.8, 23.19) / 21.07', 'h': 'assumed 2.8 (yaml)',
        'skirt d': 'assumed 22.6 (photo note: outside incl. skirt likely 22-23)', 'dish': 'assumed 0.5 (photo 233326: flat dark dish, thin lip)',
        'riser': 'assumed d 7'})
    G.add('octave_thumb_lever', {'brass': arm1}, catalogue_id='octave_thumb_lever', kind='arm', provenance={
        'ends': 'under the octave touch (photo) -> front of the octave hinge tube (photo p_lu1)',
        'path': 'assumed smooth arm 5.5 x 2.2 along the body (photos 231803/233326: the touch body runs toward the hex post)'})
    # cross lever at theta 71: pivot post with the photo screw head, straight lever around the body to a felted foot
    s_p, th_p, r_p = OCT_SCREW
    s_surf = float(kit.rtube(s_p))
    piv_c = P3(s_p, th_p, r_p - 2.6)                    # ball centre under the screw head (assumed 2.6 below the top)
    pst = kit.post(s_p, th_p, r_p - 2.6, d=3.0, ball=4.8)
    screw = kit.rod(P3(s_p, th_p, r_p - 1.6), P3(s_p, th_p, r_p - 0.9), 2.4, ends=('flat', 'slot'), head_d=3.6)
    foot = P3(*FELT)
    u_l = U(foot - piv_c)
    lev = kit.union([round_bar([piv_c + u_l * 1.0, foot - outward(foot) * 1.0], 2.6),
                     kit.cyl(foot - outward(foot) * 0.2, foot - outward(foot) * 1.6, 4.4)])
    felt = kit.cyl(foot - outward(foot) * 1.2, foot - outward(foot) * 3.4, 4.2, 32)
    G.add('octave_post_screw', {'brass': kit.union([pst, screw, lev]), 'black': felt}, catalogue_id='octave_post_screw',
          kind='screw', provenance={
              'head top': 'photo (catalogue) (350.6, 71.2, 27.8)', 'head d': 'assumed 3.6 slotted on a 4.8 post ball',
              'lever foot': 'photo (own) felted foot 233326+231808: (349.84, 133.39, 32.73) rms 0.6 px',
              'lever path': 'photo shape: straight rod d 2.6 (assumed d) from the post ball to the felt (231808/233326 show a straight rod)',
              'felt': 'assumed d 4.2 x 2.2 black'}, notes='lever pivoting at the octave post screw (identity not resolved)')

    # crescent thumb rest: wing rising from near the hex post, wrapping the touch's back side (photo own points)
    pts = [P3(372.0, 34.0, float(kit.rtube(372.0)) - 0.8), P3(370.0, 27.0, 22.0), P3(366.0, 16.0, 25.5),
           P3(*CRESCENT[1]), P3(355.0, 359.5, 31.4), P3(*CRESCENT[0])]
    P = kit.spline(pts, step=0.35)
    nP = len(P)
    sc = np.c_[np.linspace(1.0, 0.6, nP), np.r_[np.linspace(1.0, 0.75, nP // 2), np.linspace(0.75, 0.3, nP - nP // 2)]]
    cres = kit.sweep(P, kit.sec_rrect(1.8, 9.0, 0.8), up=lambda p: outward(p), up_mode='follow', scale=sc,
                     ends=('flat', 'round'))
    G.add('lh_thumb_rest', {'brass': cres}, catalogue_id='lh_thumb_rest', kind='plate', provenance={
        'tip': 'photo (own) 233326+231808: (351.2, 355.7, 30.7) rms 1.8 px', 'mid': 'photo (own): (360.0, 6.6, 31.3) rms 11 px',
        'base': 'assumed s 372 theta 34 (231803: the wing merges into the hex-ball post region; spec recon s 369-385 theta 0-48); '
                'lower body r 22-25.5 from video spin frame 95 (flat wing 30-60 px above the tube)',
        'section': 'assumed wing 9 radial x 1.8, tapering to 30 % at the tip (photo: broad horn-like blade)'})


def build_table(G):
    parts = []
    # U plate (back-projected outline, flat)
    Uq, TU, nU = quad_plate([P3(*p) for p in U_OUTLINE], t=1.8, rr=1.2)
    # D plate (4 corners) with the SR2 notch cut from the top edge
    Dc = [P3(*TAB[k]) for k in ('DTL', 'DTR', 'D_BR', 'D_BL')]
    Dq, TD, nD = quad_plate(Dc, t=1.8, rr=1.6)
    a, b = P3(*ROLL['SR2'][0]), P3(*ROLL['SR2'][1])
    notch = kit.cyl(a - (b - a) * 0.04, b + (b - a) * 0.04, ROLL['d_short'] + 1.0)
    Dq = Dq - notch
    # left (low B / Bb) plate
    Lc = [P3(*TAB['L_TL']), P3(*TAB['L_TR']), P3(251.0, 134.5, 62.5), P3(*TAB['L_BL'])]
    Lq, TL4, nL = quad_plate(Lc, t=1.8, rr=4.0)    # rr 4 assumed: video spin frames show a well-rounded far corner
    # bottom bar (C# touch) along the D plate's lower edge
    bar = arm_path([P3(254.5, 128.6, 64.0), P3(272.0, 131.0, 61.8)], w=3.6, t=2.6)
    # side wall: the L plate's low-s edge folds in toward the body (photo 233442: a gold wall below the L plate's
    # outer edge; video spin frame 24: bracket hanging from the table toward the tube). depth 9 mm assumed.
    eA, eB = P3(*TAB['L_TL']), P3(*TAB['L_BL'])
    inA, inB = eA - outward(eA) * 9.0, eB - outward(eB) * 9.0
    wall_c = [eA, eB, inB + (eB - inB) * 0.15, inA]
    wall, _, _ = quad_plate(wall_c, t=1.6, rr=2.0, dome=0.0)
    parts += [('table_wall_L', wall)]
    parts += [('table_plate_U', Uq), ('table_plate_D', Dq), ('table_plate_L', Lq), ('table_bar', bar)]
    # rollers
    rl = {}
    for k in ('SR1', 'SR2'):
        a, b = P3(*ROLL[k][0]), P3(*ROLL[k][1])
        rl[k] = kit.roller(a, b, ROLL['d_short'], axle_d=1.3)
    a, b = P3(*ROLL['LR'][0]), P3(*ROLL['LR'][1])
    rl['LR'] = kit.roller(a, b, ROLL['d_long'], axle_d=1.3)
    # roller brackets: small lugs at the roller ends tying them to the plates (assumed)
    brk = []
    for k, (p0, p1) in (('SR1', ROLL['SR1']), ('SR2', ROLL['SR2']), ('LR', ROLL['LR'])):
        a, b = P3(*p0), P3(*p1); u = U(b - a)
        for e, sg in ((a, -1), (b, 1)):
            q = e + u * sg * 0.9
            brk.append(kit.cyl(q - u * sg * 0.3, q + u * sg * 1.1, 3.0))
            brk.append(kit.cyl(q + u * sg * 0.4, q + u * sg * 0.4 - outward(q) * 4.0, 2.2))
    # long-roller foot bracket onto the L plate corner (assumed)
    lrb = P3(*ROLL['LR'][0]); u_lr = U(P3(*ROLL['LR'][1]) - lrb)
    brk.append(kit.cyl(lrb - u_lr * 1.2, P3(250.5, 138.5, 60.0), 3.0))
    # hinge sleeves on the rod_b line under the table + arms from each plate (assumed linkage)
    sl = [kit.hinge_tube(rod_b(x0), rod_b(x1), 3.9) for x0, x1 in ((238.0, 249.2), (249.8, 261.0), (261.6, 273.0), (273.6, 281.0))]
    def plate_back(T4, x=0.0, y=0.0):
        return (T4 @ np.r_[x, y, -1.4, 1])[:3]
    links = [arm_path([plate_back(TU), rod_b(256.0)], w=3.4, t=2.0),
             arm_path([plate_back(TD), P3(265.0, 150.0, 48.0), rod_b(267.0)], w=3.4, t=2.0),
             arm_path([plate_back(TL4), P3(244.0, 160.0, 47.0), rod_b(243.5)], w=3.4, t=2.0),
             arm_path([P3(271.0, 133.6, 61.2), P3(276.0, 150.0, 47.0), rod_b(277.0)], w=3.0, t=2.0)]
    G.add('lh_pinky_table', {'brass': kit.union([m for _, m in parts] + brk + sl + links)}, catalogue_id='lh_pinky_table',
          kind='pinky_table', provenance={
              'U plate': 'photo (own): outline from 233417 back-projected onto the plane of the 4 catalogue corners '
                         '(D_TL D_TR U_TL U_TR, photo; plane rms 0.01 mm); reprojection checked in 233442',
              'D plate': 'photo: top corners D_TL/D_TR (catalogue) + bottom corners (own) D_BR (272.7, 135.2, 59.5) '
                         '(233417+233442 rms 0.35 px / 233442+231727 rms 2.4 px agree to 0.8 mm), D_BL (258.05, 131.65, 61.3) '
                         '(233442+231727 rms 1.95 px); SR2 notch at the photo roller',
              'L plate': 'photo (own) L_TL/L_TR/L_BL (rms 8.3/3.0/2.5 px) + bottom-right at the long roller foot (photo LR end)',
              'bar': 'photo (own, rough): runs under the D plate bottom edge (D_BL/D_BR - 2.5 mm), photo 233442 '
                     'shows it 2-3 mm below the D plate and reaching the L plate foot; w 3.6 x 2.6 assumed',
              'thickness / edge rounds': 'assumed 1.8 / 0.7; plates polished gold = brass (photo, catalogue material)',
              'roller brackets': 'assumed lugs at the roller ends',
              'L side wall': 'photo 233442 shape + video frame 24 silhouette; fold depth 9 mm assumed',
              'linkage': 'assumed: hinge sleeves (d 3.9) on the catalogue rod_b line s 238-281 and one arm per plate '
                         '(spec: rod_b starts at the table; under-table linkage seen but not measured)'})
    G.add('lh_pinky_rollers', {'black': kit.union([r['black'] for r in rl.values()]),
                               'brass': kit.union([r['brass'] for r in rl.values()])},
          catalogue_id='lh_pinky_rollers', kind='roller', provenance={
              'SR1 / SR2 / LR ends': 'photo (catalogue check_lhtable)', 'd': 'photo short 4.0, long 3.5 (rough)',
              'axle': 'assumed 1.3 brass stubs'})
    # G# pearl: oval pearl + bezel + riser, own ellipse construction
    c = P3(*GSHARP['c']); n = -U(GSHARP['n']) if (np.asarray(GSHARP['n']) @ outward(c)) < 0 else U(GSHARP['n'])
    Tg = frame_pts(c, n, GSHARP['long_dir'])
    a_, b_ = GSHARP['a'], GSHARP['b']
    pearl = kit.place(kit.extrude(ellipse_outline(a_, b_), 0.9, round_top=0.25, dish=-0.3).translate([0, 0, -0.95]), Tg)
    bez = kit.extrude(ellipse_outline(a_ + 1.4, b_ + 1.4), 1.6, round_top=0.35).translate([0, 0, -1.55])
    bez = bez - kit.extrude(ellipse_outline(a_ - 0.05, b_ - 0.05), 2.0).translate([0, 0, -0.95])
    riser = kit.extrude(ellipse_outline(a_ * 0.7, b_ * 0.65), 3.6, round_bottom=0.0).translate([0, 0, -4.9])
    cupb = kit.place(kit.union([bez, riser]), Tg)
    # broad L-shaped G# lever (photo, own triangulation): from the pearl's upper bezel up the leg to the corner, then
    # along s to its left end, where it bears on the foot of the G# cup arm (lh_stack arm_Gsharp_cup)
    A, C, E = (P3(*GS_LEVER[k]) for k in ('left_end', 'corner', 'low_end'))
    Ti = np.linalg.inv(Tg); el = (Ti @ np.r_[E, 1])[:2]
    ang = np.linspace(0, 2 * np.pi, 360, endpoint=False)
    ring = np.c_[(a_ + 1.0) / 2 * np.cos(ang), (b_ + 1.0) / 2 * np.sin(ang)]
    rb = ring[np.argmin(np.linalg.norm(ring - el, axis=1))]
    bez_pt = (Tg @ np.r_[rb[0] * 0.92, rb[1] * 0.92, -1.2, 1])[:3]          # just inside the bezel rim
    lever_pts = [A, A + (C - A) * 0.45, C + (A - C) * 0.12, C, C + (E - C) * 0.12, C + (E - C) * 0.55, E, bez_pt]
    lever = kit.arm(lever_pts, w=GS_LEVER['w'], t=GS_LEVER['t'], step=0.3)
    # hinge: stub from the leg down to the palm sleeve on the rod_b line (s 261.6-273.0) (assumed linkage)
    leg = C + (E - C) * 0.85
    s_leg = float(kit.str_of(leg)[0][0])
    stub = round_bar([leg - outward(leg) * 0.5, rod_b(s_leg)], 3.0)
    G.add('gsharp_pearl_touch', {'pearl': pearl, 'brass': kit.union([cupb, lever, stub])}, catalogue_id='gsharp_pearl_touch',
          kind='pearl_touch', provenance={
              'centre / size / normal': 'photo (catalogue check_lhtable G#_pearl_touch: (276.7, 146.9, 48.7), 23.4 x 10.3, '
                                        'normal tube (-0.037, 0.039, -0.999))',
              'long axis': 'photo (own): ends back-projected from 233417 onto the photo pearl plane, dir (0.208, 0.978, 0.030), '
                           'length 23.38 (checks the catalogue 23.4)',
              'bezel': 'assumed 0.7 per side (catalogue note: bezel ~0.7/side not fitted)', 'riser': 'assumed',
              'L lever path': 'photo (own, kit.pm_own triangulation): left end (240.76, 198.04, 44.97) 233442+231727+231710 '
                              'rms 0.9 px; corner (262.56, 194.73, 51.22) 4 views rms 8.7 px (pairs agree to +-1.5 mm in r); '
                              'low end at the bezel (270.73, 168.33, 52.07) 4 views rms 5.2 px; last segment to the '
                              'nearest bezel rim point (derived)',
              'L lever section': f"photo visual width ~3.6-4.0 (233438, ~50 px x 0.072 mm/px) -> {GS_LEVER['w']}; "
                                 f"thickness assumed {GS_LEVER['t']}; flat side radial (assumed)",
              'hinge stub': 'assumed: round bar d 3.0 from the leg to the palm rod_b sleeve s 261.6-273 (pivot not seen)'},
          notes='replaces the earlier thin round arm to rod_b(279.5): photos 233438 / 233442 / 231727 / 231710 show a '
                'broad flat L lever')


def build_lug(G):
    """neck-receiver clamp: two split ears hanging from the rim at the neck end, a tangential thumbscrew through them
    with a broad flat slotted head (photos 231808 / 233326 / 231758)."""
    from shapely.geometry import Point, box
    H, R = P3(*LUG['head']), P3(*LUG['root'])
    ax = U(R - H)                                           # screw axis, head -> ears
    Tz = frame_pts(H, ax, kit.AXIS)                         # local z = screw axis, x = +s
    ylocal = Tz[:3, 1]
    # local y toward the body: outward at the axis midpoint points to -y if ylocal is inward
    mid = 0.5 * (H + R); sgn = -1.0 if ylocal @ outward(mid) > 0 else 1.0
    L_HR = float(np.linalg.norm(R - H))
    parts = []
    # ears: plates normal to the screw axis, rounded around the screw, reaching 1.2 mm into the body
    ear_w, ear_t, gap = LUG['ear_w'], LUG['ear_t'], LUG['gap']
    for z0 in (L_HR, L_HR + ear_t + gap):
        c = H + ax * z0
        # distance from the axis to 1.2 mm inside the body surface, along the local y toward the body
        q = c.copy(); d_in = 0.0
        for _ in range(200):
            q = c + sgn * ylocal * d_in
            st = kit.str_of(q)[0]
            if st[2] < float(kit.rtube(st[0])) - 1.2:
                break
            d_in += 0.1
        r_ear = ear_w / 2
        g = Point(0, 0).buffer(r_ear, 48).union(box(-r_ear, 0, r_ear, d_in + 0.5))
        O = np.asarray(g.exterior.coords)[:-1]
        if sgn < 0:
            O = O * [1, -1]
        Te = frame_pts(c, ax, kit.AXIS)
        parts.append(kit.place(kit.extrude(O, ear_t, round_top=0.5, round_bottom=0.5, corner_r=0.6), Te))
    # screw: head disc (flat, slotted), collar, threaded shaft (plain) through both ears
    hd, ht = LUG['head_d'], LUG['head_t']
    head = kit.cyl(H - ax * ht / 2, H + ax * ht / 2, hd, kit.SEG_CUP)
    slot = kit.place(m3d.Manifold.cube([hd + 2, 1.0, 2.0], True), frame_pts(H - ax * (ht / 2), ax, kit.AXIS))
    head = head - slot
    collar = kit.cyl(H + ax * (ht / 2 - 0.2), H + ax * (ht / 2 + 1.6), 6.0)
    shaft = kit.cyl(H + ax * (ht / 2 + 1.0), H + ax * (L_HR + 2 * ear_t + gap + 0.8), LUG['shaft_d'])
    G.add('neck_end_lug', {'brass': kit.union(parts + [head, collar, shaft])}, catalogue_id='neck_end_lug', kind='lug', provenance={
        'screw head centre': f'photo (own): pm.triangulate 231808 + 233326 + 231758: {LUG["head"]} [s, theta, r], rms 4.5 px',
        'shaft root (screw enters the first ear)': f'photo (own): 3 views {LUG["root"]}, rms 7.3 px; screw axis = head -> root '
                                                   '(tangential: a split neck-receiver clamp)',
        'head d / t': f'photo (rough) {LUG["head_d"]}: 233326 ruler touching the head (~10.5 mm); thickness {LUG["head_t"]} assumed '
                      '(photo look ~1/3.5 of d); slot 1.0 x 1.0 assumed',
        'ears': f'photo shape (231808 / 231758: two split ears under the rim, ~8 mm, read at ~0.1 mm/px, rough): width '
                f'{ear_w}, thickness {ear_t}, gap {gap} assumed; they reach 1.2 mm into the body lathe',
        'shaft / collar': f'photo (rough, 231808 / 233326 at ~0.1 mm/px): thread d {LUG["shaft_d"]}, collar 6.0 x 1.6; shaft ends 0.8 past the second ear (assumed)'},
        notes='replaces the earlier radial block + screw (rms 15-25 px)')


def build():
    G = kit.Group(GROUP)
    build_palm(G)
    build_front_f(G)
    build_octave(G)
    build_table(G)
    build_lug(G)
    doc = G.save()
    doc['not_built'] = NOT_BUILT
    doc['own_photo_measurements'] = OWN_PICKS
    (G.out / 'parts.json').write_text(json.dumps(doc, indent=1, default=float))
    return doc


NOT_BUILT = {
    'back_dome_s415': 'the domed cup seen at s ~415 theta ~355 in 233343/233453 is the side_keys_guards cup_high_E '
                      '(s 414, theta 349); not duplicated here',
    'octave_body_cup': 'absent (catalogue: photos 233334/233524 show no cup at the spec position)',
    'posts_palm_F / posts_palm_Eb / posts_palm_D': 'merged into posts_palm (one post at each end of rod_lh_side)',
}
# own photo triangulations (pm.triangulate via kit.pm_own(), full-res pixel picks; refined registration)
OWN_PICKS = {
    'palm F tip / end': {'233417': [[2292, 1920], [2526, 1895]], '233442': [[2964, 1414], [3145, 1395]], 'rms_px': [2.2, 1.1]},
    'palm Eb tip / end': {'233417': [[2395, 2157], [2614, 2089]], '233442': [[2929, 1467], [3098, 1432]], 'rms_px': [5.1, 10.1]},
    'palm D tip / end': {'233417': [[2632, 1939], [2845, 1882]], '233442': [[3195, 1411], [3364, 1370]], 'rms_px': [6.4, 7.9]},
    'crescent tip / mid': {'233326': [[1588, 1127], [1526, 1158]], '231808': [[1130, 926], [1037, 945]], 'rms_px': [1.8, 11.0]},
    'octave rod front post (hex ball)': {'233326': [1435, 1375], '231808': [941, 1096], 'rms_px': 2.8},
    'cross-lever felt foot': {'233326': [1605, 1620], '231808': [1127, 1383], 'rms_px': 0.6},
    'front F tail points': {'233417': [[2850, 1615], [2960, 1625]], '233438': [[2450, 1245], [2560, 1225]], 'rms_px': [14.0, 7.6]},
    'table D_BR': {'233417': [1976, 2165], '233442': [2699, 1571], 'rms_px': 0.35, 'second pair 233442/231727': [[2707, 1566], [2375, 1456]]},
    'table D_BL': {'233442': [2571, 1596], '231727': [2257, 1476], 'rms_px': 1.95},
    'table L_TL / L_TR / L_BL': {'233417': [[1565, 1894], [1694, 1871], [1553, 2218]],
                                 '233442': [[2455, 1400], [2532, 1388], [2408, 1624]], 'rms_px': [8.3, 3.0, 2.5]},
    'palm casting CAST points (horn, horn2, bar_a/m/r, fork_top/bot, d_join)': 'pm.triangulate 233417 + 233442 (rms in CAST); '
        'the pixel picks of the interrupted session were not recorded: all 8 points re-checked by reprojection into 233417 and '
        '233442 (each lands on the named feature in both photos)',
    'palm spoon / S casting widths and thickness': 'read from 233417 (~0.1 mm/px), 231744 (~0.19 mm/px), 233442 side view (rough)',
    'table U plate outline': 'back-projected from 233417 onto the plane of the 4 catalogue corners',
    'G# pearl long axis ends': 'back-projected from 233417 onto the catalogue pearl plane: 23.38 mm, dir (0.208, 0.978, 0.030)',
    'front cup dome': {'pairs': '233438 [2865, 950], 231727 [3488, 945], 233417 [3262, 1420]', 'rms_px': '20-36 (rough)'},
    'neck screw head centre': {'231808': [138.8, 1383.7], '233326': [319.5, 1770], '231758': [352.8, 1454.7], 'rms_px': 4.5},
    'neck screw shaft root': {'231808': [203.9, 1341], '233326': [322.7, 1661], '231758': [400, 1401.6], 'rms_px': 7.3},
}


if __name__ == '__main__':
    doc = build()
    print(json.dumps(doc['materials'], indent=1))
    for p in doc['parts']:
        bad = [m for m, c in p['materials'].items() if not (c['watertight'] and c['status'] == 'Error.NoError')]
        vols = ' '.join('%s:%.0f/%d' % (m, c['volume_mm3'], c['n_components']) for m, c in p['materials'].items())
        print('%-24s %s %s' % (p['id'], vols, ('BAD ' + str(bad)) if bad else ''))
