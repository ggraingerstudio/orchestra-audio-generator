"""The trailer's cue sounds: the take generators from build.py, unchanged, registered as recipes.

Each g_* takes v (the variant, 0-3: four hand-tuned versions). The wrappers at the bottom turn
build.py's per-cue lambdas into named recipes with plain parameters, so a cue is data.
"""
import numpy as np
from core import dsp
from core.dsp import *
from recipes import recipe
from . import sfx as S

TOTAL = 72.0
D_, A_ = 1.0, 1.4983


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
    dsp.reseed(200 + v)  # only the shared generator in core.dsp feeds noise(); S.rng was never read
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



# ---------------- recipes ----------------
PL = lambda i: S.scale_note(i, 5)  # degree of D major, from octave 5


def _simple(name, f, about):
    recipe(name, about)(lambda variant=0: f(variant))


for _name, _f, _about in [
    ('click', g_click, 'Soft interface click: a filtered tick over a low thump (60 ms). Buttons, selections, confirming.'),
    ('hover', g_hover, 'Tiny high glassy tick (50 ms). Hover, a menu opening, a cursor arriving.'),
    ('settle', g_settle, 'Low soft thud (250 ms). A card, panel or object landing in place.'),
    ('harp', g_harp, 'Rising harp run in D major (about 1.5 s). Lines drawing, things connecting, a reveal.'),
    ('pencil', g_pencil, 'Pencil scratching (0.75 s). Text or a drawing writing itself in.'),
    ('lock', g_lock, 'Warm low chord with a click (1 s). Locking in, committing, a firm confirm.'),
    ('chime', g_chime, 'Bright glass chime arpeggio (2.4 s). Success, done, an end title.'),
    ('arrive', g_arrive, 'Glass chord that swells from silence, peaks 1.5 s in, then fades (4 s). Place it 1.5 s before something appears.'),
    ('send', g_send, 'Upward blip with a glass shimmer (1.4 s). Sending, submitting, launching.'),
    ('shock', g_shock, 'Deep sub boom with a glass bloom and air (3 s). The big hit: a title slam, a key moment.'),
]:
    _simple('trailer.' + _name, _f, _about)


@recipe('trailer.typing', 'Keyboard typing, one tap per character of text. start and end are seconds that set the typing speed (only their difference matters).')
def typing(variant=0, text='', start=0.0, end=1.0, count=None, quiet=False):
    return g_typing(text, np.linspace(start, end, count or len(text)), variant, quiet)


@recipe('trailer.pop', 'Rising pop (350 ms). A pill, badge or bubble appearing; pitch 0.8 to 1.4, rising pitches for a sequence.')
def pop(variant=0, pitch=1.0):
    return g_pop(pitch, variant)


@recipe('trailer.pluck', 'Soft pluck of a D major scale degree (0 = D5, 7 = D6). Items landing one after another; climb the degrees.')
def pluck(variant=0, degree=0):
    return g_pluck(PL(degree), variant)


@recipe('trailer.marimba', 'Mallet note of a D major scale degree (0 = D5). Things switching on or lighting up in turn.')
def marimba(variant=0, degree=0):
    return g_marimba(PL(degree), variant)


@recipe('trailer.droplet', 'Water drop that glides up (400 ms). Small particles leaving or landing; note_name like A5, pan_pos -1 left to 1 right.')
def droplet(variant=0, note_name='A5', pan_pos=0.0):
    return pan(g_droplet(note(note_name), variant), pan_pos)


@recipe('trailer.whoosh', 'Air whoosh for motion: dur in seconds (0.4 to 1.2), a band from lo to hi Hz, panned from p0 to p1 (-1 to 1, follow the movement), any seed.')
def whoosh(variant=0, dur=0.8, lo=400, hi=1800, p0=-0.3, p1=0.3, seed=0):
    return g_whoosh(dur, lo, hi, p0, p1, seed, variant)


@recipe('trailer.whoosh_deep', 'Deep heavy swoop with a rumble: dur 1 to 2 s, any seed. A big camera move or a cut to a new scene.')
def whoosh_deep(variant=0, dur=1.5, seed=0):
    return g_deep(dur, seed, variant)


@recipe('trailer.book_open', 'A book opening: creak, page flutter and a forward rush (2.2 s).')
def book_open(variant=0):
    return _book_var(variant) if variant else S.book_open()


@recipe('trailer.swell', 'Soft chord swell (dur 0.6 to 1.5 s). reverse true rises into the moment it ends on; false fades out from where it starts.')
def swell(variant=0, dur=1.0, reverse=False):
    return g_swell(dur, reverse, variant)


@recipe('trailer.hum', 'The trailer orb hum, a window of a render tied to the trailer timeline.', suggest=False)
def hum(variant=0, start=0.0, end=1.0, fade_in=None, fade_out=None):
    return g_hum((None, None, start, end, fade_in, fade_out), variant)
