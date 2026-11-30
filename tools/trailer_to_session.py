"""Write the Orchestra trailer as a session: build.py's cue list as data, plus the approved mix.

python tools/trailer_to_session.py [settings.json] [project_dir]
Defaults: reference/trailer-sound-scripts/final_settings.json -> examples/trailer
"""
import json
import sys
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import render  # noqa: E402

cues = []


def add(id_, label, lane, t, db, recipe, params=None, wet=0.25):
    cues.append(dict(
        id=id_, label=label, lane=lane, t=round(float(t), 3),
        baseDb=db + 6.0,  # build.py added +6 to every cue
        wet=wet, reverb='long' if lane == 'hum' else 'room',
        generator=dict(type='recipe', recipe='trailer.' + recipe, params=params or {}),
        takes=[dict(id='abcd'[v], variant=v, seed=zlib.crc32(f'{id_}/{v}'.encode()) & 0x7fffffff) for v in range(4)],
        take='a', gainDb=0.0, fadeIn=0.0, fadeOut=0.0, len=1.0, shift=0.0, mute=False,
    ))


def W(dur, lo, hi, p0, p1, seed):
    return dict(dur=dur, lo=lo, hi=hi, p0=p0, p1=p1, seed=seed)


# ---- transcribed from build.py, in its order ----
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
add('orb-arrive', 'Orb arrives', 'orb', 0.5, -13, 'arrive', wet=0.5)
for hid, label, s, e, fi, fo in HUM_WIN:
    add(hid, label, 'hum', s, -16 - 6, 'hum', dict(start=s, end=e, fade_in=fi, fade_out=fo), 1.5)
add('whoosh-bar-in', 'Bar slides up', 'motion', 4.0, -26 - 5, 'whoosh', W(0.8, 400, 1800, -0.3, 0.2, 3), 0.3)
TEXT = 'start a brand project for Kiln'
add('typing', 'Typing the prompt', 'ui', 5.33, -23, 'typing', dict(text=TEXT, start=5.35, end=7.1), 0.08)
add('click-send', 'Enter', 'ui', 7.4, -17, 'click', wet=0.1)
add('orb-send', 'Orb send', 'orb', 7.4, -15, 'send', wet=0.5)
add('whoosh-bar-out', 'Bar slides away', 'motion', 8.5, -28 - 5, 'whoosh', W(0.7, 500, 2000, 0.2, -0.3, 5), 0.3)
add('orb-shock', 'Orb shockwave', 'orb', 8.98, -8, 'shock', wet=0.45)
SUB = 'AN AGENT FRAMEWORK FOR DESIGN WORK'
add('typing-sub', 'Subtitle types on', 'ui', 9.98, -33, 'typing', dict(text=SUB[::2], start=10.0, end=11.3, count=17, quiet=True), 0.1)
add('deep-studio', 'Swoop to the Studio', 'motion', 11.85, -12 - 3, 'whoosh_deep', dict(dur=1.5, seed=4), 0.25)
for k, t in enumerate([12.5, 13.0, 13.5]):
    add(f'settle-cover-{k+1}', f'Cover settles {k+1}', 'ui', t, -20, 'settle', wet=0.2)
add('hover-kiln', 'Hover Kiln', 'ui', 14.4, -21, 'hover', wet=0.1)
add('click-kiln', 'Click Kiln', 'ui', 16.3, -16, 'click', wet=0.1)
add('book-open', 'Book opens', 'motion', 16.35, -12 - 2, 'book_open', wet=0.3)
add('swell-spread-in', 'Book spread fades in', 'motion', 18.6, -27, 'swell', dict(dur=0.8, reverse=True), 0.5)
add('swell-spread-out', 'Book spread fades out', 'motion', 19.6, -27, 'swell', dict(dur=1.0, reverse=False), 0.5)
add('whoosh-sections', 'Research sections appear', 'motion', 21.0, -25 - 5, 'whoosh', W(0.7, 500, 2200, -0.4, 0.1, 6), 0.3)
for k, t in enumerate(np.arange(21.5, 25.51, 0.5)):
    add(f'pluck-ref-{k+1}', f'Reference lands {k+1}', 'music', t, -19, 'pluck', dict(degree=[0, 2, 4, 6][k % 4]), 0.3)
add('whoosh-pullback', 'Camera pulls back', 'motion', 26.0, -25 - 5, 'whoosh', W(0.8, 400, 1600, 0.3, -0.3, 7), 0.3)
add('settle-paper', 'Paper card appears', 'ui', 26.5, -21, 'settle', wet=0.2)
add('click-interpret', 'Click Interpret', 'ui', 27.3, -13, 'click', wet=0.1)
add('harp-wires', 'Wires draw', 'music', 27.45, -13, 'harp', wet=0.45)
add('pencil', 'Text writes in', 'ui', 28.3, -26, 'pencil', wet=0.15)
for k, t in enumerate([28.5, 29.0, 29.5]):
    add(f'pop-pill-{k+1}', ['Pill: Hand-thrown', 'Pill: Warm clay', 'Pill: Quiet serif'][k], 'ui', t, -18, 'pop', dict(pitch=1.0 + 0.12 * k), 0.3)
add('whoosh-glide', 'Camera glides right', 'motion', 29.9, -25 - 5, 'whoosh', W(0.8, 450, 1800, -0.3, 0.4, 8), 0.3)
add('deep-create', 'Sweep to Create', 'motion', 31.4, -15 - 3, 'whoosh_deep', dict(dur=1.3, seed=13), 0.25)
for k, t in enumerate([32.8, 33.3, 33.8, 34.3]):
    nm = ['Brand Kit', 'Logo', 'Motion', 'Slide Deck'][k]
    add(f'click-seat-{k+1}', f'Click {nm}', 'ui', t, -15, 'click', wet=0.1)
    add(f'mallet-seat-{k+1}', f'{nm} switches on', 'music', t + 0.02, -18, 'marimba', dict(degree=[0, 2, 4, 7][k]), 0.35)
add('lock-in', 'Lock in', 'ui', 34.85, -15, 'lock', wet=0.4)
add('whoosh-pan', 'Camera pans', 'motion', 37.5, -25 - 5, 'whoosh', W(0.8, 400, 1700, 0.3, -0.3, 14), 0.3)
add('hover-menu', 'Menu opens', 'ui', 38.5, -20, 'hover', wet=0.1)
add('click-create', 'Click Create deliverable', 'ui', 39.2, -16, 'click', wet=0.1)
add('settle-new', 'New deliverable card', 'ui', 39.5, -20, 'settle', wet=0.2)
add('swell-out-create', 'Board fades out', 'motion', 40.4, -27, 'swell', dict(dur=1.0, reverse=False), 0.5)
for k, (t, f, p, col) in enumerate([(41.46, 'A5', 0.0, 'orange, up'), (41.66, 'D6', 0.55, 'lilac, right'),
                                    (41.86, 'F#6', -0.1, 'pink, down'), (42.06, 'A6', -0.55, 'green, left')]):
    add(f'droplet-{k+1}', f'Droplet {k+1} ({col})', 'music', t, -18, 'droplet', dict(note_name=f, pan_pos=p), 0.5)
add('whoosh-dock-in', 'Dock slides in', 'motion', 43.0, -24 - 5, 'whoosh', W(0.8, 500, 2000, -0.2, 0.6, 15), 0.3)
for k, t in enumerate([44.0, 44.5, 45.0]):
    add(f'pluck-output-{k+1}', f'Output card {k+1}', 'music', t, -24, 'pluck', dict(degree=[0, 2, 4][k]), 0.4)
add('whoosh-dock-out', 'Dock collapses', 'motion', 46.0, -26 - 5, 'whoosh', W(0.7, 500, 1800, 0.6, -0.1, 16), 0.3)
add('pop-needs', 'Needs you pill', 'ui', 47.0, -19, 'pop', dict(pitch=0.9), 0.35)
add('click-pill', 'Click the pill', 'ui', 47.55, -16, 'click', wet=0.1)
add('click-answer', 'Pick Clay and chalk', 'ui', 48.8, -16, 'click', wet=0.1)
add('chime-done', 'Orb turns green', 'orb', 49.3, -14, 'chime', wet=0.5)
add('swell-out-work', 'Fade before the work', 'motion', 50.4, -28, 'swell', dict(dur=1.0, reverse=False), 0.5)
for k, t in enumerate([51.2, 52.9, 54.2, 55.4]):
    nm = ['Brand spec', 'Logo', 'Deck', 'Motion'][k]
    add(f'whoosh-fly-{k+1}', f'{nm} flies in', 'motion', t - 0.1, -18 - 5, 'whoosh', W(0.6, 600, 2600, 0.6, -0.4, 20 + k), 0.25)
add('settle-deck', 'Deck slides settle', 'ui', 54.45, -24, 'settle', wet=0.2)
add('deep-tools', 'Cut to the tools', 'motion', 56.9, -17 - 3, 'whoosh_deep', dict(dur=1.2, seed=30), 0.25)
for k, t in enumerate(np.arange(57.9, 59.45, 0.3)):
    nm = ['Figma', 'Paper', 'Photoshop', 'Illustrator', 'Blender', 'ElevenLabs'][k]
    add(f'mallet-tool-{k+1}', f'{nm} lights up', 'music', t, -19, 'marimba', dict(degree=[0, 1, 2, 4, 5, 7][k]), 0.35)
add('swell-out-tools', 'Tools fade out', 'motion', 61.4, -28, 'swell', dict(dur=1.0, reverse=False), 0.5)
add('swell-in-book', 'Book spread returns', 'motion', 61.9, -29, 'swell', dict(dur=1.0, reverse=True), 0.5)
add('whoosh-shelf', 'Shelf fans out', 'motion', 64.0, -23 - 5, 'whoosh', W(0.7, 300, 1200, -0.2, 0.2, 31), 0.25)
add('settle-shelf', 'Covers settle', 'ui', 64.45, -22, 'settle', wet=0.2)
add('chime-end', 'End title chime', 'orb', 67.0, -12, 'chime', wet=0.6)


SCENES = [(0, 'Prompt'), (9.5, 'Title'), (12, 'Studio'), (16.4, 'Book'), (21, 'Research'), (27.3, 'Interpret'),
          (31.5, 'Create'), (41, 'Many hands'), (47, 'Needs you'), (51, 'The work'), (57, 'Tools'), (62, 'Close'),
          (67, 'End title')]  # from the trailer sound editor


def session_from(settings):
    s = dict(
        format='orchestra-audio/1', sampleRate=48000, duration=71.533, length=72.0,
        tempo=dict(bpm=120, key='D', beatOffset=9.0),
        video=dict(path='inputs/cut.mp4', offset=0.0),
        markers=[dict(id=f'm{i + 1}', t=t, label=label, kind='scene') for i, (t, label) in enumerate(SCENES)],
        lanes=[dict(id='hum', name='Orb hum', gainDb=0.0), dict(id='orb', name='Orb', gainDb=0.0),
               dict(id='ui', name='Interface', gainDb=0.0), dict(id='music', name='Musical', gainDb=0.0),
               dict(id='motion', name='Motion', gainDb=0.0)],
        cues=[dict(c) for c in cues],
        music=dict(generator=dict(type='recipe', recipe='trailer.music2', params={}), seed=0, baseDb=-10.0, gainDb=0.0),
        fx=dict(gainDb=0.0),
        master=dict(baseDb=None, gainDb=0.0, endFade=0.3, limiter=dict(ceiling=0.84)),
    )
    for l in s['lanes']:
        l['gainDb'] = float(settings.get('lanes', {}).get(l['id'], 0))
    for c in s['cues']:
        e = settings.get('cues', {}).get(c['id'])
        if e:  # the editor saved ms and a take index
            c.update(take='abcd'[e.get('take', 0)], gainDb=float(e.get('gain', 0)), fadeIn=e.get('fadeIn', 0) / 1000,
                     fadeOut=e.get('fadeOut', 0) / 1000, len=float(e.get('len', 1)), shift=e.get('shift', 0) / 1000,
                     mute=bool(e.get('mute', False)))
    s['fx']['gainDb'] = float(settings.get('fx', 0))
    s['music']['gainDb'] = float(settings.get('music', 0))
    s['master']['gainDb'] = float(settings.get('master', 0))
    return s


if __name__ == '__main__':
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'reference' / 'trailer-sound-scripts' / 'final_settings.json'
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / 'examples' / 'trailer'
    s = session_from(json.loads(src.read_text(encoding='utf-8')))
    assert len(s['cues']) == len({c['id'] for c in s['cues']}) == 90, len(s['cues'])
    render.save(s, out)
    print(f"wrote {len(s['cues'])} cues to {out / 'state' / 'session.json'}")
