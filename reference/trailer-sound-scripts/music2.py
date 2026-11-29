"""Music bed v2: same arrangement and sync points as music.py, played by less perfect
instruments and run through an analog 'shader' chain (tape, wow/flutter, glue, room)."""
import numpy as np
import soundfile as sf
from dsp import *
from music import CHORDS, CYCLE, chord_at, TOTAL, N, tt, curve
from sfx import pluck

rng2 = np.random.default_rng(42)
BEAT = 0.5


# ---------- instruments ----------
def drift(n, cents=4.0, seed=0):
    return 2 ** (smooth_noise(n, 0.35, seed) * cents / 1200)


def analog_saw(freq, dur, seed, nh=12):
    n = int(dur * SR)
    f = freq * drift(n, 5.0, seed)
    x = np.zeros(n)
    ph0 = np.random.default_rng(seed).uniform(0, 2 * np.pi)
    for h in range(1, nh + 1):
        x += osc(f * h, dur, ph0 * h) / h ** 1.15
    return x


def build_pad():
    pad = np.zeros((N, 2))
    k0, k1 = int(np.floor((0 - 9) / 4)), int(np.floor((67 - 9) / 4))
    for k in range(k0, k1 + 1):
        s = 9.0 + 4 * k
        name = CYCLE[k % 4]
        start, end = max(0.0, s), min(67.0, s + 4.0)
        dur = end - start + 0.8
        t = T(dur)
        a = 0.03 if abs(start - 9.0) < 1e-6 else rng2.uniform(0.3, 0.6)
        env = np.minimum(1, t / a) * np.clip((dur - t) / 0.8, 0, 1)
        block = np.zeros((len(t), 2))
        for i, nm in enumerate(CHORDS[name][0]):
            f = note(nm)
            for v, p in enumerate([-0.7, 0.0, 0.7]):
                sd = 1000 * k + 10 * i + v + 5000
                vel = rng2.uniform(0.8, 1.0)
                block += pan(analog_saw(f * (1 + (v - 1) * 0.004), dur, sd) * env * vel, p * (0.5 + 0.1 * i))
        i0 = int(start * SR)
        j0 = min(N, i0 + len(block))
        pad[i0:j0] += block[: j0 - i0]
    # ensemble chorus
    d1 = 0.009 + 0.0025 * np.sin(2 * np.pi * 0.31 * tt)
    d2 = 0.011 + 0.0025 * np.sin(2 * np.pi * 0.23 * tt + 1.7)
    pad = 0.6 * pad + 0.4 * np.stack([mod_delay(pad[:, 0], d1), mod_delay(pad[:, 1], d2)], 1)
    # filter: crossfade three cutoffs with section curve + a slow wobble
    lo, mid, hi = lp(pad, 700, 2), lp(pad, 1500, 2), lp(pad, 3200, 2)
    cutoff = curve([(0, 450), (9, 800), (12, 950), (40, 1150), (46.5, 2300), (47.0, 650), (49.4, 700),
                    (49.6, 1500), (61, 1500), (66.5, 850), (72, 850)])
    cutoff = cutoff * (1 + 0.18 * np.sin(2 * np.pi * tt / 9.0))
    pos = np.clip((np.log2(cutoff) - np.log2(700)) / (np.log2(3200) - np.log2(700)), 0, 1) * 2
    wl = np.clip(1 - pos, 0, 1)[:, None]
    wh = np.clip(pos - 1, 0, 1)[:, None]
    wm = 1 - wl - wh
    out = lo * wl + mid * wm + hi * wh
    return out / np.max(np.abs(out))


def kick(vel=1.0, seed=0):
    r = np.random.default_rng(seed)
    t = T(0.5)
    f = 44 + 120 * np.exp(-t / 0.022) + 18 * np.exp(-t / 0.1)
    body = osc(f, 0.5) * (np.exp(-t / 0.24) * np.minimum(1, t / 0.0015))
    click = bp(r.standard_normal(len(t)), 1500, 6000) * np.exp(-t / 0.0018) * 0.22
    beater = osc(1100, 0.5) * np.exp(-t / 0.004) * 0.12
    x = np.tanh(1.8 * (body + click + beater)) * vel
    return lp(x, 7000)


def clap(vel=1.0, seed=0):
    r = np.random.default_rng(seed)
    t = T(0.4)
    nz = r.standard_normal(len(t))
    env = np.zeros(len(t))
    for d in [0.0, 0.009, 0.019, 0.027]:
        i = int(d * SR)
        env[i:] += np.exp(-(t[: len(t) - i]) / 0.0045) * 0.8
    env += np.exp(-np.maximum(t - 0.027, 0) / 0.075) * (t > 0.027) * 0.55
    x = bp(nz, 850, 2600) * env + bp(nz, 3500, 7000) * env * 0.25
    return x * vel / np.max(np.abs(x))


HAT_F = [205.3, 304.4, 369.6, 522.7, 540.0, 800.0]


def hat(vel=1.0, open_=False, seed=0):
    dur = 0.25 if open_ else 0.09
    t = T(dur)
    x = sum(np.sign(np.sin(2 * np.pi * f * 1.73 * t + seed * 0.3 + i)) for i, f in enumerate(HAT_F))
    x = hp(bp(x, 6500, 15000), 7000) + hp(np.random.default_rng(seed).standard_normal(len(t)), 9000) * 0.25
    x *= np.exp(-t / (0.08 if open_ else 0.022))
    return lp(x / np.max(np.abs(x)), 11000) * vel


def bass_note(freq, dur=0.34, vel=1.0, seed=0):
    t = T(dur)
    n = len(t)
    f = freq * drift(n, 3.0, seed)
    saw = sum(osc(f * h, dur, 0.3 * h) / h for h in range(1, 10))
    bright = lp(saw, 1100) * np.exp(-t / 0.06)
    dark = lp(saw, 320) * np.exp(-t / 0.22)
    sub = osc(f, dur) * np.exp(-t / 0.25) * 0.9
    x = (bright * 0.5 + dark * 0.8 + sub) * np.minimum(1, t / 0.004)
    x = np.tanh(1.6 * x) * vel
    return tail(lp(x, 1400), 0.03)


# ---------- the analog 'shader' ----------
def tape_chain(x, seed=3):
    n = len(x)
    # 1. mono lows
    low = lp(x, 120, 2).mean(1, keepdims=True)
    x = x - lp(x, 120, 2) + low
    # 2. tape saturation with pre/de-emphasis (adds even harmonics, softens transients)
    pre = x + 0.5 * hp(x, 3000, 1)
    sat = np.tanh(1.5 * (pre + 0.06 * pre ** 2)) / 1.2
    sat = hp(sat, 20, 1)
    x = sat - 0.33 * hp(sat, 3000, 1)
    # 3. wow and flutter (pitch wander from an imperfect transport)
    d = (0.0022 + 0.00045 * np.sin(2 * np.pi * 0.37 * tt[:n]) + 0.00025 * smooth_noise(n, 0.8, seed)
         + 0.00004 * np.sin(2 * np.pi * 6.3 * tt[:n]))
    x = mod_delay(x, d)
    # 4. glue compression (slow RMS, 2:1 above threshold)
    lvl = np.sqrt(lp(np.mean(x ** 2, 1), 4.0, 1).clip(1e-9))
    thr = np.percentile(lvl, 70)
    g = np.where(lvl > thr, (lvl / thr) ** (1 / 2.0 - 1), 1.0)
    x = x * g[:, None]
    # 5. tone: soft top end like tape, gentle low-mid warmth
    x = lp(x, 12000, 1) + 0.12 * bp(x, 180, 450, 1)
    # 6. hiss
    hiss = lp(np.random.default_rng(seed).standard_normal((n, 2)), 9000, 1)
    hiss = hiss - lp(hiss, 1500, 1) * 0.6
    x = x / np.max(np.abs(x)) + hiss * 10 ** (-66 / 20)
    # 7. short room
    x = x + reverb(x * 0.14, IR_SHORT)[:n] * 0.9
    return x


def build():
    pad = build_pad()
    bass = np.zeros(N)
    kicks = np.zeros(N)
    duck = np.ones(N)
    arp = np.zeros((N, 2))
    perc = np.zeros((N, 2))

    kick_gain = curve([(0, 0), (11.99, 0), (12.0, 0.6), (24.0, 0.8), (40.0, 1.0), (46.95, 1), (47.0, 0), (49.49, 0),
                       (49.5, 1), (61.5, 1), (64.9, 0.6), (65.0, 0), (72, 0)])
    bass_gain = curve([(0, 0), (11.99, 0), (12.0, 0.65), (24.0, 0.85), (40.0, 1.0), (46.95, 1), (47.0, 0),
                       (49.49, 0), (49.5, 1), (61.5, 0.9), (66.9, 0.6), (67, 0), (72, 0)])
    arp_gain = curve([(0, 0), (15.9, 0), (18.0, 0.8), (40, 0.9), (46.5, 1.15), (46.95, 1.0), (47.0, 0),
                      (49.49, 0), (49.5, 1.0), (61.5, 1.0), (62.5, 0), (72, 0)])
    hat_gain = curve([(0, 0), (23.9, 0), (24.0, 1), (46.95, 1), (47.0, 0), (49.49, 0), (49.5, 1),
                      (61.5, 1), (61.6, 0), (72, 0)])
    ghost_gain = curve([(0, 0), (31.9, 0), (32.0, 1), (46.95, 1), (47.0, 0), (50.0, 0), (50.1, 1), (61.5, 1),
                        (61.6, 0), (72, 0)])
    clap_gain = curve([(0, 0), (23.9, 0), (24.0, 0.8), (46.95, 1), (47.0, 0), (49.49, 0), (49.5, 1), (61.5, 1),
                       (61.6, 0), (72, 0)])
    arp2_gain = curve([(0, 0), (31.9, 0), (32.0, 0.6), (46.95, 0.7), (47.0, 0), (50.0, 0), (50.1, 0.7),
                       (61.5, 0.7), (61.6, 0), (72, 0)])

    def put(buf, x, t, g=1.0):
        i = int(round(t * SR))
        if i < 0 or i >= len(buf):
            return
        j = min(len(buf), i + len(x))
        buf[i:j] += x[: j - i] * g

    SWING = 0.014
    for k, b in enumerate(np.arange(0, 67.0, BEAT)):
        i = int(b * SR)
        hum_t = rng2.normal(0, 0.003)
        g = kick_gain[i]
        if g > 0:
            put(kicks, kick(rng2.uniform(0.9, 1.0), seed=k), b + hum_t, g)
            dl = int(0.3 * SR)
            j2 = min(N, i + dl)
            duck[i:j2] = np.minimum(duck[i:j2], 1 - 0.4 * g * np.exp(-np.arange(j2 - i) / SR / 0.1))
        # backbeat clap on 2 and 4 (bars start on odd seconds)
        if abs((b % 1.0) - 0.5) < 1e-6 and clap_gain[i] > 0:
            put(perc, pan(clap(rng2.uniform(0.75, 0.95), seed=k), rng2.uniform(-0.1, 0.1)), b + rng2.normal(0.004, 0.003), clap_gain[i] * 0.55)
        # offbeat: bass + open-ish hat
        o = b + 0.25
        io = int(o * SR)
        if io < N:
            name, _ = chord_at(o)
            if bass_gain[io] > 0:
                put(bass, bass_note(note(CHORDS[name][1]), vel=rng2.uniform(0.85, 1.0), seed=k), o + rng2.normal(0, 0.004), bass_gain[io])
            if hat_gain[io] > 0:
                put(perc, pan(hat(rng2.uniform(0.7, 0.9), open_=(k % 4 == 3), seed=k), 0.3), o + rng2.normal(0, 0.003), hat_gain[io] * 0.5)
        # swung 16th ghost hats
        for q in [0.125, 0.375]:
            s = b + q + SWING
            js = int(s * SR)
            if js < N and ghost_gain[js] > 0 and rng2.random() < 0.8:
                put(perc, pan(hat(rng2.uniform(0.25, 0.45), seed=k * 7 + int(q * 8)), -0.25), s, ghost_gain[js] * 0.5)
        # a bar-end bass pickup every second bar
        if abs(((b - 1.0) % 4.0) - 3.5) < 1e-6:
            s = b + 0.375 + SWING
            js = int(s * SR)
            if js < N and bass_gain[js] > 0:
                name, _ = chord_at(s)
                put(bass, bass_note(note(CHORDS[name][1]) * 2, 0.2, rng2.uniform(0.5, 0.7), seed=k + 999), s, bass_gain[js])

    sub_hold = osc(note('D2'), TOTAL) * curve([(0, 0), (8.99, 0), (9.0, 0.7), (11.5, 0.5), (12.0, 0), (72, 0)])
    bass += np.tanh(1.5 * sub_hold) * 0.8

    pattern = [0, 2, 1, 3, 2, 4, 3, 1]
    cache = {}
    bright_lfo = 0.5 + 0.5 * np.sin(2 * np.pi * tt / 16.0)
    for k, s in enumerate(np.arange(0, 67.0, 0.25)):
        i = int(s * SR)
        g, g2 = arp_gain[i], arp2_gain[i]
        if g <= 0 and g2 <= 0:
            continue
        name, _ = chord_at(s)
        tones = CHORDS[name][0][1:]
        f = note(tones[pattern[k % 8] % len(tones)]) * 2
        br = int(bright_lfo[i] * 2.99)
        key = (f, br)
        if key not in cache:
            cache[key] = pluck(f, decay=0.15 + 0.04 * br, bright=1700 + 700 * br)
        p = cache[key]
        acc = (1.0 if k % 2 == 0 else 0.7) * rng2.uniform(0.82, 1.0)
        st = s + (SWING if k % 2 else 0) + rng2.normal(0, 0.004)
        if g > 0:
            put(arp, pan(p, -0.2), st, g * acc)
        if g2 > 0 and k % 4 == 2:
            key2 = (f * 2, 1)
            if key2 not in cache:
                cache[key2] = pluck(f * 2, decay=0.25, bright=2800)
            put(arp, pan(cache[key2], 0.45), st, g2 * 0.5 * acc)
    d = int(0.375 * SR)
    echo = np.zeros_like(arp)
    for n_ in range(1, 4):
        sh = np.zeros_like(arp)
        sh[d * n_:] = arp[: N - d * n_][:, ::-1 if n_ % 2 else 1]
        echo += lp(sh, 1700) * (0.36 ** n_)
    arp = arp + echo

    riser = np.zeros((N, 2))
    from sfx import whoosh
    r = whoosh(1.25, 300, 2200, -0.3, 0.3, seed=21)
    rt = np.linspace(0, 1, len(r))[:, None]
    r = r * (rt ** 2) / np.max(np.abs(r))
    put(riser, r, 48.25)

    final = np.zeros((N, 2))
    dur = TOTAL - 67.0
    t = T(dur)
    env = np.minimum(1, t / 0.04) * np.exp(-t / 1.6) * np.clip((4.45 - t) / 0.6, 0, 1)
    for i_, (nm, p) in enumerate([('D3', -0.3), ('A3', 0.3), ('D4', -0.2), ('F#4', 0.2), ('A4', 0.0)]):
        f = note(nm)
        for dd, pp in [(-0.003, -0.5), (0.003, 0.5)]:
            v = lp(analog_saw(f * (1 + dd), dur, 7000 + i_ * 10 + int(pp > 0), 8), 1600) * env
            final[int(67 * SR):int(67 * SR) + len(t)] += pan(v, p + pp * 0.4)
    subf = np.tanh(1.5 * osc(note('D2'), dur)) * env * 0.9
    final[int(67 * SR):int(67 * SR) + len(t)] += stereo(lp(subf, 700))
    final /= np.max(np.abs(final))

    pad_gain = curve([(0, 0), (0.5, 0), (8.5, 0.45), (8.99, 0.5), (9.0, 0.85), (12.0, 0.65), (46.9, 0.7),
                      (47.0, 0.2), (49.4, 0.25), (49.6, 0.7), (61.5, 0.7), (66.9, 0.55), (67.0, 0), (72, 0)])
    pad = pad * (pad_gain * duck)[:, None]
    bass_st = stereo(lp(bass * duck, 1500))
    kick_st = stereo(kicks)

    mix = (pad * 0.62 + bass_st * 0.25 + kick_st * 0.33 + arp * 0.42 + perc * 0.55
           + riser * 0.12 + final * 0.6)
    mix = mix + reverb(mix * 0.16)[:N] * 0.55
    return tape_chain(mix)


if __name__ == '__main__':
    m = build()
    m = m / np.max(np.abs(m)) * 0.9
    sf.write('/root/snd/music2.wav', m, SR, subtype='PCM_24')
    print('music v2 done')
