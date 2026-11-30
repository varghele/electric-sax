"""Render README images from build/viewer.html in headless Chromium.

    exploded.gif  – camera swings around the bell while the parts explode and come back together;
                    the camera is refitted to the parts every frame, so it pulls back as they separate
    exploded.png  – still of the fully exploded three-quarter view
    bell_concept.png – assembled bell on the EMEO in four views (collar + bend close-up, three-quarter, into the
                    bell from the audience, side), captioned

Needs `pip install playwright pillow` and `python -m playwright install chromium`.
The viewer loads three.js from a CDN, so this needs internet access.
"""
from pathlib import Path
import io, math
import numpy as np
from PIL import Image

GIF_SIZE = (540, 600)      # portrait: the exploded parts stack vertically
STILL_SIZE = (1080, 1200)
FRAMES = 72                # one full explode/collapse cycle
FRAME_MS = 70
SWING_DEG = 35             # camera azimuth swing either side of the three-quarter view
MARGIN = 1.08              # breathing room around the parts


def _rot_y(v, deg):
    a = math.radians(deg); c, s = math.cos(a), math.sin(a)
    return np.array([c * v[0] + s * v[2], v[1], -s * v[0] + c * v[2]])


def _fit(b, d):
    """Camera (pos, target) looking along -d that fits the box b (from esaxViewer.bounds()) in the frame."""
    lo, hi = np.array(b['min']), np.array(b['max']); c = (lo + hi) / 2
    f = -d / np.linalg.norm(d)
    r = np.cross(f, [0, 1, 0]); r /= np.linalg.norm(r); u = np.cross(r, f)
    tv = math.tan(math.radians(b['fov'] / 2)); th = tv * b['aspect']
    dist = 0.0
    for k in range(8):
        q = np.where([k & 1, k & 2, k & 4], hi, lo) - c
        x, y, z = q @ r, q @ u, q @ f
        dist = max(dist, abs(x) * MARGIN / th - z, abs(y) * MARGIN / tv - z)
    return (c - f * dist).tolist(), c.tolist()


def _shot(page, size):
    page.evaluate('esaxViewer.render()')
    return Image.open(io.BytesIO(page.screenshot(clip=dict(x=0, y=0, width=size[0], height=size[1]))))


def _open(browser, html, size):
    """Open the viewer without UI, with the EMEO (video hull if built, else stand-in) and S-bow; return (page, three-quarter view direction)."""
    page = browser.new_page(viewport=dict(width=size[0], height=size[1]), device_scale_factor=1,
                            color_scheme='dark')
    page.goto(html.resolve().as_uri())
    page.wait_for_function('window.esaxViewer !== undefined', timeout=60000)
    page.evaluate('esaxViewer.capture(true); esaxViewer.sax(true)')
    q = page.evaluate('esaxViewer.views.q')
    return page, np.array(q['pos'], float) - np.array(q['tgt'], float)


def _pose(page, s, d):
    page.evaluate('s => esaxViewer.explode(s)', s)
    pos, tgt = _fit(page.evaluate('esaxViewer.bounds()'), d)
    page.evaluate('([p, t]) => esaxViewer.view(p, t)', [pos, tgt])


def render_images(viewer_html: Path, out_dir: Path):
    from playwright.sync_api import sync_playwright
    out_dir.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader'])

        page, d = _open(browser, viewer_html, GIF_SIZE)
        frames = []
        for i in range(FRAMES):
            u = i / FRAMES
            s = min(1.0, (0.5 - 0.5 * math.cos(2 * math.pi * u)) * 1.15)   # 0 -> 1 -> 0, eased, short hold
            _pose(page, s, _rot_y(d, SWING_DEG * math.sin(2 * math.pi * u)))
            frames.append(_shot(page, GIF_SIZE).convert('RGB'))
        page.close()

        # one shared palette keeps the background from flickering between frames
        pal = frames[FRAMES // 2].quantize(colors=128, method=Image.Quantize.MEDIANCUT)
        gif = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f in frames]
        gif_path = out_dir / 'exploded.gif'
        gif[0].save(gif_path, save_all=True, append_images=gif[1:], duration=FRAME_MS, loop=0, optimize=True)

        page, d = _open(browser, viewer_html, STILL_SIZE)
        _pose(page, 1.0, d)
        png_path = out_dir / 'exploded.png'
        _shot(page, STILL_SIZE).save(png_path, optimize=True)
        concept_path = _concept(browser, viewer_html, out_dir)
        browser.close()
    return gif_path, png_path, concept_path


CONCEPT_TILE = (640, 760)


def _concept(browser, viewer_html, out_dir):
    """Four captioned views of the assembled bell on the EMEO -> bell_concept.png."""
    from PIL import ImageDraw, ImageFont
    from .geom import PTS, TAN
    pe, te = PTS[-1], TAN[-1]
    page, d = _open(browser, viewer_html, CONCEPT_TILE)
    _pose(page, 0.0, d)
    tiles = []
    def shot(title, pos=None, tgt=None, fit_dir=None):
        if fit_dir is not None:
            pos, tgt = _fit(page.evaluate('esaxViewer.bounds()'), np.asarray(fit_dir, float))
        page.evaluate('([p, t]) => esaxViewer.view(p, t)', [list(map(float, pos)), list(map(float, tgt))])
        tiles.append((title, _shot(page, CONCEPT_TILE).convert('RGB')))
    shot('collar + U-bend close-up', pos=[260, 60, 520], tgt=[-60, -40, 0])
    shot('three-quarter view (player\'s left)', fit_dir=d)
    shot('into the bell (from the left front)', pos=(pe + te * 700 + np.array([0, 0, -120])).tolist(), tgt=pe.tolist())
    shot('side view (bend plane)', fit_dir=[0, 0, -1])
    page.close()
    W, H = CONCEPT_TILE; top = 90
    sheet = Image.new('RGB', (W * len(tiles), H + top), (27, 31, 37))
    dr = ImageDraw.Draw(sheet)
    def font(sz):
        for f in ('DejaVuSans.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'):
            try: return ImageFont.truetype(f, sz)
            except OSError: pass
        return ImageFont.load_default()
    dr.text((24, 18), 'EMEO hex bell V1 – S-bow design language: concave hex faces, sharp edges', fill=(232, 234, 236), font=font(30))
    for k, (title, im) in enumerate(tiles):
        sheet.paste(im, (k * W, top))
        dr.text((k * W + 24, top - 30), title, fill=(170, 178, 186), font=font(21))
    path = out_dir / 'bell_concept.png'
    sheet.save(path, optimize=True)
    return path
