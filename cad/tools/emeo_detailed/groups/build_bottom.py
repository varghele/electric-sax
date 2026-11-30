"""Group 'bottom': own procedural keywork at the bottom end of the EMEO.

    cd cad && .venv/bin/python tools/emeo_detailed/groups/build_bottom.py

Builds (tube frame, written in the global frame by kit.Group):
  low C cup + pad + chimney + tab + arm + hinge tube on rod_c
  low Eb cup + pad + chimney + tab bar + arm + hinge tube on rod_c
  RH pinky table: two plates (photo-traced outlines) with roller windows, two black rollers + axles, lugs, hinge tubes
  low Bb / B / C# cups + pads + chimneys + sickle arms + hinge barrels (rod_b / rod_a)
  low guard rod + 3 posts + 3 clear bumpers (pearl)
  bottom-ring brackets: back (C-clip + stop block + felt) and front (plate + two screw heads)

PROVENANCE: every number below is measured | photo | video | assumed. Nothing is read from the YAS-280 model or the
transplant meshes. Photo values come from photomeasure/check_*/values_checked.json (via the catalogue) or from our own
picks in the owner photos (kit.pm_own(): ray-plane / triangulation; picks listed in OWN_PHOTO below).
"""
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kit  # noqa
import manifold3d as m3d  # noqa

GROUP = 'bottom'
CAT = {e['id']: e for e in kit.data('own/catalogue.json')['parts']}

# ---------------------------------------------------------------------------------------------- own photo measurements
# Our own photo measurements (kit.pm_own, refined registration; full-res pixels). Kept here so they can be re-run.
OWN_PHOTO = {
    # RH pinky table: plate outlines traced in 233425 (facing 0.92, 0.094 mm/px) and intersected with the photo face
    # planes (check_bottom face_height: A |y| = 45.5 - 0.187 (s - 75), B |y| = 45.8); reprojected into the independent
    # view 231820: edges land within ~5-10 px (<1 mm). Values (s, z) in the tube frame (z = r cos theta).
    'plate_A_outline': [(56.1, 0.2), (56.3, 4.1), (57.3, 8.1), (59.5, 11.7), (62.4, 13.5), (65.9, 13.9), (69.9, 13.4),
                        (73.9, 12.3), (75.8, 11.2), (75.2, 8.3), (73.4, -0.7), (71.7, -8.9), (71.2, -11.2),
                        (68.7, -12.4), (65.4, -11.9), (61.5, -10.2), (58.4, -6.9), (56.8, -3.6)],
    'plate_A_window_inner_edge': [(70.4, 10.3), (67.1, -8.9)],
    'plate_B_outline': [(78.6, 9.0), (82.3, 9.7), (86.0, 10.0), (89.6, 8.9), (92.4, 6.4), (93.7, 2.2), (93.9, -2.3),
                        (93.4, -7.1), (91.8, -11.3), (89.5, -13.9), (86.5, -15.1), (82.5, -14.8), (79.0, -13.6),
                        (74.3, -9.7), (76.1, -0.9), (77.7, 7.5)],
    'plate_B_window_inner_edge': [(82.3, 7.7), (78.6, -11.7)],
    'plate_lugs_s': {'A': (63.0, 66.0), 'B': (80.0, 83.0), 'photo': '231820 lugs from the plate top edges to the hinge'},
    # low Eb cup centre: ellipse centres 233401 (1580,1462) x 231555 (352,980) -> (30.2, 20.4, 28.7) rms 2.1/2.7 px;
    # single-view ray-cylinder 233401 at r 31.5 -> s 31.5, theta 18.6. Outline width 233401: 355 px * 0.084 = 29.8 mm.
    'lowEb_centre': (31.0, 20.5), 'lowEb_centre_unc': '(1.0 mm, 2.5 deg)', 'lowEb_d': 29.8,
    # back tab bar (Eb key) top face in 233401, single-view ray-cylinder at r 31.5: s 8.3-23.5, theta 19-35
    'back_tab_top_face': {'s': (8.3, 23.5), 'theta': (19.0, 35.0), 'r': 31.5, 'unc': 's +-3 (r not pinned)'},
    # guard rod: low end post ball 233414 (single view, oblique) at s ~28 +-2; clear bumpers seen at Bb, B, C# (233414,
    # 231744); bumper size 233414: ~4.8 mm along s, ~5.3 mm across, reaching ~6 mm from the rod toward the cup (video f276 shows short bumpers)
    'p_gl1_s': 28.5, 'bumper': {'along_s': 4.8, 'across': 5.3, 'reach': 6.0},
    # low C arm: tip on the crown near the cup centre (233422, ~(1063,1585)) -> s ~39.5, theta ~222; leaves the cup
    # toward high theta; width ~3 mm (233422, 30-35 px at 0.093 mm/px)
    'lowC_arm': {'tip': (39.5, 222.0), 'w': 3.2},
    # front bracket plate: ~9 mm wide (233422, ~90 px at 0.093 mm/px); screw heads ~3.7 mm (40 px)
    'front_plate_w': 9.0, 'screw_head_d': 3.7,
}


def best(pid):
    return CAT[pid]['best']


def lpt(a, b, s):
    """point on the straight line between tube points a=(s,th,r), b=(s,th,r) at axial position s."""
    A = kit.tube_pt(*a); B = kit.tube_pt(*b)
    t = (s - A[0]) / (B[0] - A[0])
    return A + (B - A) * t


def rod_line(pid):
    e = best(pid)['ends']
    return (e[0]['s'], e[0]['theta'], e[0]['r']), (e[1]['s'], e[1]['theta'], e[1]['r'])


# low rod_c line: video point at the catalogue p_c1 anchor (on the yaml rod_c line) + the photo (own) p_c2 ball
# triangulation (4 views, rms 3.2 px). side_keys_guards builds the rod + posts on the same line (ROD_C_LOW there);
# the video line passed ~5.5 mm off the photo ball at s 92.
ROD_C = ((28.797, 296.03, 47.542), (91.82, 293.833, 45.533))
S_PC1, S_PC2, BALL_PC = 18.5, 91.82, 7.0     # photo (own) low-rod post balls (side_keys_guards OWN_PHOTO)
D_ROD_C_STEEL = 2.2                          # side_keys_guards' rod d (assumed); our sleeves are bored for it
ROD_A = rod_line('rod_a')       # video line (rh_stack)
ROD_B = rod_line('rod_b')       # photo/video line (rh_stack)
D_ROD_C = best('rod_c')['d']['value']        # assumed 3.73
D_ROD_A = best('rod_a')['d']['value']        # assumed 3.73
D_ROD_B = best('rod_b')['d']['value']        # photo 3.8
HINGE_WALL = 0.8                             # assumed: hinge-tube wall over the rod


def hinge_on(rod, d_rod, s0, s1):
    """sleeve on rod_c (we own the sleeves, side_keys_guards owns the rod): bored 0.06 under the steel rod d so the
    two groups touch (0.03 mm interference, one brass component) without a concentric double volume."""
    return kit.hinge_tube(lpt(*rod, s0), lpt(*rod, s1), d_rod + 2 * HINGE_WALL, chamfer=0.45,
                          d_in=D_ROD_C_STEEL - 0.06)


def bored(parts, rod, s0, s1):
    """union of a key's arm + sleeve with the rod bore cut through it (the arm ends on the rod axis)."""
    return kit.union(parts) - kit.cyl(lpt(*rod, s0 - 1.0), lpt(*rod, s1 + 1.0), D_ROD_C_STEEL - 0.06, 32)


def chimney(d_out, z_top, z_bot, lip=0.6):
    """tone-hole collar in a cup's local frame (axis local z): solid collar from z_bot up to z_top with a rolled lip.
    assumed shape (EMEO has no tone holes; the photos show a raised collar under the cups)."""
    R = d_out / 2
    prof = [(0, z_bot), (R, z_bot), (R, z_top - lip), (R + 0.35, z_top - lip * 0.5), (R, z_top), (R - 0.9, z_top),
            (R - 1.2, z_top - 0.6), (0, z_top - 0.6)]
    return kit.revolve(prof, kit.SEG_CUP)


def cup_assembly(s, th, r_top, d, h, tilt=0.0, gap=1.2, ch_shrink=4.0, resonator=False):
    """cup + pad + chimney placed at (s, theta, r_top = outer top face); returns ({mat: M}, T)."""
    T = kit.frame_tube(s, th, r_top, tilt=tilt)
    c = kit.cup(d, h, resonator=resonator)
    rt = float(kit.rtube(s))
    z_top = -h - gap                         # chimney top: gap below the cup rim (assumed open-standing gap)
    z_bot = -(r_top - rt) - 3.0              # 3 mm into the body
    ch = chimney(d - ch_shrink, z_top, z_bot)
    out = {'brass': kit.place(c['brass'], T), 'black': kit.place(c['black'], T)}
    return out, kit.place(ch, T), T


def crown_pt(T, x, y, d, dome=0.6, lift=0.0):
    """point on the cup crown (local x, y) lifted by `lift` along the cup normal (tube frame)."""
    R = d / 2; er = 0.8
    z = -dome * min(1.0, (math.hypot(x, y) / max(R - er, 1e-6)) ** 2) + lift
    return (T @ np.r_[x, y, z, 1.0])[:3]


def radial_up(p):
    v = np.array([0.0, p[1], p[2]]); return v / np.linalg.norm(v)


# ---------------------------------------------------------------------------------------------- parts
def build():
    G = kit.Group(GROUP)

    # ======================= low C cup (photo) =======================
    a = best('cup_low_C')['anchor']
    sC, thC = a['s'], a['theta']                                   # photo 39.35 / 226.0
    rC = a['r'] + 0.6             # photo rim-circle (top edge) r 37.05 -> crown peak = edge + kit.cup dome 0.6
    dC = best('cup_low_C')['d']['value']                           # photo 42.4
    tiltC = 229.2 - thC                                            # photo normal theta 229.2 +-2
    hC = 5.0                                                       # photo rim band 4.0 +-1 + crown ~1 (assumed)
    mats, chC, TC = cup_assembly(sC, thC, rC, dC, hC, tilt=tiltC, ch_shrink=4.0)
    G.add('cup_low_C', mats, catalogue_id='cup_low_C', kind='cup', provenance={
        's': 'photo 39.35 +-0.3', 'theta': 'photo 226.0 +-0.6', 'r_top': 'photo 37.05 +-0.7 = rim (top edge) circle; crown peak +0.6 (assumed dome)',
        'd': 'photo 42.4 +-0.5', 'tilt': 'photo normal theta 229.2 +-2 -> 3.2 deg toward +theta',
        'h': 'photo visible rim band 4.0 +-1 + assumed 1.0 crown', 'profile': 'assumed (kit.cup crown/fillet/bead/pad)'})
    G.add('chimney_low_C', {'brass': chC}, catalogue_id='chimney_low_C', kind='chimney', provenance={
        'axis': 'cup normal (photo)', 'd': 'assumed: cup d - 4.0', 'top': 'assumed 1.2 mm below the cup rim',
        'bottom': '3 mm into the body lathe', 'note': 'collar seen under the cup in 233422 (copper band); height not measured'})

    # tab: photo outer face s 11.1-25.4, theta 218.0-227.9, r 43.0; thickness assumed 6.6 (yaml: reaches the cup face)
    t_ = best('tab_low_C')
    sz = t_['size']['value']                                       # [14.25 photo, 7.4 photo, 6.52 assumed]
    tab_top = 43.0
    tab_h = 6.6
    Tt = kit.frame_tube(t_['anchor']['s'], t_['anchor']['theta'], tab_top - tab_h)
    L, W = sz[0], sz[1]
    out = [(-L / 2, -W / 2), (L / 2, -W / 2), (L / 2, W / 2), (-L / 2, W / 2)]
    tab = kit.place(kit.extrude(out, tab_h, round_top=1.0, round_bottom=0.0, corner_r=1.4), Tt)
    G.add('tab_low_C', {'brass': tab}, catalogue_id='tab_low_C', kind='tab', provenance={
        's': 'photo 11.1-25.4 (centre 18.25 +-0.6)', 'theta': 'photo 218.0-227.9 (centre 222.9 +-1)',
        'top_r': 'photo 43.0 +-0.8', 'length': 'photo 14.25 +-0.6', 'width': 'photo 7.4 +-0.6',
        'thickness': 'assumed 6.6 (reaches down onto the cup crown; yaml size[2] assumed 7.0 x k)',
        'edges': 'assumed 1.0 top round, 1.4 corner radius'})

    # arm: blade from the crown (photo tip s ~39.5, theta ~222) over the cup edge to the hinge tube on rod_c
    sh_C = 40.0                                                    # assumed: hinge position = cup s (+0.65)
    hpC = lpt(*ROD_C, sh_C)
    st_h = kit.str_of(hpC)[0]
    tip = kit.tube_pt(39.5, 222.0, rC + 0.55)
    pts = [tip, kit.tube_pt(39.2, 236.0, rC + 0.75), kit.tube_pt(38.8, 252.0, rC + 1.2),
           kit.tube_pt(38.9, 266.0, rC + 4.0), kit.tube_pt(39.5, 281.0, st_h[2] - 0.8), hpC]
    armC = kit.arm(pts, w=3.4, t=2.0, taper=(0.75, 1.25))
    hingeC = hinge_on(ROD_C, D_ROD_C, 36.9, 49.4)
    G.add('arm_low_C', {'brass': bored([armC, hingeC], ROD_C, 36.9, 49.4)}, catalogue_id='cup_low_C', kind='arm', provenance={
        'tip': 'photo (own pick 233422 ~(1063,1585)): s ~39.5, theta ~222 +-2 mm', 'width': 'photo ~3.2 (233422) -> 3.4, '
        'taper 0.75-1.25 assumed', 'thickness': 'assumed 2.0', 'path': 'assumed: over the crown, leaves the cup '
        'toward +theta (photo 233422 direction), rises to rod_c', 'hinge': 'low rod_c line (video p_c1 point + photo own p_c2 ball) at s 40 (assumed)',
        'hinge_tube': 'assumed s 36.9-49.4, d = rod_c d 3.73 (assumed) + 2 x 0.8 (assumed)'})

    # ======================= low Eb cup (own photo centre; d photo/video) =======================
    sE, thE = OWN_PHOTO['lowEb_centre']
    rE = 32.0                     # photo (own) top ~31 +-1.5 (ellipse centre 28.7-30.2 + half the cup); video masks
                                  # (spin 270/315 silhouette) want it higher -> 32.0 (inside the photo range)
    dE = 30.75                    # video 30.75 (photo own 29.8 single-view width is a lower bound: rounded edge)
    hE = 4.2                      # assumed (yaml 3.73 assumed; photo shows a shallow cup)
    mats, chE, TE = cup_assembly(sE, thE, rE, dE, hE, gap=1.0, ch_shrink=3.5)
    G.add('cup_low_Eb', mats, catalogue_id='cup_low_Eb', kind='cup', provenance={
        's': 'photo (own) 31.0 +-1.0: 233401 x 231555 ellipse centres (30.2) and 233401 ray-cylinder (31.5); '
             'video spec 35.5 is ~4.5 high as expected', 'theta': 'photo (own) 20.5 +-2.5 (video 26.3)',
        'r_top': 'photo (own) 31.0 +-1.5, raised to 32.0 by the video silhouettes (spin 270/315)', 'd': 'video 30.75 (photo own 29.8 = lower bound)',
        'h': 'assumed 4.2', 'normal': 'assumed radial', 'profile': 'assumed (kit.cup)'})
    G.add('chimney_low_Eb', {'brass': chE}, catalogue_id='chimney_low_Eb', kind='chimney', provenance={
        'd': 'assumed: cup d - 3.5', 'top': 'assumed 1.0 below the rim', 'bottom': '3 mm into the body'})

    # Eb tab bar over the ring (photo: 'tab bar from the Eb cup over the ring, with a stop plate under it');
    # bar resting on the felt of bracket_ring_back
    bar_bot, bar_t = 30.7, 3.0                                      # bottom = felt top (below); top 33.7
    th_bar, w_bar = 27.0, 8.0                                       # photo (own) top face theta 19-35 -> centre 27
    s_bar0, s_bar1 = 6.0, 23.5                                      # photo (own) s 8.3-23.5 (+-3) / recon s 3-19.5
    flat = kit.extrude([(0, -w_bar / 2), (s_bar1 - s_bar0, -w_bar / 2), (s_bar1 - s_bar0, w_bar / 2), (0, w_bar / 2)],
                       bar_t, round_top=0.8, corner_r=1.2)
    bar = kit.bend_to_tube(flat, s_bar0, th_bar - math.degrees((0) / bar_bot), bar_bot)
    G.add('tab_low_Eb', {'brass': bar}, catalogue_id='cup_low_Eb', kind='tab', provenance={
        's': 'photo (own, 233401 single view) 8.3-23.5 +-3 (the bar overlaps the Eb cup outline in 233401, so it sits on '
             'the crown) and 231555 (low end near the ring edge) -> 6.0-23.5', 'theta': 'photo (own) 19-35 at r 31.5 -> centre 27', 'width': 'assumed 8.0 (photo 8.8 at r 31.5)',
        'r': 'bottom 30.7 = felt top of the stop block (recon r 30.3-31.8 at theta 29), top 33.7 (above the Eb crown r 31 '
             'as seen in 233401; photo ~31.5-34 +-2)',
        'thickness': 'assumed 3.0', 'evidence': 'check_bottom lowEb_tab_bracket_theta29 (photo, qualitative)'})

    # Eb arm: from the crown around the back (theta 0) to the hinge on rod_c (photo 231555: long swooping arm)
    sh_E = 33.4
    hpE = lpt(*ROD_C, sh_E); stE = kit.str_of(hpE)[0]
    ptsE = [kit.tube_pt(31.4, 24.0, rE + 0.6), kit.tube_pt(31.6, 10.0, rE + 0.9), kit.tube_pt(32.0, 357.0, rE + 3.0),
            kit.tube_pt(32.6, 340.0, rE + 6.5), kit.tube_pt(33.0, 322.0, rE + 11.0), kit.tube_pt(33.3, 306.0, stE[2] - 1.0),
            hpE]
    armE = kit.arm(ptsE, w=3.4, t=2.0, taper=(0.75, 1.2))
    hingeE = hinge_on(ROD_C, D_ROD_C, 24.5, 36.6)
    G.add('arm_low_Eb', {'brass': bored([armE, hingeE], ROD_C, 24.5, 36.6)}, catalogue_id='cup_low_Eb', kind='arm', provenance={
        'path': 'photo (qualitative, 231555 / spec note: bent arm hangs from the cup toward theta ~300 to rod_c); '
                'control points assumed', 'hinge': 'low rod_c line (video p_c1 point + photo own p_c2 ball) at s 33.4 (assumed)',
        'w': 'assumed 3.4 (as low C)', 't': 'assumed 2.0', 'hinge_tube': 'photo (own, 231624 / 231820): sleeve from s ~24.5 '
        '(bare rod between the p_c1 ball and it); upper end assumed 36.6; bored for the side group rod'})

    # ======================= RH pinky table (two plates + rollers) =======================
    rb = best('rh_pinky_touch_A')
    plates = {
        'A': dict(outline=OWN_PHOTO['plate_A_outline'], win_in=OWN_PHOTO['plate_A_window_inner_edge'],
                  y0=-45.5, slope=0.187, side='hi', lug=OWN_PHOTO['plate_lugs_s']['A'], cid='rh_pinky_touch_A',
                  hinge=(49.8, 68.4)),
        'B': dict(outline=OWN_PHOTO['plate_B_outline'], win_in=OWN_PHOTO['plate_B_window_inner_edge'],
                  y0=-45.8, slope=0.0, side='lo', lug=OWN_PHOTO['plate_lugs_s']['B'], cid='rh_pinky_touch_B',
                  hinge=(68.7, S_PC2 - BALL_PC / 2 - 0.3)),
    }
    t_pl = 1.9                       # assumed plate thickness (photo 231820 edge ~1.2-2 mm)
    for k, P in plates.items():
        sl = P['slope']; nrm = math.sqrt(1 + sl * sl)
        x_ax = np.array([1.0, sl, 0.0]) / nrm            # along the face, +s
        y_ax = np.array([0.0, 0.0, 1.0])                 # tube +z
        z_ax = np.cross(x_ax, y_ax)                      # outward (theta ~270)
        o = np.array([75.0, P['y0'], 0.0])
        T = np.eye(4); T[:3, 0], T[:3, 1], T[:3, 2], T[:3, 3] = x_ax, y_ax, z_ax, o
        loc = lambda s, z: ((s - 75.0) * nrm, z)          # noqa: E731  (s, z) on the plane -> local 2D
        outl = np.array([loc(s, z) for s, z in P['outline']])
        body = kit.plate(outl, t=t_pl, round_top=0.6, dish=0.35, round_bottom=0.3)
        # roller window: between the traced inner edge line and the plate's own edge 1.0 mm inside (photo frame)
        (s0, z0), (s1, z1) = P['win_in']
        zt, zb = z0 - 0.8, z1 + 0.6
        def s_in(z):
            return s0 + (s1 - s0) * (z - z0) / (z1 - z0)
        # opposite edge: the plate outline at that z, 1.0 inside
        from shapely.geometry import Polygon, LineString
        poly = Polygon(P['outline'])
        def s_edge(z):
            ln = LineString([(40, z), (110, z)]).intersection(poly)
            xs = np.array(ln.coords)[:, 0] if ln.geom_type == 'LineString' else np.concatenate([np.array(g.coords)[:, 0] for g in ln.geoms])
            return (xs.max() - 1.0) if P['side'] == 'hi' else (xs.min() + 1.0)
        if P['side'] == 'hi':
            win = [(s_in(zt), zt), (s_edge(zt), zt), (s_edge(zb), zb), (s_in(zb), zb)]
        else:
            win = [(s_edge(zt), zt), (s_in(zt), zt), (s_in(zb), zb), (s_edge(zb), zb)]
        wl = np.array([loc(s, z) for s, z in win])
        cut = kit.extrude(wl, 6.0, corner_r=0.5).translate([0, 0, -4.0])
        body = body - cut
        plate_M = kit.place(body, T)
        # roller along the window centre line, axis 0.4 below the face, d = window width - 0.5
        ct = np.array([(win[0][0] + win[1][0]) / 2, zt]); cb = np.array([(win[3][0] + win[2][0]) / 2, zb])
        wwidth = abs(win[1][0] - win[0][0])
        d_roll = min(4.8, wwidth - 0.1)
        p_top = (T @ np.r_[loc(ct[0], ct[1] - 0.35), -0.4, 1.0])[:3]
        p_bot = (T @ np.r_[loc(cb[0], cb[1] + 0.35), -0.4, 1.0])[:3]
        rol = kit.roller(p_top, p_bot, d=d_roll, axle_d=1.3)
        # axle bosses in the frame ends (so the axle meets brass)
        ax = (p_bot - p_top) / np.linalg.norm(p_bot - p_top)
        boss = kit.union([kit.cyl(p_top - ax * 0.4, p_top - ax * 1.6, 2.6, 32), kit.cyl(p_bot + ax * 0.4, p_bot + ax * 1.6, 2.6, 32)])
        # lug to the hinge tube on rod_c
        sl0, sl1 = P['lug']; sm = 0.5 * (sl0 + sl1)
        zl = max(z for s_, z in P['outline'] if abs(s_ - sm) < 4.5) - 1.2
        p_on = (T @ np.r_[loc(sm, zl), -t_pl / 2, 1.0])[:3]
        hp = lpt(*ROD_C, sm)
        mid = 0.5 * (p_on + hp) + kit.radial(kit.str_of(0.5 * (p_on + hp))[0][1]) * 1.2
        lug = kit.arm([p_on, mid, hp], w=sl1 - sl0, t=2.0, taper=(1.0, 0.8))
        hinge = hinge_on(ROD_C, D_ROD_C, *P['hinge'])
        G.add(f'rh_pinky_plate_{k}', {'brass': kit.union([plate_M, boss])}, catalogue_id=P['cid'], kind='touch_plate',
              provenance={'outline': 'photo (own): traced in 233425, ray-plane onto the photo face plane; checked by '
                                     'reprojection into 231820 (<1 mm)', 'face_plane': f"photo |y| = {abs(P['y0'])} - "
                                     f"{sl} (s - 75) (check_bottom face_height, +-1.5)", 'extent_s': 'photo 55.9-93.5 '
                                     '(check_bottom, reproduced by the trace 56.1-93.9)', 'thickness': 'assumed 1.9',
                          'dish': 'assumed 0.35 finger dish', 'window': 'photo (own) inner edge line traced; frame 1.0 '
                          'assumed', 'edge_round': 'assumed 0.6'})
        G.add(f'rh_pinky_roller_{k}', {'black': rol['black'], 'brass': rol['brass']}, catalogue_id='rh_pinky_rollers',
              kind='roller', provenance={'axis': 'photo (own): window centre line (233425 trace)',
                                         'length': 'photo (own) window length - 0.7 (~17-18 mm; check_bottom '
                                                   'indicative 14-16)', 'd': f'photo (own) window width - 0.1 -> {d_roll:.2f} (rollers fill the windows in 233425)',
                                         'axle': 'assumed 1.3'})
        G.add(f'rh_pinky_lug_{k}', {'brass': bored([lug, hinge], ROD_C, *P['hinge'])}, catalogue_id='arm_rh_pinky_table', kind='arm',
              provenance={'s': f'photo (own, 231820) lug s {sl0}-{sl1}', 'hinge': 'low rod_c line (video p_c1 point + photo own p_c2 ball)',
                          'hinge_tube': f"assumed s {P['hinge'][0]}-{P['hinge'][1]}", 't': 'assumed 2.0'})

    # ======================= left low cups Bb / B / C# (photo) =======================
    # (name, rod line, rod d, rod name, rh_stack sleeve d on that rod, arm s shift)
    #   sleeve d: rh_stack SLEEVE_D 4.6 (photo visual) on rod_b / HINGE_D 5.0 (assumed) on rod_a; the arm is trimmed
    #   0.1 inside it. C# arm shifted -3.5 in s (assumed) to clear rh_stack's hoop_low (photo s 135.5-138.5).
    lows = [('low_Bb', ROD_B, D_ROD_B, 'rod_b', 4.6, 0.0), ('low_B', ROD_A, D_ROD_A, 'rod_a', 5.0, 0.0),
            ('low_Csharp', ROD_A, D_ROD_A, 'rod_a', 5.0, -3.5)]
    # guard rod: video line r (the photo bumper centroid 39.0 sits ~2.5 below the axis because the bumper reaches from
    # the rod toward the cup; the video silhouettes at spin 0/180 confirm the video r); theta photo 108.2
    g = best('rod_guard_low')['ends']
    GUARD0 = (g[0]['s'], 108.2, g[0]['r'])
    GUARD1 = (g[1]['s'], 108.2, g[1]['r'])
    for nm, rod, drod, rodname, d_slv, ds_arm in lows:
        e = best(f'cup_{nm}'); a = e['anchor']
        s, th, r = a['s'], a['theta'], a['r'] + 1.2; d = e['d']['value']; h = 4.6
        mats, ch, T = cup_assembly(s, th, r, d, h, gap=1.3, ch_shrink=3.5)
        G.add(f'cup_{nm}', mats, catalogue_id=f'cup_{nm}', kind='cup', provenance={
            's': f'photo {s}', 'theta': f'photo {th}', 'r_top': f'photo {r - 1.2:.1f} (+-2-2.5, check_lowcups: "probably 1-3 mm higher") + 1.2 -> {r:.1f}', 'd': f'photo {d}',
            'normal': 'photo radial (+-8)', 'h': 'assumed 4.6', 'profile': 'assumed (kit.cup)'})
        G.add(f'chimney_{nm}', {'brass': ch}, catalogue_id=f'chimney_{nm}', kind='chimney', provenance={
            'd': 'assumed: cup d - 3.5', 'top': 'assumed 1.3 below the rim', 'bottom': '3 mm into the body'})
        # sickle arm: hinge on the rod -> over the cup crown (attached at the centre) -> tail toward the guard bumper
        sa = s + ds_arm                                  # arm path s (cup s, or shifted for C#)
        sh = sa + 0.6
        hp = lpt(*rod, sh); sth = kit.str_of(hp)[0]
        tail = kit.tube_pt(sa - 0.3, th - 11.0, r + 0.2)
        pts = [tail, kit.tube_pt(sa - 0.2, th - 4.0, r + 0.65), kit.tube_pt(sa, th + 3.0, r + 0.7),
               kit.tube_pt(sa + 0.6, th + 14.0, r + 1.6), kit.tube_pt(sa + 1.3, 0.5 * (th + 14 + sth[1]), max(r, sth[2]) + 1.5),
               kit.tube_pt(sh + 0.4, sth[1] - 5.0, sth[2] + 2.0), hp]
        am = kit.arm(pts, w=3.4, t=1.9, taper=(0.55, 1.15))
        am = am - kit.cyl(lpt(*rod, sh - 6.0), lpt(*rod, sh + 6.0), d_slv - 0.2, 48)   # ends on the rh sleeve
        # no own barrel: rh_stack owns the sleeves on rod_b (sleeves_T3) and rod_a (hinge_rod_a_*), and the arm ends on
        # the rod axis inside them (the 8 mm barrels sat concentric on those sleeves: 3 x ~150 mm3 double volume)
        G.add(f'arm_{nm}', {'brass': am}, catalogue_id=f'arm_{nm}', kind='arm', provenance={
            'hinge': f'{rodname} line ({"photo/video" if rodname == "rod_b" else "video"}) at the cup s + 0.6 (assumed)',
            'shape': 'photo (qualitative: 231744 / 233414 sickle arm from the rod row over the cup centre down to the '
                     'guard bumper); control points assumed', 'w': 'assumed 3.4 taper 0.55-1.15', 't': 'assumed 1.9',
            'hinge': f'ends 0.1 inside the rh_stack sleeve on that rod (d {d_slv}; rh_stack owns the sleeves)',
            'arm_s_shift': (f'assumed {ds_arm} (clears rh_stack hoop_low, photo s 135.5-138.5)' if ds_arm else 'none')})

    # ======================= low guard rod, posts, bumpers =======================
    # rod line: photo bumper centre (81.1, 108.2, 39.0) on the axis, slope along s from the video line (-0.0376 mm/mm)
    s_gl = [OWN_PHOTO['p_gl1_s'], best('p_gl2')['anchor']['s'], best('p_gl3')['anchor']['s']]
    d_gr = 3.0                                                       # photo ~3.2 (233414) / assumed 2.8 -> 3.0
    pa = lpt(GUARD0, GUARD1, s_gl[0]); pb = lpt(GUARD0, GUARD1, s_gl[2])
    grod = kit.rod(pa, pb, d_gr, ends=('round', 'round'))
    posts = []
    for sp in s_gl:
        st = kit.str_of(lpt(GUARD0, GUARD1, sp))[0]
        posts.append(kit.post(sp, st[1], st[2], d=3.26, ball=4.9))
    G.add('rod_guard_low', {'brass': grod}, catalogue_id='rod_guard_low', kind='guard_rod', provenance={
        'line': 'video line r (43.4 at s 30 -> 38.5 at s 161), theta photo 108.2 (bumper); the photo bumper centroid '
                '(81.1, 108.2, 39.0) lies ~2.5 below the axis, as the bumper reaches toward the cup', 'ends': 'at the end-post balls', 'd': 'photo ~3.2 (233414, single view) / '
                'assumed 2.8 -> 3.0'})
    for i, (sp, M) in enumerate(zip(s_gl, posts), 1):
        G.add(f'p_gl{i}', {'brass': M}, catalogue_id=f'p_gl{i}', kind='post', provenance={
            's': ('photo (own, 233414 single view) 28.5 +-2' if i == 1 else f'assumed {sp:.1f} (catalogue)'),
            'theta_r': 'on the guard rod line (photo/video)', 'd': 'assumed 3.26', 'ball': 'assumed 4.9',
            'flange': 'assumed kit.post'})
    bm = OWN_PHOTO['bumper']
    for nm, s in (('Bb', best('cup_low_Bb')['anchor']['s']), ('B', 81.1), ('Csharp', best('cup_low_Csharp')['anchor']['s'])):
        c = lpt(GUARD0, GUARD1, s); stc = kit.str_of(c)[0]
        dg = math.degrees(1.0 / stc[2])                                  # degrees per mm at the rod radius
        p0 = kit.tube_pt(s, stc[1] - 1.0 * dg, stc[2] + 0.1); p1 = kit.tube_pt(s, stc[1] + (bm['reach'] - 2.6) * dg, stc[2] - 0.6)
        bump = kit.sweep(np.array([p0, p1]), kit.sec_rrect(bm['along_s'], bm['across'], 1.6), up=kit.AXIS,
                         up_mode='follow', ends='round', end_len=1.6)
        # the rod runs through the bumper (keep the brass rod continuous when materials are made disjoint)
        # bore 0.3 under the rod d so the bumper grips the rod (it was a free 0.01 mm-clearance part in the assembly);
        # the rod keeps a continuous d 2.7 core through it after materials_disjoint
        bump = bump - kit.cyl(lpt(GUARD0, GUARD1, s - 4), lpt(GUARD0, GUARD1, s + 4), d_gr - 0.3)
        G.add(f'bumper_low_{nm}', {'pearl': bump}, catalogue_id='guard_sleeve_low_B', kind='bumper', provenance={
            's': ('photo 81.1 +-0.5 (check_lowcups)' if nm == 'B' else 'photo: bumper seen under this cup (233414 / '
                  '231744), s = cup s (photo)'), 'size': 'photo (own, 233414) ~4.8 along s x 5.3 across, reaching '
                  '~6 mm from the rod toward the cup (+-2; 233414 / video f276)', 'material': 'clear plastic -> pearl'})

    # ======================= bottom-ring brackets =======================
    # back: C-clip band around the ring + L stop block with felt under the Eb tab bar (theta 0-58 recon wedge)
    r_ring = 26.9                                         # lathe ring r 27.2-27.6 at s 8-12 (own body), 0.3 embedded
    flat = kit.extrude([(0, 0), (6.0, 0), (6.0, 21.0), (0, 21.0)], 1.3, round_top=0.5, corner_r=0.8)
    clip = kit.bend_to_tube(flat, 5.5, 6.0, r_ring)
    blk = kit.extrude([(0, -3.6), (8.0, -3.6), (8.0, 3.6), (0, 3.6)], 30.1 - r_ring, round_top=0.6, corner_r=1.0)
    blk = kit.bend_to_tube(blk, 4.0, 27.0, r_ring)
    felt = kit.bend_to_tube(kit.extrude([(0, -3.2), (7.0, -3.2), (7.0, 3.2), (0, 3.2)], 0.75, round_top=0.25,
                                        corner_r=0.6), 4.5, 27.0, 30.0)
    G.add('bracket_ring_back', {'brass': kit.union([clip, blk]), 'black': felt}, catalogue_id='bracket_ring_back',
          kind='bracket', provenance={
              'extent': 'recon wedge s 3-19.5, theta 0-58 (tk.BRACKET_REGIONS, own video data); photo (own 233401 / '
                        '231555): bar over the ring at theta ~19-35 with a stop under it',
              'clip': 'assumed C-band s 5.5-11.5, theta 6-50, t 1.3', 'stop_block': 'assumed s 4-12, 7.2 wide at theta 27, '
              'top r 30.1 (recon surface r 30.3-31.8 at theta 29)', 'felt': 'assumed 0.75 thick, black'})
    # front: plate with two screw heads (photo screws s 3.6 / 10.7, theta 174.4, centre r 32.8 / 32.5)
    sc = best('bracket_ring_front')
    s_lo, s_hi = sc['screw_low']['s'], sc['screw_high']['s']
    th_f = 0.5 * (sc['screw_low']['theta'] + sc['screw_high']['theta'])
    r_head_c = 0.5 * (sc['screw_low']['r'] + sc['screw_high']['r'])
    head_d = OWN_PHOTO['screw_head_d']; head_h = 1.25
    plate_top = r_head_c - 0.6                           # head centre ~ half the dome above the plate (assumed)
    pw = OWN_PHOTO['front_plate_w']
    s0f, s1f = 2.2, 13.6
    fp = kit.extrude([(0, -pw / 2), (s1f - s0f, -pw / 2), (s1f - s0f, pw / 2), (0, pw / 2)], plate_top - r_ring,
                     round_top=0.8, corner_r=1.6)
    fplate = kit.bend_to_tube(fp, s0f, th_f, r_ring)
    heads = []
    for s in (s_lo, s_hi):
        prof = [(0, -0.3), (head_d / 2, -0.3), (head_d / 2, 0.35), (head_d / 2 - 0.45, head_h * 0.85), (0, head_h)]
        hd = kit.revolve(prof, 48) - m3d.Manifold.cube([head_d * 1.3, 0.55, 1.0], True).translate([0, 0, head_h])
        heads.append(kit.place(hd, kit.frame_tube(s, th_f, plate_top)))
    G.add('bracket_ring_front', {'brass': kit.union([fplate] + heads)}, catalogue_id='bracket_ring_front',
          kind='bracket', provenance={
              'screws': 'photo s 3.6 / 10.7 (+-0.6), theta 174.4 / 174.3 (+-1.5), r 32.8 / 32.5 (+-0.8), spacing 7.0',
              'plate_s': 'assumed 2.2-13.6 (screws +-~1.5 head radius margin; ring s 0-13.95 measured)',
              'plate_width': 'photo (own, 233422 single view) ~9 +-1.5', 'plate_top': 'photo head centre r - 0.6 '
              '(assumed head geometry) -> r 32.05; recon surface r 32.4-32.9 at theta 174 agrees',
              'head': 'photo d ~3.7 (233422), height 1.25 assumed, slot along s assumed'})
    return G.save()


if __name__ == '__main__':
    doc = build()
    print(json.dumps(doc['materials'], indent=1))
    for p in doc['parts']:
        bad = {m: v for m, v in p['materials'].items() if not (v['status'] == 'Error.NoError' and v['watertight'])}
        if bad:
            print('BAD', p['id'], bad)
