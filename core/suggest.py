"""Cue suggestions: Claude looks at the video's moments and proposes a cue list.

The engine finds the moments (core/analyze.py) and saves a frame at each; Claude reads those
frames, the brief and the recipe catalog, and answers with JSON. Nothing it says reaches the
session unchecked: check_cues() is the trust boundary, and its output is a list of whole cue
objects the user approves before they are added.
"""
import json
import math
import re
import shutil
import subprocess
import zlib

from core import synth

MAX_CUES = 150
SLUG = re.compile(r'^[a-z0-9][a-z0-9-]{0,39}$')


def claude_cli():
    return shutil.which('claude')


def run_claude(prompt, cwd, timeout=600, model='sonnet'):
    """One headless `claude -p` turn that may only read files. Returns its final text."""
    exe = claude_cli()
    if not exe:
        raise RuntimeError('The claude CLI is not installed or not on PATH. Install Claude Code, then try again.')
    out = subprocess.run([exe, '-p', '--output-format', 'json', '--model', model, '--allowedTools', 'Read'],
                         input=prompt, cwd=str(cwd), capture_output=True, text=True, encoding='utf-8', timeout=timeout)
    if out.returncode != 0:
        raise RuntimeError(f'claude exited with {out.returncode}: {(out.stderr or out.stdout).strip()[:400]}')
    data = json.loads(out.stdout)
    if data.get('is_error'):
        raise RuntimeError(f"claude reported an error: {str(data.get('result'))[:400]}")
    return data.get('result', '')


def build_prompt(session, moments, frames, brief, catalog, libraries=None):
    lanes = [dict(id=l['id'], name=l['name']) for l in session['lanes']]
    existing = [dict(t=round(c['t'] + c.get('shift', 0), 2), lane=c['lane'], label=c['label']) for c in session['cues']]
    frame_list = '\n'.join(f'- {t:.2f} s: {p}' for t, p in frames)
    return f"""You are the sound designer for a short video. Propose the sound effects for it.

What the video is and how it should sound (from the user):
{brief.strip() or '(no brief given: infer it from the frames)'}

The video is {session['duration']:.2f} s long. These moments were detected (cuts are hard picture changes, peaks are bursts of motion; strength is 0 to 1):
{json.dumps(moments)}

A frame from each moment is saved as an image. Read the images to see what happens at each moment:
{frame_list}

Recipes you can use (name, what it sounds like, parameters with defaults):
{json.dumps(catalog, indent=1)}

Lanes already in the session: {json.dumps(lanes)}
Sounds already placed (do not duplicate them): {json.dumps(existing) if existing else 'none'}
{library_note(libraries)}
Rules:
- Only score what is on screen. Not every moment needs a sound, and some sounds belong between moments (a whoosh starts just before the motion it covers).
- Use lanes to group sounds by kind. Reuse the existing lanes; add a new lane only for a new kind of sound (ids are short lowercase slugs).
- level is the sound's loudness in dB, from -36 (barely there) to -6 (a big hit); most interface sounds sit around -20.
- reverb is 0 (dry) to 0.6 (big room); 0.1 to 0.3 for most sounds.
- Use recipes and parameters from the list; leave out a parameter to use its default.
- When no recipe fits a moment, design the sound yourself: give "synth" (a patch, described below) instead of "recipe". Prefer recipes; design only what they cannot do.
- At most {MAX_CUES} sounds.

{synth.SPEC}

Answer with only a JSON object, no prose:
{{"lanes": [{{"id": "ui", "name": "Interface"}}], "cues": [{{"t": 1.25, "lane": "ui", "label": "Button pressed", "recipe": "trailer.click", "params": {{}}, "level": -20, "reverb": 0.15}},
  {{"t": 3.0, "lane": "ui", "label": "Notification", "synth": {{"dur": 0.8, "layers": [{{"source": "sine", "freq": 1320, "decay": 0.25}}]}}, "level": -22}}]}}
"""


def design_prompt(cue, request, brief, frame, current, measured):
    return f"""You are the sound designer for a short video. Design one sound as a synth patch.

The sound: "{cue['label']}", at {cue['t'] + cue.get('shift', 0):.2f} s on the {cue['lane']} lane.
What the user wants: {request.strip()}
The video, in the user's words: {brief.strip() or '(no brief given)'}
{f'A frame from that moment is saved at {frame}. Read it to see what happens.' if frame else ''}
What the sound is now: {current}
{f'Its current take measures: {json.dumps(measured)} (seconds = audible length, peak_at_ms = attack, brightness_hz = spectral centroid, rms_db = average level below the peak).' if measured else ''}

You can't hear the result, so design from what the measurements mean: a shorter sound has a smaller dur and decay, a brighter one more high partials or a higher filter, a softer attack a longer attack.

{synth.SPEC}

Answer with only a JSON object, no prose: {{"label": "a short name for the sound", "patch": {{...}}}}
"""


def parse_json(text):
    """The first JSON object in a reply, with or without a code fence."""
    m = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.S)
    raw = m.group(1) if m else text[text.find('{'):text.rfind('}') + 1]
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f'the reply was not valid JSON ({e})')


def _num(v, lo, hi):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and lo <= v <= hi


def _param_ok(default, v):
    if isinstance(default, bool) or default is None and isinstance(v, bool):
        return isinstance(v, bool)
    if isinstance(default, (int, float)) or default is None and isinstance(v, (int, float)):
        return _num(v, -1e5, 1e5)
    if isinstance(default, str):
        return isinstance(v, str) and len(v) <= 200
    return False


def new_takes(cid, salt=''):
    return [dict(id='abcd'[v], variant=v, seed=zlib.crc32(f'{cid}/{salt}{v}'.encode()) & 0x7fffffff) for v in range(4)]


def library_note(summary):
    if not summary or not summary['libraries']:
        return ''
    return f"""
The user's own sound libraries: {json.dumps(summary['libraries'])}. Common words in their file names: {', '.join(summary['common_tags'])}.
Prefer the user's recordings where they fit: add "search": "two or three words" to a sound and the best matches from those libraries become its takes. Still give a recipe or synth as the fallback, used when the search finds nothing.
"""


def check_cues(reply, session, catalog, search=None):
    """Validate a model reply. Returns (lanes to add, cues to add, problems) with cues complete."""
    problems = []
    if not isinstance(reply, dict):
        return [], [], ['the reply was not a JSON object']
    have = {l['id'] for l in session['lanes']}
    new_lanes = {}
    for l in reply.get('lanes') or []:
        if isinstance(l, dict) and isinstance(l.get('id'), str) and SLUG.match(l['id']) and l['id'] not in have:
            name = l.get('name') if isinstance(l.get('name'), str) and 0 < len(l['name']) <= 40 else l['id']
            new_lanes[l['id']] = dict(id=l['id'], name=name, gainDb=0.0)
    ids = {c['id'] for c in session['cues']}
    cues, used = [], set()
    items = reply.get('cues')
    if not isinstance(items, list):
        return [], [], ['the reply had no cue list']
    for n, c in enumerate(items[:MAX_CUES]):
        where = f'sound {n + 1}'
        if not isinstance(c, dict):
            problems.append(f'{where}: not an object'); continue
        recipe, params = c.get('recipe'), c.get('params') or {}
        patch, found = None, None
        q = c.get('search')
        if search and isinstance(q, str) and q.strip():
            found = search(q.strip()[:120], 4) or None  # the user's own recordings first
        if found:
            recipe, params = 'sound', {}
        elif recipe is None and 'synth' in c:
            patch, why = synth.check_patch(c['synth'])
            if patch is None:
                problems.append(f'{where}: the designed sound was refused ({"; ".join(why)[:160]})'); continue
            recipe, params = 'synth', {}
        elif recipe not in catalog:
            problems.append(f'{where}: unknown recipe {str(recipe)[:40]!r}'); continue
        if not _num(c.get('t'), 0, session['duration']):
            problems.append(f'{where}: time outside the video'); continue
        lane = c.get('lane')
        if not isinstance(lane, str) or (lane not in have and lane not in new_lanes):
            if isinstance(lane, str) and SLUG.match(lane):
                new_lanes[lane] = dict(id=lane, name=lane, gainDb=0.0)
            else:
                problems.append(f'{where}: bad lane'); continue
        allowed = catalog[recipe]['params'] if patch is None and not found else {}
        if not isinstance(params, dict) or any(k not in allowed or not _param_ok(allowed[k], v) for k, v in params.items()):
            problems.append(f'{where}: parameters that {recipe} does not take'); continue
        label = c.get('label') if isinstance(c.get('label'), str) and c['label'].strip() else recipe.split('.')[-1]
        label = label.strip()[:60]
        level = c.get('level', -20)
        level = min(-6.0, max(-36.0, float(level))) if _num(level, -200, 200) else -20.0
        wet = c.get('reverb', 0.2)
        wet = min(0.6, max(0.0, float(wet))) if _num(wet, -10, 10) else 0.2
        base = re.sub(r'[^a-z0-9]+', '-', label.lower()).strip('-')[:32] or 'cue'
        cid, k = base, 2
        while cid in ids:
            cid, k = f'{base}-{k}', k + 1
        ids.add(cid)
        used.add(lane)
        cues.append(dict(
            id=cid, label=label, lane=lane, t=round(float(c['t']), 3), baseDb=round(level, 1), wet=round(wet, 2),
            reverb='room',
            generator=dict(type='sound') if found else dict(type='synth', patch=patch) if patch else dict(type='recipe', recipe=recipe, params=params),
            takes=[dict(id='abcd'[k], source=dict(kind='library', library=h['library'], entry=h['id'], name=h['name']),
                        licence=h['licence'], credit=h['library_name']) for k, h in enumerate(found)] if found else new_takes(cid),
            take='a', gainDb=0.0, fadeIn=0.0, fadeOut=0.0, len=1.0, shift=0.0, mute=False,
            licence='generated', suggested=True,
        ))
    if len(items) > MAX_CUES:
        problems.append(f'kept the first {MAX_CUES} of {len(items)} sounds')
    return [new_lanes[l] for l in new_lanes if l in used], cues, problems
