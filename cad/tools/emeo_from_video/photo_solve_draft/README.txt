Draft prototypes (Nov 2026) for measuring the EMEO from the owner's photos (photos stay out of git).
They expect the photo downloads (batch1/, batch2/, photos_all/, db2/) in the working directory.

ana3.py  camera calibration from the big ChArUco card in every photo (K2.npy, dist2.npy)
ba.py    bundle adjustment of the marker bands + camera poses (markers3d.npy); 34 photos, 1.1 px rms
geo.py   band rings, axis, tilt, band length per turn (band B: 170 mm vs owner's 169)
fit.py   joint axis + radius profile from silhouette edges (dynamic programming over s)

Findings: unconstrained, fit.py measures the keywork envelope, not the tube. Constrained to r <= 24.75 above
s 25, it matches the anchor-rescaled video profile within ~1-2 mm below s 300, not above. The tube profile
in emeo_model.yaml therefore stays the video profile anchored to the measured stations (confidence video).
To be turned into a proper photo_solve.py if more photo measuring is needed.
