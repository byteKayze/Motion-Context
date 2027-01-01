#!/usr/bin/env python3
"""Request-local raster font cache regression: real MCP, synthetic text, pinned QA fonts."""
import argparse
import hashlib
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from protocol_smoke import Wire
from typography_smoke import call, entry


def main():
    p = argparse.ArgumentParser()
    p.add_argument('binary', type=pathlib.Path)
    p.add_argument('--fonts', type=pathlib.Path,
                   default=ROOT / 'tests/fixtures/visual/fonts')
    args = p.parse_args()
    original = args.fonts / 'ibm-plex-sans/IBMPlexSans_700Bold.ttf'
    alternate = args.fonts / 'space-grotesk/SpaceGrotesk_400Regular.ttf'
    with tempfile.TemporaryDirectory(prefix='motion-font-cache-') as scratch:
        root = pathlib.Path(scratch)
        shutil.copyfile(original, root / 'same.ttf')
        shutil.copyfile(original, root / 'alias.ttf')
        shutil.copyfile(alternate, root / 'different.ttf')
        w = Wire(args.binary.resolve(), root, 'legacy')

        def plan(names):
            return {'width': 640, 'height': 360, 'fps': 24,
                    'duration_ms': 1000, 'background': '#000000', 'layers': [],
                    'text_layers': [entry('Motion AV office 123', font, 20, 45 + i * 48,
                                          size=26+i) for i, font in enumerate(names)]}

        def render(label, names):
            data = plan(names)
            call(w, 'validate_tween_plan', {'plan': data})
            output = label + '.mp4'
            call(w, 'render_tween', {'plan': data, 'output': output})
            raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(root / output),
                                           '-map', '0:v:0', '-f', 'rawvideo', '-pix_fmt', 'gray',
                                           'pipe:1'], timeout=30)
            assert len(raw) == 640*360*24 and any(raw), label
            print('PASS', label, '24/24 decoded frames', flush=True)
            return hashlib.sha256(raw).hexdigest()

        try:
            w.initialize()
            first = render('same', ['same.ttf'] * 6)
            assert render('alias', ['same.ttf', 'alias.ttf'] * 3) == first
            assert render('mixed', ['same.ttf', 'different.ttf'] * 3) != first
            shutil.copyfile(alternate, root / 'same.ttf')
            assert render('same-name-new-bytes', ['same.ttf'] * 6) != first
            (root / 'same.ttf').write_bytes(b'invalid font')
            call(w, 'validate_tween_plan', {'plan': plan(['same.ttf'] * 6)}, True)
            call(w, 'validate_tween_plan', {'plan': plan(['alias.ttf', 'missing.ttf'])}, True)
            shutil.copyfile(original, root / 'same.ttf')
            assert render('restored', ['same.ttf'] * 6) == first
            print('PASS cache isolation and invalid/missing font denial')
        finally:
            w.close()


if __name__ == '__main__':
    main()
