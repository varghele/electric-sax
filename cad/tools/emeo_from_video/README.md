# emeo_from_video – EMEO MK1 silhouettes and camera calibration from the promo spin

Recovers clearance geometry of the EMEO MK1 body from the product spin on the
emeo.music homepage: per-frame silhouette masks, rotation angle per frame, the
rotation axis in the image, a perspective camera model and a provisional scale.
`reconstruct.py` (separate step) carves the geometry from these.

**Provenance / licence:** the video is EMEO's copyrighted promo render. It is used
here only for personal clearance modelling of the bell. The video, the frames, the
masks and any mesh derived from them stay in `cad/build/` (gitignored) and must
not be committed or attached to GitHub Releases.

## Run (from `cad/`)

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -r tools/emeo_from_video/requirements.txt   # ffmpeg must be on PATH
python -m tools.emeo_from_video.fetch       # -> build/emeo_scan/video/spin_2048x480.mp4 (HLS, -c copy)
python -m tools.emeo_from_video.masks       # -> build/emeo_scan/frames/, masks/ (~30 s)
python -m tools.emeo_from_video.calibrate   # -> build/emeo_scan/calib.json, diag/ (~30 s)
```

Source: bunny.net HLS `https://vz-ecb7a360-343.b-cdn.net/050cde87-29b4-413d-8f09-285356eedf07/480p/video.m3u8`,
needs `Referer: https://emeo.music/`. 2048×480, 24 fps, 366 frames. A re-download was checked
to give identical decoded frames (framemd5) on 17 Nov 2026.

## Outputs (`cad/build/emeo_scan/`)

| file | content |
|---|---|
| `masks/m_%03d.png` | silhouette, 0/255, frame index 0-based, 2048×480 |
| `masks/mask_stats.json` | per-frame contrast statistics + mask parameters |
| `calib.json` | the contract for `reconstruct.py` (frames / axis_px / camera / scale / rotation / conventions) plus per-revolution data and the evidence numbers |
| `diag/mask_contact_sheet.jpg` | every 8th frame with the mask outline (red = used) |
| `diag/axis_overlay.png` | both ends of 4 frames, axis line (yellow), tenon edges (magenta) |
| `diag/rotation_plots.png` | angle vs frame, matched lag, frame-to-frame change, quality, apparent width vs angle |
| `diag/camera_scale.png` | perspective test, diameter profile and scale measurement points |

## Conventions

- Pixels: x right, y down. Bottom end of the EMEO is on the **left**, neck socket on the right; no neck in the video.
- Object frame: **X** along the tube from the bottom end to the neck socket, **Y** = image up and
  **Z** = toward the camera at angle 0, right-handed.
- `angle_deg`: right-hand rotation about +X applied to the object (`world = R_x(angle) · p`).
  Positive = the top of the tube moves toward the camera, which is how the video plays, so the angle
  increases with the frame number: `angle = 360 · i / 122` (wrapped; `angle_unwrapped_deg` too).
- Angle 0 = frame 0 (366 frames are exactly 3 revolutions, so frames 0/122/244 show the same pose).
  At 0° the camera sees the player side (thumb rest, octave key, EMEO logo); the pearl key touches
  face the camera around 180° (frame ~61). No geometric meaning beyond that; register to CAD later.
- Units in the camera model: one pixel at the depth of the rotation axis. `mm = px · mm_per_px`.
  `distance_px` (camera to axis) equals `f_px` by this definition. Projection formula: `calib.json → conventions.projection`.
- Scale is a single number, `scale.mm_per_px`. To replace it by the owner's caliper reading set
  `SCALE_OVERRIDE` in `calibrate.py` (or edit `calib.json`) – nothing else depends on it.

## Findings (17 Nov 2026)

**Rotation.** Period 122 frames (satin↔gold IoU peak at lag 244.05 → 122.02; 366/3 = 122 used).
Constant speed: per-frame matched lag satin→gold has sd 0.75 frames and no trend, frame-to-frame
silhouette change is the same at start, end and across the finish crossfades – no easing.
Direction: from the perspective sign (below) and independently from the image motion of the
front surface (features crossing the tube middle move down in 86 % of steps).

**Camera: perspective**, f ≈ 6170 ± 140 px (horizontal FOV ≈ 19°), principal point at the image
centre (fitted cx = 1014 ± 11). Evidence: ~540 KLT feature tracks were fitted with a sinusoid
of the rotation frequency. Orthographic projection predicts no horizontal oscillation; instead
every track has an x-oscillation in quadrature with its vertical motion whose relative size
grows linearly with distance from the image centre (slope 1/f, zero at cx), i.e. near-side
points spread out from the centre. Size of the effect: a key 80 px off the axis at the ends
(±900 px from centre) shifts ±12 px horizontally over a turn – too large to ignore.
cy cannot be observed; assumed 240 (the axis is at y ≈ 239).

**Axis.** From mirror symmetry (rotation by 180° = mirror about the axis): y = 239.02 at x = 1024,
slope −0.0007 (tilt −0.04°), sd 0.43 px over 49 gold pairs; the satin revolution gives
238.16 / −0.0007 (sd 1.1 px). Independent check: the centre of the tenon's wobble circle lies
within 0.4–0.5 px of that line in both revolutions.

**Per-revolution placement (important).** The three finishes are separate scene instances. The
camera and rotation axis are the same, but the object sits slightly differently relative to
the axis in each revolution: the bare tenon cylinder circles the axis with radius 1.9 px
(satin), ~4.3 px (black) and 5.4 px (gold) at different phases; same-angle satin vs gold masks
need shifts of up to ~9 px to align. Therefore `use = true` only for the gold revolution
(frames 244–365, incl. its 12 fade-in frames; full 360°). Satin masks are good but need a
per-revolution pose correction before they can be combined; black masks lose dark parts.
Because the gold object is not exactly coaxial with the rotation axis, the reconstructed tube axis
will be slightly tilted/offset (~5 px ≈ 1.5 mm at the tenon) in the object frame; re-fit the tube axis afterwards.

**Masks.** Background is flat 27,27,27 (exact away from the object). The render draws a dark rim
(darker than the background) around the silhouette and the shadowed underside fades into the
background, so a plain threshold loses 8–16 px of tube diameter on the satin finish. Masks use
hysteresis (|Δ| ≥ 12 core, ≥ 4 within 10 px), include the dark rim, close 5 px, and fill enclosed
regions unless they contain true background (≤ 2 levels off). Tenon width then agrees between
finishes (median satin 94, black 95.5, gold 96 px). Remaining issues: masks are probably 1–3 px fat
in places (rim/haze), real gaps < ~4 px between rods are closed, the satin bottom edge is still lost
in ~10 % of frames (tenon width p10 88 px), black frames have holes in pads/cups. `mask_quality` =
best-shift IoU against the same angle in another revolution × fraction of mask pixels with direct
contrast evidence (gold ≈ 0.92, satin ≈ 0.90, black ≈ 0.88 – the metric does not fully capture the
black losses; black is excluded by `use` anyway). A dark region left of the bottom ring
(up to ~15–20 px) is included as object – probably the black bottom cap, not verified.

**Scale candidates (all weak, they disagree by up to 14 %):**

| source | mm | px | mm/px |
|---|---|---|---|
| bottom OD (catalog, `derived`) – widest diameter at the bottom ring, x≈205 | 57.0 | 192 | **0.297** (used) |
| OD 100–130 mm from the bottom (`derived`) – min diameter in that window | 50.5 | 158 | 0.319 |
| product length (`product`, probably incl. neck) vs silhouette length | 500 | 1788 | 0.280 (upper bound if it includes the neck) |

Bottom/OD-100 ratio measured 1.21 vs 1.13 expected. At 0.297 mm/px the body would be 531 mm
long, longer than the 500 mm product length – so either the derived ODs or the px diameters
(the bottom ring may not be what the clamp grips) are off. Replace with a caliper reading.

## Simplified look-alike model (`primitives.py`, `emeo_model.py`)

The visual hull fills every gap between keys. `emeo_model.py` instead builds the EMEO from primitives (lathe body,
discs for cups and pearl touches, rods, posts, boxes, strap ring), driven only by `cad/components/emeo_model.yaml`
(one entry per feature: position in the tube frame, size, `confidence` video/assumed/measured, `method` with the
frames and pixels used). Replace entries with caliper values (`confidence: measured`, not rescaled).

```bash
python -m tools.emeo_from_video.primitives tracks     # KLT point cloud (3D fit per track) -> build/emeo_scan/simple/
python -m tools.emeo_from_video.emeo_model --validate # -> build/emeo_scan/emeo_simple{,_brass,_pearl,_black}.stl,
                                                      #    emeo_simple_report.json, diag/simple_vs_frame_*.png
python -m tools.emeo_from_video.emeo_model --scale length   # body = 483.5 mm (Nerd-Sniped) instead of 0.2968 mm/px
```

Measuring helpers in `primitives.py`: `triangulate([(frame, u, v), ...])` (same point clicked in >= 2 gold frames
-> s, theta, r with the calib camera), `fit_rod(...)` (line through KLT points), `strip(...)`/`grid(...)` (frame crops
with a pixel grid), `emeo_model.overlay(...)` (model blended onto frames). `scale.active` in the yaml switches all
non-caliper lengths with one factor. The fit check keeps the hull (`emeo_mk1`) as the clearance body; the simple model
(`emeo_mk1_simple`) is info only and is what the viewer shows (hull behind the "Video hull" toggle).
