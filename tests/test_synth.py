"""python tests/test_synth.py"""
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import recipes  # noqa: E402
from core import suggest, synth  # noqa: E402
from core.dsp import SR  # noqa: E402
from core.engine import Engine  # noqa: E402

PING = {'dur': 1.2, 'layers': [
    {'source': 'sine', 'freq': 1760, 'partials': [[1, 1, 1], [2.76, 0.2, 0.4]], 'decay': 0.4},
    {'source': 'noise', 'gain': 0.3, 'decay': 0.004, 'filter': {'type': 'bandpass', 'freq': [2000, 4000], 'q': 2}, 'pan': [-0.5, 0.5]}]}


def test_check_patch_is_a_trust_boundary():
    clean, problems = synth.check_patch(dict(PING, extra='dropped', layers=PING['layers'] + [{'source': 'saw', 'freq': [200, 100], 'drive': 2, 'junk': 1}]))
    assert clean and not problems and 'extra' not in clean and 'junk' not in clean['layers'][2]
    assert clean['layers'][0]['attack'] == 0.002 and clean['layers'][2]['gain'] == 1.0  # defaults filled
    bad_layers = [
        {'source': 'sampler', 'freq': 440},                     # unknown source
        {'source': 'sine', 'freq': 99999},                      # out of range
        {'source': 'sine', 'freq': '440'},                      # a string
        {'source': 'sine', 'freq': [440, 'x']},                 # bad glide
        {'source': 'sine', 'freq': 440, 'decay': float('nan')},  # not finite
        {'source': 'noise', 'filter': {'type': 'comb', 'freq': 1000}},
        {'source': 'noise', 'vibrato': {'rate': 5}},
        {'source': 'sine', 'freq': 440, 'partials': [[1, 1]]},
    ]
    clean, problems = synth.check_patch({'dur': 1, 'layers': [{'source': 'sine', 'freq': 300}] + bad_layers[:7]})
    assert len(clean['layers']) == 1 and len(problems) == 7, problems
    assert synth.check_patch({'dur': 1, 'layers': bad_layers[7:] + [{'source': 'sine', 'freq': True}]})[0] is None
    for bad in [None, [], {'dur': 99, 'layers': [{'source': 'sine'}]}, {'dur': 1, 'layers': []}, {'dur': 1, 'layers': ['x']}]:
        assert synth.check_patch(bad)[0] is None, bad
    many, problems = synth.check_patch({'dur': 1, 'layers': [{'source': 'sine', 'freq': 200}] * 20})
    assert len(many['layers']) == synth.MAX_LAYERS and problems


def test_render_is_deterministic_and_audible():
    p, _ = synth.check_patch(PING)
    a, b, v = synth.render(p, 0, 7), synth.render(p, 0, 7), synth.render(p, 1, 7)
    assert a.shape == (int(1.2 * SR), 2) and np.isfinite(a).all()
    assert np.array_equal(a, b) and not np.array_equal(a, v)
    assert abs(np.abs(a).max() - 0.9) < 1e-6
    m = synth.measure(a)
    assert not m['silent'] and m['peak_at_ms'] < 50 and 1000 < m['brightness_hz'] < 5000, m
    assert synth.measure(np.zeros((100, 2)))['silent']


def test_suggest_accepts_designed_sounds():
    session = dict(duration=10.0, lanes=[dict(id='ui', name='Interface')], cues=[])
    reply = dict(cues=[dict(t=1, lane='ui', label='Ping', synth=PING, level=-20),
                       dict(t=2, lane='ui', label='Broken', synth={'dur': 1, 'layers': [{'source': 'laser'}]})])
    lanes, cues, problems = suggest.check_cues(reply, session, recipes.catalog())
    assert [c['label'] for c in cues] == ['Ping'] and cues[0]['generator']['type'] == 'synth'
    assert len(problems) == 1 and 'refused' in problems[0]


def _project():
    d = Path(tempfile.mkdtemp())
    (d / 'state').mkdir()
    shutil.copy(ROOT / 'examples' / 'trailer' / 'state' / 'session.json', d / 'state' / 'session.json')
    return d


def _wait(e, job):
    end = time.time() + 120
    while time.time() < end:
        st = e.call('job.status', dict(id=job))
        if st['state'] in ('done', 'error', 'cancelled'):
            return st
        time.sleep(0.05)
    raise AssertionError('timed out')


def test_design_replaces_one_sound_with_undo():
    d = _project()
    try:
        replies = [json.dumps(dict(label='Glass ping', patch=PING)),
                   'Sorry, here is a laser: {"patch": {"dur": 1, "layers": [{"source": "laser"}]}}',
                   json.dumps(dict(patch={'dur': 1, 'layers': [{'source': 'sine', 'freq': 440, 'gain': 0}]}))]
        prompts = []
        e = Engine(claude=lambda prompt, cwd: (prompts.append(prompt), replies[len(prompts) - 1])[1])
        e.call('session.open', dict(path=str(d)))
        before = next(c for c in e.session['cues'] if c['id'] == 'click-kiln')
        st = _wait(e, e.call('cue.design', dict(id='click-kiln', request='a glassy ping instead'))['job'])
        assert st['state'] == 'done', st
        after = next(c for c in e.session['cues'] if c['id'] == 'click-kiln')
        assert after['generator']['type'] == 'synth' and after['label'] == 'Glass ping' and after['take'] == 'a'
        assert (d / 'takes' / 'click-kiln').exists() and not st['result']['measured']['silent']
        assert 'a glassy ping instead' in prompts[0] and 'trailer.click' in prompts[0]
        for bad in ('refused', 'silent'):  # a bad design keeps the sound as it was
            st = _wait(e, e.call('cue.design', dict(id='click-kiln', request='again'))['job'])
            assert st['state'] == 'error' and bad in st['error'], st
            assert next(c for c in e.session['cues'] if c['id'] == 'click-kiln')['generator']['type'] == 'synth'
        e.call('session.undo')
        assert next(c for c in e.session['cues'] if c['id'] == 'click-kiln') == before
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    for t in [test_check_patch_is_a_trust_boundary, test_render_is_deterministic_and_audible,
              test_suggest_accepts_designed_sounds, test_design_replaces_one_sound_with_undo]:
        t()
        print('ok', t.__name__)
