"""Group builder: thumb_strap (RH thumb-rest plate, thumb hook, plate screw, strap ring + lug foot, back post s~302).

    cd cad && .venv/bin/python tools/emeo_detailed/groups/build_thumb_strap.py [--dump <dir>]

OWNER PRIORITY: a bell connector attaches to the thumb hook later, so the hook and plate use the owner's ruler
values and the checked photo triangulations wherever they exist.

Provenance: every number below is labelled measured | photo | video | assumed. Sources:
  measured  components/emeo_model.yaml (owner ruler, 2026-11-29), via build/emeo_scan/own/catalogue.json
  photo     photomeasure/check_hook, check_guard values_checked.json; own triangulations with kit.pm_own()
            made for this group (listed in PHOTO_OWN below, with photos, pixels and residuals)
  video     transplant/spec/emeo_keys.json (built from the yaml, the video and the recon; not from YAS)
  assumed   generic sax-craft proportions (reason given)
No YAS-280-derived geometry was loaded, sampled, traced or fitted to.

Outputs build/emeo_scan/own/groups/thumb_strap/{brass,black}.stl (global frame) + parts.json.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import manifold3d as m3d
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kit  # noqa

GROUP = 'thumb_strap'
CAT = {e['id']: e for e in kit.data('own/catalogue.json')['parts'] if e['group'] == GROUP}


def ph(pid, key):
    """raw photo record of a catalogue entry."""
    return CAT[pid]['sources']['photo'][key]


# ------------------------------------------------------------------------------------------------ own photo measurements
# Made for this group with kit.pm_own() (refined registration, own-body occluder). See the provenance in parts.json.
PHOTO_OWN = {
    'back_post_ball': dict(
        value=[301.9, 8.9, 27.45], unc='s 0.6 / theta 1.5 deg / r 0.6',
        method='triangulated ball-centre picks in 5 BA photos: 233453 (1905,1432), 233520 (2203,1033), '
               '231555 (2655,995), 231803 (1478,1213), 233319 (2575,812); rms 6.2 px (ball-centre picks on a '
               'specular ball); leave-one-out s 301.7-302.1, theta 8.7-9.2, r 27.3-27.8'),
    'hook_profile': dict(
        value='upright straight to rho 41, bend R 7 (centreline) turning 70 deg, straight tongue to the photo tip',
        unc='bend start +-1.5 mm, R +-2 mm',
        method='own outline overlays (model silhouette projected into full-res photos, zoom 4) on the profile '
               'views 231820, 231648, 231624 and the other-side views 231744, 231741: the curl rises to the tip '
               '(the tip is the top of the hook); a bend tangent at r 43 put the outer corner ~1-2 mm outside the '
               'photo outline. Keeps the photo record "thumb face straight over r 34-42" (deviation 0.09 mm at r 42)'),
    'hook_stem_width': dict(
        value='stem 10 (root) -> 7.5 (rho 35) -> 17 (spoon, rho 45); stem along the +theta edge',
        unc='+-1.5 mm',
        method='shaded-model vs photo comparisons 231808, 233334, 233520 (narrow stem ~6.6-7.5 mm, wide round '
               'spoon on top; the stem edge runs straight into the spoon edge on the same side in all three)'),
}


# ------------------------------------------------------------------------------------------------ helpers
def sheet(centre, tangent, normal, lateral, width, thick, sag, n_u=28, n_side=7, offset=None):
    """watertight curved strap ('sheet') along a centreline.
    centre/tangent/normal: (K,3); lateral (3,) or (K,3); width/thick/sag: (K,).
    The mid-surface across is C + u*L + sag*(2u/w)^2 * N (edges lifted toward +N: concave on the +N side).
    Section ring: top face (+N, u -> +), round side, bottom face (u -> -), round side."""
    K = len(centre)
    L = np.broadcast_to(np.asarray(lateral, float), (K, 3))
    rings = []
    a = np.linspace(-np.pi / 2, np.pi / 2, n_u)
    uu = np.sin(a)                                    # -1..1, dense at the edges
    for k in range(K):
        N, Lk = normal[k], L[k]
        C = centre[k] + (0.0 if offset is None else offset[k]) * Lk
        hw, ht, sg = 0.5 * width[k], 0.5 * thick[k], sag[k]
        hw_core = max(hw - ht, 1e-3)                  # flat part; the side is a half-round of radius ht
        pts = []
        def mid(u):
            return C + u * Lk + sg * (u / max(hw, 1e-6)) ** 2 * N
        for u in uu * hw_core:                        # top (+N), u increasing
            pts.append(mid(u) + ht * N)
        for j in range(1, n_side):                    # side at +u
            b = np.pi / 2 - j * np.pi / n_side
            pts.append(mid(hw_core) + ht * (math.sin(b) * N + math.cos(b) * Lk))
        for u in uu[::-1] * hw_core:                  # bottom (-N), u decreasing
            pts.append(mid(u) - ht * N)
        for j in range(1, n_side):                    # side at -u
            b = -np.pi / 2 + j * np.pi / n_side
            pts.append(mid(-hw_core) + ht * (math.sin(b) * N - math.cos(b) * Lk))
        rings.append(np.array(pts))
    R = np.array(rings)
    V, F = kit._closed_rings(R)
    return kit.from_mesh(V, F)


def plane_path(pts_sr, theta):
    """(s, rho) points in the half-plane at theta -> tube xyz."""
    P = np.asarray(pts_sr, float)
    return np.c_[P[:, 0], np.zeros(len(P)), np.zeros(len(P))] + P[:, 1:2] * kit.radial(theta)[None]


def resample(P, step):
    L = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    t = np.linspace(0, L[-1], max(2, int(L[-1] / step) + 1))
    return np.c_[[np.interp(t, L, P[:, j]) for j in range(P.shape[1])]].T, t


# ------------------------------------------------------------------------------------------------ parameters
P = {}
# --- plate (bullet shape, flat across, tangent to the tube at theta_c)
P['plate_theta'] = 19.6       # photo 19.6 +-0.8 (check_hook plate_theta_centre)
P['plate_tip_s'] = 97.0       # measured 97 (owner ruler; photo 96.7 +-0.5)
P['plate_w'] = 18.0           # photo 18.0 +-1.0 (3D distance of the edge lines); edges theta 0.0 / 39.1 (photo)
P['plate_rim_r'] = 26.8       # photo 26.8 +-1.0 (r of the visible top edge line, s 125-132)
P['plate_end_s'] = 141.0      # photo: edges seen up to s 135-137, 'about 140, under the strap root'; video 141
P['plate_t'] = 1.8            # assumed: top sheet thickness (standoff and thickness not separable in the photos)
P['plate_end_r'] = 3.0        # assumed: corner round at the +s end (hidden under the strap root)
# top plane distance from the axis: the edge line (half width 9 at the top plane) sits at r 26.8
P['plate_top'] = math.sqrt(P['plate_rim_r'] ** 2 - (P['plate_w'] / 2) ** 2)   # 25.24 (photo tip r 25.1 +-0.5 agrees)
# --- hook (strap), in the (s, rho) half-plane at theta 20
P['hook_theta'] = 20.0        # photo 20.0 +-1.5
P['hook_face_s'] = 138.5      # measured 138.5 (owner ruler 138 (139); photo 138.0 +-0.8)
P['hook_t'] = 2.2             # photo 2.2 +-0.3 (strap thickness)
P['hook_straight_top'] = 41.0  # photo: thumb-face edge straight (s const +-0.1) over r 34-42; the bend starts ~41 (profile fit 231820/231648)
P['hook_tip_s'] = 130.9       # photo 130.9 +-0.6 (curl tip, -s extreme of the outline)
P['hook_tip_r'] = 48.8        # photo 48.8 +-1.0
P['hook_w'] = 17.0            # photo 17.0 +-1.5 (claim, plausible vs the plate edges)
P['hook_root_R'] = 3.5        # video: '~4 mm radius bend' at the root (centreline 3.5 = inner ~2.4)
P['hook_sag'] = 1.0           # assumed: thumb-face concavity across the strap (photo 235120 shows curled edges)
P['hook_waist_w'] = 7.5       # stem waist width: photo overlay fit (231808, 233334, 233520 all ~6.6-7.5 mm)
P['hook_waist_rho'] = 35.0
# width control points (rho from the axis -> width): narrow stem rising off the plate, spoon from rho ~39
P['hook_w_ctrl'] = [(24.0, 10.0), (30.0, 8.3), (35.0, 7.5), (39.0, 10.5), (43.0, 15.5), (45.0, 17.0)]
P['hook_sag_spoon'] = 2.0     # assumed/photo look: the spoon is strongly dished (233520, 235120)
P['hook_waist_side'] = 1.0     # stem runs along the +theta (1) / -theta (-1) edge (photo overlay)
P['hook_bend_R'] = 7.0         # photo-fit (profile 231820/231648/231624 overlays): centreline bend radius upright -> tongue
P['hook_tongue_up'] = 20.0     # photo-fit: tongue rises toward -s at ~20 deg (231820 profile: the tip is the top)
# --- screw (hidden under paper band A)
P['screw_s'] = 114.0          # assumed: video 120-121 minus the ~6 mm video-vs-photo s offset near the hook
P['screw_d'] = 10.5           # video 10.5 (spec screw head_d; param disc 11.18)
P['screw_top_r'] = 29.7       # video 29.7-30.0
# --- strap ring
P['ring_s'] = 253.0           # photo 253.0 +-0.4
P['ring_top_r'] = 34.2        # photo 34.2 +-0.5
P['ring_d'] = 15.6            # photo 15.6 +-0.3
P['ring_wire'] = 2.8          # photo 2.8 +-0.2
P['ring_theta'] = 20.0        # photo ~20 +-5 (orientation: plane contains the axis and the radial)
P['foot_len'] = 15.0          # photo look (shaded comparisons), +-2
P['foot_w'] = 5.6             # photo look (shaded comparisons), +-1.5
P['foot_t'] = 1.3             # photo look: raised lens foot (233520/231808); assumed value
P['lug_len'] = 7.0            # assumed: the lug hump that holds the ring wire
P['lug_h'] = 2.4              # assumed
# --- back post (s ~302, theta ~9)
P['bp_ball'] = 5.0            # photo-fit: shaded overlays 233453/233520/231803 (ball ~52 px at ~0.1 mm/px; kit 4.6 was ~10 % small)
P['bp_d'] = 3.2               # assumed (kit post shaft)


def hook_centreline(p):
    """(s, rho) centreline of the hook strap and the arc-length positions of its segments."""
    sc = p['hook_face_s'] + p['hook_t'] / 2                 # upright centre plane s
    rho0 = p['plate_top'] - p['hook_t'] / 2                # root runs inside the plate top sheet
    Rb = p['hook_root_R']
    pts = []
    for x in np.linspace(sc - Rb - 6.0, sc - Rb, 7)[:-1]:   # buried run along the plate
        pts.append((x, rho0))
    for f in np.linspace(0, np.pi / 2, 16)[:-1]:            # root bend
        pts.append((sc - Rb + Rb * math.sin(f), rho0 + Rb - Rb * math.cos(f)))
    for y in np.linspace(rho0 + Rb, p['hook_straight_top'], 12)[:-1]:
        pts.append((sc, y))
    # top: bend of radius R from the vertical upright (at straight_top) turning toward -s by phi = 90 - alpha,
    # then a straight tongue rising at alpha toward the photo tip (the tip outline point is the -s extreme of the
    # rounded end, so the centreline end sits ~0.3 mm inside it).
    R = p['hook_bend_R']; al = math.radians(p['hook_tongue_up']); phi = math.pi / 2 - al
    y0 = p['hook_straight_top']
    for f in np.linspace(0, phi, 24):
        pts.append((sc - R + R * math.cos(f), y0 + R * math.sin(f)))
    e = np.array([sc - R + R * math.cos(phi), y0 + R * math.sin(phi)])
    tip = np.array([p['hook_tip_s'] + 0.3, p['hook_tip_r']])
    d = tip - e; Ls = float(np.linalg.norm(d))
    for f in np.linspace(0, 1, 16)[1:]:
        pts.append(tuple(e + f * d))
    Rt = R
    return np.array(pts), sc, rho0, Rt, phi


def build_hook(p):
    pts, sc, rho0, Rt, phi = hook_centreline(p)
    th = p['hook_theta']
    C3 = plane_path(pts, th)
    C3, t = resample(C3, 0.35)
    sr = kit.str_of(C3)
    s_, rho_ = sr[:, 0], sr[:, 2]
    T = np.gradient(C3, axis=0); T /= np.linalg.norm(T, axis=1, keepdims=True)
    Lat = kit.tangential(th)
    N = np.cross(Lat, T)                                    # in the s-rho plane, 90 deg from T
    # orient N toward the thumb side (-s) on the upright
    k_up = np.argmin(np.abs(rho_ - 38.0))
    if N[k_up, 0] > 0:
        N = -N
    K = len(C3)
    # width: root = plate width, waist on the stem, full width at the top, D-shaped curl end (plan semicircle)
    w = np.full(K, p['hook_w'])
    on_root = rho_ < rho0 + p['hook_root_R'] + 0.5
    stem = ~on_root & (rho_ <= p['hook_straight_top'] + 0.01) & (np.abs(s_ - sc) < 0.2)
    rr = np.clip((rho_ - (rho0 + p['hook_root_R'])) / max(p['hook_straight_top'] - rho0 - p['hook_root_R'], 1), 0, 1)
    # smooth width law along the stem: plate width at the root -> waist -> hook width at the top
    from scipy.interpolate import PchipInterpolator
    cw = np.array(p['hook_w_ctrl'], float)
    wf = PchipInterpolator(cw[:, 0], cw[:, 1], extrapolate=False)
    w = np.nan_to_num(wf(np.clip(rho_, cw[0, 0], cw[-1, 0])), nan=cw[-1, 1])
    w_stem = w.copy()
    curl = (np.arange(K) > np.where(stem)[0].max())
    Rp = sc - p['hook_tip_s'] - 0.3                          # plan radius of the D (to the tip centre point)
    dd = np.clip(sc - s_, 0, None)
    Dw = 2 * np.sqrt(np.clip(Rp ** 2 - dd ** 2, 0, None)) * (p['hook_w'] / (2 * Rp))
    w = np.where(curl, np.minimum(w, Dw), w)
    w = np.maximum(w, 1.2)
    # stem runs along one edge: shift the centre so that edge stays straight (offset 0 where the width is full)
    # (uses the stem width law, not the D clip, so the offset is continuous into the curl and 0 on the spoon)
    off = p['hook_waist_side'] * (p['hook_w'] - w_stem) / 2
    # the end: stop where the D closes (width ~1.2), drop the rest
    keep = np.ones(K, bool)
    idx_end = np.where(curl & (Dw < 1.2))[0]
    if len(idx_end):
        keep[idx_end[0] + 1:] = False
    thick = np.full(K, p['hook_t'])
    sag = np.where(on_root, 0.0, p['hook_sag'] * np.clip((rho_ - rho0 - p['hook_root_R']) / 4.0, 0, 1))
    spoon = np.clip((w - cw[:, 1].min()) / (p['hook_w'] - cw[:, 1].min()), 0, 1)
    sag = sag + (p['hook_sag_spoon'] - p['hook_sag']) * spoon * (~on_root)
    M = sheet(C3[keep], T[keep], N[keep], Lat, w[keep], thick[keep], sag[keep], offset=off[keep])
    info = dict(sc=sc, rho0=rho0, Rt=Rt, phi_deg=math.degrees(phi), top_rho_outer=p['hook_straight_top'] + Rt + p['hook_t'] / 2,
                end=kit.str_of(C3[keep][-1:])[0].round(2).tolist())
    return M, info


def build_plate(p):
    """bullet plate: semicircular nose (radius w/2) at the tip, parallel sides, rounded +s end; flat across,
    tangent plane at plate_top from the axis; a saddle (inset 1.0, assumed) fills down into the tube."""
    hw = p['plate_w'] / 2
    s_nose_c = p['plate_tip_s'] + hw
    nose = [(s_nose_c - hw * math.cos(a), -hw * math.sin(a)) for a in np.linspace(-np.pi / 2, np.pi / 2, 41)]
    # nose: a=-pi/2 -> (s_nose_c, +hw); a=0 -> tip; a=pi/2 -> (s_nose_c, -hw)
    e, r = p['plate_end_s'], p['plate_end_r']
    tail = [(e - r + r * math.sin(a), -hw + r - r * math.cos(a)) for a in np.linspace(0, np.pi / 2, 9)]
    tail += [(e - r + r * math.cos(a), hw - r + r * math.sin(a)) for a in np.linspace(0, np.pi / 2, 9)]
    outline = np.array(nose + tail)
    T = kit.frame([0, 0, 0], kit.radial(p['plate_theta']), kit.AXIS)
    top = kit.extrude(outline, p['plate_t'], round_top=0.7, round_bottom=0.25, corner_r=0.75)
    top = top.translate([0, 0, p['plate_top'] - p['plate_t']])
    from shapely.geometry import Polygon
    inset = Polygon(outline).buffer(-1.0, join_style=1)
    saddle_ol = np.asarray(inset.exterior.coords)[:-1]
    z0 = 18.5
    saddle = kit.extrude(saddle_ol, p['plate_top'] - p['plate_t'] + 0.3 - z0).translate([0, 0, z0])
    M = kit.place(kit.union([top, saddle]), T)
    return M


def build_screw(p):
    """domed slotted screw head on the plate (hidden under band A in every photo)."""
    R = p['screw_d'] / 2
    H = p['screw_top_r'] - p['plate_top']
    prof = [(0, -0.4), (R, -0.4), (R, 0.25)]
    for a in np.linspace(0, np.pi / 2, 20)[1:]:
        prof.append((R * math.cos(a) if a < np.pi / 2 else 0.0, 0.25 + (H - 0.25) * math.sin(a)))
    prof[-1] = (0, H)
    prof = [(max(x, 0), z) for x, z in prof]
    head = kit.revolve(prof, kit.SEG_CUP)
    slot = kit.box([0, 0, H], [2 * R + 2, 1.0, 2.0])          # assumed slot 1.0 wide x 1.0 deep, along theta
    head = head - kit.place(slot, kit.frame([0, 0, 0], [0, 0, 1], [0, 1, 0]))
    T = kit.frame(kit.tube_pt(p['screw_s'], p['plate_theta'], 0) + kit.radial(p['plate_theta']) * p['plate_top'],
                  kit.radial(p['plate_theta']), kit.AXIS)
    return kit.place(head, T)


def build_ring(p):
    s, th = p['ring_s'], p['ring_theta']
    c = kit.tube_pt(s, th, p['ring_top_r'] - p['ring_d'] / 2)
    ring = kit.strap_ring(c, kit.tangential(th), p['ring_d'], p['ring_wire'])
    # lens-shaped foot soldered to the tube, long along s
    L, W = p['foot_len'], p['foot_w']
    xs = np.linspace(-L / 2, L / 2, 61)
    half = (W / 2) * np.sqrt(np.clip(1 - (2 * xs / L) ** 2, 0, 1)) ** 0.85
    ol = np.r_[np.c_[xs, -half], np.c_[xs[::-1], half[::-1]]]
    ol = ol[np.r_[True, np.linalg.norm(np.diff(ol, axis=0), axis=1) > 1e-6]]
    r0 = float(kit.rtube(s)) - 0.4
    foot = kit.extrude(ol, p['foot_t'] + 0.4, round_top=0.35, corner_r=0.4)
    foot = kit.bend_to_tube(foot, s, th, r0)
    # lug hump: half-ellipsoid around the ring wire bottom
    lug = m3d.Manifold.sphere(1.0, 48).scale([p['lug_len'] / 2, 1.55, p['lug_h']])
    lug = kit.place(lug, kit.frame_tube(s, th, float(kit.rtube(s)) + 0.1))
    return kit.union([ring, foot, lug])


def build_back_post(p):
    s, th, r = PHOTO_OWN['back_post_ball']['value']
    return kit.post(s, th, r, d=p['bp_d'], ball=p['bp_ball'])


def build(dump=None):
    import os
    p = dict(P)
    p.update(json.loads(os.environ.get('TS_P', '{}')))   # experiment overrides (not used for the delivered build)
    if 'plate_rim_r' in p or 'plate_w' in p:
        p['plate_top'] = math.sqrt(p['plate_rim_r'] ** 2 - (p['plate_w'] / 2) ** 2)
    G = kit.Group(GROUP)
    plate = build_plate(p)
    hook, hinfo = build_hook(p)
    screw = build_screw(p)
    ring = build_ring(p)
    bpost = build_back_post(p)

    G.add('thumb_rest_plate', {'brass': plate}, catalogue_id='thumb_rest_plate', kind='plate', provenance={
        'tip_s': 'measured 97.0 (owner ruler; photo 96.7 +-0.5)',
        'theta_centre': 'photo 19.6 +-0.8 (check_hook plate_theta_centre)',
        'width': 'photo 18.0 +-1.0 (check_hook plate_width; edges theta 0.0 / 39.1 photo)',
        'top_plane': f"derived: sqrt(26.8^2 - 9^2) = {p['plate_top']:.2f} from photo rim r 26.8 +-1.0 and width 18.0; "
                     'photo tip r 25.1 +-0.5 agrees',
        'outline': 'bullet: semicircular nose r 9 (= half width; photo edges reach theta 0/39.1 from s ~106, tip 96.7) '
                   '+ parallel sides; shape label from the task (photo 231555/235120 views)',
        'end_s': 'photo ~140 (edges seen to s 135-137, end under the strap root), video 141',
        'thickness': 'assumed 1.8 top sheet on a saddle inset 1.0 that fills down into the tube (standoff and '
                     'thickness not separable in the photos)',
        'edge_rounds': 'assumed 0.7 top / 0.25 bottom'})
    G.add('thumb_hook', {'brass': hook}, catalogue_id='thumb_hook', kind='hook', provenance={
        'thumb_face_s': 'measured 138.5 (owner ruler 138 (139); photo 138.0 +-0.8)',
        'thickness': 'photo 2.2 +-0.3 (back face 140.7 here vs photo 140.2 +-0.8)',
        'theta': 'photo 20.0 +-1.5',
        'straight_upright': 'photo r 33.5-43.0 straight (edge s constant +-0.1 over r 34-42)',
        'tip': 'photo 130.9 +-0.6 / r 48.8 +-1.0 (owner 134-135 unresolved; the photo value is used, as in the yaml)',
        'width': 'photo 17.0 +-1.5 at the top (top-view overlay 231555 matches the D within ~0.3 mm); stem '
                 'width law ' + json.dumps(p['hook_w_ctrl']) + ': photo (own) ' + json.dumps(PHOTO_OWN['hook_stem_width']),
        'bend_and_tongue': 'photo (own) ' + json.dumps(PHOTO_OWN['hook_profile']),
        'plan_D': 'tongue width follows a plan semicircle about the upright (spec: D plan shape, video) reaching the '
                  'photo tip s 130.9',
        'root_bend': 'video: ~4 mm radius bend at the plate end (centreline R 3.5)',
        'concavity': f"assumed {p['hook_sag']} mm across the stem, {p['hook_sag_spoon']} mm on the spoon (not measured; "
                     'dished spoon visible in 233520 / 235120)',
        'video_note': 'the video masks prefer the hook ~2.5 mm higher in s (region IoU_v 0.848 vs 0.841); measured/photo '
                      'values win (owner ruler 138-139), so it is not moved'},
        notes=f'hook geometry summary {hinfo}')
    G.add('thumb_rest_screw', {'brass': screw}, catalogue_id='thumb_rest_screw', kind='screw', provenance={
        's': 'assumed 114 (video spec 120-121 minus the ~6 mm video s offset at the hook; photo: under band A)',
        'theta': 'photo plate centre 19.6 (video 22)',
        'head_d': 'video 10.5 (spec screw head_d)',
        'top_r': 'video 29.7 (param disc)',
        'slot': 'video: straight slot along theta; width/depth assumed 1.0'})
    G.add('strap_ring', {'brass': ring}, catalogue_id='strap_ring', kind='strap_ring', provenance={
        's': 'photo 253.0 +-0.4', 'top_r': 'photo 34.2 +-0.5', 'd_out': 'photo 15.6 +-0.3', 'wire': 'photo 2.8 +-0.2',
        'theta': 'photo ~20 +-5 (upright; plane contains the axis and the radial)',
        'foot': f"lens-shaped foot {p['foot_len']} x {p['foot_w']} +-2 mm (photo look: shaded-model comparisons 233520/231808/231758/233524, not triangulated), thickness assumed {p['foot_t']}",
        'lug': f"assumed hump {p['lug_len']} long x {p['lug_h']} high around the ring wire (seen in 233520/231808, not measured)"},
        notes='includes the strap_lug catalogue entry (foot + lug); ring bottom (r 18.6) sinks into the lug as in the photo flag')
    # back_post_s306 is NOT built here any more: it is the upper hinge post of side_keys_guards' side C seesaw key
    # (same ball, s ~301-302 / theta 9-11). side_keys_guards builds it at our triangulation (PHOTO_OWN['back_post_ball']).
    doc = G.save()
    doc['not_built'] = {'back_post_s306': 'built by side_keys_guards as the side C upper hinge post (E_ub_post_top), '
                        'using this group\'s 5-view triangulation ' + json.dumps(PHOTO_OWN['back_post_ball'])}
    (G.out / 'parts.json').write_text(json.dumps(doc, indent=1, default=float))
    if dump:
        import trimesh
        Path(dump).mkdir(parents=True, exist_ok=True)
        for nm, M in dict(plate=plate, hook=hook, screw=screw, ring=ring, bpost=bpost).items():
            kit.to_trimesh(M).export(str(Path(dump) / f'{nm}_tube.stl'))
    return doc, hinfo


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--dump', default=None, help='also write tube-frame STLs per part here')
    a = ap.parse_args()
    doc, hinfo = build(a.dump)
    print(json.dumps(doc['materials'], indent=1))
    print(hinfo)
    for pt in doc['parts']:
        print(pt['id'], {m: (v['status'], v['watertight'], v['volume_mm3'], v['n_components']) for m, v in pt['materials'].items()})
