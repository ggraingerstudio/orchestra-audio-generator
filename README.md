# Orchestra · Audio generator

A full plugin for [Orchestra](https://github.com/ggraingerstudio/orchestra): drop in a video, and it scores a background track that follows the cut, with sound effects layered on top. Research, Create and Refine run inside one window, and you can drive it by talking to the Orchestrator or by clicking.

- **Generator:** Claude by default (it reads the video and a prompt, then writes and renders the sound design). ElevenLabs and other generators can be plugged in.
- **Libraries:** bring your own (a folder of files, or a service with an API) alongside open libraries such as Freesound.
- **Runs alone or inside Orchestra:** inside Orchestra it shares the project's prerequisites (brand kit, references); running alone, it has its own onboarding.

## Status

**M0 and M1 done:** the trailer's synthesis scripts are split into an engine (`core/`) and a recipe pack (`recipes/trailer/`), the trailer is a session file (`examples/trailer/state/session.json`), and one command renders it through to the limited mix and the video. Next: M2, the engine API (JSON-RPC).

## Quick start

Needs Python 3.12, plus ffmpeg for the limiter and the video (`winget install Gyan.FFmpeg`). Without ffmpeg you get the mix and stems only.

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m core render examples/trailer/state/session.json
```

That writes `out/mix/mix.wav` (before the limiter), `out/mix/final.wav` (limited, 24-bit), `out/stems/` and, when the session's video is in `inputs/`, `out/video/<name>-sound.mp4`. The first render takes about 25 s; after that the cache makes it about 3 s. Takes are cached in `takes/`; delete it any time, since every take re-renders from its recipe, parameters and seed. `python tools/trailer_to_session.py` rebuilds the session from the editor's saved settings, and `python tests/test_render.py` runs the tests.

The trailer's video (`examples/trailer/inputs/cut.mp4`) isn't in git; copy it there to get the video output.

## Layout

- `core/`: the engine. `dsp.py` (oscillators, filters, noise, reverb) and `render.py` (takes, cache, mixdown, outputs).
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
