"""Download the EMEO homepage spin video (480p HLS rendition) with ffmpeg.

    cd cad && python -m tools.emeo_from_video.fetch [--force]

The video is EMEO's copyrighted promo render. It is used for personal clearance
modelling only and must never be committed or attached to a release; it lands in
cad/build/ (gitignored).
"""
import argparse
import subprocess

from .common import VIDEO

URL = ('https://vz-ecb7a360-343.b-cdn.net/050cde87-29b4-413d-8f09-285356eedf07/'
       '480p/video.m3u8')
REFERER = 'https://emeo.music/'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--force', action='store_true', help='re-download even if the file exists')
    a = ap.parse_args()
    if VIDEO.exists() and not a.force:
        print(f'{VIDEO} exists (use --force to re-download)')
        return
    VIDEO.parent.mkdir(parents=True, exist_ok=True)
    cmd = ['ffmpeg', '-y', '-headers', f'Referer: {REFERER}\r\n', '-i', URL,
           '-c', 'copy', str(VIDEO)]
    print(' '.join(cmd))
    subprocess.run(cmd, check=True)
    print(f'wrote {VIDEO}')


if __name__ == '__main__':
    main()
