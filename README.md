# Orchestra · Audio generator

A full plugin for [Orchestra](https://github.com/ggraingerstudio/orchestra): drop in a video, and it scores a background track that follows the cut, with sound effects layered on top. Research, Create and Refine run inside one window, and you can drive it by talking to the Orchestrator or by clicking.

- **Generator:** Claude by default (it reads the video and a prompt, then writes and renders the sound design). ElevenLabs and other generators can be plugged in.
- **Libraries:** bring your own (a folder of files, or a service with an API) alongside open libraries such as Freesound.
- **Runs alone or inside Orchestra:** inside Orchestra it shares the project's prerequisites (brand kit, references); running alone, it has its own onboarding.

## Status

**M0 to M2 done:** the trailer's synthesis scripts are split into an engine (`core/`) and a recipe pack (`recipes/trailer/`), the trailer is a session file (`examples/trailer/state/session.json`), and one command renders it through to the limited mix and the video. The engine API (M2) is up over stdio and HTTP. Next: M3, the UI rebuilt in Nocturne against that API.

## Quick start

Needs Python 3.12, plus ffmpeg for the limiter and the video (`winget install Gyan.FFmpeg`). Without ffmpeg you get the mix and stems only.

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m core render examples/trailer/state/session.json
```

That writes `out/mix/mix.wav` (before the limiter), `out/mix/final.wav` (limited, 24-bit), `out/stems/` and, when the session's video is in `inputs/`, `out/video/<name>-sound.mp4`. The first render takes about 25 s; after that the cache makes it about 3 s. Takes are cached in `takes/`; delete it any time, since every take re-renders from its recipe, parameters and seed. `python tools/trailer_to_session.py` rebuilds the session from the editor's saved settings, and `python tests/test_render.py` and `python tests/test_engine.py` run the tests.

The trailer's video (`examples/trailer/inputs/cut.mp4`) isn't in git; copy it there to get the video output.

## Engine API

```
.venv\Scripts\python -m core serve examples/trailer            # HTTP on 127.0.0.1:8765
.venv\Scripts\python -m core serve examples/trailer --stdio    # JSON-RPC lines on stdin/stdout (Orchestra)
```

JSON-RPC 2.0. Over HTTP: `POST /rpc`, `GET /events` (server-sent events), `GET /files/<path>` (files inside the open project only). Over stdio, events arrive as `event` notifications.

| Method | Does |
| --- | --- |
| `describe` | Name, version, recipes |
| `session.open {path}` / `session.create {path, duration}` / `session.get` | Open, start or read the session |
| `session.patch {ops}` | JSON Patch (RFC 6902), all or nothing. Every edit goes through it |
| `session.undo` / `session.redo` | Step back and forward through edits |
| `cue.set {id, patch}` | Change one cue's gain, fades, length, shift, timing, take or mute (a patch under the hood) |
| `cue.regenerate {id}` | Add a take with a fresh seed, select it, render it |
| `cue.render {id, takes?}` / `music.render` | Render takes or the music bed into the cache |
| `render.mix` | Mix, limited final, stems, video; writes `out/outputs.json` |
| `job.status {id}` / `job.cancel {id}` | Renders run as background jobs |

Events: `session_changed`, `progress`, `take_rendered`, `artifact_written`, `job_done`, `log`.

`orchestra.plugin.json` is the plugin manifest (Orchestra plugin contract 1.0). It lists only what is built so far.

## Layout

- `core/`: the engine. `dsp.py` (oscillators, filters, noise, reverb), `render.py` (takes, cache, mixdown, outputs), `engine.py` (session, patches, undo, jobs) and `server.py` (stdio and HTTP).
- `recipes/`: sound recipes, `f(variant, **params)`, registered by name such as `trailer.whoosh`. `recipes/trailer/` holds the trailer's 26 recipes and its music bed.
- `examples/trailer/`: the trailer as a project: `state/session.json`, with `takes/` and `out/` generated.
- `tools/`: the trailer converter and `compare.py` for checking two renders against each other.

## Spec Spec: Audio plugin · Spec v0.1 (Claude Docs).

Two specs: **Audio plugin · Spec v0.1** (Claude Docs) is current and covers the flow, sound sources, bring-your-own libraries and the UI. `reference/audio-engine-spec.md` (v0) covers the engine: session model, JSON-RPC API, bridge and milestones M0 to M6. Where they disagree, v0.1 wins.

`reference/` is reference only:
- `trailer-sound-scripts/`: the Python synthesis scripts that made the Orchestra trailer audio (Nov 23). They are the seed for M0. Paths are still hard-coded to `/root/snd`.
- `trailer-editor.html` + `trailer-manifest.json`: the trailer sound editor the UI starts from, to be rebuilt in Orchestra's Nocturne style.

## Licences of sounds

Each sound shows its licence as a flag (CC0, CC-BY, non-commercial, unknown, own library). The tool does not check or enforce rights; which sounds you use, and how, is up to you.
