"""The sound library: warm, muted, filtered; tonal sounds in D major."""
import numpy as np
from core.dsp import *

D_SCALE = ['D', 'E', 'F#', 'G', 'A', 'B', 'C#']


def scale_note(i, base_oct=5):
    return note(D_SCALE[i % 7] + str(base_oct + i // 7))


# ---------- interface ----------
def click():
    t = T(0.06)
    body = noise(0.06) * np.exp(-t / 0.0035)
    body = bp(body, 900, 4200)
    tone = osc(1650, 0.06) * np.exp(-t / 0.007) * 0.6
    thock = osc(210, 0.06) * np.exp(-t / 0.012) * 0.5
    return norm(att(body + tone + thock, 0.0005))


def hover():
    t = T(0.05)
    x = osc(2400, 0.05) * np.exp(-t / 0.004) + bp(noise(0.05), 2000, 6000) * np.exp(-t / 0.002) * 0.3
    return norm(lp(att(x, 0.001), 6000))


def keytap(seed):
    r = np.random.default_rng(seed)
    t = T(0.07)
    f = r.uniform(140, 200)
    x = bp(noise(0.07), r.uniform(800, 1300), r.uniform(2500, 3500)) * np.exp(-t / r.uniform(0.004, 0.007))
    x += osc(f, 0.07) * np.exp(-t / 0.014) * 0.8
    return norm(att(x, 0.0007)) * r.uniform(0.7, 1.0)


def pluck(freq, decay=0.22, bright=2600):
    t = T(1.0)
    x = (osc(freq, 1.0) + 0.35 * osc(2 * freq, 1.0) * np.exp(-t / 0.08)
         + 0.12 * osc(3 * freq, 1.0) * np.exp(-t / 0.04)) * np.exp(-t / decay)
    return norm(tail(lp(att(x, 0.002), bright), 0.05))


def marimba(freq):
    t = T(1.2)
    x = (osc(freq, 1.2) * np.exp(-t / 0.38)
         + 0.28 * osc(3.98 * freq, 1.2) * np.exp(-t / 0.05)
         + 0.08 * osc(9.9 * freq, 1.2) * np.exp(-t / 0.012))
    x += bp(noise(1.2), 300, 1500) * np.exp(-t / 0.004) * 0.15  # mallet
    return norm(tail(lp(att(x, 0.0008), 5000), 0.05))


def pop(pitch=1.0):
    t = T(0.35)
    f = 380 * pitch + 700 * pitch * (1 - np.exp(-t / 0.018))
    x = osc(f, 0.35) * np.exp(-t / 0.05)
    x += 0.2 * osc(2350 * pitch, 0.35) * np.exp(-t / 0.12)
    return norm(lp(att(x, 0.003), 5000))


def droplet(f0):
    t = T(0.4)
    f = f0 * (1 + 0.9 * (1 - np.exp(-t / 0.02)))
    x = osc(f, 0.4) * np.exp(-t / 0.09)
    return norm(att(x, 0.002))


def card_settle():
    t = T(0.25)
    f = 120 * (1 + 0.3 * np.exp(-t / 0.02))
    x = osc(f, 0.25) * np.exp(-t / 0.045)
    x += lp(noise(0.25), 1200) * np.exp(-t / 0.018) * 0.5
    return norm(att(x, 0.001))


def pencil(dur=0.8, seed=2):
    r = np.random.default_rng(seed)
    t = T(dur)
    env = np.zeros(len(t))
    pos = 0.0
    while pos < dur:
        L = r.uniform(0.02, 0.07)
        i, j = int(pos * SR), int(min(dur, pos + L) * SR)
        env[i:j] += np.hanning(j - i) * r.uniform(0.5, 1)
        pos += L * r.uniform(0.7, 1.3)
    x = bp(noise(dur), 1800, 5500) * env
    x *= np.minimum(1, np.minimum(t / 0.05, (dur - t) / 0.1))
    return norm(lp(x, 5000))


def harp_gliss(dur=0.7):
    out = np.zeros(int((dur + 1.2) * SR))
    n = 11
    for k in range(n):
        f = scale_note(k, 4)
        p = pluck(f, decay=0.5, bright=4000) * (0.6 + 0.4 * k / n)
        i = int(k / n * dur * SR)
        out[i:i + len(p)] += p[: len(out) - i]
    shimmer = osc(note('D6'), len(out) / SR) * np.exp(-T(len(out) / SR) / 0.6) * 0.08
    return norm(out + shimmer)


def whoosh(dur=0.9, lo=500, hi=2600, p0=-0.5, p1=0.5, seed=1, width=0.8):
    x = spectral_whoosh(dur, [lo, hi, lo * 1.2], width, seed)
    t = np.linspace(0, 1, len(x))
    env = np.sin(np.pi * np.clip(t, 0, 1)) ** 1.6 * (t < 1)
    env *= np.where(t < 0.6, 1, 1)
    x = lp(x * env, 6000)
    return norm(pan(x, np.linspace(p0, p1, len(x))))


def whoosh_deep(dur=1.6, seed=4):
    x = spectral_whoosh(dur, [140, 520, 180], 1.0, seed)
    t = np.linspace(0, 1, len(x))
    env = (np.sin(np.pi * t) ** 1.3)
    rumble = osc(46 * (1 + 0.2 * t), dur) * env * 0.6
    x = x / np.max(np.abs(x)) * env + rumble
    x = np.tanh(1.4 * lp(x, 2500))
    return norm(pan(x, np.linspace(-0.6, 0.6, len(x))))


def book_open():
    # creak: slow friction pulses through a resonant band
    t = T(0.45)
    rate = 34 + 18 * t / 0.45
    pulses = (np.sin(2 * np.pi * np.cumsum(rate) / SR) > 0.97).astype(float)
    creak = bp(pulses + noise(0.45) * 0.02, 350, 1400) * np.sin(np.pi * t / 0.45) ** 0.5
    creak = norm(creak) * 0.5
    # page turn: fluttering paper
    tp = T(0.35)
    page = bp(noise(0.35), 1200, 5000) * (0.6 + 0.4 * np.sin(2 * np.pi * 26 * tp)) * np.sin(np.pi * tp / 0.35)
    page = norm(lp(page, 5000)) * 0.45
    # forward rush
    rush = whoosh_deep(1.7, seed=9)
    out = np.zeros((int(2.2 * SR), 2))
    out[: len(creak)] += stereo(creak)
    i = int(0.3 * SR)
    out[i:i + len(page)] += stereo(page)
    i = int(0.45 * SR)
    out[i:i + len(rush)] += rush[: len(out) - i] * 0.9
    return norm(out)


def lock_in():
    t = T(1.0)
    x = np.zeros(len(t))
    for nm in ['D3', 'A3', 'D4', 'F#4']:
        f = note(nm)
        for h in range(1, 9):
            x += osc(f * h * (1 + 0.002 * (h % 3 - 1)), 1.0) / h * np.exp(-t / (0.45 / h ** 0.6))
    x = lp(x * np.exp(-t / 0.5), 2200)
    x = norm(att(x, 0.004))
    c = click()
    x[: len(c)] += c * 0.25
    return norm(x)


def swell(dur=1.1, reverse=False):
    t = T(dur)
    x = sum(osc(note(n), dur) for n in ['D4', 'F#4', 'A4', 'D5'])
    x += 0.3 * lp(noise(dur), 3000)
    env = (t / dur) ** 2.2
    x = lp(x * env, 2500)
    x = norm(x)
    return x if reverse else x[::-1].copy()


# ---------- the orb ----------
def glass_tone(freq, dur, decay=1.2, bright=1.0):
    t = T(dur)
    parts = [(1, 1.0, 1.0), (2.0, 0.35 * bright, 0.6), (2.76, 0.18 * bright, 0.35), (4.07, 0.08 * bright, 0.2)]
    x = sum(a * osc(freq * r, dur) * np.exp(-t / (decay * d)) for r, a, d in parts)
    return att(x, 0.01)


def orb_arrive():
    dur = 1.8
    t = T(dur)
    f = note('D4') * (0.5 + 0.5 * (t / dur) ** 0.7)
    x = osc(f, dur) + 0.3 * osc(2 * f, dur) + 0.15 * osc(2.01 * f, dur)
    x *= (t / dur) ** 2
    bloom = np.zeros(len(t))
    i = int(1.45 * SR)
    for k, nm in enumerate(['D6', 'A6', 'F#6']):
        g = glass_tone(note(nm), dur - 1.45, decay=0.4) * 0.25
        bloom[i:] += g[: len(t) - i]
    return norm(lp(x + bloom, 7000))


def orb_send():
    t = T(1.4)
    f = 300 + 500 * (1 - np.exp(-t / 0.03))
    blip = osc(f, 1.4) * np.exp(-t / 0.08)
    sh = np.zeros(len(t))
    for k, nm in enumerate(['A5', 'D6', 'F#6', 'A6']):
        g = glass_tone(note(nm), 1.0, decay=0.35) * 0.18
        i = int((0.08 + 0.07 * k) * SR)
        sh[i:i + len(g)] += g[: len(t) - i]
    return norm(att(blip, 0.002) + sh)


def shockwave():
    dur = 3.0
    t = T(dur)
    f = 58 * (0.75 + 0.25 * np.exp(-t / 0.15))
    sub = osc(f, dur) * np.exp(-t / 0.7)
    sub = np.tanh(2.0 * sub) * 0.9
    bloom = sum(glass_tone(note(n), dur, decay=1.0) for n in ['D5', 'A5', 'D6', 'F#6']) * 0.12
    air = whoosh(1.6, 200, 1400, 0, 0, seed=12)[:, 0] * 0.35
    a = np.zeros(len(t))
    a[: len(air)] += air
    return norm(att(sub + bloom + a, 0.008))


def done_chime():
    dur = 2.4
    out = np.zeros(int(dur * SR))
    for k, nm in enumerate(['D5', 'F#5', 'A5', 'D6']):
        g = glass_tone(note(nm), dur - 0.09 * k, decay=0.9) * (0.7 + 0.1 * k)
        i = int(0.09 * k * SR)
        out[i:i + len(g)] += g
    return norm(out)


def orb_hum(total, segments):
    """Continuous orb hum. segments: list of (t, amp, bright, swirl, pulse, pitch_ratio)."""
    n = int(total * SR)
    tt = np.arange(n) / SR
    keys = np.array([s[0] for s in segments])

    def curve(i):
        return np.interp(tt, keys, [s[i] for s in segments])

    amp, bright, swirl, pulse, pr = (curve(i) for i in range(1, 6))
    f0 = note('D4') * pr
    breath = 1 + 0.25 * np.sin(2 * np.pi * tt / 6.0 - np.pi / 2)
    swirl_lfo = np.sin(2 * np.pi * 0.7 * tt)
    pulse_env = 1 - pulse * (0.5 + 0.5 * np.cos(2 * np.pi * 2.0 * tt))  # 120 BPM pulse
    x = (osc(f0, total) + 0.5 * osc(f0 * 1.0035, total, 1.0)
         + bright * 0.45 * osc(2 * f0 * (1 + 0.004 * swirl * swirl_lfo), total)
         + bright * 0.22 * osc(3 * f0, total, 0.5)
         + 0.25 * osc(0.5 * f0, total)
         + swirl * 0.3 * osc(f0 * (1.5 + 0.01 * swirl_lfo), total))
    shimmer = lp(noise(total), 9000)
    shimmer = bp(shimmer, 2500, 7000) * 0.015 * bright
    x = (x / 2.2 + shimmer) * amp * breath * pulse_env
    return lp(x, 4500)


def orb_hum2(total, segments, seed=0):
    """Ethereal orb: glassy partials an octave up that drift on their own, a breath layer
    tuned to the chord, slow vibrato. Same segment format as orb_hum."""
    n = int(total * SR)
    tt = np.arange(n) / SR
    keys = np.array([s[0] for s in segments])

    def curve(i):
        return np.interp(tt, keys, [s[i] for s in segments])

    amp, bright, swirl, pulse, pr = (curve(i) for i in range(1, 6))
    f0 = note('D5') * pr
    vib = 1 + 0.0025 * np.sin(2 * np.pi * 4.6 * tt) * (0.3 + 0.7 * np.clip(bright, 0, 1)) \
        + 0.0012 * smooth_noise(n, 0.4, seed + 1)
    # ratio, weight, brightness-dependence
    parts = [(1.0, 1.0, 0), (1.5, 0.42, 0.4), (2.0, 0.5, 0.6), (2.5, 0.22, 1.0),
             (3.0, 0.18, 1.0), (4.0, 0.10, 1.0), (5.0, 0.05, 1.0)]
    out = np.zeros((n, 2))
    for k, (r, w, bd) in enumerate(parts):
        wb = w * ((1 - bd) + bd * np.clip(bright * 1.6, 0, 1.3))
        for c in range(2):
            wander = 0.55 + 0.45 * smooth_noise(n, 0.12 + 0.05 * k + 0.25 * swirl.mean(), seed + 10 * k + c)
            det = 1 + (c - 0.5) * 0.0018 * (1 + 0.5 * k)
            ph = c * 1.3 + k * 0.7
            out[:, c] += osc(f0 * r * det * vib, total, ph) * wb * wander
    # breath: noise through narrow resonators at the chord tones, following the pitch
    def breath(ratio_set, sd):
        z = np.zeros((n, 2))
        for c in range(2):
            src = np.random.default_rng(sd + c).standard_normal(n)
            for r, w in ratio_set:
                fc = note('D5') * r
                z[:, c] += bp(src, fc * 0.985, fc * 1.015, 2) * w
        return z
    bD = breath([(1.0, 1.0), (1.5, 0.6), (2.0, 0.5), (3.0, 0.3)], seed + 50)
    bA = breath([(1.4983, 1.0), (2.247, 0.6), (2.9966, 0.5)], seed + 60)
    wa = np.clip((pr - 1) / 0.4983, 0, 1)[:, None]
    br = bD * (1 - wa) + bA * wa
    br *= (0.6 + 0.4 * smooth_noise(n, 0.3, seed + 70))[:, None]
    br = br / (np.max(np.abs(br)) + 1e-9) * 0.9
    breathe = 1 + 0.18 * np.sin(2 * np.pi * tt / 6.0 - np.pi / 2)
    pulse_env = 1 - pulse * (0.5 + 0.5 * np.cos(2 * np.pi * 2.0 * tt))
    x = (out / 2.6 + br * (0.35 + 0.25 * swirl)[:, None]) * (amp * breathe * pulse_env)[:, None]
    # gentle chorus for width
    d = 0.012 + 0.003 * np.sin(2 * np.pi * 0.21 * tt)
    x = 0.75 * x + 0.25 * mod_delay(x[:, ::-1], d)
    return lp(hp(x, 300), 8000)
