"""python tests/test_engine.py"""
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core.engine import Engine, RpcError  # noqa: E402
from core import server  # noqa: E402

TRAILER = ROOT / 'examples' / 'trailer' / 'state' / 'session.json'


def project():
    d = Path(tempfile.mkdtemp())
    (d / 'state').mkdir()
    shutil.copy(TRAILER, d / 'state' / 'session.json')
    return d


def wait(engine, job, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        st = engine.call('job.status', dict(id=job))
        if st['state'] in ('done', 'error', 'cancelled'):
            return st
        time.sleep(0.05)
    raise AssertionError('job timed out')


def test_patch_undo_redo():
    d = project()
    e = Engine()
    e.call('session.open', dict(path=str(d)))
    before = e.session['cues'][0]['gainDb']
    e.call('cue.set', dict(id='orb-arrive', patch=dict(gainDb=-6.0, mute=True)))
    assert e.session['cues'][0]['gainDb'] == -6.0 and e.session['cues'][0]['mute'] is True
    assert json.loads((d / 'state' / 'session.json').read_text())['cues'][0]['gainDb'] == -6.0  # saved
    e.call('session.undo')
    assert e.session['cues'][0]['gainDb'] == before
    e.call('session.redo')
    assert e.session['cues'][0]['gainDb'] == -6.0
    # a failing op leaves the session untouched
    try:
        e.call('session.patch', dict(ops=[dict(op='replace', path='/cues/0/gainDb', value=1.0),
                                          dict(op='test', path='/cues/0/label', value='wrong')]))
        raise AssertionError('test op should fail')
    except RpcError:
        pass
    assert e.session['cues'][0]['gainDb'] == -6.0
    for bad in [dict(id='nope', patch=dict(gainDb=0)), dict(id='orb-arrive', patch=dict(generator={})),
                dict(id='orb-arrive', patch=dict(take='zz'))]:
        try:
            e.call('cue.set', bad)
            raise AssertionError(f'should refuse {bad}')
        except RpcError:
            pass
    shutil.rmtree(d)


def test_regenerate_adds_and_renders_a_take():
    d = project()
    events = []
    e = Engine(emit=lambda ev, data: events.append(ev))
    e.call('session.open', dict(path=str(d)))
    job = e.call('cue.regenerate', dict(id='click-send'))['job']
    cue = next(c for c in e.session['cues'] if c['id'] == 'click-send')
    assert [t['id'] for t in cue['takes']] == ['a', 'b', 'c', 'd', 'e'] and cue['take'] == 'e'
    st = wait(e, job)
    assert st['state'] == 'done', st
    assert (d / st['result']['takes'][0]['file']).exists()
    assert 'take_rendered' in events and 'job_done' in events
    e.call('session.undo')  # undo takes the new take back out
    assert len(next(c for c in e.session['cues'] if c['id'] == 'click-send')['takes']) == 4
    shutil.rmtree(d)


def test_stdio_round_trip():
    d = project()
    p = subprocess.Popen([sys.executable, '-m', 'core', 'serve', str(d), '--stdio'], cwd=ROOT,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        def ask(i, method, params=None):
            p.stdin.write(json.dumps(dict(jsonrpc='2.0', id=i, method=method, params=params or {})) + '\n')
            p.stdin.flush()
            while True:
                m = json.loads(p.stdout.readline())
                if m.get('id') == i:
                    return m
        assert ask(1, 'describe')['result']['name'] == 'Audio generator'
        assert ask(2, 'nope')['error']['code'] == -32601
        job = ask(3, 'cue.render', dict(id='hover-kiln', takes=['a']))['result']['job']
        seen = set()
        while 'job_done' not in seen:
            m = json.loads(p.stdout.readline())
            if m.get('method') == 'event':
                seen.add(m['params']['event'])
        assert 'take_rendered' in seen, seen
        assert ask(4, 'job.status', dict(id=job))['result']['state'] == 'done'
    finally:
        p.stdin.close()
        p.wait(10)
        shutil.rmtree(d)


def test_http():
    d = project()
    (d / 'secret.txt').write_text('x')
    httpd, _ = server.make_http_server(0, str(d))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{httpd.server_address[1]}'
    try:
        req = urllib.request.Request(base + '/rpc', json.dumps(dict(jsonrpc='2.0', id=1, method='session.get')).encode(),
                                     {'Content-Type': 'application/json'})
        r = json.loads(urllib.request.urlopen(req).read())
        assert len(r['result']['session']['cues']) == 90
        assert urllib.request.urlopen(base + '/files/state/session.json').status == 200
        # the editor is served at /, and byte ranges work (video seeking needs them)
        assert b'Audio generator' in urllib.request.urlopen(base + '/').read()
        assert 'javascript' in urllib.request.urlopen(base + '/app.js').headers['Content-Type']
        r = urllib.request.urlopen(urllib.request.Request(base + '/files/state/session.json', headers={'Range': 'bytes=0-9'}))
        assert r.status == 206 and len(r.read()) == 10 and r.headers['Content-Range'].startswith('bytes 0-9/')
        files = json.loads(urllib.request.urlopen(urllib.request.Request(
            base + '/rpc', json.dumps(dict(jsonrpc='2.0', id=2, method='takes.files')).encode())).read())['result']
        assert set(files) == {'cues', 'music', 'video'} and len(files['cues']) == 90
        for bad in ['/files/../../etc/passwd', '/files/..%2f..%2fwindows%2fwin.ini', '/files/nope.wav',
                    '/..%2fcore%2fengine.py', '/..%2f..%2fsecret.txt']:
            try:
                urllib.request.urlopen(base + bad)
                raise AssertionError(f'served {bad}')
            except urllib.error.HTTPError as err:
                assert err.code == 404
    finally:
        httpd.shutdown()
        shutil.rmtree(d)


if __name__ == '__main__':
    for t in [test_patch_undo_redo, test_regenerate_adds_and_renders_a_take, test_stdio_round_trip, test_http]:
        t()
        print('ok', t.__name__)
