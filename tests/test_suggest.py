"""python tests/test_suggest.py"""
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
from core import analyze, suggest  # noqa: E402
from core.engine import Engine  # noqa: E402

CUT = ROOT / 'examples' / 'trailer' / 'inputs' / 'cut.mp4'


def test_find_moments():
    fps = 30
    rng = np.random.default_rng(0)
    c = 0.004 + 0.001 * rng.random(300)
    c[100] = 0.3  # a hard cut: one frame, far above its neighbours
    for centre in (40, 160, 165, 240):  # motion bursts; 165 sits 5 frames from 160
        c[centre - 4:centre + 5] += 0.05 * np.hanning(9)
    c[160] += 0.01  # 160 is the stronger of the close pair
    m = analyze.find_moments(c, fps)
    assert m['cuts'] == [round(100 / fps, 3)], m['cuts']
    times = [p['t'] for p in m['peaks']]
    for centre in (40, 160, 240):
        assert any(abs(t - centre / fps) <= 1 / fps for t in times), (centre, times)
    assert not any(abs(t - 165 / fps) < 1 / fps for t in times), 'peaks closer than min_gap should merge'
    assert not any(abs(t - 100 / fps) <= 1 / fps for t in times), 'a cut is not also a motion peak'


def test_parse_json():
    assert suggest.parse_json('Here you go:\n```json\n{"cues": []}\n```\nEnjoy') == {'cues': []}
    assert suggest.parse_json('{"lanes": [], "cues": [{"t": 1}]}')['cues'][0]['t'] == 1
    try:
        suggest.parse_json('no json here')
        raise AssertionError('should fail')
    except ValueError:
        pass


def test_check_cues_is_a_trust_boundary():
    cat = recipes.catalog()
    session = dict(duration=10.0, lanes=[dict(id='ui', name='Interface')],
                   cues=[dict(id='button-pressed', t=1, lane='ui', label='x')])
    reply = dict(lanes=[dict(id='motion', name='Motion'), dict(id='unused', name='Nobody'), dict(id='Bad Lane!', name='x')],
                 cues=[
                     dict(t=1.5, lane='ui', label='Button pressed', recipe='trailer.click', level=-99, reverb=5),
                     dict(t=2.0, lane='motion', label='Pan', recipe='trailer.whoosh', params=dict(dur=0.6, p0=-1, p1=1)),
                     dict(t=3.0, lane='fx', label='New lane on the fly', recipe='trailer.pop', params=dict(pitch=1.2)),
                     dict(t=4.0, lane='ui', label='Nope', recipe='trailer.hum'),                       # not suggestable
                     dict(t=4.0, lane='ui', label='Nope', recipe='os.system'),                         # unknown
                     dict(t=11.0, lane='ui', label='Late', recipe='trailer.click'),                    # past the end
                     dict(t=4.0, lane='ui', label='Bad param', recipe='trailer.click', params=dict(x=1)),
                     dict(t=4.0, lane='ui', label='Bad type', recipe='trailer.pop', params=dict(pitch='loud')),
                     dict(t=4.0, lane='Bad Lane!', label='Bad lane', recipe='trailer.click'),
                     dict(t=True, lane='ui', label='Bool time', recipe='trailer.click'),
                     'not a dict',
                 ])
    lanes, cues, problems = suggest.check_cues(reply, session, cat)
    assert [c['label'] for c in cues] == ['Button pressed', 'Pan', 'New lane on the fly'], [c['label'] for c in cues]
    assert sorted(l['id'] for l in lanes) == ['fx', 'motion'], lanes  # only lanes a kept cue uses
    assert cues[0]['id'] == 'button-pressed-2'  # never reuses an existing id
    assert cues[0]['baseDb'] == -36.0 and cues[0]['wet'] == 0.6  # clamped
    assert all(len(c['takes']) == 4 and c['take'] == 'a' and c['licence'] == 'generated' for c in cues)
    assert len(problems) == 8, problems


def test_suggest_job_end_to_end():
    d = Path(tempfile.mkdtemp())
    try:
        (d / 'inputs').mkdir()
        shutil.copy(CUT, d / 'inputs' / 'cut.mp4')
        seen = {}

        def fake_claude(prompt, cwd):
            seen['prompt'], seen['cwd'] = prompt, cwd
            frame = next(l.split(': ', 1)[1] for l in prompt.splitlines() if l.startswith('- ') and '.jpg' in l)
            seen['frame_exists'] = (Path(cwd) / frame).is_file()
            return '```json\n' + json.dumps(dict(lanes=[dict(id='ui', name='Interface')], cues=[
                dict(t=5.3, lane='ui', label='Typing', recipe='trailer.typing', params=dict(text='hello', start=0, end=0.6)),
                dict(t=7.4, lane='ui', label='Enter', recipe='trailer.click', level=-18)])) + '\n```'

        e = Engine(claude=fake_claude)
        e.call('session.create', dict(path=str(d), video='inputs/cut.mp4'))
        assert abs(e.session['duration'] - 71.533) < 0.01
        job = e.call('cues.suggest', dict(brief='A product trailer for a design app. Calm, glassy.'))['job']
        st = _wait(e, job)
        assert st['state'] == 'done', st
        r = st['result']
        assert seen['frame_exists'] and 'Calm, glassy' in seen['prompt'] and 'trailer.whoosh' in seen['prompt']
        assert 'trailer.hum' not in seen['prompt']
        assert [c['label'] for c in r['cues']] == ['Typing', 'Enter'] and r['problems'] == []
        st = e.call('state.get')
        assert st['analysis']['peaks'] and 'Calm, glassy' in st['brief']
        # accepting is one patch, so one undo takes it all back
        ops = [dict(op='add', path='/lanes/-', value=l) for l in r['lanes']] + \
              [dict(op='add', path='/cues/-', value=c) for c in r['cues']]
        e.call('session.patch', dict(ops=ops))
        assert len(e.session['cues']) == 2
        st = _wait(e, e.call('render.mix')['job'])
        assert st['state'] == 'done', st
        e.call('session.undo')
        assert e.session['cues'] == [] and e.session['lanes'] == []
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _wait(e, job, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        st = e.call('job.status', dict(id=job))
        if st['state'] in ('done', 'error', 'cancelled'):
            return st
        time.sleep(0.05)
    raise AssertionError('job timed out')


if __name__ == '__main__':
    for t in [test_find_moments, test_parse_json, test_check_cues_is_a_trust_boundary, test_suggest_job_end_to_end]:
        t()
        print('ok', t.__name__)
