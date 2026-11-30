"""Your own sound libraries: folders of audio files, indexed so they can be searched.

A library is a folder you point at (bought packs, your recordings). Scanning reads each file's
length and builds tags from its folder and file names (pro libraries often name files in the
UCS style, e.g. WHOOSH_Air_Fast_01.wav). The index lives in the user's home folder, shared by
every project. Files stay where they are; a cue points at a file by library id and entry id,
and resolve() is the only way back to a path, so nothing outside a library can be read.
"""
import hashlib
import json
import os
import re
import time
from pathlib import Path

import soundfile as sf

AUDIO = {'.wav', '.aif', '.aiff', '.flac', '.ogg', '.mp3'}
LICENCES = ['own', 'royalty-free', 'CC0', 'CC-BY', 'CC-BY-NC', 'unknown']
MAX_FILES = 50000


def home():
    h = Path(os.environ.get('ORCHESTRA_AUDIO_HOME') or Path.home() / '.orchestra-audio')
    h.mkdir(parents=True, exist_ok=True)
    return h


def _registry_file():
    return home() / 'libraries.json'


def libraries():
    f = _registry_file()
    return json.loads(f.read_text(encoding='utf-8')) if f.exists() else []


def _save_registry(libs):
    _registry_file().write_text(json.dumps(libs, indent=1), encoding='utf-8')


def _index_file(lib_id):
    return home() / 'libraries' / f'{lib_id}.json'


def tags_for(rel):
    """Words from the folder names and the file name: 'Whooshes/WHOOSH_AirFast_01.wav' -> whooshes, whoosh, air, fast."""
    words = []
    for part in Path(rel).with_suffix('').parts:
        part = re.sub(r'([a-z])([A-Z])', r'\1 \2', part)
        words += [w.lower() for w in re.split(r'[^A-Za-z0-9]+', part) if len(w) > 1 and not w.isdigit()]
    return list(dict.fromkeys(words))


def scan(folder, progress=lambda frac, msg: None):
    """Index every readable audio file under folder. Returns (entries, files skipped)."""
    folder = Path(folder)
    files = [p for p in folder.rglob('*') if p.suffix.lower() in AUDIO and p.is_file()][:MAX_FILES]
    entries, skipped = [], 0
    for k, p in enumerate(files):
        if k % 200 == 0:
            progress(k / max(1, len(files)), p.name)
        rel = p.relative_to(folder).as_posix()
        try:
            info = sf.info(str(p))
        except Exception:  # unreadable or unsupported: leave it out, keep going
            skipped += 1
            continue
        entries.append(dict(id=hashlib.sha1(rel.encode()).hexdigest()[:12], path=rel, name=p.stem,
                            tags=tags_for(rel), duration=round(info.duration, 3)))
    return entries, skipped


def add(path, name=None, licence='own', progress=lambda frac, msg: None):
    folder = Path(path).expanduser()
    if not folder.is_dir():
        raise ValueError(f'There is no folder at {folder}.')
    if licence not in LICENCES:
        raise ValueError(f'licence must be one of {", ".join(LICENCES)}')
    folder = folder.resolve()
    libs = libraries()
    if any(Path(l['path']) == folder for l in libs):
        raise ValueError(f'{folder} is already a library.')
    name = (name or folder.name).strip()[:60] or folder.name
    lib_id = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:24] + '-' + hashlib.sha1(str(folder).encode()).hexdigest()[:6]
    entries, skipped = scan(folder, progress)
    _index_file(lib_id).parent.mkdir(parents=True, exist_ok=True)
    _index_file(lib_id).write_text(json.dumps(entries), encoding='utf-8')
    lib = dict(id=lib_id, name=name, path=str(folder), licence=licence, count=len(entries), skipped=skipped,
               scanned=int(time.time()))
    _save_registry(libs + [lib])
    _cache.pop(lib_id, None)
    return lib


def rescan(lib_id, progress=lambda frac, msg: None):
    libs = libraries()
    lib = next((l for l in libs if l['id'] == lib_id), None)
    if not lib:
        raise ValueError(f'No library {lib_id!r}.')
    entries, skipped = scan(lib['path'], progress)
    _index_file(lib_id).write_text(json.dumps(entries), encoding='utf-8')
    lib.update(count=len(entries), skipped=skipped, scanned=int(time.time()))
    _save_registry(libs)
    _cache.pop(lib_id, None)
    return lib


def remove(lib_id):
    libs = libraries()
    if not any(l['id'] == lib_id for l in libs):
        raise ValueError(f'No library {lib_id!r}.')
    _save_registry([l for l in libs if l['id'] != lib_id])
    _index_file(lib_id).unlink(missing_ok=True)
    _cache.pop(lib_id, None)


_cache = {}  # lib id -> (index mtime, entries by id)


def _entries(lib_id):
    f = _index_file(lib_id)
    if not f.exists():
        return {}
    mt = f.stat().st_mtime
    if lib_id not in _cache or _cache[lib_id][0] != mt:
        _cache[lib_id] = (mt, {e['id']: e for e in json.loads(f.read_text(encoding='utf-8'))})
    return _cache[lib_id][1]


def search(query, limit=12, max_duration=None):
    """Best matches across every library. A word scores 3 for a whole tag, 2 for the start of a
    tag, 1 for part of the name; sounds missing every word are left out."""
    words = [w for w in re.split(r'[^a-z0-9]+', str(query).lower()) if len(w) > 1]
    if not words:
        return []
    hits = []
    for lib in libraries():
        for e in _entries(lib['id']).values():
            if max_duration and e['duration'] > max_duration:
                continue
            score, matched = 0, 0
            name = e['name'].lower()
            for w in words:
                s = 3 if w in e['tags'] else 2 if any(t.startswith(w) for t in e['tags'] if len(w) >= 3) else 1 if w in name else 0
                score += s
                matched += s > 0
            if matched:
                hits.append((matched, score, -e['duration'], dict(source='library', library=lib['id'], library_name=lib['name'],
                                                                  id=e['id'], name=e['name'], duration=e['duration'],
                                                                  licence=lib['licence'], tags=e['tags'][:8])))
    hits.sort(key=lambda h: h[:3], reverse=True)
    return [h[3] for h in hits[:limit]]


def resolve(lib_id, entry_id):
    """The file for an entry, or None. Only indexed files inside the library folder come back."""
    lib = next((l for l in libraries() if l['id'] == lib_id), None)
    e = _entries(lib_id).get(entry_id) if lib else None
    if not e:
        return None
    root = Path(lib['path']).resolve()
    p = (root / e['path']).resolve()
    return p if root in p.parents and p.is_file() else None


def entry(lib_id, entry_id):
    lib = next((l for l in libraries() if l['id'] == lib_id), None)
    e = _entries(lib_id).get(entry_id) if lib else None
    return (lib, e) if e else (None, None)


def summary(top=40):
    """What the libraries hold, for the suggester: names, sizes and the commonest tags."""
    from collections import Counter
    libs, tags = libraries(), Counter()
    for l in libs:
        for e in _entries(l['id']).values():
            tags.update(e['tags'])
    return dict(libraries=[dict(name=l['name'], sounds=l['count']) for l in libs],
                common_tags=[t for t, _ in tags.most_common(top)])
