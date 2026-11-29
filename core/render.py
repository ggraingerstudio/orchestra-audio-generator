"""Session renderer: cue takes (cached), the music bed, the mix and stems.

A project folder holds state/session.json, takes/ (a cache: delete it freely, every take
re-renders from its recipe, params, variant and seed) and out/ (deliverables).
"""
import hashlib
import json
from pathlib import Path

import numpy as np
import soundfile as sf

import recipes
from core import dsp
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


def render_take(cue, take):
    """Dry recipe plus its reverb send, silent tail trimmed. Not normalized: level comes from cue gain."""
    g = cue['generator']
    dsp.reseed(take['seed'])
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


def take_audio(root, cue, take):
    k = _key(cue['generator'], cue.get('reverb'), cue.get('wet'), take['variant'], take['seed'])
    return _cached(Path(root) / 'takes' / cue['id'] / f"{take['id']}-{k}.wav", lambda: render_take(cue, take))


def music_audio(root, music):
    g = music['generator']
    k = _key(g, music.get('seed', 0))
    return _cached(Path(root) / 'takes' / 'music' / f'bed-{k}.wav',
                   lambda: stereo(np.asarray(recipes.get(g['recipe'])(music.get('seed', 0), **g.get('params', {})), float)))


def _db(x):
    return 10 ** (x / 20)


def mixdown(session, root, defaults=False):
    """Effects and music busses, before the master gain. defaults=True ignores the user's edits (take a, no gain)."""
    n = int(session['length'] * SR)
    fx = np.zeros((n, 2))
    lanes = {l['id']: (0 if defaults else l.get('gainDb', 0)) for l in session['lanes']}
    for c in session['cues']:
        if c.get('mute') and not defaults:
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
    m = session['music']
    mu = music_audio(root, m)[:n]
    mu = np.pad(mu, ((0, n - len(mu)), (0, 0)))
    fx_db = 0 if defaults else session.get('fx', {}).get('gainDb', 0)
    return fx * _db(fx_db), mu * _db(m['baseDb'] + (0 if defaults else m.get('gainDb', 0)))


def auto_master_db(session, root):
    """Master base level: the default mix peaks at 0.89 within the cut, then +4.5 dB (the trailer's rule)."""
    fx, mu = mixdown(session, root, defaults=True)
    end = int(session['duration'] * SR)
    return float(20 * np.log10(0.89 / np.abs((fx + mu)[:end]).max()) + 4.5)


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
