"""lh_stack group builder: LH G / A / bis / B keys (cups, pads, pearl touches, arms, hinge tubes), rod_top_long and
rod_top_short with their posts. Own procedural geometry only (kit), no YAS-280-derived input.

    cd cad && .venv/bin/python tools/emeo_detailed/groups/build_lh_stack.py

Sources (precedence measured > photo > video > assumed):
  * photo  : photomeasure/check_top/values_checked.json (final pearl / bezel / cup centres and diameters) and
             photomeasure/top/values.json (the 3D circle fits' NORMALS of pearls, bezels and cups, the
             'pearl above cup face' heights). Both are own photo measurements (owner photos, refined registration).
  * video  : rod lines (yaml / spec rod_top_long, rod_top_short: KLT rod fit) and the post s positions, which this
             builder read itself from the video side views f301 (spin 168) and f362 (spin 348) by projecting own
             tube-frame tick marks along the rod lines into the frames (tk.project_global); +-2 mm.
  * photo-observed (by eye, own crops 233433 / 233435 with projected ticks): which s each key arm leaves the hinge
             at, the hinge-tube split, arm widths (~40 px at 0.086 mm/px = 3.4 mm).
  * assumed: generic sax-craft proportions (rod / tube diameters, arm thickness, riser height, cup height, ball).
"""
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kit  # noqa

GROUP = 'lh_stack'
CAT = {e['id']: e for e in kit.data('own/catalogue.json')['parts'] if e['group'] == GROUP}
PM = kit.SCAN / 'photomeasure'
CHK = kit.data('photomeasure/check_top/values_checked.json')
FIT = kit.data('photomeasure/top/values.json')        # own photo circle fits (normals)


# ------------------------------------------------------------------------------------------------ helpers
def P(s, th, r):
    return kit.tube_pt(s, th, r)


def unit(v):
    v = np.asarray(v, float); return v / np.linalg.norm(v)


def normal_of(key):
    return unit(FIT[key]['normal_tube'])


def normal_theta_tilt(theta_dir, tilt_s, at_theta=None):
    """unit normal pointing radially at theta_dir, tilted tilt_s deg toward +s."""
    n = kit.radial(theta_dir); t = math.radians(tilt_s)
    return unit(math.cos(t) * n + math.sin(t) * kit.AXIS)


# rod lines (video, yaml/spec rod fits)
# NOTE (tried and rejected): own photo triangulations of three post-ball centres (kit.pm_own, silhouette centres picked
# by eye in 233425 / 231710 / 233428 / 233433 / 231727 / 233438) gave s 192.2 th 254.4 r 36.8, s 441.7 th 255.0 r 37.6
# (long rod) and s 232.5 th 254.4 r 43.0 (short rod), i.e. both rods ~3.5-4 mm off these lines (rms 3-11 px, so the
# ball picks on polished gold are unreliable). Rebuilding with those lines LOWERED the lh region score on all 320
# video frames (iou_v 0.750 -> 0.713, precision 0.977 -> 0.934) and on the 39 photos (0.712 -> 0.667): the moved rods
# and posts project outside the instrument silhouette, so the picks are wrong, not the video fit. Video lines kept.
RL = CAT['rod_top_long']['best']['ends']          # [{s, theta, r}, {s, theta, r}]
RS = CAT['rod_top_short']['best']['ends']


def line_pt(ends, s):
    a, b = ends
    A = P(a['s'], a['theta'], a['r']); B = P(b['s'], b['theta'], b['r'])
    t = (s - a['s']) / (b['s'] - a['s'])
    return A + t * (B - A)


def line_str(ends, s):
    return kit.str_of(line_pt(ends, s))[0]


# ------------------------------------------------------------------------------------------------ dimensions
# assumed generic sax-craft proportions
ROD_D = 3.0            # assumed: hinge rod d 2.5-3 on alto/soprano saxes (video rod width ~8 px x 0.28 = 2.2-3 mm)
TUBE_D = 4.2           # assumed: key hinge tube d (rod 3.0 + wall 0.6); video f59 thick sleeve ~13 px = 3.6 mm (blurred)
LUG_D = 5.0            # assumed: thicker lug where an arm leaves its hinge tube
RISER_K = 0.86         # assumed: pearl cup (riser) d / bezel d - the LH pearls sit in deep gold cups (video f306, photo 231710)
POST_D = 3.3           # assumed: catalogue default 3.262 (yaml assumed)
POST_BALL = 5.0        # assumed: ball ~1.5 post d (catalogue 4.893 assumed)
ARM_W = 3.4            # photo (by eye): LH arm width ~40 px at 0.086 mm/px in 233435
ARM_T = 1.6            # assumed: key arm thickness
CUP_H = 3.5            # assumed: the photo circle fits assumed h 3.5 for the LH cups (top/values.json h_assumed)
RISER_H = 4.0          # photo (RH riser 4.0 +-0.8, kit docstring) used for the LH G / bis pearls (not seen directly)
BEZEL_H = 1.2          # assumed
CHIMNEY_GAP = 0.8      # assumed: open-standing key, pad 0.8 mm above the tone-hole rim

# post s positions read from the video side views (own projection of tube-frame ticks), +-2 mm
POSTS_LONG = {'p_tl1': 196.0, 'p_tl2': 324.5, 'p_tl3': 391.5, 'p_tl4': 446.0}
POSTS_SHORT = {'p_ts1': 236.0, 'p_ts2': 296.5}

# (the high-E side key's sleeve at s ~409-418 is built by side_keys_guards)
# hinge-tube split on rod_top_long (photo-observed arm crossings in 233433 / 233435; ends assumed 0.5 mm gaps)
TUBES = {
    'hinge_low_sleeve': (199.0, 268.8, 'photo-observed: thick sleeve on the rod between the posts in 231727 (s ~200-268) '
                                       'with an arm leaving it toward a cup of another group; split / ends assumed'),
    'hinge_G': (269.4, 299.6, 'photo-observed: G cup arm crosses the rod at s ~278, G pearl arm at s ~290 (233433)'),
    'hinge_A': (300.2, 313.0, 'photo-observed: A arms cross at s ~305-312 (233433 strip)'),
    'hinge_bis': (313.6, 321.6, 'assumed: bis key between A and the post at 324.5 (bis arm at s ~318)'),
    'hinge_B': (327.3, 388.6, 'photo-observed: thick sleeve from the B arm (s ~339) up to the post near the band '
                              '(233433 strip s 320-390); upper end assumed at the post'),
}


# G# cup, photo (own): kit.pm_own(), rim picks (full-res px) on the visible top outline in three BA photos, fitted as a
# 3D circle by minimising the distance of each pick to the projected rim (scipy least_squares); rms 4.8 px (~0.5 mm).
GSHARP_CUP = dict(s=243.87, theta=205.83, r=26.49, d=30.4, dir=212.8, tilt_s=-1.2, rms_px=4.8, picks={
    '233442': [(2392, 959), (2492, 956), (2529.5, 974.6), (2559.5, 1034)],
    '231727': [(2039.5, 1005), (2077, 949), (2121, 930), (2189.5, 925), (2239.5, 949), (2271, 1005), (2280, 1061)],
    '233438': [(771.6, 1142), (812, 1061), (862, 1020), (918.5, 1005), (1006, 1005), (1093.5, 1042), (1137, 1086),
               (1156, 1142), (1156, 1192)]})
GSHARP_BLADE_S = 244.0    # photo-observed (s ticks 243-247 on the blade crossing the cup)


def pearl_spec(tag):
    """visible pearl centre (top face), d, bezel d, normal (bezel fit normal) from the photo values."""
    pv = CHK[f'LH_p{tag}_pearl_visible']['final']
    bz = CHK[f'LH_p{tag}_bezel_outer']['final_d']
    n = normal_of(f'LH_p{tag}_bezel_outer')
    return dict(c=P(pv['s'], pv['theta'], pv['r']), str=(pv['s'], pv['theta'], pv['r']), d=pv['d'], d_bezel=bz, n=n)


def cup_spec(tag, tilt_s_override=None):
    f = CHK[f'LH_cup_{tag}']['final']
    fit = FIT[f'LH_cup_{tag}']
    ts = fit['normal_tilt_s_deg'] if tilt_s_override is None else tilt_s_override
    n = normal_theta_tilt(fit['normal_theta_dir'], ts)
    return dict(c=P(f['s'], f['theta'], f['r']), str=(f['s'], f['theta'], f['r']), d=f['d'], n=n,
                ndir=fit['normal_theta_dir'], tilt_s=ts)


def build_cup(cs):
    """cup + pad + tone-hole chimney. returns {'brass', 'black'} and the chimney separately (brass, on the tube)."""
    T = kit.frame(cs['c'], cs['n'], kit.AXIS)
    parts = kit.place_all(kit.cup(cs['d'], CUP_H, resonator=False), T)
    # tone-hole chimney: from inside the tube to CHIMNEY_GAP below the pad face, along the cup normal
    pad_face = cs['c'] - cs['n'] * (CUP_H + 0.35)
    top = pad_face - cs['n'] * CHIMNEY_GAP
    s = cs['str'][0]
    # foot point: on the axis line of the cup normal, 1.5 mm inside the tube surface
    foot = np.array(top, float)
    for _ in range(60):
        st = kit.str_of(foot)[0]
        if st[2] < kit.rtube(st[0]) - 1.5:
            break
        foot = foot - cs['n'] * 0.25
    ch_d = cs['d'] - 2 * 0.7 - 0.6      # assumed: chimney fits inside the pad area
    chim = kit.revolve([(0, 0), (ch_d / 2, 0), (ch_d / 2, np.linalg.norm(top - foot) - 0.25),
                        (ch_d / 2 - 0.25, np.linalg.norm(top - foot)), (0, np.linalg.norm(top - foot))])
    chim = kit.place(chim, kit.frame(foot, cs['n'], kit.AXIS))
    # hollow look: shallow dark bore is not needed (covered by the pad); keep it solid brass
    return parts, chim


def build_pearl(ps, riser_h=RISER_H):
    T = kit.frame(ps['c'], ps['n'], kit.AXIS)
    m = kit.pearl_touch(ps['d'], ps['d_bezel'], bezel_h=BEZEL_H, riser_h=riser_h, d_riser=RISER_K * ps['d_bezel'])
    # rounded bottom of the pearl cup (assumed): a shallow cone closing the riser toward the arm
    Rr = RISER_K * ps['d_bezel'] / 2; zb = -0.35 + 0.15 - riser_h
    m['brass'] = m['brass'] + kit.revolve([(0, zb + 0.5), (Rr, zb + 0.5), (Rr - 0.6, zb - 0.3), (Rr * 0.45, zb - 1.0), (0, zb - 1.0)])
    return kit.place_all(m, T)


def hinge_pt(s, dr=0.0):
    return line_pt(RL, s)


def arm_path(s0, pts_str, end_pt):
    """arm from the hinge tube at s0 (start inside the tube) through tube-frame waypoints to end_pt (xyz)."""
    a = line_pt(RL, s0)
    pts = [a] + [P(*q) for q in pts_str] + [end_pt]
    return pts


def save_meta():
    pass


# ------------------------------------------------------------------------------------------------ build
def build():
    G = kit.Group(GROUP)
    th_rl = line_str(RL, 320)[1]

    # ---------------- rod_top_long + posts
    s0, s1 = RL[0]['s'], RL[1]['s']
    rod_l = kit.rod(line_pt(RL, s0 - 0.5), line_pt(RL, s1 + 0.3), ROD_D, ends=('slot', 'round'))
    G.add('rod_top_long', {'brass': rod_l}, catalogue_id='rod_top_long', kind='rod', provenance={
        'line': f"video: rod fit ends s {s0}..{s1}, theta {RL[0]['theta']}..{RL[1]['theta']}, r {RL[0]['r']}..{RL[1]['r']} "
                '(spec/yaml rod_top_long, KLT rod fit +-1-2 mm); confirmed by own projection onto the rod in photo 233433',
        'd': f'assumed {ROD_D} (generic hinge rod)', 'ends': 'assumed: slot screw head at the low end, round tip at the top'})
    for pid, s in POSTS_LONG.items():
        st = line_str(RL, s)
        M = kit.post(s, st[1], st[2], d=POST_D, ball=POST_BALL)
        G.add(pid, {'brass': M}, catalogue_id=pid, kind='post', provenance={
            's': f'video {s} +-2 (own read of f301 spin 168 / f362 spin 348 with projected tube ticks; '
                 'catalogue s was assumed)',
            'theta_r': f'video (rod line) theta {st[1]:.2f} r {st[2]:.2f}',
            'd': f'assumed {POST_D}', 'ball': f'assumed {POST_BALL}', 'flange': 'kit default (assumed 2.1 d)'})

    # ---------------- rod_top_short + posts
    s0, s1 = RS[0]['s'], RS[1]['s']
    rod_s = kit.rod(line_pt(RS, s0), line_pt(RS, s1), ROD_D, ends=('slot', 'round'))
    G.add('rod_top_short', {'brass': rod_s}, catalogue_id='rod_top_short', kind='rod', provenance={
        'line': f"video: rod fit ends s {s0}..{s1} (spec/yaml rod_top_short)", 'd': f'assumed {ROD_D}',
        'ends': 'assumed slot / round'})
    for pid, s in POSTS_SHORT.items():
        st = line_str(RS, s)
        M = kit.post(s, st[1], st[2], d=POST_D, ball=POST_BALL)
        G.add(pid, {'brass': M}, catalogue_id=pid, kind='post', provenance={
            's': f'video {s} +-2 (own read of f301 / f362 with projected ticks)',
            'theta_r': f'video (rod line) theta {st[1]:.2f} r {st[2]:.2f}', 'd': f'assumed {POST_D}',
            'ball': f'assumed {POST_BALL}'})

    # ---------------- hinge tubes
    for pid, (a, b, why) in TUBES.items():
        M = kit.hinge_tube(line_pt(RL, a), line_pt(RL, b), TUBE_D)
        G.add(pid, {'brass': M}, catalogue_id='hinge_tubes_rod_top_long', kind='hinge_tube', provenance={
            'axis': 'video rod_top_long line', 's_range': f'{a}..{b}: {why}', 'd': f'assumed {TUBE_D}'})

    # ---------------- cups G / A / B
    cups = {'G': cup_spec('G'), 'A': cup_spec('A', tilt_s_override=0.0), 'B': cup_spec('B')}
    for tag, cs in cups.items():
        parts, chim = build_cup(cs)
        cid = f'cup_LH_{tag}'
        G.add(cid, parts, catalogue_id=cid, kind='cup', provenance={
            'centre_s_theta_r': f"photo {cs['str']} (check_top final, top-face centre, sd 0.5/1.0/0.5)",
            'd': f"photo {cs['d']} (check_top final)",
            'normal': f"photo: circle-fit normal theta_dir {cs['ndir']}, tilt_s {cs['tilt_s']} (top/values.json)"
                      + (' ; tilt_s of the fit (-12.3) rejected as implausible -> 0 assumed' if tag == 'A' else ''),
            'h': f'assumed {CUP_H} (same as the photo fit assumption)', 'profile': 'kit.cup assumed proportions'})
        G.add(f'chimney_LH_{tag}', {'brass': chim}, catalogue_id=cid, kind='chimney', provenance={
            'axis': 'cup normal through the cup centre (photo)', 'height': f'assumed: to {CHIMNEY_GAP} below the pad',
            'd': 'assumed: cup d - 2.0'})

    # ---------------- pearls
    pearls = {t: pearl_spec(t) for t in ('G', 'A', 'bis', 'B')}
    # risers: A and B pearls stand on their cups (photo: pearl above cup face A 6.16, B 4.16)
    hA = FIT['LH_stack_spacings']['pearlA_above_cupA_face']
    hB = FIT['LH_stack_spacings']['pearlB_above_cupB_face']
    riser = {'G': RISER_H, 'bis': RISER_H, 'A': hA + 0.6, 'B': hB + 0.6}
    for tag, ps in pearls.items():
        mats = build_pearl(ps, riser[tag])
        pid = f'pearl_LH_{"bis_Bb" if tag == "bis" else tag}'
        G.add(pid, mats, catalogue_id=pid, kind='pearl_touch', provenance={
            'centre_s_theta_r': f"photo {ps['str']} (check_top final, visible pearl face centre)",
            'd_pearl': f"photo {ps['d']}", 'd_bezel': f"photo {ps['d_bezel']} (check_top bezel final)",
            'normal': f"photo bezel circle-fit normal {np.round(ps['n'], 3).tolist()} (top/values.json)",
            'riser_h': (f'photo: pearl {tag} above cup face {hA if tag == "A" else hB} (+0.6 into the crown)'
                        if tag in ('A', 'B') else f'photo-grade RH riser {RISER_H} (kit) reused, assumed for LH'),
            'bezel_h': f'assumed {BEZEL_H}',
            'riser_d': f'assumed {RISER_K} x bezel d with a closed conical bottom (deep pearl cup look, video f306 / photo 231710)'})

    def riser_foot(ps, h):
        return ps['c'] - ps['n'] * (h - 0.4)

    # ---------------- arms (flat bars, thickness radial): hinge -> around the tube -> cup crown / pearl riser
    def add_arm(pid, pts, prov, w=ARM_W, t=ARM_T, cat=None, taper=None, lug=True):
        M = kit.arm(pts, w=w, t=t, taper=taper)
        if lug:
            # lug: short thicker collar on the hinge tube where the arm leaves it (assumed sax-craft detail)
            s_root = float(kit.str_of(pts[0])[0, 0])
            M = M + kit.hinge_tube(line_pt(RL, s_root - (w / 2 + 0.6)), line_pt(RL, s_root + (w / 2 + 0.6)), LUG_D, chamfer=0.5)
            prov = dict(prov, lug=f'assumed: collar d {LUG_D} x {w + 1.2} on the hinge tube at the arm root')
        if taper:
            prov = dict(prov, taper=f'assumed {taper}: arm narrows to a point on the cup crown (video f306 / photo 231710 look)')
        G.add(pid, {'brass': M}, catalogue_id=cat or pid, kind='arm', provenance=prov)

    rl = lambda s: line_str(RL, s)
    # G pearl arm: leaves the G hinge at s ~290 (photo-observed), runs at r ~33 around to the G pearl riser
    pG = pearls['G']; fG = riser_foot(pG, riser['G']); stG = kit.str_of(fG)[0]
    add_arm('arm_LH_G', [line_pt(RL, 290.5), P(290.8, 245, 34.2), P(291.2, 225, 34.0), P(291.5, 200, 34.6),
                         P(stG[0], stG[1] + 8, stG[2] - 0.3), fG],
            {'start': 'photo-observed: crosses the rod at s ~290 (233433)', 'end': 'pearl G riser foot (photo pearl)',
             'path_r': 'assumed ~33-35 (clears the G cup crown r 27.8, photo)', 'w': f'photo ~{ARM_W}', 't': f'assumed {ARM_T}'},
            cat='arm_LH_G')
    # G cup arm: hinge at s ~278 -> over the cup crown to its centre
    cG = cups['G']; tG = cG['c'] + cG['n'] * 0.5
    add_arm('arm_LH_G_cup', [line_pt(RL, 278.5), P(278.3, 245, 32.5), P(278.0, 228, 30.5), P(277.9, 214, 29.0), tG],
            {'start': 'photo-observed: G cup arm crosses the rod at s ~272-278 (233433 / 233435)',
             'end': 'G cup crown centre (photo)', 'w': f'photo ~{ARM_W}', 't': f'assumed {ARM_T}'}, cat='arm_LH_G',
            taper=(1.0, 0.25))

    # A: pearl arm (s ~306) to the A pearl riser, cup arm (s ~310.5) to the cup centre (233435: two bars)
    pA = pearls['A']; fA = riser_foot(pA, 2.5); stA = kit.str_of(fA)[0]
    add_arm('arm_LH_A', [line_pt(RL, 305.5), P(305.8, 245, 33.5), P(306.3, 228, 32.6), P(stA[0], stA[1] + 10, stA[2]), fA],
            {'start': 'photo-observed: A pearl arm crosses the rod at s ~305-306 (233433)',
             'end': 'joins the A pearl riser 2.5 mm under the pearl face (233435: bar meets the bezel top)',
             'w': f'photo ~{ARM_W}', 't': f'assumed {ARM_T}'}, cat='arm_LH_A')
    cA = cups['A']; tA = cA['c'] + cA['n'] * 0.5
    add_arm('arm_LH_A_cup', [line_pt(RL, 310.5), P(310.3, 245, 32.0), P(309.6, 228, 29.6), P(cA['str'][0], 216, 27.0), tA],
            {'start': 'photo-observed: A cup arm crosses at s ~310-312 (233433)', 'end': 'A cup crown centre (photo)',
             'w': f'photo ~{ARM_W}', 't': f'assumed {ARM_T}'}, cat='arm_LH_A', taper=(1.0, 0.25))

    # bis: arm from the bis hinge (s ~318) between the A and B cups to the bis pearl riser
    pb = pearls['bis']; fb = riser_foot(pb, riser['bis']); stb = kit.str_of(fb)[0]
    add_arm('arm_LH_bis_Bb', [line_pt(RL, 318.0), P(318.6, 245, 32.0), P(320.5, 228, 30.4), P(322.6, 210, 30.0),
                              P(stb[0], stb[1] + 8, stb[2] - 0.2), fb],
            {'start': 'assumed: bis hinge s ~318 (between the A sleeve and the post 324.5)',
             'route': 'photo-observed: the bis arm runs over the pad area between the A and B cups (check_top not_present)',
             'end': 'bis pearl riser foot (photo pearl)', 'w': 'assumed 3.0', 't': f'assumed {ARM_T}'}, w=3.0,
            cat='arm_LH_bis_Bb')

    # B: one arm (s ~340) to the B cup crown; the B pearl stands on the crown
    cB = cups['B']; tB = cB['c'] + cB['n'] * 0.5
    add_arm('arm_LH_B', [line_pt(RL, 340.0), P(340.0, 245, 32.6), P(340.0, 228, 30.0), P(cB['str'][0], 214, 27.6), tB],
            {'start': 'photo-observed: B arm crosses the rod at s ~337-341 (233433)', 'end': 'B cup crown centre (photo)',
             'w': f'photo ~{ARM_W}', 't': f'assumed {ARM_T}'}, cat='arm_LH_B', taper=(1.0, 0.35))

    # A pearl riser foot onto the A cup crown (keeps the pearl on its key even if the riser overhangs the cup)
    fA2 = riser_foot(pA, riser['A']); cr = cA['c'] + cA['n'] * 0.3
    stA2 = kit.str_of(fA2)[0]
    G.add('foot_LH_A', {'brass': kit.arm([fA2, cr + 0.5 * (fA2 - cr) , cr], w=4.0, t=1.6)}, catalogue_id='arm_LH_A',
          kind='arm', provenance={'what': 'pearl A riser foot to the A cup crown (photo: pearl stands 6.16 above the '
                                          'cup face)', 'w': 'assumed 4.0', 't': 'assumed 1.6'})

    # absent / not built
    G.parts.append(dict(id='cup_LH_C', catalogue_id='cup_LH_C', kind='cup', materials={}, provenance={},
                        notes='absent: photo 231710 shows no separate C cup (check_top not_present). Not built.'))
    G.parts.append(dict(id='cup_LH_bis_Bb', catalogue_id='cup_LH_bis_Bb', kind='cup', materials={}, provenance={},
                        notes='not built: photo 233433 shows no separate bis cup (bis arm over the pad area).'))

    # ---------------- G# cup (own photo measurement) + its arm from the low rod_top_long sleeve across the cup
    gs = GSHARP_CUP
    n_gs = normal_theta_tilt(gs['dir'], gs['tilt_s'])
    cs_gs = dict(c=P(gs['s'], gs['theta'], gs['r']), str=(gs['s'], gs['theta'], gs['r']), d=gs['d'], n=n_gs,
                 ndir=gs['dir'], tilt_s=gs['tilt_s'])
    parts, chim = build_cup(cs_gs)
    G.add('cup_Gsharp', parts, catalogue_id='cup_Gsharp', kind='cup', provenance={
        'centre_s_theta_r': f"photo (own): {cs_gs['str']} top-face centre; circle fitted to 20 rim picks in 233442 / "
                            f"231727 / 233438 (projected-rim distance, rms {gs['rms_px']} px; leave-one-view-out "
                            's 243.8-244.2, theta 204.8-205.6)',
        'd': f"photo (own) {gs['d']} (top outline; leave-one-view-out 30.0-32.6)",
        'normal': f"photo (own fit) theta_dir {gs['dir']}, tilt_s {gs['tilt_s']} (weak: +-8 deg)",
        'h': f'assumed {CUP_H} (as the other LH cups)', 'profile': 'kit.cup assumed proportions'},
        notes='photo 233442 / 231727 / 233438: a third cup between the RH F# cup (s 200.8) and the LH G cup (s 277.9)')
    G.add('chimney_Gsharp', {'brass': chim}, catalogue_id='cup_Gsharp', kind='chimney', provenance={
        'axis': 'cup normal through the cup centre (photo, own fit)', 'height': f'assumed: to {CHIMNEY_GAP} below the pad',
        'd': 'assumed: cup d - 2.0'})
    s_b = GSHARP_BLADE_S
    crown = cs_gs['c'] + n_gs * 0.5
    pts = [line_pt(RL, s_b), P(s_b, 248.0, 33.6), P(s_b, 236.0, 31.9), P(s_b, 222.0, 29.2), crown,
           P(s_b - 0.3, 190.0, 28.4), P(s_b - 0.8, 192.0, 34.0), P(s_b - 1.4, 194.0, 39.5), P(242.2, 196.2, 42.9)]
    add_arm('arm_Gsharp_cup', pts, {
        'start': 'photo-observed: the thick low sleeve on rod_top_long (231727, s ~200-268) has an arm toward this cup',
        's': f'photo-observed {s_b}: the tall blade crosses the cup over its centre in 233442 / 231727 / 233438 '
             '(projected s ticks: s 243-247)',
        'route': 'photo-observed: hinge -> over the cup crown -> down past the cup\'s low edge toward the T-rod bundle '
                 'where the G# touch lever (palm_octave_top gsharp_lever) bears on it; waypoint r assumed (clear the '
                 'cup rim at r ~30.5); foot tip (242.2, 196.2, 42.9) assumed just under the photo lever left end', 'w': f'photo ~{ARM_W}', 't': f'assumed {ARM_T}'}, cat='cup_Gsharp')
    return G.save()


if __name__ == '__main__':
    doc = build()
    print(json.dumps(doc['materials'], indent=1))
