"""Build the keywork part catalogue build/emeo_scan/own/catalogue.json from the ALLOWED sources only:

  * components/emeo_model.yaml (measured + photo + video + assumed values, resolved by emeo_model.Ctx with the
    measured > photo > video > assumed precedence; per-field source log),
  * build/emeo_scan/photomeasure/check_*/values_checked.json (photo, checked),
  * build/emeo_scan/photomeasure/update/measurements_for_yaml.json (photo rows incl. photo_unmapped),
  * build/emeo_scan/transplant/spec/emeo_keys.json (video / recon spec of the EMEO, built without YAS),
  * the part NAMES of placements_all.json (text only, to make sure nothing is forgotten; no transforms read).

    cd cad && .venv/bin/python tools/emeo_detailed/catalogue.py

Each entry: id, group, kind, name, status (build | uncertain | absent), materials, best (anchors / sizes with their
source label), region (tube points + radius for the evaluation proxies), sources (yaml resolved values and source log,
yaml photo_data, photo rows, raw photo records, spec element), ref_names (reference part names covered), notes.
Coordinates: tube frame (s mm from the gold ring start, theta deg, r mm), real mm.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kit  # noqa

SCAN = kit.SCAN
PM = SCAN / 'photomeasure'
OUT = kit.OWN / 'catalogue.json'
GROUPS = ('bottom', 'rh_stack', 'lh_stack', 'palm_octave_top', 'side_keys_guards', 'thumb_strap')


def jsonable(x):
    if isinstance(x, dict):
        return {str(k): jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [jsonable(v) for v in x]
    if isinstance(x, np.ndarray):
        return jsonable(x.tolist())
    if isinstance(x, (np.floating, float)):
        return round(float(x), 3)
    if isinstance(x, (np.integer,)):
        return int(x)
    return x


# ------------------------------------------------------------------------------------------------ sources
def _load_photo():
    out = {}
    for f in sorted(PM.glob('check_*/values_checked.json')):
        out[f.parent.name] = json.loads(f.read_text())
    return out


PHOTO = _load_photo()
SPEC = json.loads((SCAN / 'transplant/spec/emeo_keys.json').read_text())['elements']
ROWS = json.loads((PM / 'update/measurements_for_yaml.json').read_text())['rows']
TK = kit.tk()
EM = TK.EM
YAML = TK.P
CTX = EM.Ctx(YAML, TK.K_SCALE)
for _e in YAML['features']:
    if not _e.get('skip'):
        EM.build_feature(_e, CTX)
for _p in YAML.get('posts', []) or []:
    EM.build_post(_p['id'], CTX)
UNMAPPED = YAML.get('photo_unmapped', []) or []


def photo(path):
    """'check_x/key[/sub]' -> raw record (list items matched by their 'name')."""
    parts = path.split('/')
    x = PHOTO[parts[0]]; rest = parts[1:]
    while rest:                         # keys may contain '/': take the longest matching prefix
        for j in range(len(rest), 0, -1):
            k = '/'.join(rest[:j])
            if isinstance(x, list):
                hit = next((i for i in x if i.get('name') == k), None)
            else:
                hit = x.get(k)
            if hit is not None:
                x, rest = hit, rest[j:]
                break
        else:
            raise KeyError(path)
    return x


def yaml_info(fid):
    e = CTX.feat.get(fid) or CTX.posts.get(fid)
    if e is None:
        raise KeyError(fid)
    return dict(id=fid, resolved=CTX.res.get(fid), source_log=CTX.log.get(fid, {}), confidence=e.get('confidence'),
                photo_data=e.get('photo_data'), note=e.get('note'),
                photo_rows=[{k: r.get(k) for k in ('field', 'value_real_mm', 'value', 'unc', 'status', 'note', 'source')}
                            for r in ROWS if r.get('yaml_id') == fid])


def unmapped(sub):
    return [u for u in UNMAPPED if sub in str(u.get('what'))]


def src_of(log, key):
    v = log.get(key)
    return 'default (assumed)' if v is None else v


def _spatula_best(sub):
    """best values of a side-key spatula from its photo_unmapped row: s_start, s_end, width and the two edges."""
    u = unmapped(sub)
    if not u:
        return {}
    u = u[0]; v = u['value']; note = json.loads(u.get('note') or '{}')
    ed = note.get('edges') or {'high': note.get('high_theta_edge'), 'low': note.get('low_theta_edge')}
    s0, s1 = float(v[0]), float(v[1]); sm = 0.5 * (s0 + s1)
    hi, lo = ed['high'], ed['low']
    return dict(s_start=V(s0, 'photo', u['unc']), s_end=V(s1, 'photo'), width=V(float(v[2]), 'photo'),
                edge_high=[P(s0, hi['theta'], hi['r'], 'photo'), P(s1, hi['theta'], hi['r'], 'photo')],
                edge_low=[P(s0, lo['theta'], lo['r'], 'photo'), P(s1, lo['theta'], lo['r'], 'photo')],
                anchor=P(sm, 0.5 * (hi['theta'] + lo['theta']), 0.5 * (hi['r'] + lo['r']), 'photo (mid of the edges)'))


# ------------------------------------------------------------------------------------------------ entries
CAT = []


def E(pid, group, kind, name, yaml=None, spec=None, photos=(), unm=(), ref=(), mats=('brass',), status='build',
      best=None, region=None, notes=''):
    assert group in GROUPS, group
    CAT.append(dict(id=pid, group=group, kind=kind, name=name, yaml=yaml, spec=spec, photos=list(photos),
                    unm=list(unm), ref_names=list(ref), materials=list(mats), status=status, best=best or {},
                    region=region, notes=notes))


def P(s, th, r, src, unc=None, note=None):
    d = dict(s=s, theta=th, r=r, source=src)
    if unc is not None:
        d['unc'] = unc
    if note:
        d['note'] = note
    return d


def V(v, src, unc=None, note=None):
    d = dict(value=v, source=src)
    if unc is not None:
        d['unc'] = unc
    if note:
        d['note'] = note
    return d


# ---- bottom ---------------------------------------------------------------------------------------
E('cup_low_C', 'bottom', 'cup', 'low C cup (largest, front at the bottom end)', yaml='cup_bc1', spec='cup_low_C',
  photos=['check_bottom/lowC_cup_diameter', 'check_bottom/lowC_cup_centre', 'check_bottom/lowC_cup_normal_theta',
          'check_bottom/lowC_cup_wall_height'], ref=['cup_low_C'], mats=('brass', 'black'))
E('chimney_low_C', 'bottom', 'chimney', 'tone-hole chimney under the low C cup (visual only; EMEO has no tone holes '
  'but shows the cup on a raised collar)', spec='cup_low_C', ref=['cup_low_C__chimney'], status='uncertain',
  notes='height/diameter not measured; derive from the cup underside (yaml back point) down to the tube; assumed')
E('tab_low_C', 'bottom', 'tab', 'low C cup foot / bumper tab over the bottom ring', yaml='tab_bc1', spec='tab_low_C',
  photos=['check_bottom/lowC_tab_outer_face'], ref=['tab_low_C'])
E('cup_low_Eb', 'bottom', 'cup', 'low Eb cup (back, bottom end)', yaml='cup_p1', spec='cup_low_Eb',
  photos=['check_bottom/lowEb_tab_bracket_theta29'], ref=['cup_low_Eb'], mats=('brass', 'black'))
E('chimney_low_Eb', 'bottom', 'chimney', 'collar under the low Eb cup', spec='cup_low_Eb', ref=['cup_low_Eb__chimney'],
  status='uncertain', notes='assumed, as chimney_low_C')
E('rh_pinky_touch_A', 'bottom', 'touch_plate', 'RH pinky table plate A (low C / low Eb touch, lower-theta plate)',
  yaml='spatula_low', spec='touch_rh_pinky_table',
  photos=['check_bottom/rh_pinky_table_topology', 'check_bottom/rh_pinky_table_extent',
          'check_bottom/rh_pinky_table_inner_corners', 'check_bottom/rh_pinky_table_face_height'],
  ref=['touch_rh_pinky_table'],
  best=dict(extent_s=V([55.9, 93.5], 'photo', 1.0), theta_centre=V(269, 'photo', 2),
            inner_tip=P(69.66, 254.46, 46.83, 'photo'), face_height=V('|y| = 45.5 - 0.187 (s - 75)', 'photo', 1.5)),
  notes='two separate plates, each with its own black roller (photo topology); yaml spatula_low is one box stand-in')
E('rh_pinky_touch_B', 'bottom', 'touch_plate', 'RH pinky table plate B', yaml='spatula_low',
  photos=['check_bottom/rh_pinky_table_inner_corners', 'check_bottom/rh_pinky_table_face_height'],
  ref=['touch_rh_pinky_table'],
  best=dict(inner_tip=P(72.86, 254.05, 45.81, 'photo'), face_height=V('|y| = 45.8', 'photo', 1.5)))
E('rh_pinky_rollers', 'bottom', 'roller', 'two black rollers between the RH pinky plates', yaml='spatula_low',
  photos=['check_bottom/rh_pinky_rollers'], ref=['touch_rh_pinky_table__rollers'], mats=('black', 'brass'),
  best=dict(s_range=V([68, 80], 'photo (indicative, not checked)'), length=V([14, 16], 'photo (indicative)')),
  status='uncertain')
E('arm_rh_pinky_table', 'bottom', 'arm', 'RH pinky table arms to the rod_c hinge', yaml='spatula_low_arm',
  spec='arm_rh_pinky_table', ref=['arm_rh_pinky_table'])
E('sleeve_rod_c_low', 'bottom', 'hinge_tube', 'hinge sleeve of the low C / low Eb / pinky table keys on rod_c',
  yaml='rod_c', ref=['arm_rh_pinky_table__sleeve_rod_c'],
  notes='sleeve span along rod_c: not measured; choose between the rod_c posts (p_c1 .. p_c2), assumed')
for nm, y, sp, ph, ref in (('Bb', 'cup_low1', 'cup_left_low_Bb', 'low_Bb', 'cup_left_low_Bb'),
                           ('B', 'cup_low2', 'cup_left_low_B', 'low_B', 'cup_left_low_B'),
                           ('Csharp', 'cup_low3', 'cup_left_low_Csharp', 'low_Csharp', 'cup_left_low_Csharp')):
    od = {'Bb': 'd_outer Bb', 'B': 'd_outer B', 'Csharp': 'd_outer C#'}[nm]
    E(f'cup_low_{nm}', 'bottom', 'cup', f'left low {nm} cup (open-standing, brown pad)', yaml=y, spec=sp,
      photos=[f'check_lowcups/values/{ph}.s', f'check_lowcups/values/{ph}.theta', f'check_lowcups/values/{ph}.r_top',
              f'check_lowcups/values/{od}', 'check_lowcups/values/height_top_above_tube (Bb/B/C#)',
              'check_lowcups/values/tilt along s'] + (['check_lowcups/values/normal tilt (phi) Bb/B'] if nm != 'Csharp'
                                                       else ['check_lowcups/values/normal C#']),
      ref=[ref], mats=('brass', 'black'))
    E(f'chimney_low_{nm}', 'bottom', 'chimney', f'collar under the left low {nm} cup', spec=sp, ref=[ref + '__chimney'],
      status='uncertain', notes='assumed')
E('arm_low_Bb', 'bottom', 'arm', 'low Bb cup arm from the rod row', ref=['cup_left_low_Bb'], status='uncertain',
  notes='not in the yaml: by analogy with arm_low2/arm_low3 (assumed); unresolved region s 101-123 theta 121-166 is '
        'the arm/foot between the left low cups and rod_a (spec)')
E('arm_low_B', 'bottom', 'arm', 'low B cup arm', yaml='arm_low2', spec='arm_low_B', ref=['cup_left_low_B'])
E('arm_low_Csharp', 'bottom', 'arm', 'low C# cup arm', yaml='arm_low3', spec='arm_low_Csharp', ref=['cup_left_low_Csharp'])
E('rod_guard_low', 'bottom', 'guard_rod', 'guard rod over the left low cups (Bb/B/C#)', yaml='rod_guard_low',
  spec='rod_guard_low', photos=['check_lowcups/values/guard-rod sleeve (under low B)'])
for p in ('p_gl1', 'p_gl2', 'p_gl3'):
    E(p, 'bottom', 'post', f'post of rod_guard_low ({p})', yaml=p, spec=p)
E('guard_sleeve_low_B', 'bottom', 'bumper', 'clear bumper sleeve on the guard rod under low B', yaml='rod_guard_low',
  photos=['check_lowcups/values/guard-rod sleeve (under low B)'],
  best=dict(centre=P(81.1, 108.2, 39.0, 'photo', '0.5 / 1 deg / 0.5')), mats=('pearl',),
  notes='clear plastic: use pearl (white) or brass; photo shows the sleeve on the guard rod')
E('bracket_ring_back', 'bottom', 'bracket', 'L-bracket / tab stop on the bottom ring, back (next to low Eb, theta ~29)',
  spec='bracket_ring_back', photos=['check_bottom/lowEb_tab_bracket_theta29'],
  notes='replace tk.load_body bracket_a (blobby recon) by clean procedural geometry; extents: recon wedge s 3-19.5, '
        'theta 0-58 (tk.BRACKET_REGIONS, own recon data)')
E('bracket_ring_front', 'bottom', 'bracket', 'bracket plate with two screw heads on the bottom ring, front-left '
  '(foot of rod_b / p_b1)', spec='bracket_ring_front', photos=['check_bottom/front_bracket_screws'],
  best=dict(screw_low=P(3.6, 174.4, 32.8, 'photo', '0.6 / 1.5 deg / 0.8'), screw_high=P(10.7, 174.3, 32.5, 'photo'),
            screw_spacing=V(7.0, 'photo', 0.5)),
  notes='replace tk.load_body bracket_b (recon wedge s 3-19.5, theta 125-200)')

# ---- rh_stack -------------------------------------------------------------------------------------
for i, (nm, nt) in enumerate((('D', 'D'), ('E', 'E'), ('F', 'F'), ('Fsharp', 'F#')), 1):
    E(f'cup_RH_{nm}', 'rh_stack', 'cup', f'RH stack {nt} cup', yaml=f'cup_rh{i}', spec=f'cup_RH_{nt}',
      ref=[f'cup_RH_{nt}'], mats=('brass', 'black'))
    E(f'chimney_RH_{nm}', 'rh_stack', 'chimney', f'tone-hole collar under the RH {nt} cup', spec=f'cup_RH_{nt}',
      ref=[f'tonehole_cup_RH_{nt}'], status='uncertain', notes='assumed')
for i, nm in enumerate(('D', 'E', 'F'), 1):
    E(f'pearl_RH_{nm}', 'rh_stack', 'pearl_touch', f'RH {nm} pearl touch', yaml=f'pearl_rh{i}', spec=f'pearl_RH_{nm}',
      photos=[f'check_sidekeys/pearls/RH_{nm}', 'check_sidekeys/pearls/RH_riser'], ref=[f'pearl_RH_{nm}'],
      mats=('pearl', 'brass'), status='build' if nm != 'E' else 'uncertain',
      notes='RH_E pearl not visible in the photos (band A): yaml / video position' if nm == 'E' else '')
    E(f'arm_RH_{nm}', 'rh_stack', 'arm', f'RH {nm} key arm (pearl -> cup / hinge)', yaml=f'arm_rh{i}', spec=f'arm_RH_{nm}',
      ref=[f'arm_RH_{nm}'], notes='spec unresolved region s 30-130 theta 178-201: real arms are curved')
E('rod_a', 'rh_stack', 'rod', 'lower-stack hinge rod (RH stack / low left cups), front-left', yaml='rod_a', spec='rod_a')
for p in ('p_a1', 'p_a2'):
    E(p, 'rh_stack', 'post', f'post of rod_a ({p})', yaml=p, spec=p)
E('rod_b', 'rh_stack', 'rod', 'long rod T3 (LH pinky table -> bottom, low C#/B/Bb linkage)', yaml='rod_b', spec='rod_b',
  photos=['check_rhrods/values/T3_line (model rod_b)', 'check_rhrods/values/count', 'check_rhrods/values/diameter'])
for p, ph in (('p_b1', 'check_rhrods/values/post_B1 (end post of T3)'), ('p_b2', None), ('p_b3', None)):
    E(p, 'rh_stack', 'post', f'post of rod_b ({p})', yaml=p, spec=p, photos=[ph] if ph else [])
E('rod_rh_T1', 'rh_stack', 'rod', 'RH hinge-side rod T1 (theta ~189, of the 3 parallel tubes)',
  photos=['check_rhrods/values/T1_line (model rh3)', 'check_rhrods/values/diameter'], unm=['rod T1'], ref=['rod_rh3'],
  best=dict(line=[P(150, 189.1, 44.5, 'photo', 0.8), P(190, 188.7, 43.3, 'photo'), P(226, 188.3, 42.2, 'photo')],
            d=V(3.8, 'photo', 0.4, 'visual width 3.9; tangent fits biased low')),
  notes='T1 below s 136 not measured (photo); extend to its posts by assumption')
E('rod_rh_T2', 'rh_stack', 'rod', 'RH hinge-side rod T2 (middle tube, theta ~180) + lower post B2',
  photos=['check_rhrods/values/T2_line (model rh4)', 'check_rhrods/values/post_B2 (lower post of T2, model rh4_1)'],
  unm=['rod T2'], ref=['rod_rh4'],
  best=dict(line=[P(59.7, 180.1, 47.5, 'photo', 1.0), P(150, 180.5, 45.2, 'photo'), P(190, 180.0, 43.9, 'photo'),
                  P(226, 179.5, 42.8, 'photo')], d=V(3.8, 'photo', 0.4)))
E('post_B2', 'rh_stack', 'post', 'lower post of T2', photos=['check_rhrods/values/post_B2 (lower post of T2, model rh4_1)'],
  best=dict(axis=P(59.7, 180.1, 47.5, 'photo', 1.0)))
E('post_B4', 'rh_stack', 'post', 'post above the RH rod bundle (theta ~198), rod not identified',
  photos=['check_rhrods/values/post_B4 (above the bundle, theta ~198)'], unm=['post B4'],
  best=dict(axis=P(223.6, 198.7, 42.8, 'photo', '0.8 / 1 deg / 0.9')))
E('hinge_tubes_RH_rods', 'rh_stack', 'hinge_tube', 'hinge tubes (sleeves) on the 3 parallel RH-side rods',
  photos=['check_rhrods/values/free_span'], unm=['free span'],
  best=dict(free_span=V([139, 240], 'photo', '4 / 5', 'bare rod span between the sleeves'),
            T1=[P(150, 189.1, 44.5, 'photo'), P(226, 188.3, 42.2, 'photo')],
            T2=[P(59.7, 180.1, 47.5, 'photo'), P(226, 179.5, 42.8, 'photo')]),
  notes='sleeves below s 139 and above s 240; diameter assumed slightly above rod d')
E('hinge_tubes_rod_a', 'rh_stack', 'hinge_tube', 'hinge tubes of the RH cup keys on rod_a', yaml='rod_a',
  status='uncertain', notes='split per key between the posts: assumed')

# ---- lh_stack -------------------------------------------------------------------------------------
for i, (nm, top) in enumerate((('G', 'G'), ('A', 'A'), ('bis_Bb', 'bis'), ('B', 'B')), 1):
    ph_cup = {'G': ['check_top/LH_cup_G'], 'A': ['check_top/LH_cup_A'], 'bis_Bb': ['check_top/not_present'],
              'B': ['check_top/LH_cup_B']}[nm]
    E(f'cup_LH_{nm}', 'lh_stack', 'cup', f'LH stack {nm} cup', yaml=f'cup_lh{i}', spec=f'cup_LH_{nm}', photos=ph_cup,
      ref=[f'cup_LH_{nm}'], mats=('brass', 'black'), status='uncertain' if nm == 'bis_Bb' else 'build',
      notes='photo 233433: no separate bis cup outline at the spec position (the bis arm runs over the pad area)'
      if nm == 'bis_Bb' else '')
    E(f'pearl_LH_{nm}', 'lh_stack', 'pearl_touch', f'LH {nm} pearl touch', yaml=f'pearl_lh{i}', spec=f'pearl_LH_{nm}',
      photos=[f'check_top/LH_p{top}_pearl_visible', f'check_top/LH_p{top}_bezel_outer', f'check_sidekeys/pearls/LH_{nm}',
              'check_top/LH_stack_spacings'], ref=[f'pearl_LH_{nm}'], mats=('pearl', 'brass'))
    E(f'arm_LH_{nm}', 'lh_stack', 'arm', f'LH {nm} key arm (pearl -> hinge)', yaml=f'arm_lh{i}', spec=f'arm_LH_{nm}',
      ref=[f'arm_LH_{nm}'])
E('cup_Gsharp', 'lh_stack', 'cup', 'G# cup', ref=['cup_Gsharp'], mats=('brass', 'black'), status='uncertain',
  notes='not located in video, photos or yaml; spec unresolved region s 211-290 theta 181-254 "possibly the G# cup"; '
        'build only with an own photo measurement (pm toolkit) or leave out')
E('cup_LH_C', 'lh_stack', 'cup', 'LH C cup', spec='cup_LH_C', photos=['check_top/not_present'], status='absent',
  notes='photo 231710: no separate C cup at the spec position (only the front F touch, posts and rods). Do not build.')
E('rod_top_long', 'lh_stack', 'rod', 'LH stack hinge rod (G, A, bis, B) + long rod to the upper side-key cup',
  yaml='rod_top_long', spec='rod_top_long')
for p in ('p_tl1', 'p_tl2', 'p_tl3', 'p_tl4'):
    E(p, 'lh_stack', 'post', f'post of rod_top_long ({p})', yaml=p, spec=p)
E('rod_top_short', 'lh_stack', 'rod', 'second long rod beside rod_top_long', yaml='rod_top_short', spec='rod_top_short')
for p in ('p_ts1', 'p_ts2'):
    E(p, 'lh_stack', 'post', f'post of rod_top_short ({p})', yaml=p, spec=p)
E('hinge_tubes_rod_top_long', 'lh_stack', 'hinge_tube', 'hinge tubes of the LH cup keys on rod_top_long',
  yaml='rod_top_long', status='uncertain', notes='split per key: assumed')

# ---- palm_octave_top ------------------------------------------------------------------------------
for nm, y, sp in (('F', 'lever_lh_side', 'touch_palm_F'), ('Eb', 'fork_key', 'touch_palm_Eb'),
                  ('D', 'lever_lh_side2', 'touch_palm_D')):
    E(f'touch_palm_{nm}', 'palm_octave_top', 'touch_plate', f'LH palm {nm} touch', yaml=y, spec=sp,
      ref=[f'touch_palm_{nm}'], notes='D/Eb/F assignment medium-low (spec)')
    E(f'arm_palm_{nm}', 'palm_octave_top', 'arm', f'LH palm {nm} key arm (touch -> hinge rod)', yaml=y + '_arm',
      spec=f'arm_{y}_arm', ref=[f'arm_{y}_arm'])
    E(f'cup_palm_{nm}', 'palm_octave_top', 'cup', f'palm {nm} cup (candidate)',
      spec={'F': 'cup_palm_F', 'Eb': 'cup_palm_Eb', 'D': 'cup_palm_D'}[nm], ref=[f'cup_palm_{nm}'],
      mats=('brass', 'black'), status='uncertain',
      photos=['check_top/padded_cup_s430_th140'] if nm == 'F' else [],
      unm=['padded cup'] if nm == 'F' else [],
      best=dict(centre=P(429.7, 145.5, 17.1, 'photo', '0.8 / 2.5 deg / 1.0', 'r = top of the cup'),
                d=V(18.2, 'photo', 0.7)) if nm == 'F' else {},
      notes='photo: a closed domed gold cup at s 429.7 theta 145.5 (identity palm F or octave open); the spec '
            'candidate at theta 205 is video-grade' if nm == 'F' else 'video crop candidate, +-3 mm; assignment low')
    E(f'posts_palm_{nm}', 'palm_octave_top', 'post', f'post(s) of the palm {nm} key', ref=[f'posts_palm_{nm}'],
      status='uncertain', notes='not measured: put on the palm hinge rod rod_lh_side line (yaml), assumed')
E('rod_palm_hinge', 'palm_octave_top', 'rod', 'palm-key hinge rod (left side)', yaml='rod_lh_side', spec='rod_palm_hinge')
for p in ('p_ls1', 'p_ls2'):
    E(p, 'palm_octave_top', 'post', f'post of rod_lh_side ({p})', yaml=p, spec=p)
E('octave_touch', 'palm_octave_top', 'touch_plate', 'octave key thumb touch (LH thumb, round)', yaml='octave_touch',
  spec='octave_touch', photos=['check_top/octave_thumb_touch'], ref=['octave_touch'])
E('octave_thumb_lever', 'palm_octave_top', 'arm', 'octave thumb lever / mechanism', photos=['check_top/octave_thumb_lever'],
  status='uncertain', notes='shape visible in 233343/233326/231808, not measured (photo)')
E('rod_octave', 'palm_octave_top', 'rod', 'octave key hinge rod / long octave lever (back-left, upper body)',
  yaml='rod_low_upper', spec='rod_octave', ref=['rod_octave'])
for p in ('p_lu1', 'p_lu2'):
    E(p, 'palm_octave_top', 'post', f'post of rod_low_upper ({p})', yaml=p, spec=p)
E('octave_post_screw', 'palm_octave_top', 'screw', 'octave post screw head', photos=['check_top/octave_post_screw_head'],
  unm=['octave post screw'], best=dict(centre=P(350.6, 71.2, 27.8, 'photo', '0.5 / 1.5 deg / 0.5')))
E('octave_body_cup', 'palm_octave_top', 'cup', 'body octave key cup (spec candidate)', spec='octave_body_cup',
  photos=['check_top/not_present'], status='absent',
  notes='photo 233334/233524: no cup at the spec position (s 432 theta 62); see cup_palm_F (s 430, theta 145)')
E('back_dome_s415', 'palm_octave_top', 'cup', 'domed part on the back at s ~415', photos=['check_top/back_dome_s415'],
  status='uncertain', notes='guide position only (+-3 mm), not fitted')
E('lh_thumb_rest', 'palm_octave_top', 'plate', 'LH thumb rest (crescent plate under the octave touch)',
  spec='lh_thumb_rest', ref=['lh_thumb_rest'], status='uncertain', notes='video+recon, +-3 mm')
E('lh_pinky_table', 'palm_octave_top', 'pinky_table', 'LH pinky table: G#, low C#, B, Bb touch plates (polished gold), '
  'rollers, G# pearl', yaml='black_box', spec='lh_pinky_table',
  photos=['check_lhtable/values/D_TL', 'check_lhtable/values/D_TR', 'check_lhtable/values/U_TL',
          'check_lhtable/values/U_TR', 'check_lhtable/values/sizes_mm', 'check_lhtable/values/plate_material',
          'check_lhtable/values/under_table_linkage'],
  ref=['lh_pinky_table'],
  best=dict(D_TL=P(255.9, 142.4, 51.7, 'photo', '0.5 / 1 deg / 0.6'), D_TR=P(269.85, 144.5, 49.9, 'photo'),
            U_TL=P(252.1, 160.9, 46.5, 'photo'), U_TR=P(266.85, 165.0, 45.2, 'photo', '0.6 / 1.3 deg / 1.0')),
  notes='touch plates are polished GOLD (brass), only the G# oval is pearl; yaml black_box is a black stand-in')
E('lh_pinky_rollers', 'palm_octave_top', 'roller', 'LH pinky table rollers SR1, SR2, long roller',
  photos=['check_lhtable/values/short_roller_SR1', 'check_lhtable/values/short_roller_SR2',
          'check_lhtable/values/long_roller', 'check_lhtable/values/roller_diameter'],
  mats=('black', 'brass'),
  best=dict(SR1=[P(258.1, 147.2, 49.0, 'photo', 'ends s 0.8, theta 1.2 deg, r 1.0'), P(265.8, 147.2, 49.0, 'photo')],
            SR2=[P(258.6, 142.9, 52.4, 'photo', 's 0.6, theta 1.2 deg, r 0.8'), P(267.0, 142.9, 52.4, 'photo')],
            long=[P(253.2, 135.8, 62.4, 'photo', 'bottom 1.0 along the axis'), P(248.3, 154.2, 49.8, 'photo', 'top 1.5')],
            d_short=V(4.0, 'photo', 0.7, 'rough, single view'), d_long=V(3.5, 'photo (claim, rough)', 0.8)))
E('gsharp_pearl_touch', 'palm_octave_top', 'pearl_touch', 'G# oval pearl touch beside the LH table', spec='lh_table_clear_touch',
  photos=['check_lhtable/values/G#_pearl_touch'], ref=['lh_table_clear_touch'], mats=('pearl', 'brass'),
  best=dict(centre=P(276.7, 146.9, 48.7, 'photo', 's 0.6, theta 1.0 deg, r 0.6'),
            size=V([23.4, 10.3], 'photo', 0.4, 'oval pearl insert; bezel ~0.7 per side not fitted'),
            normal_tube=V([-0.037, 0.039, -0.999], 'photo', '3 deg', 'tilted 31 deg from radial')))
E('front_F_touch', 'palm_octave_top', 'touch_plate', 'front F teardrop touch (round head + tail)',
  photos=['check_top/front_F_touch_head'], unm=['front F touch'], ref=['touch_front_F'],
  best=dict(head_centre=P(355.26, 199.77, 30.19, 'photo', '0.5 / 1 deg / 0.5'), head_d=V(12.13, 'photo', 0.4)),
  mats=('brass',), notes='tail not measured (photo)')
E('neck_end_lug', 'palm_octave_top', 'lug', 'small loop/lug at the neck end', spec='neck_end_lug', ref=['neck_end_lug'],
  status='uncertain', notes='recon (h 18.7) + video')

# ---- side_keys_guards -----------------------------------------------------------------------------
for nm, key, un, mod in (('P1', 'P1 (model: side Bb)', 'side key P1', 'side_Bb'),
                          ('P2', 'P2 (model: side C)', 'side key P2', 'side_C'),
                          ('P3', 'P3 (model: high E)', 'side key P3', 'high_E')):
    E(f'side_key_{nm}', 'side_keys_guards', 'touch_plate', f'RH side key spatula {nm} (model: {mod})',
      photos=[f'check_sidekeys/spatulas/{key}'], unm=[un], spec='touch_side_keys_region',
      ref=[f'spatula_{nm}_{mod}', f'touch_{mod}'], best=_spatula_best(un))
E('side_key_LB', 'side_keys_guards', 'lever', 'long low lever LB (sandblasted top; identity unresolved)',
  photos=['check_sidekeys/spatulas/LB (long low lever, sandblasted top; identity unresolved)'], unm=['side key LB'],
  ref=['spatula_LB_long_lever'], best=_spatula_best('side key LB'))
E('touch_high_Fsharp', 'side_keys_guards', 'touch_plate', 'high F# plate (side lever)',
  photos=['check_sidekeys/spatulas/F# plate (model: high F#)'], unm=['F# plate'], ref=['touch_high_Fsharp'],
  best=dict(end=P(135.0, 283, 36, 'photo', '1.5 (s)', 's_end only; theta/r of the end from the ladder')),
  status='uncertain', notes='only its s_end 135.0 at theta 283, r 36 is measured')
E('cup_high_Fsharp', 'side_keys_guards', 'cup', 'high F# cup (back, above the thumb hook), under the domed guard',
  yaml='cup_p2', spec='cup_high_Fsharp', ref=['cup_high_Fsharp', 'tonehole_cup_high_Fsharp'], mats=('brass', 'black'))
E('guard_high_Fsharp', 'side_keys_guards', 'guard', 'domed perforated guard (crown) over the high F# cup',
  spec='guard_high_Fsharp',
  photos=['check_guard/guard/' + k for k in ('rim_mid_and_high_s', 'rim_low_s_end_points_0_3', 'max_height', 'rim_circle',
                                              'hole_centre', 'hole_diameter', 'low_s_foot', 'high_s_leg_outer_edge',
                                              'high_s_foot_tip', 'length_s', 'windows', 'width_theta')],
  ref=['guard_high_Fsharp'])
for nm, y, sp in (('side_Bb', 'cup_ua', 'cup_side_Bb'), ('side_C', 'cup_ub', 'cup_side_C'), ('high_E', 'cup_uc', 'cup_high_E')):
    E(f'cup_{nm}', 'side_keys_guards', 'cup', f'{nm} side-key cup (right-back, upper body)', yaml=y, spec=sp,
      ref=[f'cup_{nm}', f'tonehole_cup_{nm}'], mats=('brass', 'black'), notes='naming medium-low (spec)')
E('side_key_arms', 'side_keys_guards', 'arm', 'side-key arms / needle arms between the spatulas and the upper side cups',
  status='uncertain', notes='spec unresolved region s 152-429, theta 257-359 (largest unexplained area); assumed paths '
                            'along rod_c / rod_e* / rod_top lines')
E('rod_c', 'side_keys_guards', 'rod', 'RH side long rod (pinky low C/Eb + side keys), right', yaml='rod_c', spec='rod_c')
for p in ('p_c1', 'p_c2', 'p_c3'):
    E(p, 'side_keys_guards', 'post', f'post of rod_c ({p})', yaml=p, spec=p)
E('rod_e1', 'side_keys_guards', 'rod', 'high F# lever hinge rod, right-back', yaml='rod_e1', spec='rod_e1')
E('rod_e2', 'side_keys_guards', 'rod', 'short side-key hinge rod, right', yaml='rod_e2', spec='rod_e2')
for p in ('p_e1_1', 'p_e1_2', 'p_e2_1', 'p_e2_2'):
    E(p, 'side_keys_guards', 'post', f'post of {p[:4].replace("p_", "rod_")} ({p})', yaml=p, spec=p)
E('hinge_tubes_side', 'side_keys_guards', 'hinge_tube', 'hinge tubes of the side keys on rod_c / rod_e1 / rod_e2',
  status='uncertain', notes='assumed')

# ---- thumb_strap ----------------------------------------------------------------------------------
E('thumb_rest_plate', 'thumb_strap', 'plate', 'RH thumb-rest plate (teardrop, hugging the tube)', yaml='thumb_rest',
  spec='thumb_hook',
  photos=['check_hook/values/' + k for k in ('plate_edge_high_theta', 'plate_edge_low_theta', 'plate_theta_centre',
                                             'plate_edge_radius', 'plate_width', 'plate_tip', 'plate_plus_s_end',
                                             'standoff_thickness_separately', 'clearance_to_high_F#_guard')],
  ref=['thumb_hook'],
  best=dict(tip_s=V(97.0, 'measured', None, 'owner ruler 2026-11-29 (photo 96.7 +-0.5)')),
  notes='OWNER PRIORITY: a bell connector will attach here later; measured tip s 97, photo width 18.0')
E('thumb_hook', 'thumb_strap', 'hook', 'RH thumb hook (raised strap + curled tongue)', yaml='thumb_hook', spec='thumb_hook',
  photos=['check_hook/values/' + k for k in ('strap_thumb_face_s', 'strap_back_face_s', 'strap_thickness',
                                             'strap_upright_straight_r_range', 'hook_width', 'hook_theta_centre',
                                             'hook_height_above_tube', 'attachment')],
  ref=['thumb_hook'],
  best=dict(thumb_face_s=V(138.5, 'measured', None, 'owner ruler 138 (139); photo 138.0 +-0.8')),
  notes='OWNER PRIORITY')
E('thumb_hook_tongue', 'thumb_strap', 'hook', 'thumb hook curled tongue', yaml='thumb_hook_tongue',
  photos=['check_hook/values/hook_tongue_tip', 'check_hook/values/tongue_curl_reach_from_thumb_face',
          'check_hook/values/thumb_face_concavity'],
  ref=['thumb_hook'], notes='owner curl tip 134-135 is UNRESOLVED vs photo 130.9 (yaml keeps the photo value)')
E('thumb_rest_screw', 'thumb_strap', 'screw', 'thumb-rest screw head', yaml='thumb_rest_screw',
  photos=['check_hook/values/screw'], ref=['thumb_hook'], notes='photo: not visible (under paper band A)')
E('strap_ring', 'thumb_strap', 'strap_ring', 'strap ring', yaml='strap_ring', spec='strap_ring',
  photos=['check_guard/strap_ring/' + k for k in ('orientation', 'outer_diameter', 'inner_diameter', 'wire', 'centre_s',
                                                  'top_r')], ref=['strap_ring'])
E('strap_lug', 'thumb_strap', 'lug', 'strap ring lug / post', yaml='p_strap', spec='p_strap', ref=['strap_ring'])
E('back_post_s306', 'thumb_strap', 'post', 'small part on the back at s ~306 (post?)', status='uncertain',
  best=dict(region_centre=P(306, 10, 25.5, 'video (spec unresolved region s 303-309, theta 0-19, h 12)')),
  notes='spec unresolved region s 303-309, theta 0-19, h 12; not measured')


# ------------------------------------------------------------------------------------------------ resolve
def _best_from_yaml(y, out):
    res = y['resolved'] or {}; log = y['source_log']
    kind = res.get('kind')
    if 'anchor' in res and res.get('anchor') is not None:
        s, th, r = (float(v) for v in res['anchor'])
        src = ', '.join(f'{k}: {src_of(log, k)}' for k in ('s', 's_low', 'theta', 'r', 'standoff', 'top_r') if k in log)
        out.setdefault('anchor', P(s, th, r, src or 'see source_log'))
    for k in ('d', 'h'):
        if res.get(k) is not None:
            out.setdefault(k, V(float(res[k]), src_of(log, k)))
    if res.get('size') is not None:
        out.setdefault('size', V(res['size'], src_of(log, 'size'), note='[along s, tangential, radial]'))
    if res.get('ends') is not None:
        out.setdefault('ends', [P(*map(float, e), 'rod line / posts: ' + ', '.join(f'{k}: {v}' for k, v in log.items()))
                                for e in res['ends']])
    if res.get('points') is not None:
        out.setdefault('points', [P(*map(float, p), 'arm points (yaml refs): ' + ', '.join(f'{k}: {v}' for k, v in log.items()))
                                  for p in res['points']])
    if kind == 'post' or res.get('ball') is not None:
        for k in ('ball', 'standoff'):
            if res.get(k) is not None:
                out.setdefault(k, V(float(res[k]), src_of(log, k) if k in log else 'default (assumed: ball 1.5 d)'))
    return out


def _region(entry):
    """tube points + radius for the evaluation proxies (from the best anchors)."""
    pts = []
    b = entry['best']

    def add(p):
        if isinstance(p, dict) and {'s', 'theta', 'r'} <= set(p):
            pts.append([p['s'], p['theta'], p['r']])
    for k, v in b.items():
        if isinstance(v, list):
            for p in v:
                add(p)
        else:
            add(v)
    if not pts and entry['spec']:
        sp = SPEC.get(entry['spec'])
        if sp and sp.get('s') is not None:
            pts.append([sp['s'], sp['theta'], sp['r']])
    if not pts:
        return None
    rad = 4.0
    for k in ('d',):
        if k in b and isinstance(b[k].get('value'), (int, float)):
            rad = max(rad, b[k]['value'] / 2)
    if 'size' in b:
        rad = max(rad, 0.5 * max(b['size']['value'][:2]))
    if entry['kind'] in ('rod', 'guard_rod') and len(pts) >= 2:   # sample along the rod
        A = kit.tube_pt(*np.array(pts).T)
        L = np.linalg.norm(A[-1] - A[0]); n = max(2, int(L / 8))
        Q = A[0] + (A[-1] - A[0]) * np.linspace(0, 1, n)[:, None]
        pts = kit.str_of(Q).tolist(); rad = 3.0
    return dict(points=[[round(float(x), 2) for x in p] for p in pts], radius=round(float(rad), 2))


def build():
    out = []
    for c in CAT:
        e = dict(c)
        src = {}
        best = dict(e.pop('best'))
        if c['yaml']:
            y = yaml_info(c['yaml']); src['yaml'] = y
            best = _best_from_yaml(y, best)
        if c['spec']:
            sp = c['spec'] if isinstance(c['spec'], str) else None
            src['spec'] = SPEC.get(sp)
            if src['spec'] and src['spec'].get('s') is not None and 'anchor' not in best and not any(
                    isinstance(v, dict) and 's' in v for v in best.values()):
                q = src['spec']
                best['anchor'] = P(q['s'], q['theta'], q['r'], 'video (spec emeo_keys.json; ~4-8 mm high in s vs photo)')
                for k in ('d', 'size'):
                    if q.get(k) is not None:
                        best.setdefault(k, V(q[k], 'video (spec)'))
        if c['photos']:
            src['photo'] = {p: photo(p) for p in c['photos']}
        if c['unm']:
            src['photo_unmapped'] = [u for s_ in c['unm'] for u in unmapped(s_)]
        e['best'] = best
        e['sources'] = src
        e.pop('photos'); e.pop('unm')
        e['region'] = c['region'] or _region(e)
        out.append(e)
    return out


def main():
    cat = build()
    counts = {g: sum(1 for e in cat if e['group'] == g) for g in GROUPS}
    status = {g: {s: sum(1 for e in cat if e['group'] == g and e['status'] == s) for s in ('build', 'uncertain', 'absent')}
              for g in GROUPS}
    doc = dict(meta=dict(
        frame='tube frame: s mm from the gold bottom-ring start (= yaml bottom face of the metal ring), theta deg '
              '(0 = player/back side), r mm from the axis; real mm (photo/measured not rescaled; video/assumed '
              'rescaled by the caliper k as emeo_model does). Global: kit.to_global / tk.T_TG.',
        precedence='measured > photo > video > assumed; photo/measured win over the video spec (video s is ~4-8 mm '
                   'too high where photo values exist)',
        sources=['components/emeo_model.yaml (resolved with emeo_model.Ctx)', 'photomeasure/check_*/values_checked.json',
                 'photomeasure/update/measurements_for_yaml.json', 'transplant/spec/emeo_keys.json',
                 'placements_all.json part NAMES only (ref_names)'],
        provenance='no YAS-280-derived geometry was read to build this file',
        groups=GROUPS, counts=counts, status=status,
        fields=dict(best='best available anchors / sizes with their source label', region='evaluation proxy: tube '
                    'points + radius (dilated in image space by evaluate.py)', sources='raw records per source',
                    status='build | uncertain (needs own measurement or assumption) | absent (photo shows it is not '
                           'there: do not build)')),
        parts=cat)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(jsonable(doc), indent=1))
    print(json.dumps(counts), json.dumps(status))
    print('->', OUT)


if __name__ == '__main__':
    main()
