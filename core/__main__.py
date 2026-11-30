"""Audio generator engine.

python -m core new path/to/project video.mp4       a new project scored to that video
python -m core render path/to/state/session.json   render the mix, the limited final and the video
python -m core serve [project] --stdio              JSON-RPC over stdin/stdout (how Orchestra runs it)
python -m core serve [project] [--port 8765]        the editor and JSON-RPC over HTTP on 127.0.0.1
                                                    (opens the browser; --no-open to skip)
"""
import sys
import time

from core import render


def cmd_render(path):
    t0 = time.time()
    session, root = render.load(path)
    had_base = session['master'].get('baseDb') is not None
    render.render_mix(session, root)
    if not had_base:
        render.save(session, root)  # keep the computed master level so later renders match
    done = render.finish(session, root)
    render.write_outputs(root, ['out/mix/mix.wav', 'out/stems/sfx.wav', 'out/stems/music.wav']
                         + [str(f.relative_to(root)).replace('\\', '/') for f in done])
    print(f"rendered {len(session['cues'])} cues to {root / 'out'} in {time.time() - t0:.1f}s")
    for f in done:
        print('  ', f.relative_to(root))
    if not done:
        print('  ffmpeg not found: wrote mix.wav and stems only (no limiter, no video)')


def cmd_new(folder, video):
    """A new project: the video copied into inputs/, an empty session timed to it."""
    import shutil
    from pathlib import Path
    from core.engine import Engine, RpcError
    root, src = Path(folder), Path(video)
    if not src.is_file():
        sys.exit(f'no video at {src}')
    if (root / 'state' / 'session.json').exists():
        sys.exit(f'{root} already has a session')
    (root / 'inputs').mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, root / 'inputs' / src.name)
    try:
        s = Engine().call('session.create', dict(path=str(root), video=f'inputs/{src.name}'))['session']
    except RpcError as e:
        sys.exit(str(e))
    print(f"new project in {root} ({s['duration']:.2f} s). Open it with: python -m core serve {root}")


def cmd_serve(args):
    from core import server
    project = next((a for a in args if not a.startswith('--') and not a.isdigit()), None)
    if '--stdio' in args:
        server.serve_stdio(project)
    else:
        port = int(args[args.index('--port') + 1]) if '--port' in args else 8765
        server.serve_http(port, project, open_browser='--no-open' not in args)


def main(argv):
    if argv[:1] == ['render'] and len(argv) == 2:
        cmd_render(argv[1])
    elif argv[:1] == ['new'] and len(argv) == 3:
        cmd_new(argv[1], argv[2])
    elif argv[:1] == ['serve']:
        cmd_serve(argv[1:])
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main(sys.argv[1:])
