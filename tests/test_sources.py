"""python tests/test_sources.py  (everything runs against a temporary home folder and no network)"""
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf

HOME = Path(tempfile.mkdtemp())
os.environ['ORCHESTRA_AUDIO_HOME'] = str(HOME)
for k in ('FREESOUND_API_KEY', 'ELEVENLABS_API_KEY'):
    os.environ.pop(k, None)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import recipes  # noqa: E402
from core import library, online, server, suggest  # noqa: E402
from core.engine import Engine  # noqa: E402


def tone(sr, secs=0.3, f=440):
    t = np.arange(int(sr * secs)) / sr
    return 0.3 * np.sin(2 * np.pi * f * t)


def make_library():
    d = Path(tempfile.mkdtemp())
    (d / 'Whooshes').mkdir()
    (d / 'UI').mkdir()
    sf.write(d / 'Whooshes' / 'WHOOSH_Air_Fast_01.wav', tone(44100, 0.6), 44100)
    sf.write(d / 'Whooshes' / 'WHOOSH_Air_Slow_02.wav', tone(44100, 1.4), 44100)
    sf.write(d / 'UI' / 'UI_ClickSoft.wav', tone(48000, 0.05), 48000)
    sf.write(d / 'UI' / 'UI_Click_Hard.flac', np.stack([tone(96000, 0.05)] * 2, 1), 96000)
    (d / 'notes.txt').write_text('not audio')
    (d / 'broken.wav').write_bytes(b'RIFF nonsense')
    return d


def test_library_scan_search_and_safety():
    d = make_library()
    lib = library.add(str(d), 'Test pack', 'royalty-free')
    assert lib['count'] == 4 and lib['skipped'] == 1, lib
    assert library.tags_for('Whooshes/WHOOSH_AirFast_01.wav') == ['whooshes', 'whoosh', 'air', 'fast']
    hits = library.search('whoosh fast')
    assert hits[0]['name'] == 'WHOOSH_Air_Fast_01' and hits[0]['licence'] == 'royalty-free', hits
    assert {h['name'] for h in library.search('click')} == {'UI_ClickSoft', 'UI_Click_Hard'}
    assert library.search('click', max_duration=0.01) == [] and library.search('') == []
    assert library.resolve(lib['id'], hits[0]['id']).name == 'WHOOSH_Air_Fast_01.wav'
    assert library.resolve(lib['id'], 'nope') is None and library.resolve('nope', hits[0]['id']) is None
    try:
        library.add(str(d), 'Again')
        raise AssertionError('the same folder twice')
    except ValueError:
        pass
    for bad in [(str(d / 'missing'), None, 'own'), (str(d), None, 'stolen')]:
        try:
            library.add(*bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    return lib, d


def test_keys_and_online_sources_without_network():
    assert online.connected() == {'freesound': False, 'elevenlabs': False}
    online.set_key('freesound', ' abc ')
    assert online.key('freesound') == 'abc'
    os.environ['FREESOUND_API_KEY'] = 'from-env'
    assert online.key('freesound') == 'from-env'  # the host's key wins
    del os.environ['FREESOUND_API_KEY']
    calls = []
    sound = dict(id=7, name='Door creak', tags=['door'], duration=1.5, license='Attribution NonCommercial', username='amy',
                 url='https://freesound.org/s/7/', previews={'preview-hq-mp3': 'https://cdn.freesound.org/previews/7.mp3'})
    buf = io.BytesIO()
    sf.write(buf, tone(44100), 44100, format='WAV')

    def fake_http(method, url, headers=None, body=None, timeout=60):
        calls.append((method, url, headers))
        if '/search/' in url:
            return json.dumps(dict(results=[sound, dict(sound, id=8, previews={})])).encode()
        if '/sounds/7/' in url:
            return json.dumps(sound).encode()
        if '/sounds/9/' in url:
            return json.dumps(dict(sound, id=9, previews={'preview-hq-mp3': 'https://evil.example/x.mp3'})).encode()
        if url.startswith('https://cdn.freesound.org/'):
            return buf.getvalue()
        if url.startswith(online.EL_URL):
            return buf.getvalue()
        raise AssertionError(url)

    real, online.http = online.http, fake_http
    try:
        res = online.fs_search('door', 5, max_duration=3)
        assert [r['id'] for r in res] == [7] and res[0]['licence'] == 'CC-BY-NC' and res[0]['credit'] == 'amy'
        assert 'duration%3A%5B0+TO+3.0%5D' in calls[0][1] and calls[0][2]['Authorization'] == 'Token abc'
        assert online.fs_file(7).exists()
        try:
            online.fs_file(9)
            raise AssertionError('should refuse a preview outside freesound.org')
        except online.SourceError:
            pass
        try:
            online.el_generate('a door')
            raise AssertionError('no key yet')
        except online.SourceError:
            pass
        online.set_key('elevenlabs', 'el')
        assert online.el_generate('a door', 0.1)
        el_call = [c for c in calls if c[1].startswith(online.EL_URL)][0]
        assert el_call[2]['xi-api-key'] == 'el' and 'output_format=mp3_44100_128' in el_call[1]
    finally:
        online.http = real
        online.set_key('elevenlabs', '')
        online.set_key('freesound', '')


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


def test_using_found_sounds(lib):
    d = _project()
    try:
        e = Engine()
        e.call('session.open', dict(path=str(d)))
        before = next(c for c in e.session['cues'] if c['id'] == 'whoosh-pan')
        found = e.call('sounds.search', dict(query='whoosh'))['results']
        picks = [dict(source=r['source'], library=r['library'], id=r['id']) for r in found]
        st = _wait(e, e.call('cue.use_sounds', dict(id='whoosh-pan', picks=picks))['job'])
        assert st['state'] == 'done', st
        cue = next(c for c in e.session['cues'] if c['id'] == 'whoosh-pan')
        assert cue['generator'] == {'type': 'sound'} and [t['id'] for t in cue['takes']] == ['a', 'b']
        assert cue['takes'][0]['licence'] == 'royalty-free' and cue['takes'][0]['credit'] == 'Test pack'
        st = _wait(e, e.call('render.mix')['job'])  # the 44.1 kHz file is resampled into the mix
        assert st['state'] == 'done', st
        try:
            e.call('cue.regenerate', dict(id='whoosh-pan'))
            raise AssertionError('a recording has no seed to re-roll')
        except Exception as err:
            assert 'recording' in str(err)
        bad = _wait(e, e.call('cue.use_sounds', dict(id='whoosh-pan', picks=[dict(source='library', library=lib['id'], id='../../etc')]))['job'])
        assert bad['state'] == 'error'
        e.call('session.undo')
        assert next(c for c in e.session['cues'] if c['id'] == 'whoosh-pan') == before
        # suggestions: a "search" that finds something becomes recorded takes; one that doesn't falls back
        session = dict(duration=10.0, lanes=[dict(id='ui', name='UI')], cues=[])
        reply = dict(cues=[dict(t=1, lane='ui', label='Click', search='ui click', recipe='trailer.click'),
                           dict(t=2, lane='ui', label='Laser', search='laser zap', recipe='trailer.click')])
        _, cues, problems = suggest.check_cues(reply, session, recipes.catalog(), search=library.search)
        assert cues[0]['generator'] == {'type': 'sound'} and len(cues[0]['takes']) == 2 and not problems
        assert cues[1]['generator']['recipe'] == 'trailer.click'
        assert 'Test pack' in suggest.library_note(library.summary())
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_generated_sound_is_kept_in_the_project():
    d = _project()
    buf = io.BytesIO()
    sf.write(buf, tone(44100, 0.8), 44100, format='WAV')
    real, online.el_generate = online.el_generate, lambda prompt, duration=None, influence=0.3: buf.getvalue()
    try:
        e = Engine()
        e.call('session.open', dict(path=str(d)))
        try:
            e.call('cue.generate', dict(id='click-kiln', prompt='a door'))
            raise AssertionError('no key')
        except Exception as err:
            assert 'not connected' in str(err)
        online.set_key('elevenlabs', 'el')
        for _ in range(2):
            st = _wait(e, e.call('cue.generate', dict(id='click-kiln', prompt='a heavy wooden door'))['job'])
            assert st['state'] == 'done', st
        cue = next(c for c in e.session['cues'] if c['id'] == 'click-kiln')
        assert [t['id'] for t in cue['takes']] == ['a', 'b'] and cue['take'] == 'b'
        assert all((d / t['source']['file']).is_file() and t['source']['file'].startswith('inputs/generated/') for t in cue['takes'])
    finally:
        online.el_generate = real
        online.set_key('elevenlabs', '')
        shutil.rmtree(d, ignore_errors=True)


def test_library_route(lib):
    d = _project()
    httpd, _ = server.make_http_server(0, str(d))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{httpd.server_address[1]}'
    try:
        hit = library.search('whoosh fast')[0]
        assert urllib.request.urlopen(f"{base}/library/{lib['id']}/{hit['id']}").read()[:4] == b'RIFF'
        for bad in [f"/library/{lib['id']}/nope", '/library/x/y', f"/library/{lib['id']}/..%2f..%2fnotes.txt", '/library/a/b/c']:
            try:
                urllib.request.urlopen(base + bad)
                raise AssertionError(bad)
            except urllib.error.HTTPError as err:
                assert err.code == 404
    finally:
        httpd.shutdown()
        shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    try:
        lib, folder = test_library_scan_search_and_safety(); print('ok test_library_scan_search_and_safety')
        test_keys_and_online_sources_without_network(); print('ok test_keys_and_online_sources_without_network')
        test_using_found_sounds(lib); print('ok test_using_found_sounds')
        test_generated_sound_is_kept_in_the_project(); print('ok test_generated_sound_is_kept_in_the_project')
        test_library_route(lib); print('ok test_library_route')
        library.remove(lib['id'])
        assert library.libraries() == []
        print('ok remove')
    finally:
        shutil.rmtree(HOME, ignore_errors=True)
