"""Place every cue on the 71.5 s timeline, mix with the music, write stems and the mix."""
import numpy as np
import soundfile as sf
from dsp import *
import sfx as S

TOTAL = 72.0
N = int(TOTAL * SR)
dry = np.zeros((N, 2))
send = np.zeros((N, 2))   # to reverb


def cue(t, x, db, wet=0.25, p=None):
    db += 6.0
    x = S.stereo(x) if x.ndim == 1 and p is None else (pan(x, p) if x.ndim == 1 else x)
    place(dry, x, t, db)
    place(send, x, t, db + 20 * np.log10(max(wet, 1e-4)))


# ---- library ----
CLICK, HOVER = S.click(), S.hover()
SETTLE = S.card_settle()
PLUCKS = [S.pluck(S.scale_note(i, 5), 0.25, 2600) for i in [0, 2, 4, 6]]  # D F# A C#
MAR = [S.marimba(S.scale_note(i, 5)) for i in range(8)]

# ---- 0-11: the prompt and the title ----
cue(0.5, S.orb_arrive(), -13, 0.5)
cue(4.0, S.whoosh(0.8, 400, 1800, -0.3, 0.2, seed=3), -26, 0.3)
text = "start a brand project for Kiln"
times = np.linspace(5.35, 7.1, len(text))
r = np.random.default_rng(11)
for k, (ch, t) in enumerate(zip(text, times)):
    t += r.uniform(-0.02, 0.02)
    cue(t, S.keytap(k), -27 if ch == ' ' else -23, 0.08, p=r.uniform(-0.15, 0.15))
cue(7.4, CLICK, -13, 0.1)
cue(7.4, S.orb_send(), -15, 0.5)
cue(8.5, S.whoosh(0.7, 500, 2000, 0.2, -0.3, seed=5), -28, 0.3)
cue(8.98, S.shockwave(), -8, 0.45)
for k, t in enumerate(np.linspace(10.0, 11.3, 17)):
    cue(t, S.keytap(100 + k), -33, 0.1, p=0.0)

# ---- 12-20: the Studio and the book ----
cue(11.85, S.whoosh_deep(1.5, seed=4), -12, 0.25)
for t in [12.5, 13.0, 13.5]:
    cue(t, SETTLE, -20, 0.2, p=r.uniform(-0.4, 0.4))
cue(14.4, HOVER, -21, 0.1)
cue(16.3, CLICK, -12, 0.1)
cue(16.35, S.book_open(), -12, 0.3)
cue(18.6, S.swell(0.8, reverse=True), -27, 0.5)
cue(19.6, S.swell(1.0), -27, 0.5)

# ---- 21-31: Research and Interpret ----
cue(21.0, S.whoosh(0.7, 500, 2200, -0.4, 0.1, seed=6), -25, 0.3)
for k, t in enumerate(np.arange(21.5, 25.51, 0.5)):
    cue(t, PLUCKS[k % 4], -19, 0.3, p=[-0.35, 0.0, 0.35, 0.0][k % 4])
cue(26.0, S.whoosh(0.8, 400, 1600, 0.3, -0.3, seed=7), -25, 0.3)
cue(26.5, SETTLE, -21, 0.2)
cue(27.3, CLICK, -12, 0.1)
cue(27.45, S.harp_gliss(0.6), -13, 0.45)
cue(28.3, S.pencil(0.75), -26, 0.15)
for k, t in enumerate([28.5, 29.0, 29.5]):
    cue(t, S.pop(1.0 + 0.12 * k), -18, 0.3, p=-0.2 + 0.2 * k)
cue(29.9, S.whoosh(0.8, 450, 1800, -0.3, 0.4, seed=8), -25, 0.3)

# ---- 31-40: Create ----
cue(31.4, S.whoosh_deep(1.3, seed=13), -15, 0.25)
for k, t in enumerate([32.8, 33.3, 33.8, 34.3]):
    cue(t, CLICK, -15, 0.1)
    cue(t + 0.02, MAR[[0, 2, 4, 7][k]], -18, 0.35, p=-0.3 + 0.2 * k)
cue(34.85, S.lock_in(), -15, 0.4)
cue(37.5, S.whoosh(0.8, 400, 1700, 0.3, -0.3, seed=14), -25, 0.3)
cue(38.5, HOVER, -20, 0.1)
cue(39.2, CLICK, -12, 0.1)
cue(39.5, SETTLE, -20, 0.2)
cue(40.4, S.swell(1.0), -27, 0.5)

# ---- 41-50: many hands, needs you ----
for t, f in [(41.0, 'A5'), (41.6, 'D6'), (42.2, 'F#5')]:
    cue(t, S.droplet(note(f)), -18, 0.5, p=r.uniform(-0.5, 0.5))
cue(43.0, S.whoosh(0.8, 500, 2000, -0.2, 0.6, seed=15), -24, 0.3)
for k, t in enumerate([44.0, 44.5, 45.0]):
    cue(t, PLUCKS[k], -24, 0.4)
cue(46.0, S.whoosh(0.7, 500, 1800, 0.6, -0.1, seed=16), -26, 0.3)
cue(47.0, S.pop(0.9), -19, 0.35, p=0.4)
cue(47.55, CLICK, -12, 0.1)
cue(48.8, CLICK, -12, 0.1)
cue(49.3, S.done_chime(), -14, 0.5)

# ---- 50-61: the work and the tools ----
cue(50.4, S.swell(1.0), -28, 0.5)
for k, t in enumerate([51.2, 52.9, 54.2, 55.4]):
    cue(t - 0.1, S.whoosh(0.6, 600, 2600, 0.6, -0.4, seed=20 + k), -18, 0.25)
cue(54.45, SETTLE, -24, 0.2)
cue(56.9, S.whoosh_deep(1.2, seed=30), -17, 0.25)
for k, t in enumerate(np.arange(57.9, 59.45, 0.3)):
    cue(t, MAR[[0, 1, 2, 4, 5, 7][k]], -19, 0.35, p=-0.5 + 0.2 * k)
cue(61.4, S.swell(1.0), -28, 0.5)
cue(61.9, S.swell(1.0, reverse=True), -29, 0.5)
cue(64.0, S.whoosh(0.7, 300, 1200, -0.2, 0.2, seed=31), -23, 0.25)
cue(64.45, SETTLE, -22, 0.2)

# ---- 67-71.5: end title ----
cue(67.0, S.done_chime(), -12, 0.6)

# ---- the orb hum ----
D, A = 1.0, 1.4983
seg = [
    (0, 0, .2, 0, 0, D), (1.7, 0, .2, 0, 0, D), (2.2, .9, .2, 0, 0, D), (5.1, .9, .2, 0, 0, D),
    (5.5, 1.0, .65, 0, 0, D), (7.45, 1.0, .65, 0, 0, D), (7.8, 1.0, .45, 1, 0, D), (8.95, 1.0, .45, 1, 0, D),
    (9.1, 0, .45, 0, 0, D),
    (40.8, 0, .3, 0, .6, D), (41.2, .75, .3, 0, .6, D), (42.9, .75, .3, 0, .6, D), (43.3, 0, .3, 0, .6, D),
    (45.9, 0, .3, 0, .5, D), (46.3, .65, .3, 0, .5, D), (47.0, .7, .4, .3, 0, D),
    (47.35, 1.05, .5, .3, 0, D), (48.2, 1.15, .55, .3, 0, A), (49.25, 1.15, .55, .2, 0, A),
    (49.7, .6, .5, 0, 0, D), (50.3, 0, .3, 0, 0, D),
    (56.9, 0, .3, 0, .5, D), (57.4, .6, .3, 0, .5, D), (61.3, .6, .3, 0, .5, D), (62.0, 0, .3, 0, 0, D),
    (68.3, 0, .2, 0, 0, D), (69.0, .65, .2, 0, 0, D), (70.4, .65, .2, 0, 0, D), (71.45, 0, .2, 0, 0, D),
    (72, 0, .2, 0, 0, D),
]
hum = S.orb_hum(TOTAL, seg)
hum = S.stereo(hum)
# a slight stereo widening on the hum
hum[:, 1] = np.roll(hum[:, 1], int(0.011 * SR))
place(dry, hum, 0, -16)
place(send, hum, 0, -14)

wet = reverb(send)[:N]
sfx = dry + wet * 0.9

music, _ = sf.read('/root/snd/music.wav')
music = music[:N]
MUSIC_DB = -10.0
mus = music * 10 ** (MUSIC_DB / 20)

mix = mus + sfx
# end at 71.5
fade_end = np.clip((71.5 - np.arange(N) / SR) / 0.3, 0, 1)[:, None]
mix *= fade_end
sfx *= fade_end
mus = mus * fade_end
g = 0.89 / np.max(np.abs(mix))
mix, sfx, mus = mix * g, sfx * g, mus * g
mix = mix[: int(71.533 * SR)]
sf.write('/root/snd/mix_raw.wav', mix, SR, subtype='PCM_24')
sf.write('/root/snd/stem_sfx.wav', sfx[: len(mix)], SR, subtype='PCM_24')
sf.write('/root/snd/stem_music.wav', mus[: len(mix)], SR, subtype='PCM_24')
print('peak gain', g)
