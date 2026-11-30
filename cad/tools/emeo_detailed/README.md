# emeo_detailed: our own detailed EMEO keywork

Procedural, from-scratch keywork for the EMEO MK1 model, built so it can be **published**. The quality bar is
the local-only transplant model (`build/emeo_scan/photomeasure/update/emeo_transplant*.stl`). That model's keywork
comes from a purchased YAS-280 mesh, so it must never be published.

Run everything from `cad/` with `.venv/bin/python`. CPU only (trimesh, manifold3d, scipy, shapely, numba).

## Reproducible build (publishable)

```bash
cd cad
.venv/bin/python -m tools.emeo_detailed.build            # -> build/emeo_detailed/ (groups/ + emeo_own_*.stl, emeo_own.stl, emeo_own_view.ply, report.json)
.venv/bin/python -m tools.emeo_detailed.build --check DIR # + bit-compare the meshes with an earlier build
.venv/bin/python -m tools.emeo_detailed.build --capture   # development: refresh components/emeo_detailed.json
```

The build reads only repo files: `components/emeo_model.yaml` (body lathe, cap, USB block, tube -> global frame via
`tools/emeo_from_video/emeo_model.py`), `components/emeo_detailed.json` (the catalogue entries and photo-measurement
values the builders read, pruned to the fields actually used, each with its source) and the group scripts. Group
scripts get every external value through `kit.data('<path under build/emeo_scan>')`: by default from the data file
(`EMEO_DETAILED_SOURCE=repo`), or with `EMEO_DETAILED_SOURCE=build` from the original files. After changing the
catalogue or a photo measurement, run `--capture`. `kit.GROUPS_OUT` (env `EMEO_DETAILED_GROUPS_OUT`) sets where the
groups are written; the group scripts run on their own still write `build/emeo_scan/own/groups/`.

| file | what |
|---|---|
| `kit.py` | Part kit (manifold3d, watertight). Frames, placement, sweeps, revolve, extrude, sax parts, Group writer. `python kit.py` runs the self-test. |
| `catalogue.py` | Builds `build/emeo_scan/own/catalogue.json`: every keywork part with its group, kind, best anchors and sizes (with source), raw source records and an evaluation region. |
| `evaluate.py` | Video (320 frames, video + exact masks, edge) and owner-photo scores (refined registration), overall and per group region. |
| `render.py` | Per-group close-up sheets: ours, reference, video crop, video + our outline, owner photos + our outline. |
| `build.py` | Reproducible entry point (`python -m tools.emeo_detailed.build`), see above. |
| `assemble.py` | Body + all groups → `own/assembly/emeo_own_{brass,pearl,black}.stl`, `emeo_own.stl`, `emeo_own_view.ply`, `report.json`. |
| `groups/_template.py` | Starting point for `groups/build_<group>.py`. |

## The provenance rule

No geometry may come from the YAS-280 model or anything derived from it. **Never load, sample, trace, copy, fit
to, boolean with, or read the vertices, outlines, profiles or bounding boxes** of any of these:

- `build/emeo_scan/refs/yas280*`
- `build/emeo_scan/transplant/**` meshes (library, parts, placed, assembly, final)
- `build/emeo_scan/photomeasure/update/*.stl|*.ply|parts/*`
- the transforms in `placements_all.json`. Its part names, groups and evidence text are fine; they are already in the catalogue as `ref_names`.

**Allowed:**

- Look at rendered images of the reference. `render.py` rasterises it into the sheets for a visual comparison only.
- Compute evaluation scores of the reference (`evaluate.py --reference`).

**Hidden traps:**

- `pm.visible`, `pm.find_views`, `pm.crops` (green/red marks) and `pm.surface_point` z-buffer the transplant mesh. Use **`pm = kit.pm_own()`** instead of `import pm`. It swaps the occluder for our body and avoids the cached transplant z-buffers.
- Don't use `pm.surface_point` as a measurement: it is single-view and model-dependent.
- Don't use `tk.recon_distance` targets taken from the transplant. The recon itself (`overnight/recon`) is our own video data and is fine.

**Allowed sources for every number:**

| source | where |
|---|---|
| measured | `components/emeo_model.yaml` (owner) |
| photo | `photomeasure/check_*/values_checked.json`, `photomeasure/update/measurements_for_yaml.json`, the yaml `photo_unmapped` rows, your own triangulations with `kit.pm_own()` |
| video | yaml video values, `transplant/spec/emeo_keys.json`, the video cameras and masks through `tk` |
| assumed | generic sax-craft proportions; say why |

**Precedence:** measured > photo > video > assumed. Where photo values exist, video s values are about 4-8 mm too high.

Every part goes into `parts.json` with a `provenance` dict that gives the source of each dimension.

## Frames

- **Tube frame (build here):** X = s mm from the start of the gold bottom ring, Y = r sin θ, Z = r cos θ. θ is in degrees: 0 is the player/back side (thumb rest ~20), and θ increases counter-clockwise seen from the bottom end. Photo and measured values are real mm in this frame. The owner's ruler confirmed it (strap thumb face 138-139).
- **Global frame (all output STLs):** Y up along the EMEO, tube axis at x = z = 0. `kit.to_global(M)` applies `tk.T_TG`, the same transform that `pm.tube_to_global` uses.
- **Helpers:**
  - `kit.tube_pt(s, θ, r)` and `kit.str_of(P)` convert between (s, θ, r) and points.
  - `kit.radial(θ)` and `kit.tangential(θ)` give directions; `kit.AXIS` is +s.
  - `kit.rtube(s)` is the radius of the kept body lathe.
  - `kit.surf_pt(s, θ, h)` is the point h above the body surface.
- **Body:** `tk.load_body()` is the lathe + bottom cap + USB block + 2 recon brackets. The brackets are blobby and `bracket_a` does not even touch the lathe. The bottom group replaces them: when `groups/bottom/parts.json` contains `bracket_ring_back` and `bracket_ring_front`, `assemble.py` drops the recon brackets.

## kit API (all return `manifold3d.Manifold`, or `{material: Manifold}`)

Dimensions in the kit defaults are **assumed** sax proportions. Pass the EMEO's own values where they exist.

**Placement**

| call | does |
|---|---|
| `frame_tube(s, θ, r, normal=None, x_dir=None, tilt=0, tilt_s=0)` | 4×4 local → tube. Local z is the outward normal (radial, turned by `tilt` toward +θ and `tilt_s` toward +s, as the yaml disc does); local x is +s. |
| `frame(origin, z, x_hint)` | General 4×4 frame. |
| `frame_axis(p0, p1)` | Local z from p0 to p1. |
| `place(M, T)`, `place_all(dict, T)` | Apply a frame. |
| `to_global(M)`, `tube_dir_to_global(d)` | Tube → global. |
| `bend_to_tube(M_flat, s0, θ0, r0)` | Wraps a flat part onto the tube: x → s, y → arc along +θ at r0, z → radial. Use it for plates that hug the body. |

**Shapes**

| call | does |
|---|---|
| `revolve(profile_rho_z, n)` | Lathe about local z. |
| `round_profile(poly, radii)` | Fillets 2D corners. |
| `sweep(path, section, up=None, up_mode='rmf'\|'follow', scale=None, ends='round'\|'flat'\|pair)` | Sweeps any star-shaped 2D section along a 3D polyline, with dome end caps and an optional taper. `up_mode='follow'` with `up=callable` keeps the section's v axis on e.g. the radial direction. |
| `sec_circle`, `sec_ellipse`, `sec_rrect(w, h, rr)`, `sec_dshape` | 2D sections for `sweep`. |
| `spline(ctrl, step)` | Smooth 3D path through control points. |
| `tube_path([(s, θ, r), ...])` | Path interpolated in tube coordinates; follows the tube's curvature. |
| `arc_pts` | Arc as path points. |
| `extrude(outline, h, round_top, round_bottom, dish, corner_r)` | Plate with quarter-round edges and a dished (concave, `dish` > 0) or domed (`dish` < 0) top. |
| `plate(outline, t, round_top, dish)` | The same, with the top face at z = 0. |
| `cyl`, `sphere`, `box`, `torus` | Primitives. |

**Sax parts**

| call | builds |
|---|---|
| `cup(d, h, wall, top_t, dome, edge_r, lip, lip_h, pad, pad_proud, resonator)` | Key cup: crowned top, edge fillet, rim bead and a black pad that fills the cavity. Origin is the outer top-face centre and the cup extends to z = -h. Returns `{brass, black}`. **Attach chimneys and arms to the brass wall or crown, not under the pad**: brass is cut by the pad when the materials are made disjoint. |
| `cup_arm_stub(d, h, angle, length, w, t)` | Key foot leaving the cup wall. |
| `pearl_touch(d_pearl, d_bezel, bezel_h, riser_h, dome, recess)` | `{pearl, brass}`. Origin is the pearl's top-face centre. |
| `post(s, θ, r_axis, d, ball, flange_d, flange_t, r_surf, normal, rod_dir, hole_d)` | Pillar in the tube frame. Its flange is clipped to the tube cylinder (it hugs the body), with a neck collar and a ball centred on the rod axis. |
| `rod(p0, p1, d, ends=('slot', 'round'))` | Rod. Ends can be `slot` (screw head), `round`, `point`, `ball` or `flat`. |
| `hinge_tube(p0, p1, d)` | Sleeve with chamfered ends. |
| `roller(p0, p1, d, axle_d)` | `{black, brass}`. |
| `spring_wire(path, d)` | Spring wire. |
| `strap_ring(center, axis, d_out, wire)` | Strap ring (torus). |
| `guard_wire([(s, θ, r) ...], d)` | Guard wire through tube points. |
| `arm(points, w, t, up=radial, taper)` | Flat key arm whose thickness stays radial. |

**Mesh and output**

| call | does |
|---|---|
| `union(list)`, `clean(M, min_vol)` | Union; drop slivers. |
| `check(M)` | Status, watertight, volume, components, genus. |
| `to_trimesh`, `from_mesh`, `from_trimesh` | Conversions. |
| `export(M, path)` | Tube → global STL. |
| `materials_disjoint` | Brass minus pearl and black. |
| `Group(name).add(pid, mats, provenance, catalogue_id, notes, kind)` then `.save()` | Writes `own/groups/<g>/{brass,pearl,black}.stl` (global, union per material, disjoint) and `parts.json`. |
| `pm_own()` | Provenance-safe photo toolkit. |

**Tessellation:** 96 segments around cups, pearls and rings; 48 around rods, posts and balls. `nseg(r)` chooses by radius. The self-test builds one of each part and checks that it is watertight (`python tools/emeo_detailed/kit.py`).

## Catalogue (`build/emeo_scan/own/catalogue.json`)

Each part has these fields:

| field | content |
|---|---|
| `id`, `group`, `kind`, `name` | Identity. |
| `status` | `build`; `uncertain` (needs your own photo measurement or a stated assumption); or `absent` (the photos show it is not there, so don't build it). |
| `materials` | The materials of the part. |
| `best` | Anchors and sizes, each with `source` (and `unc`). |
| `region` | Evaluation proxy. |
| `sources` | The yaml resolved values plus the per-field source log, yaml `photo_data`, photo rows, the raw photo records keyed `check_x/key`, the spec element, and the `photo_unmapped` rows. |
| `ref_names` | The reference part names that this entry covers. |
| `notes` | Free text. |

Rebuild it with `python tools/emeo_detailed/catalogue.py` after a yaml change.

**Groups:**

| group | covers |
|---|---|
| `bottom` | Low C cup/tab, low Eb, RH pinky table + arms + rollers, low Bb/B/C# cups and arms, guard rod + posts + sleeve, bottom-ring brackets, chimneys. |
| `rh_stack` | RH cups, pearls and arms; rod_a, rod_b (T3), T1, T2 and their posts; B2, B4; hinge tubes. |
| `lh_stack` | LH cups, pearls and arms; rod_top_long and rod_top_short with their posts; hinge tubes; G# cup (uncertain); LH C cup (absent). |
| `palm_octave_top` | Palm touches, arms, cups and posts; palm hinge rod; octave touch, rod and screw; LH thumb rest; LH pinky table (polished-gold plates + G# pearl + rollers); front F; neck lug. |
| `side_keys_guards` | Side keys P1-P3, LB, high F# plate, high F# cup + domed guard, upper side cups; rod_c, rod_e1, rod_e2 with their posts; side arms and hinge tubes. |
| `thumb_strap` | Thumb-rest plate, hook, tongue, screw, strap ring + lug, back post. **Owner priority:** a bell connector attaches here later. |

## What a group builder delivers

1. `tools/emeo_detailed/groups/build_<group>.py`, copied from `_template.py`. It builds the group's parts with kit from the catalogue and the allowed sources only.
2. `build/emeo_scan/own/groups/<group>/{brass,pearl,black}.stl` (global frame, watertight) and `parts.json`, written by `kit.Group.save()`. `parts.json` holds per-part provenance: the source of every dimension, assumptions with a reason, and its catalogue id.

**Rules:**

- **Brass must connect to the body where the real part does.** Post flanges sink 1.6 mm into the tube. Feet, arms and chimneys overlap their neighbours by ≥ 0.2 mm. `assemble.py` lists floating brass components.
- Prefer smooth surfaces: splines, round sections and fillets.
- Use the same material split as the real instrument:
  - pearl = white touch faces;
  - black = pads, felt, rollers, the cap;
  - the LH pinky-table plates are polished gold (brass).
- Check yourself:

  ```bash
  .venv/bin/python tools/emeo_detailed/evaluate.py --groups <group> --context simple --frames fast   # quick
  .venv/bin/python tools/emeo_detailed/evaluate.py --groups <group> --context simple                 # 320 frames
  .venv/bin/python tools/emeo_detailed/render.py <group>                                              # own/sheets/<group>.jpg
  ```

  - `--context simple` fills the other groups with the yaml stand-ins so that your region sits in a full scene.
  - Compare your `regions.<group>` numbers with `own/eval_reference.json` → `summary.reference.regions.<group>` (the target) and `summary.simple` (the floor).
  - Look at the sheet. Don't claim success from the numbers alone.
- Coordinate with the neighbouring groups at the borders:
  - shared rods and posts belong to the group named in the catalogue;
  - `rod_c` is in `side_keys_guards`, but the low-C/Eb sleeve on it is in `bottom`.

## Evaluation numbers

`own/eval_reference.json` holds the reference transplant (target) and the yaml simple model (floor), overall and per group region, video (all 320 frames) and photos. Per-group region numbers depend only on the catalogue regions, so they are comparable across all mesh sets. They are not comparable with the older `photomeasure/update/eval.json` regions.
