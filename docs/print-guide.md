# Printing and assembly (V1)

Printer: Prusa CORE One (250 × 220 × 270 mm), every part fits. Material: **ASA** (stays stable on a hot stage / in a car), cover plate D in **white/natural** so the LED ring glows through.

## Parts (build with `cd cad && python build.py`)

| File | Part | Notes |
|---|---|---|
| A_collar_bow | Collar + U-bend | Contains Nerd-Sniped's clamp socket (OCL v1 remix), inserts re-bored for M3. Supports in the bend. Two drain holes at the lowest point. |
| B_leg_controls | Straight leg, both control pads | Player's left (+z): 3 toggles (MIDI / Pi / LED), Pi button, headphone jack (D-size), USB-C charge slot. Player's right (−z): MIDI socket (D-size), 2 inserts for the TX02 cradle. Vents. |
| C_bell_rim | Flare + rim with Ø154 mm screen pocket | Print rim-down with organic supports. |
| D_cover_plate | V1 cover for the screen pocket | LED ring seat behind a 1 mm skin. Add your logo in the slicer. |
| E_tx02_cradle | Slide-in cradle for the midiBeam TX02 | Print flat. |
| F_hole_gauge | Test coupon | **Print first.** Toggle 6.2 / 6.4 / 6.7, button 16.2, D-size 24.2 + 2× 3.4, insert 4.0, USB-C slot. |
| G_clamp_half_NerdSniped | Removable clamp half | Unchanged original. |
| H_collar_fit_test | Socket region of A only (~36 cm³) | **Print second.** Fit on the EMEO with G before printing A. |

## Order

1. **F** – check every hole against the real part; report the best toggle size.
2. **H + G** on the EMEO: seats without wobble, clamp closes with 3× M3×20 without force, USB-C reachable with the A-to-C plug, nothing hits a key or the thumb rest.
3. **A, B, C, D, E**.

## Hardware

- A–B and B–C joints: 6× ruthex M3 × 5.7 insert (4.0 mm holes) + 6× M3 × 8
- Clamp G → A: 3× insert + 3× M3 × 20
- Cover plate: 4× insert (in D) + 4× M3 × 8 from inside through the rim ledge
- TX02 cradle: 2× insert (in B) + 2× M3 × 10 countersunk
- MIDI socket, headphone jack: 2× M3 × 10 + nuts each

## Weight and strength (check 30 Nov 2026)

Printed parts from the CAD volumes at solid ASA (1.07 g/cm³; 2.2 mm walls print solid): A 177 g, B 132 g, C 170 g, D 62 g, E 16 g, G 16 g = **≈ 570 g**. With electronics (≈ 340 g, assumed, sled not designed) and hardware the bell is **≈ 1.0 kg**, centre of mass ≈ 100 mm beside the EMEO axis. With the EMEO (1.7 kg) ≈ 2.7 kg. If it's too heavy, drop `wall` in `cad/esax/geom.py` to 1.8.

- **Shell:** the weakest section (collar end) has S ≈ 10 000 mm³. The bell's weight gives ≈ 1 N·m at the collar, ≈ 3 N·m with 3 g of jolts on stage: about 0.3 MPa in the wall, against ≈ 20 MPa for ASA across layers. The shell and the A–B / B–C joints (3× M3 each, ≈ 20 N per screw at 3 g) are far from their limits; only a drop onto a rim corner is a real risk.
- **Attachment to the EMEO is the weak link:** the whole moment and any twist about the EMEO axis go through the clamp on the 14 mm tall bottom ring. Nerd-Sniped's socket bore is Ø57.0, the owner's caliper gives the ring as Ø54.85 (st_ring, measured): about 1 mm of play all round, so the clamp only grips along two lines and the bell can rock and turn. Before printing A, check with H + G; likely fixes are a bore matched to Ø54.85 + 0.25 or a 1 mm TPU liner. A second support at the thumb hook was studied (30 Nov 2026, four concepts) and dropped: the owner prints V1 as is and judges the wobble on the real instrument first.
- **Mounting angle:** seat the bell directly opposite the thumb hook (decision #19), so the bell points straight away from the player.
- **Print A with the collar axis vertical** so the clamp's hoop forces run along the layers, not across them.
