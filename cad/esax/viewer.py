"""Build the self-contained three.js preview page (cad/build/viewer.html).

Meshes are decimated and embedded as base64 so the page works offline / as a published artifact.
"""
from pathlib import Path
import base64, json, os
import numpy as np, trimesh
from .geom import PTS, TAN, DIST, P, frame, idx_at_y_leg, profile, face_point

HERE = Path(__file__).resolve().parent.parent


def _enc(a):
    return base64.b64encode(np.ascontiguousarray(a).tobytes()).decode()


def _pack(m, target=None):
    if target and len(m.faces) > target:
        m = m.simplify_quadric_decimation(face_count=target)
    return dict(v=_enc(m.vertices.astype(np.float32)), f=_enc(m.faces.astype(np.uint32)),
                nv=len(m.vertices), nf=len(m.faces))


def _padp(phi, y, v):
    i = idx_at_y_leg(y); a, k, w = profile(DIST[i]); _, n, t = face_point(i, phi)
    vv = np.cross(n, t)
    return (PTS[i] + n * a + vv * v).tolist(), n.tolist()


def build_viewer(build_dir: Path, out_html: Path):
    load = lambda n: trimesh.load(build_dir / f'{n}.stl')
    meshes = dict(A=_pack(load('A_collar_bow'), 30000), B=_pack(load('B_leg_controls')),
                  C=_pack(load('C_bell_rim')), G=_pack(load('G_clamp_half_NerdSniped'), 8000))
    # cover plate seated in the rim pocket
    e = len(PTS) - 1; pe, te = PTS[e], TAN[e]; Ne, Be = frame(te)
    cov = load('D_cover_plate'); T = np.eye(4)
    T[:3, 0] = Ne; T[:3, 1] = Be; T[:3, 2] = -te; T[:3, 3] = pe + te * P['rim_plate']
    cov.apply_transform(T); meshes['D'] = _pack(cov)
    # TX02 cradle on the -z pad (player's right)
    cr = load('E_tx02_cradle'); T = np.eye(4)
    T[:3, 0] = [0, 1, 0]; T[:3, 1] = [1, 0, 0]; T[:3, 2] = [0, 0, -1]; T[:3, 3] = [-116, 85, -46]
    cr.apply_transform(T); meshes['E'] = _pack(cr)
    tx = trimesh.creation.box([62, 48, 15]); tx.apply_translation([-1, 0, 3 + 7.8]); tx.apply_transform(T)
    meshes['TX'] = _pack(tx)
    # the player's own S-bow on top of the EMEO
    sb = trimesh.load(HERE / 'vendor' / 's-bow' / 's_bow_v3.3mf', force='mesh')
    sb.apply_translation([0, 482.6, 0]); meshes['S'] = _pack(sb, 10000)
    # optional: EMEO envelope reconstructed from the promo video (tools/emeo_from_video), global frame
    # EMEO references (tools/emeo_from_video, global frame): the primitive look-alike (emeo_simple*.stl, split by
    # material) is shown as the EMEO; the conservative video hull stays available as a ghost toggle.
    from .components import reference_meshes, emeo_mount
    for rid, part, m in reference_meshes():
        if part == 'emeo_mk1_simple':
            d = HERE / 'build' / 'emeo_scan'
            # ESAX_EMEO picks the EMEO shown (all in the global frame, split by material where available):
            #   own (default when built): our own detailed model, `python -m tools.emeo_detailed.build` ->
            #       build/emeo_detailed/emeo_own_*.stl (no third-party geometry, publishable).
            #   yas: photo-measured model with keywork from the owner's licensed YAS-280 model
            #       (emeo_scan/photomeasure/update/emeo_transplant_*.stl). Local only: never commit or publicly share
            #       a viewer.html or images built with it.
            #   simple: the primitive model built from emeo_model.yaml (owner + photo measurements).
            #   hybrid: the video-reconstruction hybrid (one material).
            want = os.environ.get('ESAX_EMEO', 'own')
            hy = d / 'emeo_hybrid.stl'
            if want == 'hybrid' and hy.exists():
                meshes['EMEO_B'] = _pack(trimesh.load(hy, force='mesh').apply_transform(emeo_mount()))
                continue
            srcs = {'own': (HERE / 'build' / 'emeo_detailed', 'emeo_own_{}.stl'),
                    'yas': (d / 'photomeasure' / 'update', 'emeo_transplant_{}.stl')}
            src_dir, pat = srcs.get(want, (None, None))
            detailed = src_dir is not None and (src_dir / pat.format('brass')).exists()
            for key, name, target in (('EMEO_B', 'brass', 300000), ('EMEO_P', 'pearl', 40000), ('EMEO_K', 'black', 60000)):
                f = src_dir / pat.format(name) if detailed else d / f'emeo_simple_{name}.stl'
                if f.exists():
                    meshes[key] = _pack(trimesh.load(f).apply_transform(emeo_mount()), target if detailed else None)
        else:
            meshes['EMEO_H'] = _pack(m, 30000)
    # LED ring glow just in front of the cover skin
    ring = trimesh.creation.annulus(r_min=17, r_max=22, height=0.4, sections=64)
    Tr = np.eye(4); Tr[:3, 0] = Ne; Tr[:3, 1] = Be; Tr[:3, 2] = te; Tr[:3, 3] = pe + te * (P['rim_plate'] + 0.35)
    ring.apply_transform(Tr); meshes['R'] = _pack(ring)

    hw = []
    for y, v, kind in [(28, -15, 'toggle'), (28, 0, 'toggle'), (28, 15, 'toggle'), (52, 0, 'button'),
                       (82, 0, 'djack'), (110, 0, 'usbc')]:
        p, n = _padp(90, y, v); hw.append(dict(p=p, n=n, kind=kind))
    p, n = _padp(270, 32, 0); hw.append(dict(p=p, n=n, kind='midi'))

    ex = dict(A=[0, 0, 0], B=[0, 1, 0], C=(np.array([0, 1, 0]) * 1.6 + te * 0.8).tolist(),
              D=(te * 2.6 + np.array([0, 1.6, 0])).tolist(), E=[0, 0, -1.2], TX=[0, 0, -1.9],
              G=[-1.0, 0, 0], R=(te * 2.6 + np.array([0, 1.6, 0])).tolist())
    data = json.dumps(dict(meshes=meshes, hw=hw, explode=ex,
                           rim=dict(p=(pe + te * P['rim_plate']).tolist(), t=te.tolist())))
    tpl = (HERE / 'viewer' / 'template.html').read_text()
    out_html.write_text(tpl.replace('__DATA__', data))
    return out_html
