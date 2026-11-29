# Orchestra · Audio generator

A full plugin for [Orchestra](https://github.com/ggraingerstudio/orchestra): drop in a video, and it scores a background track that follows the cut, with sound effects layered on top. Research, Create and Refine run inside one window, and you can drive it by talking to the Orchestrator or by clicking.

- **Generator:** Claude by default (it reads the video and a prompt, then writes and renders the sound design). ElevenLabs and other generators can be plugged in.
- **Libraries:** bring your own (a folder of files, or a service with an API) alongside open libraries such as Freesound.
- **Runs alone or inside Orchestra:** inside Orchestra it shares the project's prerequisites (brand kit, references); running alone, it has its own onboarding.

## Status

**M0 done:** the trailer's synthesis scripts are split into an engine (`core/`) and a recipe pack (`recipes/trailer/`), and the trailer is a session file (`examples/trailer/state/session.json`). Next: M1 (CLI render), then the engine API.

## Quick start

Needs Python 3.12.

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m core render examples/trailer/state/session.json
```

That writes `examples/trailer/out/mix/mix.wav` and `out/stems/` (about 25 s). Takes are cached in `takes/`; delete it any time, since every take re-renders from its recipe, parameters and seed. `python tools/trailer_to_session.py` rebuilds the session from the editor's saved settings, and `python tests/test_render.py` runs the tests.

The final limiter and putting the audio on the video still use ffmpeg by hand (see `reference/trailer-sound-scripts/README.md`).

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
