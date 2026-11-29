"""Build the cue manifest with 4 takes per cue, audio sprites for the editor,
and the full mix (take 1 of every cue) for the trailer.

Settings JSON (from the editor) can be passed as argv[1] to render a custom mix.
"""
import json, sys, os, subprocess
import numpy as np
import soundfile as sf
from dsp import *
import sfx as S

OUT = '/root/snd/editor'
os.makedirs(OUT, exist_ok=True)
TOTAL = 72.0
END = 71.533
TAKES = 4
D_, A_ = 1.0, 1.4983

cues = []   # dict(id, label, lane, t, db, wet, gen)


def add(id_, label, lane, t, db, gen, wet=0.25):
    cues.append(dict(id=id_, label=label, lane=lane, t=round(t, 3), db=db + 6.0, wet=wet, gen=gen))


def R(v, k=0):
    return np.random.default_rng(1000 * v + k)


# ---------------- variant generators ----------------
def g_click(v):
    tone = [1650, 1900, 1350, 2200][v]
    dec = [0.0035, 0.0025, 0.005, 0.003][v]
    t = T(0.06)
    body = bp(R(v).standard_normal(len(t)), 900, 4200) * np.exp(-t / dec)
    x = body + osc(tone, 0.06) * np.exp(-t / 0.007) * [0.6, 0.4, 0.8, 0.5][v] + osc(210 - 20 * v, 0.06) * np.exp(-t / 0.012) * 0.5
    return norm(att(x, 0.0005))


def g_hover(v):
    t = T(0.05)
    f = [2400, 2900, 2000, 3300][v]
    x = osc(f, 0.05) * np.exp(-t / 0.004) + bp(R(v, 1).standard_normal(len(t)), 2000, 6000) * np.exp(-t / 0.002) * 0.3
    return norm(lp(att(x, 0.001), 6000))


def g_typing(text, times, v, quiet=False):
    r = R(v, 2)
    dur = times[-1] - times[0] + 0.2
    out = np.zeros(int(dur * SR) + SR // 10)
    for k, (ch, tm) in enumerate(zip(text, times)):
        tap = S.keytap(1000 * v + k + (500 if quiet else 0))
        tap = tap * (0.55 if ch == ' ' else 1.0)
        i = int((tm - times[0] + r.uniform(-0.02, 0.02) + 0.02) * SR)
        out[i:i + len(tap)] += tap[: len(out) - i]
    return norm(out)


def g_settle(v):
    t = T(0.25)
    f0 = [120, 100, 145, 88][v]
    f = f0 * (1 + 0.3 * np.exp(-t / 0.02))
    x = osc(f, 0.25) * np.exp(-t / [0.045, 0.06, 0.035, 0.07][v])
    x += lp(R(v, 3).standard_normal(len(t)), 1200) * np.exp(-t / 0.018) * 0.5
    return norm(att(x, 0.001))


def g_pop(pitch, v):
    base = [380, 330, 440, 300][v]
    t = T(0.35)
    f = base * pitch + 700 * pitch * (1 - np.exp(-t / [0.018, 0.025, 0.012, 0.03][v]))
    x = osc(f, 0.35) * np.exp(-t / 0.05) + 0.2 * osc([2350, 2000, 2700, 1800][v] * pitch, 0.35) * np.exp(-t / 0.12)
    return norm(lp(att(x, 0.003), 5000))


def g_pluck(freq, v):
    dec, br = [(0.25, 2600), (0.18, 2000), (0.38, 3300), (0.22, 1600)][v]
    x = S.pluck(freq, dec, br)
    if v == 2:
        x = x + 0.25 * S.pluck(freq * 2.003, 0.2, 3500)
    return norm(x)


def g_marimba(freq, v):
    if v == 0:
        return S.marimba(freq)
    t = T(1.2)
    if v == 1:  # kalimba-ish
        x = osc(freq, 1.2) * np.exp(-t / 0.5) + 0.3 * osc(5.4 * freq, 1.2) * np.exp(-t / 0.03)
    elif v == 2:  # vibraphone-ish with tremolo
        x = (osc(freq, 1.2) + 0.2 * osc(4.0 * freq, 1.2) * np.exp(-t / 0.2)) * np.exp(-t / 0.7) * (1 - 0.25 * (0.5 + 0.5 * np.sin(2 * np.pi * 5.5 * t)))
    else:  # soft glass mallet
        x = S.glass_tone(freq, 1.2, decay=0.5)
    return norm(tail(lp(att(x, 0.001), 5000), 0.05))


def g_harp(v):
    dur = [0.6, 0.45, 0.85, 0.6][v]
    out = np.zeros(int((dur + 1.2) * SR))
    n = [11, 9, 14, 11][v]
    step = [1, 1, 1, 2][v]
    for k in range(n):
        f = S.scale_note(k * step if v != 3 else k, 4)
        p = S.pluck(f, decay=[0.5, 0.35, 0.6, 0.45][v], bright=[4000, 3000, 4500, 3500][v]) * (0.6 + 0.4 * k / n)
        i = int(k / n * dur * SR)
        out[i:i + len(p)] += p[: len(out) - i]
    return norm(out)


def g_pencil(v):
    return S.pencil(0.75, seed=10 + v)


def g_lock(v):
    voic = [['D3', 'A3', 'D4', 'F#4'], ['D3', 'A3', 'E4', 'F#4'], ['D3', 'F#3', 'A3', 'D4'], ['D2', 'A3', 'D4', 'F#4']][v]
    t = T(1.0)
    x = np.zeros(len(t))
    for nm in voic:
        f = note(nm)
        for h in range(1, 9):
            x += osc(f * h * (1 + 0.002 * (h % 3 - 1)), 1.0) / h * np.exp(-t / (0.45 / h ** 0.6))
    x = lp(x * np.exp(-t / [0.5, 0.4, 0.6, 0.45][v]), [2200, 1800, 2600, 2000][v])
    x = norm(att(x, 0.004))
    c = g_click(v)
    x[: len(c)] += c * 0.25
    return norm(x)


def g_droplet(f, v):
    t = T(0.4)
    glide = [0.9, 0.6, 1.3, 0.4][v]
    ff = f * (1 + glide * (1 - np.exp(-t / [0.02, 0.03, 0.015, 0.04][v])))
    return norm(att(osc(ff, 0.4) * np.exp(-t / [0.09, 0.12, 0.07, 0.15][v]), 0.002))


def g_chime(v):
    orders = [['D5', 'F#5', 'A5', 'D6'], ['A4', 'D5', 'F#5', 'A5'], ['D5', 'A5', 'F#6', 'D6'], ['F#5', 'A5', 'D6', 'F#6']]
    sp = [0.09, 0.12, 0.06, 0.1][v]
    dur = 2.4
    out = np.zeros(int(dur * SR))
    for k, nm in enumerate(orders[v]):
        g = S.glass_tone(note(nm), dur - sp * k, decay=[0.9, 1.1, 0.7, 1.0][v]) * (0.7 + 0.1 * k)
        i = int(sp * k * SR)
        out[i:i + len(g)] += g
    return norm(out)


def g_arrive(v):
    """v4: one arc. A soft glass chord on the hum's notes fades up from silence, peaks as the
    orb appears (1.5 s in = 2.0 s on the timeline), then tapers away over about 2.5 s."""
    land, total = 1.5, 4.2
    n = int(total * SR)
    tt_ = np.arange(n) / SR
    chords = [[1.0, 1.5, 2.0, 2.5], [1.0, 2.0, 3.0], [1.0, 1.5, 2.0, 3.0], [1.0, 1.25, 1.5, 2.0]]
    f0 = note('D5')
    # the arc: ease-in rise (perceptually even), ease-out fall
    up = np.clip(tt_ / land, 0, 1)
    down = np.clip((tt_ - land) / (total - land), 0, 1)
    # steady in decibels: -42 dB up to 0 dB, then 0 down to -36 dB, with soft ends
    rise = 10 ** (-42 * (1 - up) / 20) * np.minimum(1, up / 0.1)
    fall = 10 ** (-36 * down / 20) * (1 - down ** 3)
    env = np.where(tt_ < land, rise, fall)
    # sustained glass chord with drifting partials
    body = np.zeros((n, 2))
    for i, r in enumerate(chords[v]):
        for c in range(2):
            wob = 0.7 + 0.3 * smooth_noise(n, 0.5 + 0.2 * i, 100 * v + 10 * i + c)
            det = 1 + (c - 0.5) * 0.002
            body[:, c] += osc(f0 * r * det, total, 0.7 * i + c) * wob / (1 + 0.6 * i)
    # breath that opens with the rise
    air = R(v, 9).standard_normal((n, 2))
    air = bp(air, f0 * 0.98, f0 * 1.02, 2) + 0.5 * bp(air, f0 * 1.98, f0 * 2.02, 2)
    air = air / np.max(np.abs(air))
    x = (body / np.max(np.abs(body)) * 0.8 + air * 0.3) * env[:, None]
    # bloom at the climax
    blooms = [['D6', 'A6', 'F#6'], ['A5', 'D6', 'A6'], ['D6', 'F#6', 'A6', 'D7'], ['F#6', 'A6']][v]
    i0 = int((land - 0.02) * SR)
    for k, nm in enumerate(blooms):
        g = S.glass_tone(note(nm), total - land, decay=[0.45, 0.6, 0.4, 0.5][v]) * (0.22 - 0.03 * k)
        i = i0 + int(0.03 * k * SR)
        x[i:i + len(g)] += pan(g, (-0.4 + 0.4 * k))[: n - i]
    return norm(lp(x, 9000))


def g_send(v):
    t = T(1.4)
    f = [300, 260, 360, 240][v] + [500, 420, 600, 700][v] * (1 - np.exp(-t / 0.03))
    blip = osc(f, 1.4) * np.exp(-t / [0.08, 0.1, 0.06, 0.12][v])
    sh = np.zeros(len(t))
    notes = [['A5', 'D6', 'F#6', 'A6'], ['D6', 'A6'], ['F#5', 'A5', 'D6'], ['A5', 'D6', 'F#6', 'A6', 'D7']][v]
    for k, nm in enumerate(notes):
        g = S.glass_tone(note(nm), 1.0, decay=0.35) * 0.18
        i = int((0.08 + 0.07 * k) * SR)
        sh[i:i + len(g)] += g[: len(t) - i]
    return norm(att(blip, 0.002) + sh)


def g_shock(v):
    dur = 3.0
    t = T(dur)
    f = [58, 50, 64, 45][v] * (0.75 + 0.25 * np.exp(-t / 0.15))
    sub = np.tanh(2.0 * osc(f, dur) * np.exp(-t / [0.7, 0.9, 0.5, 1.0][v])) * 0.9
    ch = [['D5', 'A5', 'D6', 'F#6'], ['D5', 'F#5', 'A5'], ['A5', 'D6', 'E6', 'F#6'], ['D4', 'A4', 'D5']][v]
    bloom = sum(S.glass_tone(note(n), dur, decay=1.0) for n in ch) * 0.12
    air = S.whoosh(1.6, 200, 1400, 0, 0, seed=12 + v)[:, 0] * 0.35
    a = np.zeros(len(t))
    a[: len(air)] += air
    return norm(att(sub + bloom + a, 0.008))


def g_whoosh(dur, lo, hi, p0, p1, seed, v):
    m = [1.0, 0.8, 1.25, 0.65][v]
    return S.whoosh(dur * [1, 1.1, 0.85, 1.2][v], lo * m, hi * m, p0, p1, seed=seed + 50 * v, width=[0.8, 0.6, 1.0, 0.9][v])


def g_deep(dur, seed, v):
    return S.whoosh_deep(dur * [1, 1.15, 0.85, 1.0][v], seed=seed + 50 * v)


def _book_var(v):
    S.rng = np.random.default_rng(100 + v)
    import dsp
    dsp.rng = np.random.default_rng(200 + v)
    x = S.book_open()
    return x


def g_swell(dur, reverse, v):
    chords = [['D4', 'F#4', 'A4', 'D5'], ['A3', 'D4', 'E4', 'A4'], ['D4', 'A4', 'C#5', 'E5'], ['F#4', 'A4', 'D5']][v]
    t = T(dur)
    x = sum(osc(note(n), dur) for n in chords) + 0.3 * lp(R(v, 7).standard_normal(len(t)), 3000)
    x = norm(lp(x * (t / dur) ** 2.2, 2500))
    return x if reverse else x[::-1].copy()


# ---------------- the hum ----------------
SEG = [
    (0, 0, .2, 0, 0, D_), (2.0, 0, .2, 0, 0, D_), (3.8, .6, .2, 0, 0, D_), (5.1, .9, .2, 0, 0, D_),
    (5.5, 1.0, .65, 0, 0, D_), (7.45, 1.0, .65, 0, 0, D_), (7.8, 1.0, .45, 1, 0, D_), (8.95, 1.0, .45, 1, 0, D_),
    (9.1, 0, .45, 0, 0, D_),
    (40.8, 0, .3, 0, .6, D_), (41.2, .75, .3, 0, .6, D_), (42.9, .75, .3, 0, .6, D_), (43.3, 0, .3, 0, .6, D_),
    (45.9, 0, .3, 0, .5, D_), (46.3, .65, .3, 0, .5, D_), (47.0, .7, .4, .3, 0, D_),
    (47.35, 1.05, .5, .3, 0, D_), (48.2, 1.15, .55, .3, 0, A_), (49.25, 1.15, .55, .2, 0, A_),
    (49.7, .6, .5, 0, 0, D_), (50.3, 0, .3, 0, 0, D_),
    (56.9, 0, .3, 0, .5, D_), (57.4, .6, .3, 0, .5, D_), (61.3, .6, .3, 0, .5, D_), (62.0, 0, .3, 0, 0, D_),
    (68.3, 0, .2, 0, 0, D_), (69.0, .65, .2, 0, 0, D_), (70.4, .65, .2, 0, 0, D_), (71.45, 0, .2, 0, 0, D_),
    (72, 0, .2, 0, 0, D_),
]
_hum_cache = {}


def hum_full(v):
    if v not in _hum_cache:
        bf = [1.0, 0.6, 1.5, 0.9][v]
        sw = [0.0, 0.3, 0.0, 0.6][v]
        seg = [(t, a, min(1.2, b * bf), s + sw * (a > 0), p, pr) for (t, a, b, s, p, pr) in SEG]
        # v3: the ethereal hum, +6 dB to sit about where the old one did
        _hum_cache[v] = S.orb_hum2(TOTAL, seg, seed=100 * v) * 2.0
    return _hum_cache[v]


# windows: (id, label, start, end, fade_in_zone, fade_out_zone)
HUM_WIN = [
    ('hum-wait', 'Hum · waiting', 1.6, 5.5, None, (5.1, 5.5)),
    ('hum-listen', 'Hum · listening', 5.1, 7.8, (5.1, 5.5), (7.45, 7.8)),
    ('hum-think', 'Hum · thinking', 7.45, 9.25, (7.45, 7.8), None),
    ('hum-work-1', 'Hum · working', 40.7, 43.4, None, None),
    ('hum-work-2', 'Hum · working', 45.8, 47.3, None, (46.9, 47.3)),
    ('hum-needs', 'Hum · needs you', 46.9, 50.4, (46.9, 47.3), None),
    ('hum-work-3', 'Hum · working', 56.8, 62.1, None, None),
    ('hum-end', 'Hum · waiting', 68.2, 71.5, None, None),
]


def g_hum(win, v):
    _, _, s, e, fi, fo = win
    h = hum_full(v)
    x = h[int(s * SR):int(e * SR)].copy()
    tt = s + np.arange(len(x)) / SR
    w = np.ones(len(x))
    if fi:
        w *= np.clip((tt - fi[0]) / (fi[1] - fi[0]), 0, 1)
    if fo:
        w *= np.clip((fo[1] - tt) / (fo[1] - fo[0]), 0, 1)
    return x * w[:, None]


# ---------------- the cue list ----------------
PL = lambda i: S.scale_note(i, 5)
add('orb-arrive', 'Orb arrives', 'orb', 0.5, -13, g_arrive, 0.5)
for win in HUM_WIN:
    # hum dry -16 and wet -14 in the old mix: base -16 (before +6 boost) and wet 1.26
    add(win[0], win[1], 'hum', win[2], -16 - 6, (lambda w: lambda v: g_hum(w, v))(win), 1.5)
add('whoosh-bar-in', 'Bar slides up', 'motion', 4.0, -26 - 5, lambda v: g_whoosh(0.8, 400, 1800, -0.3, 0.2, 3, v), 0.3)
TEXT = "start a brand project for Kiln"
add('typing', 'Typing the prompt', 'ui', 5.33, -23, lambda v: g_typing(TEXT, np.linspace(5.35, 7.1, len(TEXT)), v), 0.08)
add('click-send', 'Enter', 'ui', 7.4, -17, g_click, 0.1)
add('orb-send', 'Orb send', 'orb', 7.4, -15, g_send, 0.5)
add('whoosh-bar-out', 'Bar slides away', 'motion', 8.5, -28 - 5, lambda v: g_whoosh(0.7, 500, 2000, 0.2, -0.3, 5, v), 0.3)
add('orb-shock', 'Orb shockwave', 'orb', 8.98, -8, g_shock, 0.45)
SUB = "AN AGENT FRAMEWORK FOR DESIGN WORK"
add('typing-sub', 'Subtitle types on', 'ui', 9.98, -33, lambda v: g_typing(SUB[::2], np.linspace(10.0, 11.3, 17), v, True), 0.1)
add('deep-studio', 'Swoop to the Studio', 'motion', 11.85, -12 - 3, lambda v: g_deep(1.5, 4, v), 0.25)
for k, t in enumerate([12.5, 13.0, 13.5]):
    add(f'settle-cover-{k+1}', f'Cover settles {k+1}', 'ui', t, -20, g_settle, 0.2)
add('hover-kiln', 'Hover Kiln', 'ui', 14.4, -21, g_hover, 0.1)
add('click-kiln', 'Click Kiln', 'ui', 16.3, -16, g_click, 0.1)
add('book-open', 'Book opens', 'motion', 16.35, -12 - 2, lambda v: (_book_var(v) if v else S.book_open()), 0.3)
add('swell-spread-in', 'Book spread fades in', 'motion', 18.6, -27, lambda v: g_swell(0.8, True, v), 0.5)
add('swell-spread-out', 'Book spread fades out', 'motion', 19.6, -27, lambda v: g_swell(1.0, False, v), 0.5)
add('whoosh-sections', 'Research sections appear', 'motion', 21.0, -25 - 5, lambda v: g_whoosh(0.7, 500, 2200, -0.4, 0.1, 6, v), 0.3)
for k, t in enumerate(np.arange(21.5, 25.51, 0.5)):
    add(f'pluck-ref-{k+1}', f'Reference lands {k+1}', 'music', t, -19, (lambda kk: lambda v: g_pluck(PL([0, 2, 4, 6][kk % 4]), v))(k), 0.3)
add('whoosh-pullback', 'Camera pulls back', 'motion', 26.0, -25 - 5, lambda v: g_whoosh(0.8, 400, 1600, 0.3, -0.3, 7, v), 0.3)
add('settle-paper', 'Paper card appears', 'ui', 26.5, -21, g_settle, 0.2)
add('click-interpret', 'Click Interpret', 'ui', 27.3, -13, g_click, 0.1)
add('harp-wires', 'Wires draw', 'music', 27.45, -13, g_harp, 0.45)
add('pencil', 'Text writes in', 'ui', 28.3, -26, g_pencil, 0.15)
for k, t in enumerate([28.5, 29.0, 29.5]):
    add(f'pop-pill-{k+1}', ['Pill: Hand-thrown', 'Pill: Warm clay', 'Pill: Quiet serif'][k], 'ui', t, -18, (lambda kk: lambda v: g_pop(1.0 + 0.12 * kk, v))(k), 0.3)
add('whoosh-glide', 'Camera glides right', 'motion', 29.9, -25 - 5, lambda v: g_whoosh(0.8, 450, 1800, -0.3, 0.4, 8, v), 0.3)
add('deep-create', 'Sweep to Create', 'motion', 31.4, -15 - 3, lambda v: g_deep(1.3, 13, v), 0.25)
for k, t in enumerate([32.8, 33.3, 33.8, 34.3]):
    nm = ['Brand Kit', 'Logo', 'Motion', 'Slide Deck'][k]
    add(f'click-seat-{k+1}', f'Click {nm}', 'ui', t, -15, g_click, 0.1)
    add(f'mallet-seat-{k+1}', f'{nm} switches on', 'music', t + 0.02, -18, (lambda kk: lambda v: g_marimba(PL([0, 2, 4, 7][kk]), v))(k), 0.35)
add('lock-in', 'Lock in', 'ui', 34.85, -15, g_lock, 0.4)
add('whoosh-pan', 'Camera pans', 'motion', 37.5, -25 - 5, lambda v: g_whoosh(0.8, 400, 1700, 0.3, -0.3, 14, v), 0.3)
add('hover-menu', 'Menu opens', 'ui', 38.5, -20, g_hover, 0.1)
add('click-create', 'Click Create deliverable', 'ui', 39.2, -16, g_click, 0.1)
add('settle-new', 'New deliverable card', 'ui', 39.5, -20, g_settle, 0.2)
add('swell-out-create', 'Board fades out', 'motion', 40.4, -27, lambda v: g_swell(1.0, False, v), 0.5)
# one droplet per dot leaving the orb (frames 41.467, 41.667, 41.867, 42.067), panned toward where it flies
for k, (t, f, p, col) in enumerate([(41.46, 'A5', 0.0, 'orange, up'), (41.66, 'D6', 0.55, 'lilac, right'),
                                    (41.86, 'F#6', -0.1, 'pink, down'), (42.06, 'A6', -0.55, 'green, left')]):
    add(f'droplet-{k+1}', f'Droplet {k+1} ({col})', 'music', t, -18,
        (lambda ff, pp: lambda v: pan(g_droplet(note(ff), v), pp))(f, p), 0.5)
add('whoosh-dock-in', 'Dock slides in', 'motion', 43.0, -24 - 5, lambda v: g_whoosh(0.8, 500, 2000, -0.2, 0.6, 15, v), 0.3)
for k, t in enumerate([44.0, 44.5, 45.0]):
    add(f'pluck-output-{k+1}', f'Output card {k+1}', 'music', t, -24, (lambda kk: lambda v: g_pluck(PL([0, 2, 4][kk]), v))(k), 0.4)
add('whoosh-dock-out', 'Dock collapses', 'motion', 46.0, -26 - 5, lambda v: g_whoosh(0.7, 500, 1800, 0.6, -0.1, 16, v), 0.3)
add('pop-needs', 'Needs you pill', 'ui', 47.0, -19, lambda v: g_pop(0.9, v), 0.35)
add('click-pill', 'Click the pill', 'ui', 47.55, -16, g_click, 0.1)
add('click-answer', 'Pick Clay and chalk', 'ui', 48.8, -16, g_click, 0.1)
add('chime-done', 'Orb turns green', 'orb', 49.3, -14, g_chime, 0.5)
add('swell-out-work', 'Fade before the work', 'motion', 50.4, -28, lambda v: g_swell(1.0, False, v), 0.5)
for k, t in enumerate([51.2, 52.9, 54.2, 55.4]):
    nm = ['Brand spec', 'Logo', 'Deck', 'Motion'][k]
    add(f'whoosh-fly-{k+1}', f'{nm} flies in', 'motion', t - 0.1, -18 - 5, (lambda kk: lambda v: g_whoosh(0.6, 600, 2600, 0.6, -0.4, 20 + kk, v))(k), 0.25)
add('settle-deck', 'Deck slides settle', 'ui', 54.45, -24, g_settle, 0.2)
add('deep-tools', 'Cut to the tools', 'motion', 56.9, -17 - 3, lambda v: g_deep(1.2, 30, v), 0.25)
for k, t in enumerate(np.arange(57.9, 59.45, 0.3)):
    nm = ['Figma', 'Paper', 'Photoshop', 'Illustrator', 'Blender', 'ElevenLabs'][k]
    add(f'mallet-tool-{k+1}', f'{nm} lights up', 'music', t, -19, (lambda kk: lambda v: g_marimba(PL([0, 1, 2, 4, 5, 7][kk]), v))(k), 0.35)
add('swell-out-tools', 'Tools fade out', 'motion', 61.4, -28, lambda v: g_swell(1.0, False, v), 0.5)
add('swell-in-book', 'Book spread returns', 'motion', 61.9, -29, lambda v: g_swell(1.0, True, v), 0.5)
add('whoosh-shelf', 'Shelf fans out', 'motion', 64.0, -23 - 5, lambda v: g_whoosh(0.7, 300, 1200, -0.2, 0.2, 31, v), 0.25)
add('settle-shelf', 'Covers settle', 'ui', 64.45, -22, g_settle, 0.2)
add('chime-end', 'End title chime', 'orb', 67.0, -12, g_chime, 0.6)


# ---------------- render ----------------
def render_take(c, v):
    x = S.stereo(c['gen'](v))
    is_hum = c['lane'] == 'hum'
    wet = reverb(x, IR_LONG if is_hum else IR)[: len(x) + int((3.0 if is_hum else 1.5) * SR)] * c['wet'] * 0.9
    y = np.zeros((len(wet), 2))
    y[: len(x)] += x
    y += wet
    # trim silent tail
    a = np.abs(y).max(1)
    nz = np.where(a > 10 ** (-62 / 20) * a.max())[0]
    y = y[: nz[-1] + int(0.02 * SR)] if len(nz) else y
    y = tail(y, 0.02)
    pk = np.abs(y).max()
    k = 0.9 / pk
    return y * k, c['db'] - 20 * np.log10(k)


def main(settings=None):
    takes = {}
    meta = []
    for c in cues:
        tk = []
        for v in range(TAKES):
            y, base = render_take(c, v)
            tk.append((y, base))
        takes[c['id']] = tk
    music, _ = sf.read('/root/snd/music2.wav')
    music = music[: int(TOTAL * SR)]
    MUSIC_DB = -10.0

    # the default mix (take 1)
    def mixdown(st):
        N = int(TOTAL * SR)
        fx = np.zeros((N, 2))
        lanes = st.get('lanes', {}) if st else {}
        for c in cues:
            cs = (st or {}).get('cues', {}).get(c['id'], {})
            if cs.get('mute'):
                continue
            v = cs.get('take', 0)
            y, base = takes[c['id']][v]
            y = y.copy()
            L = int(len(y) * cs.get('len', 1.0))
            y = y[:L]
            fi, fo = cs.get('fadeIn', 0) / 1000, cs.get('fadeOut', 0) / 1000
            tt = np.arange(len(y)) / SR
            w = np.ones(len(y))
            if fi > 0:
                w *= np.clip(tt / fi, 0, 1)
            if fo > 0:
                w *= np.clip((len(y) / SR - tt) / fo, 0, 1)
            g = 10 ** ((base + cs.get('gain', 0) + lanes.get(c['lane'], 0)) / 20)
            t0 = c['t'] + cs.get('shift', 0) / 1000
            place(fx, y * w[:, None], t0, 20 * np.log10(g))
        fxg = 10 ** ((st or {}).get('fx', 0) / 20)
        mg = 10 ** ((MUSIC_DB + (st or {}).get('music', 0)) / 20)
        return fx * fxg, music * mg

    fx0, mu0 = mixdown(None)
    raw = fx0 + mu0
    norm_g = 0.89 / np.abs(raw[: int(END * SR)]).max()
    master_db = 20 * np.log10(norm_g) + 4.5

    if settings is not None:
        fx1, mu1 = mixdown(settings)
        mix = (fx1 + mu1) * 10 ** ((master_db + settings.get('master', 0)) / 20)
        tag = 'custom'
    else:
        mix = raw * 10 ** (master_db / 20)
        fx1, mu1 = fx0, mu0
        tag = 'default'
    fade = np.clip((END - np.arange(len(mix)) / SR) / 0.3, 0, 1)[:, None]
    mix = (mix * fade)[: int(END * SR)]
    sf.write(f'/root/snd/mix_{tag}.wav', mix, SR, subtype='FLOAT')
    gm = 10 ** (master_db / 20) * fade[: int(END * SR)]
    sf.write(f'/root/snd/stem_sfx_{tag}.wav', (fx1[: int(END * SR)] * gm), SR, subtype='PCM_24')
    sf.write(f'/root/snd/stem_music_{tag}.wav', (mu1[: int(END * SR)] * gm), SR, subtype='PCM_24')
    if settings is not None:
        return

    # sprites: one per take, sync impulse at 0.5 s
    for v in range(TAKES):
        parts = [np.zeros((SR, 2))]
        parts[0][int(0.5 * SR)] = [0.95, 0.95]
        pos = 1.0
        for c in cues:
            y, base = takes[c['id']][v]
            c.setdefault('takes', []).append(dict(o=round(pos, 5), d=round(len(y) / SR, 5), b=round(base, 2)))
            parts.append(y)
            gap = np.zeros((int(0.25 * SR), 2))
            parts.append(gap)
            pos += len(y) / SR + 0.25
        spr = np.concatenate(parts)
        sf.write(f'/root/snd/sprite_{v}.wav', spr, SR, subtype='PCM_16')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', f'/root/snd/sprite_{v}.wav', '-c:a', 'libmp3lame',
                        '-b:a', '160k', f'{OUT}/sprite_{v}.mp3'], check=True)
    mus = np.concatenate([np.zeros((SR, 2)), music])
    mus[int(0.5 * SR)] = [0.95, 0.95]
    sf.write('/root/snd/music_spr.wav', mus, SR, subtype='PCM_16')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', '/root/snd/music_spr.wav', '-c:a', 'libmp3lame',
                    '-b:a', '192k', f'{OUT}/music.mp3'], check=True)
    manifest = dict(
        sr=SR, duration=END, musicDb=MUSIC_DB, masterDb=round(master_db, 2), takes=TAKES,
        lanes=[dict(id='hum', name='Orb hum'), dict(id='orb', name='Orb'), dict(id='ui', name='Interface'),
               dict(id='music', name='Musical'), dict(id='motion', name='Motion')],
        cues=[dict(id=c['id'], label=c['label'], lane=c['lane'], t=c['t'], takes=c['takes']) for c in cues],
    )
    json.dump(manifest, open(f'{OUT}/manifest.json', 'w'))
    print('cues', len(cues), 'master_db', master_db)


if __name__ == '__main__':
    st = json.load(open(sys.argv[1])) if len(sys.argv) > 1 else None
    main(st)
