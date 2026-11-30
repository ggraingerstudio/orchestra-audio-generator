"""The engine: one open session, edits as JSON Patch with undo, renders as background jobs.

Transport-free: core/server.py exposes call() over stdio and HTTP. Every UI edit and every
agent edit goes through session.patch (or cue.set, which builds a patch), so undo covers both.
"""
import copy
import json
import queue
import random
import shutil
import threading
import traceback
import zlib
from pathlib import Path

import soundfile as sf

import recipes
from core import analyze, render, suggest, synth

VERSION = '0.2.0'


class RpcError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Cancelled(Exception):
    pass


# ---------------- JSON Patch (RFC 6902: add, remove, replace, move, copy, test) ----------------
def _parts(path):
    if path == '':
        return []
    if not path.startswith('/'):
        raise RpcError(-32602, f'bad path {path!r}')
    return [p.replace('~1', '/').replace('~0', '~') for p in path[1:].split('/')]


def _walk(doc, parts):
    for p in parts:
        doc = doc[int(p)] if isinstance(doc, list) else doc[p]
    return doc


def _get(doc, path):
    try:
        return _walk(doc, _parts(path))
    except (KeyError, IndexError, ValueError, TypeError):
        raise RpcError(-32602, f'no value at {path!r}')


def _put(doc, path, value, replace):
    *head, last = _parts(path)
    parent = _get(doc, '/' + '/'.join(head) if head else '')
    if isinstance(parent, list):
        i = len(parent) if last == '-' else int(last)
        if replace:
            parent[i] = value
        else:
            parent.insert(i, value)
    else:
        if replace and last not in parent:
            raise RpcError(-32602, f'no value at {path!r}')
        parent[last] = value


def _remove(doc, path):
    *head, last = _parts(path)
    parent = _get(doc, '/' + '/'.join(head) if head else '')
    try:
        return parent.pop(int(last)) if isinstance(parent, list) else parent.pop(last)
    except (KeyError, IndexError, ValueError):
        raise RpcError(-32602, f'no value at {path!r}')


def apply_patch(doc, ops):
    """Apply ops to a copy of doc; all or nothing."""
    doc = copy.deepcopy(doc)
    for op in ops:
        kind, path = op.get('op'), op.get('path', '')
        if kind == 'add':
            _put(doc, path, copy.deepcopy(op['value']), False)
        elif kind == 'replace':
            _put(doc, path, copy.deepcopy(op['value']), True)
        elif kind == 'remove':
            _remove(doc, path)
        elif kind == 'move':
            _put(doc, path, _remove(doc, op['from']), False)
        elif kind == 'copy':
            _put(doc, path, copy.deepcopy(_get(doc, op['from'])), False)
        elif kind == 'test':
            if _get(doc, path) != op['value']:
                raise RpcError(-32001, f'test failed at {path!r}')
        else:
            raise RpcError(-32602, f'unknown op {kind!r}')
    return doc


# ---------------- the engine ----------------
CUE_FIELDS = {'take', 'gainDb', 'fadeIn', 'fadeOut', 'len', 'shift', 'mute', 't', 'lane', 'label', 'note', 'wet'}


class Engine:
    def __init__(self, emit=lambda event, data: None, claude=suggest.run_claude):
        self.emit = emit
        self.claude = claude  # (prompt, cwd) -> reply text; tests pass a stand-in
        self.session = None
        self.root = None
        self.undo_stack, self.redo_stack = [], []
        self.lock = threading.RLock()
        self.jobs = {}
        self.queue = queue.Queue()
        self._next_job = 0
        threading.Thread(target=self._worker, daemon=True).start()

    # ---- dispatch ----
    def call(self, method, params=None):
        fn = self.METHODS.get(method)
        if fn is None:
            raise RpcError(-32601, f'unknown method {method!r}')
        params = params or {}
        if method not in ('describe', 'session.open', 'session.create') and self.session is None:
            raise RpcError(-32002, 'no session open')
        return fn(self, **params) if isinstance(params, dict) else fn(self, *params)

    def describe(self):
        import recipes
        import recipes.trailer  # noqa: F401  (registers the bundled pack)
        return dict(name='Audio generator', version=VERSION, format='orchestra-audio/1',
                    recipes=sorted(recipes.RECIPES), providers=[])

    # ---- session ----
    def session_open(self, path):
        p = Path(path)
        p = p / 'state' / 'session.json' if p.is_dir() else p
        if not p.exists():
            raise RpcError(-32602, f'no session at {p}')
        with self.lock:
            self.session, self.root = render.load(p)
            self.undo_stack, self.redo_stack = [], []
        return self.session_get()

    def session_create(self, path, duration=None, video=None, length=None, lanes=None):
        """A new project folder. With video (a path inside the folder, such as inputs/cut.mp4) the
        duration comes from the video."""
        root = Path(path)
        if (root / 'state' / 'session.json').exists():
            raise RpcError(-32602, f'a session already exists in {root}')
        if video:
            ff = render.ffmpeg()
            if not ff or not (root / video).is_file():
                raise RpcError(-32602, f'cannot read the video {video!r} in {root} (is ffmpeg installed?)')
            duration = analyze.probe(ff, root / video)[0]
        if not duration:
            raise RpcError(-32602, 'give a duration or a video')
        s = dict(format='orchestra-audio/1', sampleRate=48000, duration=round(float(duration), 3),
                 length=float(length or duration), tempo=dict(bpm=120, key='C', beatOffset=0.0),
                 video=dict(path=video, offset=0.0), markers=[], lanes=lanes or [], cues=[],
                 music=None, fx=dict(gainDb=0.0), master=dict(baseDb=None, gainDb=0.0, endFade=0.3, limiter=dict(ceiling=0.84)))
        render.save(s, root)
        return self.session_open(root)

    def session_get(self):
        with self.lock:
            return dict(session=self.session, root=str(self.root),
                        canUndo=bool(self.undo_stack), canRedo=bool(self.redo_stack))

    def _commit(self, new):
        """Swap in a new session, keep the old one for undo, save, tell listeners."""
        self.undo_stack.append(self.session)
        del self.undo_stack[:-200]
        self.redo_stack.clear()
        self.session = new
        render.save(new, self.root)
        self.emit('session_changed', dict(canUndo=True, canRedo=False))

    def session_patch(self, ops):
        with self.lock:
            self._commit(apply_patch(self.session, ops))
        return dict(ok=True)

    def session_undo(self):
        with self.lock:
            if not self.undo_stack:
                return dict(ok=False)
            self.redo_stack.append(self.session)
            self.session = self.undo_stack.pop()
            render.save(self.session, self.root)
            self.emit('session_changed', dict(canUndo=bool(self.undo_stack), canRedo=True))
        return dict(ok=True)

    def session_redo(self):
        with self.lock:
            if not self.redo_stack:
                return dict(ok=False)
            self.undo_stack.append(self.session)
            self.session = self.redo_stack.pop()
            render.save(self.session, self.root)
            self.emit('session_changed', dict(canUndo=True, canRedo=bool(self.redo_stack)))
        return dict(ok=True)

    # ---- cue helpers (each one is a patch, so undo covers them) ----
    def _cue_index(self, cue_id):
        for i, c in enumerate(self.session['cues']):
            if c['id'] == cue_id:
                return i
        raise RpcError(-32602, f'no cue {cue_id!r}')

    def cue_set(self, id, patch):
        bad = set(patch) - CUE_FIELDS
        if bad:
            raise RpcError(-32602, f'cannot set {sorted(bad)} with cue.set')
        with self.lock:
            i = self._cue_index(id)
            ops = [dict(op='replace' if k in self.session['cues'][i] else 'add', path=f'/cues/{i}/{k}', value=v)
                   for k, v in patch.items()]
            if 'take' in patch and patch['take'] not in {t['id'] for t in self.session['cues'][i]['takes']}:
                raise RpcError(-32602, f"cue {id!r} has no take {patch['take']!r}")
            return self.session_patch(ops)

    def cue_regenerate(self, id, variant=None):
        """Add a take with a fresh seed, select it, and render it. Returns the job."""
        with self.lock:
            i = self._cue_index(id)
            c = self.session['cues'][i]
            n = len(c['takes'])
            tid = _take_id(n)
            v = variant if variant is not None else random.randrange(4)
            seed = zlib.crc32(f"{id}/{tid}/{random.random()}".encode()) & 0x7fffffff
            self.session_patch([dict(op='add', path=f'/cues/{i}/takes/-', value=dict(id=tid, variant=v, seed=seed)),
                                dict(op='replace', path=f'/cues/{i}/take', value=tid)])
        return self.cue_render(id, takes=[tid])

    # ---- renders (background jobs on one worker thread) ----
    def _submit(self, kind, fn):
        with self.lock:
            self._next_job += 1
            jid = f'j{self._next_job}'
            self.jobs[jid] = dict(id=jid, kind=kind, state='queued', progress=0.0, result=None, error=None, cancel=False)
            snap, root = copy.deepcopy(self.session), self.root
        self.queue.put((jid, fn, snap, root))
        return dict(job=jid)

    def _worker(self):
        while True:
            jid, fn, snap, root = self.queue.get()
            job = self.jobs[jid]
            if job['cancel']:
                job['state'] = 'cancelled'
                continue
            job['state'] = 'running'

            def progress(frac, msg=''):
                if job['cancel']:
                    raise Cancelled()
                job['progress'] = round(frac, 3)
                self.emit('progress', dict(job=jid, progress=job['progress'], message=msg))

            try:
                job['result'] = fn(snap, root, progress)
                job['state'], job['progress'] = 'done', 1.0
                self.emit('job_done', dict(job=jid, result=job['result']))
            except Cancelled:
                job['state'] = 'cancelled'
                self.emit('job_done', dict(job=jid, cancelled=True))
            except Exception as e:  # report to the caller instead of killing the worker
                job['state'], job['error'] = 'error', f'{type(e).__name__}: {e}'
                self.emit('log', dict(level='error', job=jid, message=traceback.format_exc()))
                self.emit('job_done', dict(job=jid, error=job['error']))

    def cue_render(self, id, takes=None):
        with self.lock:
            cue = copy.deepcopy(self.session['cues'][self._cue_index(id)])
        want = [t for t in cue['takes'] if takes is None or t['id'] in takes]

        def run(snap, root, progress):
            out = []
            for k, t in enumerate(want):
                progress(k / len(want), f"{id} take {t['id']}")
                render.take_audio(root, cue, t)
                f = render.take_file(root, cue, t)
                out.append(dict(take=t['id'], file=str(f.relative_to(root)).replace('\\', '/')))
                self.emit('take_rendered', dict(cue=id, take=t['id'], file=out[-1]['file']))
            return dict(cue=id, takes=out)
        return self._submit('cue.render', run)

    def takes_files(self):
        """What is already rendered: {cues: {id: {take: path|null}}, music: path|null, video: path|null}."""
        with self.lock:
            s, root = self.session, self.root
            rel = lambda f: str(f.relative_to(root)).replace('\\', '/') if f.exists() else None  # noqa: E731
            cues = {c['id']: {t['id']: rel(render.take_file(root, c, t)) for t in c['takes']} for c in s['cues']}
            music = rel(render.music_file(root, s['music'])) if s.get('music') else None
            v = (s.get('video') or {}).get('path')
            return dict(cues=cues, music=music, video=v if v and (Path(root) / v).is_file() else None)

    def takes_prepare(self):
        """Render every cue's selected take and the music bed, so the editor can play the session."""
        def run(snap, root, progress):
            cues = snap['cues']
            for k, c in enumerate(cues):
                t = {t['id']: t for t in c['takes']}[c['take']]
                if not render.take_file(root, c, t).exists():
                    progress(k / max(1, len(cues)), c['id'])
                    render.take_audio(root, c, t)
                    f = str(render.take_file(root, c, t).relative_to(root)).replace('\\', '/')
                    self.emit('take_rendered', dict(cue=c['id'], take=t['id'], file=f))
            if snap.get('music') and not render.music_file(root, snap['music']).exists():
                progress(0.95, 'music')
                render.music_audio(root, snap['music'])
                self.emit('music_rendered', dict(file=str(render.music_file(root, snap['music']).relative_to(root)).replace('\\', '/')))
            return dict(ok=True)
        return self._submit('takes.prepare', run)

    # ---- suggestions ----
    def _video(self, snap, root):
        v = (snap.get('video') or {}).get('path')
        if not v or not (Path(root) / v).is_file():
            raise RpcError(-32003, 'This session has no video. Add one to inputs/ and set video.path first.')
        ff = render.ffmpeg()
        if not ff:
            raise RpcError(-32004, 'ffmpeg is not installed. Install it (winget install Gyan.FFmpeg) to analyse video.')
        return ff, Path(root) / v

    def state_get(self):
        """What earlier work left in state/: the last analysis and the brief (null when there is none)."""
        st = Path(self.root) / 'state'
        a, b = st / 'analysis.json', st / 'brief.md'
        return dict(analysis=json.loads(a.read_text(encoding='utf-8')) if a.exists() else None,
                    brief=b.read_text(encoding='utf-8') if b.exists() else None)

    def analyze_video(self):
        with self.lock:
            self._video(self.session, self.root)  # refuse now rather than in the job

        def run(snap, root, progress):
            ff, video = self._video(snap, root)
            progress(0.1, 'reading the video')
            a = analyze.analyze(ff, video)
            (Path(root) / 'state' / 'analysis.json').write_text(json.dumps(a, indent=1), encoding='utf-8')
            self.emit('analysis', a)
            return a
        return self._submit('analyze.video', run)

    def cues_suggest(self, brief=None):
        with self.lock:
            self._video(self.session, self.root)
            if brief is not None:
                (Path(self.root) / 'state' / 'brief.md').write_text(str(brief)[:4000], encoding='utf-8')

        def run(snap, root, progress):
            ff, video = self._video(snap, root)
            progress(0.05, 'finding the moments')
            a = analyze.analyze(ff, video)
            (Path(root) / 'state' / 'analysis.json').write_text(json.dumps(a, indent=1), encoding='utf-8')
            self.emit('analysis', a)
            moments = [dict(t=t, kind='cut') for t in a['cuts']] + [dict(t=p['t'], kind='peak', strength=p['strength']) for p in a['peaks']]
            moments.sort(key=lambda m: m['t'])
            keep = sorted(moments, key=lambda m: -m.get('strength', 1))[:60]  # a frame each; cap the reading
            progress(0.15, 'saving frames')
            fdir = Path(root) / 'state' / 'frames'
            if fdir.exists():
                shutil.rmtree(fdir)
            paths = analyze.frames_at(ff, video, sorted(m['t'] for m in keep), fdir)
            frames = [(float(p.stem), str(p.relative_to(root)).replace('\\', '/')) for p in paths]
            bf = Path(root) / 'state' / 'brief.md'
            text = bf.read_text(encoding='utf-8') if bf.exists() else ''
            cat = recipes.catalog()
            progress(0.25, 'Claude is watching the frames')
            reply = self.claude(suggest.build_prompt(snap, moments, frames, text, cat), root)
            progress(0.95, 'checking the suggestions')
            try:
                parsed = suggest.parse_json(reply)
            except ValueError as e:
                raise RuntimeError(f'Could not read the suggestions: {e}')
            lanes, cues, problems = suggest.check_cues(parsed, snap, cat)
            return dict(lanes=lanes, cues=cues, problems=problems, moments=len(moments))
        return self._submit('cues.suggest', run)

    def cue_design(self, id, request):
        """Claude redesigns one sound as a synth patch from a description or feedback. The new sound
        replaces the old one as one patch (one undo brings the old sound back)."""
        if not isinstance(request, str) or not request.strip() or len(request) > 1000:
            raise RpcError(-32602, 'describe the sound you want in 1 to 1000 characters')
        with self.lock:
            cue = copy.deepcopy(self.session['cues'][self._cue_index(id)])

        def run(snap, root, progress):
            root = Path(root)
            g = cue['generator']
            if g.get('type') == 'synth':
                current = 'a synth patch: ' + json.dumps(g['patch'])
            else:
                meta = recipes.META.get(g.get('recipe'), {}) if recipes.get(g['recipe']) else {}
                current = f"the recipe {g['recipe']} ({meta.get('about', '')}) with parameters {json.dumps(g.get('params', {}))}"
            take = {t['id']: t for t in cue['takes']}[cue['take']]
            f = render.take_file(root, cue, take)
            measured = synth.measure(sf.read(f, always_2d=True)[0]) if f.exists() else None
            frame = None
            v = (snap.get('video') or {}).get('path')
            ff = render.ffmpeg()
            if v and ff and (root / v).is_file():
                progress(0.05, 'saving the frame')
                p = analyze.frames_at(ff, root / v, [min(snap['duration'] - 0.05, cue['t'] + cue.get('shift', 0))],
                                      root / 'state' / 'frames' / 'design')[0]
                frame = str(p.relative_to(root)).replace('\\', '/')
            bf = root / 'state' / 'brief.md'
            progress(0.15, 'Claude is designing the sound')
            reply = self.claude(suggest.design_prompt(cue, request, bf.read_text(encoding='utf-8') if bf.exists() else '',
                                                      frame, current, measured), root)
            try:
                parsed = suggest.parse_json(reply)
            except ValueError as e:
                raise RuntimeError(f'Could not read the design: {e}')
            patch, problems = synth.check_patch(parsed.get('patch') if isinstance(parsed, dict) else None)
            if patch is None:
                raise RuntimeError('The design was refused: ' + '; '.join(problems)[:300])
            progress(0.85, 'checking the sound')
            m = synth.measure(synth.render(patch, 0, 1))
            if m.get('silent'):
                raise RuntimeError('The designed sound came out silent, so the old one was kept.')
            label = parsed.get('label') if isinstance(parsed.get('label'), str) and 0 < len(parsed['label'].strip()) <= 60 else None
            gen = dict(type='synth', patch=patch)
            takes = suggest.new_takes(cue['id'], salt=f'{zlib.crc32(json.dumps(patch).encode())}/')
            with self.lock:
                i = self._cue_index(id)  # the session may have changed while Claude worked
                ops = [dict(op='replace', path=f'/cues/{i}/generator', value=gen),
                       dict(op='replace', path=f'/cues/{i}/takes', value=takes),
                       dict(op='replace', path=f'/cues/{i}/take', value='a')]
                if label:
                    ops.append(dict(op='replace', path=f'/cues/{i}/label', value=label.strip()))
                self.session_patch(ops)
                new = copy.deepcopy(self.session['cues'][i])
            render.take_audio(root, new, new['takes'][0])
            fa = str(render.take_file(root, new, new['takes'][0]).relative_to(root)).replace('\\', '/')
            self.emit('take_rendered', dict(cue=id, take='a', file=fa))
            return dict(cue=id, label=new['label'], measured=m, before=measured, problems=problems)
        return self._submit('cue.design', run)

    def music_render(self):
        def run(snap, root, progress):
            progress(0, 'music')
            render.music_audio(root, snap['music'])
            return dict(ok=True)
        return self._submit('music.render', run)

    def render_mix(self):
        def run(snap, root, progress):
            cues = snap['cues']
            for k, c in enumerate(cues):  # warm the cache first so progress means something
                progress(0.8 * k / max(1, len(cues)), c['id'])
                if not c.get('mute'):
                    render.take_audio(root, c, {t['id']: t for t in c['takes']}[c['take']])
            if snap.get('music'):
                progress(0.85, 'music')
                render.music_audio(root, snap['music'])
            progress(0.9, 'mixdown')
            had = snap['master'].get('baseDb') is not None
            render.render_mix(snap, root)
            if not had:
                with self.lock:  # remember the computed master level in the live session
                    self.session['master']['baseDb'] = snap['master']['baseDb']
                    render.save(self.session, root)
            progress(0.95, 'limiter and video')
            files = [root / 'out' / 'mix' / 'mix.wav', root / 'out' / 'stems' / 'sfx.wav',
                     root / 'out' / 'stems' / 'music.wav'] + render.finish(snap, root)
            rel = [str(f.relative_to(root)).replace('\\', '/') for f in files]
            render.write_outputs(root, rel)
            for f in rel:
                self.emit('artifact_written', dict(file=f))
            return dict(files=rel)
        return self._submit('render.mix', run)

    def job_status(self, id):
        if id not in self.jobs:
            raise RpcError(-32602, f'no job {id!r}')
        return {k: v for k, v in self.jobs[id].items() if k != 'cancel'}

    def job_cancel(self, id):
        if id not in self.jobs:
            raise RpcError(-32602, f'no job {id!r}')
        self.jobs[id]['cancel'] = True
        return dict(ok=True)

    METHODS = {
        'describe': describe,
        'session.open': session_open, 'session.create': session_create, 'session.get': session_get,
        'session.patch': session_patch, 'session.undo': session_undo, 'session.redo': session_redo,
        'cue.set': cue_set, 'cue.regenerate': cue_regenerate, 'cue.render': cue_render,
        'takes.files': takes_files, 'takes.prepare': takes_prepare,
        'state.get': state_get, 'analyze.video': analyze_video, 'cues.suggest': cues_suggest, 'cue.design': cue_design,
        'music.render': music_render, 'render.mix': render_mix,
        'job.status': job_status, 'job.cancel': job_cancel,
    }


def _take_id(n):
    """0 -> a, 25 -> z, 26 -> aa ..."""
    s = ''
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(97 + r) + s
    return s


def handle(engine, msg):
    """One JSON-RPC 2.0 request dict -> response dict (None for a notification)."""
    rid = msg.get('id')
    try:
        if msg.get('jsonrpc') != '2.0' or not isinstance(msg.get('method'), str):
            raise RpcError(-32600, 'invalid request')
        result = engine.call(msg['method'], msg.get('params'))
        return None if rid is None else dict(jsonrpc='2.0', id=rid, result=result)
    except RpcError as e:
        return dict(jsonrpc='2.0', id=rid, error=dict(code=e.code, message=str(e)))
    except TypeError as e:  # wrong params for the method
        return dict(jsonrpc='2.0', id=rid, error=dict(code=-32602, message=str(e)))
    except Exception as e:
        return dict(jsonrpc='2.0', id=rid, error=dict(code=-32603, message=f'{type(e).__name__}: {e}'))


def dumps(obj):
    return json.dumps(obj, separators=(',', ':'))
