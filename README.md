# Orchestra · Audio generator

A full plugin for [Orchestra](https://github.com/ggraingerstudio/orchestra): drop in a video, and it scores a background track that follows the cut, with sound effects layered on top. Research, Create and Refine run inside one window, and you can drive it by talking to the Orchestrator or by clicking.

- **Generator:** Claude by default (it reads the video and a prompt, then writes and renders the sound design). ElevenLabs and other generators can be plugged in.
- **Libraries:** bring your own (a folder of files, or a service with an API) alongside open libraries such as Freesound.
- **Runs alone or inside Orchestra:** inside Orchestra it shares the project's prerequisites (brand kit, references); running alone, it has its own onboarding.

## Status

**M0 to M5 done, plus designed sounds:** the trailer's synthesis scripts are split into an engine (`core/`) and a recipe pack (`recipes/trailer/`), the trailer is a session file (`examples/trailer/state/session.json`), and one command renders it through to the limited mix and the video. The engine API (M2) is up over stdio and HTTP, and the editor (M3) is rebuilt in Nocturne against it. M4 suggests sounds from the video, and Claude designs new sounds as synth patches when no recipe fits. M5 adds your own sound libraries, Freesound and ElevenLabs. Next: M6, loading into Orchestra.

## Quick start

Needs Python 3.12, plus ffmpeg for the limiter and the video (`winget install Gyan.FFmpeg`). Without ffmpeg you get the mix and stems only.

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m core render examples/trailer/state/session.json
```

That writes `out/mix/mix.wav` (before the limiter), `out/mix/final.wav` (limited, 24-bit), `out/stems/` and, when the session's video is in `inputs/`, `out/video/<name>-sound.mp4`. The first render takes about 25 s; after that the cache makes it about 3 s. Takes are cached in `takes/`; delete it any time, since every take re-renders from its recipe, parameters and seed. `python tools/trailer_to_session.py` rebuilds the session from the editor's saved settings, and `python tests/test_<name>.py` runs each test file (render, engine, suggest, synth, sources).

The trailer's video (`examples/trailer/inputs/cut.mp4`) isn't in git; copy it there to get the video output.

## Start from your own video

```
.venv\Scripts\python -m core new my-project path\to\video.mp4
.venv\Scripts\python -m core serve my-project
```

In the editor, **Find moments** marks the cuts and motion peaks on the ruler. **Suggest sounds** asks what the video is and how it should sound, then Claude looks at a frame from each moment and proposes sounds from the recipe pack (about a minute). Pick the ones you want and add them; one undo takes them all back. When no recipe fits a moment, Claude designs the sound itself.

To change one sound, select it, describe what you want ("softer and glassier", "two bell notes rising a fifth") and press **Redesign**. Claude designs it as a synth patch: layers of oscillators or noise with pitch glides, envelopes, filters and pan, written as data (`core/synth.py` describes the format). The engine renders it; nothing the model writes runs as code. Undo brings the old sound back. Suggestions need the `claude` CLI (Claude Code) signed in; they run on that account.

## Sound sources

**Sources** (top right) sets up where recorded sounds come from:

- **Your libraries:** add a folder of sound files (bought packs, your own recordings) with its licence. It is indexed (names, folders, lengths), not copied. Tags come from folder and file names, so UCS-style names such as `WHOOSH_Air_Fast_01.wav` search well.
- **Freesound:** paste a free API key (freesound.org/apiv2/apply). Searches include Freesound; a chosen sound's preview (about 128 kbps mp3) is downloaded once and kept. Its licence (CC0, CC-BY, CC-BY-NC) and author go on the take.
- **ElevenLabs:** paste a key and **Generate with ElevenLabs** appears beside Redesign. Each sound uses your credits and is saved into the project (`inputs/generated/`), since it can't be made again.

Keys can also come from `FREESOUND_API_KEY` and `ELEVENLABS_API_KEY`. Saved keys and the library index live in `~/.orchestra-audio` (or `ORCHESTRA_AUDIO_HOME`), shared by every project.

In a sound's panel, **Find a recorded sound** searches everything; play a result, tick up to four, and they become the sound's takes. Suggestions search your libraries first and fall back to recipes and designed sounds. Licences are shown on every take and never enforced.

## The editor

```
.venv\Scripts\python -m core serve examples/trailer
```

Opens the editor in your browser at http://127.0.0.1:8765. Video and timeline on one screen: pick a sound to change its level, fades, length, timing or take, make a new take, solo and mute lanes, set music, effects and master, undo and redo, and Render. Every change is saved to the session as you make it, and changes made through the engine by anything else (an agent, a script) show up live.

`ui/` is plain HTML, CSS and JavaScript with no build step. It talks to the engine only through `window.orchestra` (plugin spec section 7); `ui/shim.js` provides that object when the editor runs on its own.

## Engine API

```
.venv\Scripts\python -m core serve examples/trailer            # HTTP on 127.0.0.1:8765
.venv\Scripts\python -m core serve examples/trailer --stdio    # JSON-RPC lines on stdin/stdout (Orchestra)
```

JSON-RPC 2.0. Over HTTP: `GET /` (the editor), `GET /library/<library>/<entry>` (a library sound, by index id only), `POST /rpc`, `GET /events` (server-sent events), `GET /files/<path>` (files inside the open project only, with byte ranges). Over stdio, events arrive as `event` notifications.

| Method | Does |
| --- | --- |
| `describe` | Name, version, recipes |
| `session.open {path}` / `session.create {path, duration}` / `session.get` | Open, start or read the session |
| `session.patch {ops}` | JSON Patch (RFC 6902), all or nothing. Every edit goes through it |
| `session.undo` / `session.redo` | Step back and forward through edits |
| `cue.set {id, patch}` | Change one cue's gain, fades, length, shift, timing, take or mute (a patch under the hood) |
| `cue.regenerate {id}` | Add a take with a fresh seed, select it, render it |
| `cue.render {id, takes?}` / `music.render` | Render takes or the music bed into the cache |
| `state.get` | The last moment analysis and the brief |
| `analyze.video` | Cuts and motion peaks, saved to `state/analysis.json` |
| `cues.suggest {brief?}` | Moments, a frame each, then Claude proposes sounds; returns lanes and cues to approve (nothing is added) |
| `cue.design {id, request}` | Claude redesigns one sound as a synth patch; applied as one patch (undo restores the old one) |
| `sources.list` / `sources.set_key {source, key}` | Libraries and which online sources are connected (keys are never sent back) |
| `library.add {path, name?, licence}` / `library.rescan {id}` / `library.remove {id}` | Your library folders (adding and rescanning are jobs) |
| `sounds.search {query, limit?, max_duration?}` | Your libraries, then Freesound |
| `cue.use_sounds {id, picks}` | One to four found sounds become a cue's takes |
| `cue.generate {id, prompt, duration?}` | One ElevenLabs sound, saved into the project, added as a take |
| `takes.files` / `takes.prepare` | Which takes are rendered (paths), and a job that renders every selected take and the music |
| `render.mix` | Mix, limited final, stems, video; writes `out/outputs.json` |
| `job.status {id}` / `job.cancel {id}` | Renders run as background jobs |

Events: `session_changed`, `progress`, `take_rendered`, `music_rendered`, `analysis`, `artifact_written`, `job_done`, `log`.

`orchestra.plugin.json` is the plugin manifest (Orchestra plugin contract 1.0). It lists only what is built so far.

## Layout

- `core/`: the engine. `dsp.py` (oscillators, filters, noise, reverb), `render.py` (takes, cache, mixdown, outputs), `engine.py` (session, patches, undo, jobs), `server.py` (stdio and HTTP), `library.py` (your folders: scan, tags, search), `online.py` (keys, Freesound, ElevenLabs), `analyze.py` (cuts and motion peaks), `suggest.py` (the Claude prompts and the check on what comes back) and `synth.py` (designed sounds: the patch format, its check, its renderer).
- `recipes/`: sound recipes, `f(variant, **params)`, registered by name such as `trailer.whoosh`. `recipes/trailer/` holds the trailer's 26 recipes and its music bed.
- `ui/`: the editor (`index.html`, `style.css`, `app.js`) and the standalone bridge (`shim.js`).
- `examples/trailer/`: the trailer as a project: `state/session.json`, with `takes/` and `out/` generated.
- `tools/`: the trailer converter and `compare.py` for checking two renders against each other.

## Spec Spec: Audio plugin · Spec v0.1 (Claude Docs).

Two specs: **Audio plugin · Spec v0.1** (Claude Docs) is current and covers the flow, sound sources, bring-your-own libraries and the UI. `reference/audio-engine-spec.md` (v0) covers the engine: session model, JSON-RPC API, bridge and milestones M0 to M6. Where they disagree, v0.1 wins.

`reference/` is reference only:
- `trailer-sound-scripts/`: the Python synthesis scripts that made the Orchestra trailer audio (Nov 23). They are the seed for M0. Paths are still hard-coded to `/root/snd`.
- `trailer-editor.html` + `trailer-manifest.json`: the trailer sound editor the UI starts from, to be rebuilt in Orchestra's Nocturne style.

## Licences of sounds

Each sound shows its licence as a flag (CC0, CC-BY, non-commercial, unknown, own library). The tool does not check or enforce rights; which sounds you use, and how, is up to you.
