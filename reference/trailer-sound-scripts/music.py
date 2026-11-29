"""Warm, filtered, minimal deep-house bed in D, 120 BPM, timed to the 71.5 s cut."""
import numpy as np
from dsp import *

TOTAL = 72.0
BEAT = 0.5
N = int(TOTAL * SR)
tt = np.arange(N) / SR

# chord blocks of 4 s (2 bars), anchored so 9.0 s lands on D
CHORDS = {
    'D':  (['D3', 'A3', 'C#4', 'E4', 'F#4'], 'D2'),
    'Bm': (['B2', 'F#3', 'A3', 'C#4', 'D4'], 'B1'),
    'G':  (['G2', 'D3', 'F#3', 'A3', 'B3'], 'G1'),
    'A':  (['A2', 'E3', 'F#3', 'B3', 'D4'], 'A1'),
}
CYCLE = ['D', 'Bm', 'G', 'A']


def chord_at(t):
    k = int(np.floor((t - 9.0) / 4.0))
    return CYCLE[k % 4], 9.0 + 4.0 * k


def curve(points):
    p = np.array(points, float)
    return np.interp(tt, p[:, 0], p[:, 1])


def saw_voice(freq, dur, nh=7):
    t = T(dur)
    x = np.zeros(len(t))
    for h in range(1, nh + 1):
        x += osc(freq * h, dur, phase=h * 0.7) / h ** 1.4
    return x


# ---------- pad ----------
def build_pad():
    pad = np.zeros((N, 2))
    k0 = int(np.floor((0 - 9) / 4))
    k1 = int(np.floor((67 - 9) / 4))
    for k in range(k0, k1 + 1):
        s = 9.0 + 4 * k
        name = CYCLE[k % 4]
        start = max(0.0, s)
        end = min(67.0, s + 4.0)
        dur = end - start + 0.6
        t = T(dur)
        a = 0.02 if abs(start - 9.0) < 1e-6 else 0.35
        env = np.minimum(1, t / a) * np.clip((end - start + 0.6 - t) / 0.6, 0, 1)
        block = np.zeros((len(t), 2))
        for i, nm in enumerate(CHORDS[name][0]):
            f = note(nm)
            for d, p in [(-0.0035, -0.6), (0.0, 0.0), (0.0035, 0.6)]:
                v = saw_voice(f * (1 + d), dur) * env
                block += pan(v, p * (0.5 + 0.1 * i))
        i0 = int(start * SR)
        j0 = min(N, i0 + len(block))
        pad[i0:j0] += block[: j0 - i0]
    dark = lp(pad, 750, 2)
    brightv = lp(pad, 3400, 2)
    cutoff = curve([(0, 450), (9, 800), (12, 950), (40, 1150), (46.5, 2300), (47.0, 650), (49.4, 700),
                    (49.6, 1500), (61, 1500), (66.5, 850), (72, 850)])
    mix = np.clip((np.log2(cutoff) - np.log2(750)) / (np.log2(3400) - np.log2(750)), 0, 1)[:, None]
    out = dark * (1 - mix) + brightv * mix
    return out / np.max(np.abs(out))


# ---------- drums, bass, arp ----------
def kick():
    t = T(0.35)
    f = 48 + 70 * np.exp(-t / 0.03)
    x = osc(f, 0.35) * np.exp(-t / 0.16)
    x += lp(noise(0.35), 2000) * np.exp(-t / 0.004) * 0.15
    return norm(att(x, 0.001))


def hat():
    t = T(0.08)
    x = bp(noise(0.08), 4500, 9000) * np.exp(-t / 0.025)
    return norm(lp(x, 8000))


def bass_note(freq, dur=0.32):
    t = T(dur)
    x = osc(freq, dur) + 0.25 * osc(2 * freq, dur)
    x *= np.exp(-t / 0.2) * np.minimum(1, t / 0.006)
    x = np.tanh(2.2 * x)  # harmonics so it reads on small speakers
    return tail(lp(x, 900), 0.03)


def build():
    pad = build_pad()
    bass = np.zeros(N)
    kicks = np.zeros(N)
    duck = np.ones(N)
    arp = np.zeros((N, 2))
    hats = np.zeros((N, 2))

    kick_gain = curve([(0, 0), (11.99, 0), (12.0, 0.6), (24.0, 0.8), (40.0, 1.0), (46.95, 1), (47.0, 0), (49.49, 0), (49.5, 1),
                       (61.5, 1), (64.9, 0.6), (65.0, 0), (72, 0)])
    bass_gain = curve([(0, 0), (11.99, 0), (12.0, 0.65), (24.0, 0.85), (40.0, 1.0), (46.95, 1), (47.0, 0), (49.49, 0), (49.5, 1),
                       (61.5, 0.9), (66.9, 0.6), (67, 0), (72, 0)])
    arp_gain = curve([(0, 0), (15.9, 0), (18.0, 0.8), (40, 0.9), (46.5, 1.15), (46.95, 1.0), (47.0, 0),
                      (49.49, 0), (49.5, 1.0), (61.5, 1.0), (62.5, 0), (72, 0)])
    hat_gain = curve([(0, 0), (23.9, 0), (24.0, 1), (46.95, 1), (47.0, 0), (49.49, 0), (49.5, 1),
                      (61.5, 1), (61.6, 0), (72, 0)])
    arp2_gain = curve([(0, 0), (31.9, 0), (32.0, 0.6), (46.95, 0.7), (47.0, 0), (50.0, 0), (50.1, 0.7),
                       (61.5, 0.7), (61.6, 0), (72, 0)])

    K = kick()
    H = hat()
    beats = np.arange(0, 67.0, BEAT)
    for b in beats:
        i = int(b * SR)
        g = kick_gain[i]
        if g > 0:
            j = min(N, i + len(K))
            kicks[i:j] += K[: j - i] * g
            dl = int(0.28 * SR)
            j2 = min(N, i + dl)
            duck[i:j2] = np.minimum(duck[i:j2], 1 - 0.45 * g * np.exp(-np.arange(j2 - i) / SR / 0.09))
        # offbeat bass and hat
        o = b + 0.25
        io = int(o * SR)
        if io < N:
            name, _ = chord_at(o)
            gb = bass_gain[io]
            if gb > 0:
                bn = bass_note(note(CHORDS[name][1]))
                j = min(N, io + len(bn))
                bass[io:j] += bn[: j - io] * gb
            gh = hat_gain[io]
            if gh > 0:
                j = min(N, io + len(H))
                hats[io:j] += pan(H, 0.25)[: j - io] * gh

    # sustained sub under the title (9-12 s) and the held note in the drop
    sub_hold = osc(note('D2'), TOTAL) * curve([(0, 0), (8.99, 0), (9.0, 0.7), (11.5, 0.5), (12.0, 0), (72, 0)])
    bass += np.tanh(1.5 * sub_hold) * 0.8

    # arpeggio: eighth notes over chord tones, an octave up
    pattern = [0, 2, 1, 3, 2, 4, 3, 1]
    from sfx import pluck
    cache = {}
    for k, s in enumerate(np.arange(0, 67.0, 0.25)):
        i = int(s * SR)
        g = arp_gain[i]
        g2 = arp2_gain[i]
        if g <= 0 and g2 <= 0:
            continue
        name, _ = chord_at(s)
        tones = CHORDS[name][0][1:]
        nm = tones[pattern[k % 8] % len(tones)]
        f = note(nm) * 2
        acc = 1.0 if k % 2 == 0 else 0.7
        if f not in cache:
            cache[f] = pluck(f, decay=0.17, bright=2300)
        p = cache[f]
        j = min(N, i + len(p))
        if g > 0:
            arp[i:j] += pan(p, -0.2)[: j - i] * g * acc
        if g2 > 0 and k % 4 == 2:
            f2 = f * 2
            if f2 not in cache:
                cache[f2] = pluck(f2, decay=0.25, bright=3000)
            p2 = cache[f2]
            j = min(N, i + len(p2))
            arp[i:j] += pan(p2, 0.45)[: j - i] * g2 * 0.5
    # dotted-eighth echo, ping-pong
    d = int(0.375 * SR)
    echo = np.zeros_like(arp)
    src = arp.copy()
    for n in range(1, 4):
        sh = np.zeros_like(arp)
        sh[d * n:] = src[: N - d * n][:, ::-1 if n % 2 else 1]
        echo += lp(sh, 1800) * (0.38 ** n)
    arp = arp + echo

    # riser into the return (48.3 to 49.5)
    riser = np.zeros((N, 2))
    from sfx import whoosh
    r = whoosh(1.25, 300, 2200, -0.3, 0.3, seed=21)
    rt = np.linspace(0, 1, len(r))[:, None]
    r = r * (rt ** 2) / np.max(np.abs(r))
    i = int(48.25 * SR)
    riser[i:i + len(r)] += r

    # final chord at 67 s
    final = np.zeros((N, 2))
    dur = TOTAL - 67.0
    t = T(dur)
    env = np.minimum(1, t / 0.04) * np.exp(-t / 1.6) * np.clip((4.45 - t) / 0.6, 0, 1)
    for nm, p in [('D3', -0.3), ('A3', 0.3), ('D4', -0.2), ('F#4', 0.2), ('A4', 0.0)]:
        f = note(nm)
        for dd, pp in [(-0.003, -0.5), (0.003, 0.5)]:
            final[int(67 * SR):int(67 * SR) + len(t)] += pan(lp(saw_voice(f * (1 + dd), dur, 5), 1600) * env, p + pp * 0.4)
    subf = np.tanh(1.5 * osc(note('D2'), dur)) * env * 0.9
    final[int(67 * SR):int(67 * SR) + len(t)] += stereo(lp(subf, 700))
    final /= np.max(np.abs(final))

    pad_gain = curve([(0, 0), (0.5, 0), (8.5, 0.45), (8.99, 0.5), (9.0, 0.85), (12.0, 0.65), (46.9, 0.7),
                      (47.0, 0.2), (49.4, 0.25), (49.6, 0.7), (61.5, 0.7), (66.9, 0.55), (67.0, 0), (72, 0)])

    pad = pad * (pad_gain * duck)[:, None]
    bass_st = stereo(bass * duck)
    kick_st = stereo(lp(kicks, 3500))

    mix = (pad * 0.60 + bass_st * 0.26 + kick_st * 0.42 + arp * 0.38 + hats * 0.07
           + riser * 0.12 + final * 0.6)
    mix = mix + reverb(mix * 0.18)[:N] * 0.6
    # gentle tape-style glue
    mix = np.tanh(1.2 * mix) / np.tanh(1.2)
    return mix


if __name__ == '__main__':
    import soundfile as sf
    m = build()
    m = m / np.max(np.abs(m)) * 0.9
    sf.write('/root/snd/music.wav', m, SR, subtype='PCM_24')
    print('music done', m.shape)
