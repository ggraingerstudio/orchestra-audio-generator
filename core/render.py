"""Session renderer: cue takes (cached), the music bed, the mix and stems.

A project folder holds state/session.json, takes/ (a cache: delete it freely, every take
re-renders from its recipe, params, variant and seed) and out/ (deliverables).
"""
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

import recipes
from core import dsp, synth
from core.dsp import SR, IR, IR_LONG, reverb, stereo, tail, place

REVERBS = {'room': IR, 'long': IR_LONG}
TAILS = {'room': 1.5, 'long': 3.0}  # seconds of reverb kept after the dry sound


def load(path):
    path = Path(path)
    return json.loads(path.read_text(encoding='utf-8')), path.parent.parent


def save(session, root):
    p = Path(root) / 'state' / 'session.json'
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(session, indent=1), encoding='utf-8')


def _key(*parts):
    return hashlib.sha1(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:10]


def _cached(file, render):
    file.parent.mkdir(parents=True, exist_ok=True)
    if file.exists():
        return sf.read(file, always_2d=True)[0]
    y = render()
    sf.write(file, y, SR, subtype='FLOAT')
    return y


def load_source(src, root=None):
    """A recorded take (a library file, a Freesound preview, a generated file in the project) as
    stereo audio at the engine's rate, peak 0.9, so a cue's level means the same as for recipes."""
    from core import library, online
    kind = src.get('kind')
    if kind == 'library':
        f = library.resolve(src.get('library'), src.get('entry'))
        if f is None:
            raise FileNotFoundError(f"The library sound {src.get('name', src.get('entry'))!r} is no longer in its library.")
    elif kind == 'freesound':
        f = online.fs_file(src['id'])
    elif kind == 'generated':
        f = (Path(root) / src['file']).resolve()
        if Path(root).resolve() not in f.parents or not f.is_file():
            raise FileNotFoundError(f"The generated sound {src['file']!r} is missing from the project.")
    else:
        raise ValueError(f'unknown sound source {kind!r}')
    x, sr = sf.read(str(f), always_2d=True)
    x = x[:, :2] if x.shape[1] >= 2 else np.repeat(x, 2, axis=1)
    if sr != SR:
        from math import gcd
        from scipy.signal import resample_poly
        g_ = gcd(SR, sr)
        x = resample_poly(x, SR // g_, sr // g_, axis=0)
    x = x[: int(30 * SR)]  # recorded takes are sound effects; a long file is cut at 30 s
    peak = np.abs(x).max()
    return x * (0.9 / peak) if peak > 1e-9 else x


def render_take(cue, take, root=None):
    """Dry recipe plus its reverb send, silent tail trimmed. Not normalized: level comes from cue gain."""
    g = cue['generator']
    dsp.reseed(take.get('seed', 0))  # recorded takes have no seed
    if g.get('type') == 'synth':
        x = synth.render(g['patch'], take['variant'], take['seed'])
    elif g.get('type') == 'sound':
        x = load_source(take['source'], root)
    else:
        x = stereo(np.asarray(recipes.get(g['recipe'])(take['variant'], **g.get('params', {})), float))
    rv = cue.get('reverb', 'room')
    wet = reverb(x, REVERBS[rv])[: len(x) + int(TAILS[rv] * SR)] * cue.get('wet', 0.25) * 0.9
    y = np.zeros((len(wet), 2))
    y[: len(x)] += x
    y += wet
    a = np.abs(y).max(1)
    nz = np.where(a > 10 ** (-62 / 20) * a.max())[0]
    y = y[: nz[-1] + int(0.02 * SR)] if len(nz) else y
    return tail(y, 0.02)


def take_file(root, cue, take):
    parts = [cue['generator'], cue.get('reverb'), cue.get('wet'), take.get('variant'), take.get('seed')]
    if 'source' in take:  # only recorded takes add this, so recipe caches keep their names
        parts.append(take['source'])
    return Path(root) / 'takes' / cue['id'] / f"{take['id']}-{_key(*parts)}.wav"


def take_audio(root, cue, take):
    return _cached(take_file(root, cue, take), lambda: render_take(cue, take, root))


def write_outputs(root, files):
    """out/outputs.json: the deliverables of the last render, paths relative to the project."""
    p = Path(root) / 'out' / 'outputs.json'
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(dict(files=files), indent=1), encoding='utf-8')


def music_file(root, music):
    return Path(root) / 'takes' / 'music' / f"bed-{_key(music['generator'], music.get('seed', 0))}.wav"


def music_audio(root, music):
    g = music['generator']
    return _cached(music_file(root, music),
                   lambda: stereo(np.asarray(recipes.get(g['recipe'])(music.get('seed', 0), **g.get('params', {})), float)))


def _db(x):
    return 10 ** (x / 20)


def mixdown(session, root, defaults=False):
    """Effects and music busses, before the master gain. defaults=True ignores the user's edits (take a, no gain)."""
    n = int(session['length'] * SR)
    fx = np.zeros((n, 2))
    lanes = {l['id']: (0 if defaults else l.get('gainDb', 0)) for l in session['lanes']}
    muted_lanes = set() if defaults else {l['id'] for l in session['lanes'] if l.get('mute')}
    for c in session['cues']:
        if not defaults and (c.get('mute') or c['lane'] in muted_lanes):
            continue
        takes = {t['id']: t for t in c['takes']}
        y = take_audio(root, c, takes[c['takes'][0]['id'] if defaults else c['take']])
        if not defaults:
            y = y[: int(len(y) * c.get('len', 1.0))]
            tt = np.arange(len(y)) / SR
            w = np.ones(len(y))
            fi, fo = c.get('fadeIn', 0), c.get('fadeOut', 0)
            if fi > 0:
                w *= np.clip(tt / fi, 0, 1)
            if fo > 0:
                w *= np.clip((len(y) / SR - tt) / fo, 0, 1)
            y = y * w[:, None]
        gain = c['baseDb'] + (0 if defaults else c.get('gainDb', 0)) + lanes[c['lane']]
        place(fx, y, c['t'] + (0 if defaults else c.get('shift', 0)), gain)
    fx_db = 0 if defaults else session.get('fx', {}).get('gainDb', 0)
    m = session.get('music')
    if not m:
        return fx * _db(fx_db), np.zeros((n, 2))
    mu = music_audio(root, m)[:n]
    mu = np.pad(mu, ((0, n - len(mu)), (0, 0)))
    return fx * _db(fx_db), mu * _db(m.get('baseDb', 0) + (0 if defaults else m.get('gainDb', 0)))


def auto_master_db(session, root):
    """Master base level: the default mix peaks at 0.89 within the cut, then +4.5 dB (the trailer's rule)."""
    fx, mu = mixdown(session, root, defaults=True)
    end = int(session['duration'] * SR)
    peak = np.abs((fx + mu)[:end]).max()
    return float(20 * np.log10(0.89 / peak) + 4.5) if peak > 0 else 0.0


def render_mix(session, root):
    """Write out/mix/mix.wav (float, before the limiter) and out/stems/{sfx,music}.wav. Returns the mix."""
    root = Path(root)
    master = session['master']
    if master.get('baseDb') is None:
        master['baseDb'] = auto_master_db(session, root)
    fx, mu = mixdown(session, root)
    end = int(session['duration'] * SR)
    fade = np.clip((session['duration'] - np.arange(len(fx)) / SR) / master.get('endFade', 0.3), 0, 1)[:, None]
    g_mix = _db(master['baseDb'] + master.get('gainDb', 0))
    g_stem = _db(master['baseDb'])  # stems carry the base level, not the user's master trim (as build.py did)
    mix = ((fx + mu) * g_mix * fade)[:end]
    (root / 'out' / 'mix').mkdir(parents=True, exist_ok=True)
    (root / 'out' / 'stems').mkdir(parents=True, exist_ok=True)
    sf.write(root / 'out' / 'mix' / 'mix.wav', mix, SR, subtype='FLOAT')
    sf.write(root / 'out' / 'stems' / 'sfx.wav', (fx * g_stem * fade)[:end], SR, subtype='PCM_24')
    sf.write(root / 'out' / 'stems' / 'music.wav', (mu * g_stem * fade)[:end], SR, subtype='PCM_24')
    return mix


def ffmpeg():
    """ffmpeg from PATH, or from winget's links folder (a fresh install isn't on PATH until a new shell)."""
    found = shutil.which('ffmpeg')
    if found:
        return found
    links = Path(os.environ.get('LOCALAPPDATA', '')) / 'Microsoft' / 'WinGet' / 'Links' / 'ffmpeg.exe'
    return str(links) if links.exists() else None


def finish(session, root):
    """Limit the mix to out/mix/final.wav (48 kHz, 24-bit) and, if the session has a video, put the
    sound on it at out/video/. Returns the files written; empty without ffmpeg."""
    ff = ffmpeg()
    if not ff:
        return []
    root = Path(root)
    lim = session['master'].get('limiter', {})
    final = root / 'out' / 'mix' / 'final.wav'
    subprocess.run([ff, '-v', 'error', '-y', '-i', str(root / 'out' / 'mix' / 'mix.wav'),
                    '-af', f"alimiter=limit={lim.get('ceiling', 0.84)}:attack={lim.get('attackMs', 4)}"
                           f":release={lim.get('releaseMs', 80)}:level=disabled",
                    '-c:a', 'pcm_s24le', str(final)], check=True)
    written = [final]
    video = session.get('video', {}).get('path')
    if video and (root / video).exists():
        out = root / 'out' / 'video' / (Path(video).stem + '-sound.mp4')
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([ff, '-v', 'error', '-y', '-i', str(root / video), '-i', str(final),
                        '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '256k',
                        '-shortest', str(out)], check=True)
        written.append(out)
    return written
