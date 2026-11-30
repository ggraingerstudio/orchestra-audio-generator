"""Synth patches: sounds Claude designs as data, rendered here.

A patch is JSON (layers of oscillators or noise, each with pitch, envelope, filter, pan and a
few modulators), so a sound the model invents never runs as code. check_patch() is the trust
boundary: it keeps only known fields within ranges and fills defaults. render() is
deterministic for a (patch, variant, seed); variants above 0 nudge pitch, decay and filter a
little so takes differ the way the trailer's hand-made variants do.
"""
import math

import numpy as np
from scipy import signal

from core.dsp import SR, pan, tail

SOURCES = ('sine', 'triangle', 'saw', 'square', 'noise')
FILTERS = ('lowpass', 'highpass', 'bandpass')
MAX_DUR, MAX_LAYERS, MAX_PARTIALS = 8.0, 8, 12

SPEC = """A synth patch is JSON:
{"dur": seconds 0.03-8,
 "layers": [  // 1-8 layers, summed
  {"source": "sine" | "triangle" | "saw" | "square" | "noise",
   "freq": Hz 20-16000, or [start, end] to glide (exponential); ignored for noise,
   "partials": [[ratio, amp 0-1, decay_scale 0.05-4], ...]  // optional, sine only, up to 12: additive tones (ratio 2 = octave; inharmonic ratios like 2.76 sound glassy/bell-like)
   "gain": 0-1 (default 1),
   "start": seconds into the sound the layer begins (default 0),
   "attack": seconds 0-4 (default 0.002),
   "decay": seconds 0.002-20, exponential time constant after the attack (default 0.3; large = sustained),
   "release": seconds 0-4, fade at the end of the sound (default 0.01),
   "filter": {"type": "lowpass" | "highpass" | "bandpass", "freq": Hz 20-18000 or [start, end] to sweep, "q": 0.3-30 (bandpass width; default 1)},
   "pan": -1 (left) to 1 (right), or [start, end] to move,
   "vibrato": {"rate": Hz 0-20, "depth": cents 0-200},
   "tremolo": {"rate": Hz 0-40, "depth": 0-1},
   "drive": 0-6 soft saturation (default 0)}]}
Recipes for common sounds: a click = 10 ms noise burst through a bandpass near 3 kHz plus a short sine tick; a whoosh = noise through a bandpass sweeping up then down with a slow attack and a pan sweep; a glass tone = sine with partials like [[1,1,1],[2,0.35,0.6],[2.76,0.18,0.35],[4.07,0.08,0.2]]; a thud = a low sine gliding down (120 -> 60 Hz) with a 60 ms decay."""


# ---------------- validation ----------------
def _num(v, lo, hi):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and lo <= v <= hi


def _span(v, lo, hi):
    """A number, or a [start, end] pair, within range."""
    if _num(v, lo, hi):
        return float(v)
    if isinstance(v, list) and len(v) == 2 and all(_num(x, lo, hi) for x in v):
        return [float(v[0]), float(v[1])]
    return None


def check_patch(p):
    """(clean patch or None, problems). Unknown fields are dropped, bad values refuse the layer."""
    problems = []
    if not isinstance(p, dict):
        return None, ['the patch is not an object']
    if not _num(p.get('dur'), 0.03, MAX_DUR):
        return None, [f'dur must be 0.03 to {MAX_DUR} s']
    dur = float(p['dur'])
    layers = p.get('layers')
    if not isinstance(layers, list) or not layers:
        return None, ['the patch has no layers']
    out = []
    for n, l in enumerate(layers[:MAX_LAYERS]):
        where = f'layer {n + 1}'
        if not isinstance(l, dict) or l.get('source') not in SOURCES:
            problems.append(f'{where}: source must be one of {", ".join(SOURCES)}'); continue
        c = dict(source=l['source'])
        if l['source'] != 'noise':
            f = _span(l.get('freq', 440), 20, 16000)
            if f is None:
                problems.append(f'{where}: freq must be 20 to 16000 Hz'); continue
            c['freq'] = f
        if 'partials' in l and l['source'] == 'sine':
            ps = l['partials']
            if not isinstance(ps, list) or not all(isinstance(x, list) and len(x) == 3 and _num(x[0], 0.1, 32)
                                                   and _num(x[1], 0, 1) and _num(x[2], 0.05, 4) for x in ps[:MAX_PARTIALS]):
                problems.append(f'{where}: partials must be [ratio, amp, decay_scale] lists'); continue
            c['partials'] = [[float(a) for a in x] for x in ps[:MAX_PARTIALS]]
        for key, lo, hi, default in [('gain', 0, 1, 1.0), ('start', 0, dur, 0.0), ('attack', 0, 4, 0.002),
                                     ('decay', 0.002, 20, 0.3), ('release', 0, 4, 0.01), ('drive', 0, 6, 0.0)]:
            v = l.get(key, default)
            if not _num(v, lo, hi):
                problems.append(f'{where}: {key} must be {lo} to {hi}'); break
            c[key] = float(v)
        else:
            if 'filter' in l:
                fl = l['filter']
                ff = _span(fl.get('freq'), 20, 18000) if isinstance(fl, dict) else None
                q = fl.get('q', 1.0) if isinstance(fl, dict) else None
                if not isinstance(fl, dict) or fl.get('type') not in FILTERS or ff is None or not _num(q, 0.3, 30):
                    problems.append(f'{where}: filter needs a type, a freq of 20 to 18000 Hz and q of 0.3 to 30'); continue
                c['filter'] = dict(type=fl['type'], freq=ff, q=float(q))
            pn = _span(l.get('pan', 0.0), -1, 1)
            if pn is None:
                problems.append(f'{where}: pan must be -1 to 1'); continue
            c['pan'] = pn
            for key, rmax, dmax in [('vibrato', 20, 200), ('tremolo', 40, 1)]:
                m = l.get(key)
                if m is None:
                    continue
                if not isinstance(m, dict) or not _num(m.get('rate'), 0, rmax) or not _num(m.get('depth'), 0, dmax):
                    problems.append(f'{where}: {key} needs rate 0 to {rmax} and depth 0 to {dmax}'); break
                c[key] = dict(rate=float(m['rate']), depth=float(m['depth']))
            else:
                out.append(c)
    if len(layers) > MAX_LAYERS:
        problems.append(f'kept the first {MAX_LAYERS} layers')
    if not out:
        return None, problems or ['no usable layers']
    return dict(dur=dur, layers=out), problems


# ---------------- rendering ----------------
def _curve(v, n, exp=True):
    if not isinstance(v, list):
        return np.full(n, float(v))
    a, b = v
    x = np.linspace(0, 1, n) if n > 1 else np.zeros(n)
    if exp and a > 0 and b > 0:
        return a * (b / a) ** x
    return a + (b - a) * x


def _filter(x, f):
    """Second-order filter; a swept cutoff is filtered in 512-sample blocks with the state carried."""
    kind = {'lowpass': 'low', 'highpass': 'high', 'bandpass': 'band'}[f['type']]
    nyq = SR / 2 * 0.95

    def sos(fc):
        fc = min(max(fc, 20), nyq)
        if kind == 'band':
            half = fc / (2 * f['q'])
            return signal.butter(2, [max(15, fc - half), min(nyq, fc + half)], 'band', fs=SR, output='sos')
        return signal.butter(2, fc, kind, fs=SR, output='sos')

    if not isinstance(f['freq'], list):
        return signal.sosfilt(sos(f['freq']), x)
    fc = _curve(f['freq'], len(x))
    out, zi = np.empty_like(x), None
    for s in range(0, len(x), 512):
        so = sos(float(fc[s]))
        if zi is None:
            zi = np.zeros((so.shape[0], 2))
        out[s:s + 512], zi = signal.sosfilt(so, x[s:s + 512], zi=zi)
    return out


def _wave(source, phase):
    if source == 'triangle':
        return 2 * np.abs(2 * (phase - np.floor(phase + 0.5))) - 1
    if source == 'saw':
        return 2 * (phase - np.floor(phase + 0.5))
    return np.where((phase % 1) < 0.5, 1.0, -1.0)  # square


def render(patch, variant=0, seed=0):
    """Stereo float array, peak 0.9 (the cue's level sets loudness)."""
    rng = np.random.default_rng(seed)
    jit = (lambda lo, hi: rng.uniform(lo, hi)) if variant else (lambda lo, hi: 1.0)
    n = int(patch['dur'] * SR)
    out = np.zeros((n, 2))
    for l in patch['layers']:
        i0 = int(l['start'] * SR)
        ln = n - i0
        if ln <= 0:
            continue
        t = np.arange(ln) / SR
        decay = l['decay'] * jit(0.85, 1.15)
        if l['source'] == 'noise':
            x = rng.standard_normal(ln)
        else:
            f = _curve(l['freq'], ln) * jit(0.96, 1.04)
            if 'vibrato' in l:
                f = f * 2 ** (l['vibrato']['depth'] / 1200 * np.sin(2 * np.pi * l['vibrato']['rate'] * t))
            phase = np.cumsum(f) / SR
            if l['source'] == 'sine':
                parts = l.get('partials') or [[1.0, 1.0, 1.0]]
                x = sum(a * np.sin(2 * np.pi * r * phase) * np.exp(-t / max(1e-3, decay * d)) for r, a, d in parts)
                decay = None  # each partial already carries its own decay
            else:
                x = _wave(l['source'], phase)
                x = signal.sosfilt(signal.butter(4, 16000, 'low', fs=SR, output='sos'), x)  # tame aliasing
        env = np.minimum(1, t / l['attack']) if l['attack'] > 0 else np.ones(ln)
        if decay is not None:
            env = env * np.exp(-np.maximum(0, t - l['attack']) / decay)
        if l['release'] > 0:
            env = env * np.clip((ln / SR - t) / l['release'], 0, 1)
        if 'tremolo' in l:
            env = env * (1 - l['tremolo']['depth'] * (0.5 + 0.5 * np.sin(2 * np.pi * l['tremolo']['rate'] * t)))
        x = x * env
        if 'filter' in l:
            flt = dict(l['filter'])
            if variant:
                k = jit(0.92, 1.08)
                flt['freq'] = [v * k for v in flt['freq']] if isinstance(flt['freq'], list) else flt['freq'] * k
            x = _filter(x, flt)
        if l['drive'] > 0:
            x = np.tanh(l['drive'] * x) / math.tanh(l['drive'])
        p = l['pan']
        out[i0:] += pan(x * l['gain'], _curve(p, ln, exp=False) if isinstance(p, list) else p)
    k = min(n, int(0.002 * SR))  # a 2 ms fade in and 10 ms fade out, so nothing clicks
    out[:k] *= np.linspace(0, 1, k)[:, None]
    out = tail(out, 0.01)
    peak = np.abs(out).max()
    return out * (0.9 / peak) if peak > 1e-9 else out


def measure(x):
    """What a sound measures as (Claude can't listen, so it reads these): seconds, attack, brightness, loudness."""
    m = np.asarray(x, float)
    m = m.mean(axis=1) if m.ndim == 2 else m
    peak = float(np.abs(m).max()) if len(m) else 0.0
    if peak < 1e-6:
        return dict(silent=True)
    env = np.abs(m)
    audible = np.where(env > peak * 10 ** (-50 / 20))[0]
    spec = np.abs(np.fft.rfft(m * np.hanning(len(m)))) ** 2
    freqs = np.fft.rfftfreq(len(m), 1 / SR)
    return dict(
        silent=False,
        seconds=round(float(audible[-1] - audible[0]) / SR, 3),
        peak_at_ms=round(float(np.argmax(env)) / SR * 1000, 1),
        brightness_hz=round(float((freqs * spec).sum() / max(spec.sum(), 1e-12))),
        rms_db=round(20 * math.log10(math.sqrt(float(np.mean(m ** 2))) / peak + 1e-12), 1),
    )
