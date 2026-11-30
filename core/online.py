"""Online sources: Freesound (recorded sounds) and ElevenLabs (generated sounds). Both optional.

Keys come from the environment (FREESOUND_API_KEY, ELEVENLABS_API_KEY; how a host such as
Orchestra hands them over) or from keys.json in the user's home folder. The editor is only
ever told whether a key is set, never the key.

Freesound: search with an API key; previews (~128 kbps mp3) download with the key alone,
originals need OAuth2, so previews are what we use. Licences arrive as the strings
"Creative Commons 0", "Attribution" and "Attribution NonCommercial".
ElevenLabs: POST /v1/sound-generation, 0.5 to 30 s, no seed, so a generation can't be
re-made; each one is saved into the project and costs credits.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from core.library import home

SOURCES = {'freesound': 'FREESOUND_API_KEY', 'elevenlabs': 'ELEVENLABS_API_KEY'}
FS_API = 'https://freesound.org/apiv2'
FS_LICENCES = {'Creative Commons 0': 'CC0', 'Attribution': 'CC-BY', 'Attribution NonCommercial': 'CC-BY-NC'}
FS_FIELDS = 'id,name,tags,duration,license,username,url,previews'
EL_URL = 'https://api.elevenlabs.io/v1/sound-generation'
UA = {'User-Agent': 'orchestra-audio-generator'}


class SourceError(Exception):
    pass


# ---------------- keys ----------------
def _keys_file():
    return home() / 'keys.json'


def key(source):
    env = os.environ.get(SOURCES[source])
    if env:
        return env
    f = _keys_file()
    return json.loads(f.read_text(encoding='utf-8')).get(source) if f.exists() else None


def set_key(source, value):
    if source not in SOURCES:
        raise SourceError(f'unknown source {source!r}')
    f = _keys_file()
    keys = json.loads(f.read_text(encoding='utf-8')) if f.exists() else {}
    if value:
        keys[source] = value.strip()
    else:
        keys.pop(source, None)
    f.write_text(json.dumps(keys), encoding='utf-8')
    try:
        os.chmod(f, 0o600)  # owner only, where the OS honours it
    except OSError:
        pass


def connected():
    return {s: bool(key(s)) for s in SOURCES}


# ---------------- http (one place, so tests can stand in for the network) ----------------
def http(method, url, headers=None, body=None, timeout=60):
    req = urllib.request.Request(url, data=body, method=method, headers={**UA, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        detail = e.read()[:300].decode('utf-8', 'replace')
        if e.code in (401, 403):
            raise SourceError('The key was refused. Check it in Sources.')
        if e.code == 429:
            raise SourceError('Too many requests for now (Freesound allows 60 a minute). Try again shortly.')
        raise SourceError(f'{urllib.parse.urlsplit(url).hostname} answered {e.code}: {detail}')
    except urllib.error.URLError as e:
        raise SourceError(f'Could not reach {urllib.parse.urlsplit(url).hostname}: {e.reason}')


# ---------------- Freesound ----------------
def _fs_key():
    k = key('freesound')
    if not k:
        raise SourceError('Freesound is not connected. Add an API key in Sources (free at freesound.org/apiv2/apply).')
    return k


def _fs_result(s):
    prev = (s.get('previews') or {}).get('preview-hq-mp3')
    return dict(source='freesound', id=int(s['id']), name=str(s.get('name', ''))[:120], duration=float(s.get('duration') or 0),
                licence=FS_LICENCES.get(s.get('license'), 'unknown'), credit=str(s.get('username', ''))[:60],
                url=str(s.get('url', '')), preview=prev, tags=[str(t) for t in (s.get('tags') or [])[:8]])


def fs_search(query, limit=12, max_duration=None):
    q = dict(query=str(query)[:200], fields=FS_FIELDS, page_size=min(150, max(1, int(limit))))
    if max_duration:
        q['filter'] = f'duration:[0 TO {float(max_duration)}]'
    data = json.loads(http('GET', f'{FS_API}/search/?{urllib.parse.urlencode(q)}', {'Authorization': f'Token {_fs_key()}'}))
    return [_fs_result(s) for s in data.get('results', []) if (s.get('previews') or {}).get('preview-hq-mp3')]


def fs_sound(sound_id):
    """Fresh details for one sound, straight from Freesound (never trust a caller's copy)."""
    data = json.loads(http('GET', f'{FS_API}/sounds/{int(sound_id)}/?fields={FS_FIELDS}', {'Authorization': f'Token {_fs_key()}'}))
    return _fs_result(data)


def _freesound_host(url):
    u = urllib.parse.urlsplit(url or '')
    return u.scheme == 'https' and (u.hostname == 'freesound.org' or (u.hostname or '').endswith('.freesound.org'))


def fs_file(sound_id):
    """The preview mp3 for a sound, downloaded once into the shared cache."""
    f = home() / 'freesound' / f'{int(sound_id)}.mp3'
    if f.exists():
        return f
    s = fs_sound(sound_id)
    if not _freesound_host(s['preview']):
        raise SourceError('Freesound gave a preview link outside freesound.org, so it was not downloaded.')
    data = http('GET', s['preview'], {'Authorization': f'Token {_fs_key()}'})
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(data)
    return f


# ---------------- ElevenLabs ----------------
def el_generate(prompt, duration=None, influence=0.3):
    """Raw mp3 bytes for one generated sound."""
    k = key('elevenlabs')
    if not k:
        raise SourceError('ElevenLabs is not connected. Add an API key in Sources.')
    body = dict(text=str(prompt)[:1000], model_id='eleven_text_to_sound_v3', prompt_influence=float(influence))
    if duration:
        body['duration_seconds'] = min(30.0, max(0.5, float(duration)))
    return http('POST', f'{EL_URL}?output_format=mp3_44100_128', {'xi-api-key': k, 'Content-Type': 'application/json'},
                json.dumps(body).encode(), timeout=120)
