"""python -m core render path/to/state/session.json"""
import sys
import time

from core import render


def main(argv):
    if len(argv) != 2 or argv[0] != 'render':
        sys.exit(__doc__)
    t0 = time.time()
    session, root = render.load(argv[1])
    had_base = session['master'].get('baseDb') is not None
    render.render_mix(session, root)
    if not had_base:
        render.save(session, root)  # keep the computed master level so later renders match
    print(f"rendered {len(session['cues'])} cues to {root / 'out'} in {time.time() - t0:.1f}s")


if __name__ == '__main__':
    main(sys.argv[1:])
