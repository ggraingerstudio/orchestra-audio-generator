# Audio engine: spec v0 (plugin-ready)

Status: draft, Nov 23 2026. Working name: **Audio Engine**. An open-source sound design and mix tool for motion media. It runs on its own and loads into Orchestra as the first full plugin (see `plugin-spec.md`).

**Where it comes from:** the Orchestra trailer sound (see `trailer-storyboard.md`). Python numpy/scipy synthesis made a music bed plus 89 cues, each placed on a frame, and a sound editor artifact provided lanes, takes, fades and nudging. This spec turns that rough version into a product, without having to rework it later to fit Orchestra.

---

## 1. What it does

1. Takes a cut (a video file) and/or a timeline of shots and actions.
2. Suggests **cues**: what should make a sound, when, and what kind.
3. Generates several **takes** for each cue. Generation is procedural DSP first; outside providers are optional.
4. Lets you arrange them on a **timeline**: lanes, waveforms, gain, fades, length, nudge, mute and solo, and take picking.
5. Generates or imports a **music bed** synced to the cut's beats.
6. Renders a **mix**, **stems** and a **cue sheet**. Everything can be reproduced from one session file.

## 2. The rules that keep it Orchestra-ready

Follow these from day one, and nothing needs to be redone later.

1. **Headless first.** Every operation is an engine call that works with no UI open. The UI is just one client.
2. **The UI only talks through `window.orchestra`.** No direct `fetch` to the engine and no file APIs. Standalone, a shim provides the same object (section 7).
3. **One session file is the truth.** `state/session.json` plus rendered take files. A render is fully determined by the session and its seeds.
4. **Slot folder layout** (plugin spec section 8): working data in `state/`, deliverables in `out/<port>/`, indexed in `outputs.json`. Standalone uses the same layout in whatever folder you open.
5. **Relative paths only** inside the session.
6. **Typed inputs and outputs** use the shared port types: `video/mp4`, `storyboard/json`, `brand/tokens` in; `audio/wav`, `audio/stems`, `audio/cuesheet+json` out.
7. **Theme with `--orc-*` CSS variables,** with your own fallbacks.
8. **Ship `orchestra.plugin.json` in the repo from the first commit,** even if it's only partly true at first.
9. **Approvals go through `requestApproval`** (cue list, final mix), never through a custom modal that Orchestra can't see.

## 3. Architecture

```
audio-engine/
  orchestra.plugin.json
  core/            Python package: DSP, generators, session model, renderer   (no I/O to UI)
  engine/          JSON-RPC server wrapping core (stdio + optional localhost HTTP)
  cli/             `audio-engine render session.json`, `audio-engine serve`
  ui/              React + TypeScript web app; Web Audio for preview playback
  shim/            standalone `window.orchestra` implementation (talks to engine over HTTP)
  recipes/         sound recipes as data (JSON/YAML) + their DSP functions
```

- **Core:** Python, numpy/scipy, `soundfile`; `pyloudnorm` for LUFS; ffmpeg for video decode, scene cuts and muxing. This is where `dsp.py`, `sfx.py`, `music.py` and `build.py` from the trailer go, split into modules.
- **Engine:** a thin JSON-RPC 2.0 layer over core. It holds one open session, a job queue and events.
- **UI:** the trailer's sound editor artifact rebuilt as a proper app: canvas waveforms, a virtualized timeline, a video preview synced to the transport.
- **Standalone v1:** `audio-engine serve ./my-session` starts the engine and serves `ui/` plus `shim/` on localhost, then opens the browser. A desktop wrapper (Tauri or Electron) can come later and changes nothing else.

## 4. Session model

`state/session.json`, format `orchestra-audio/1`. It grows from the trailer's mix settings shape (`cues`, `lanes`, `fx`, `music`, `master`).

```json
{
  "format": "orchestra-audio/1",
  "sampleRate": 48000,
  "fps": 30,
  "duration": 71.5,
  "tempo": { "bpm": 120, "key": "D", "beatOffset": 0.0 },
  "video": { "path": "../inputs/cut.mp4", "offset": 0.0 },
  "markers": [
    { "id": "m1", "t": 9.0,  "label": "Orb shockwave", "kind": "sync" },
    { "id": "m2", "t": 47.0, "label": "Needs you (drop)", "kind": "sync" }
  ],
  "lanes": [
    { "id": "orb-hum", "name": "Orb hum", "gainDb": 0, "mute": false, "solo": false },
    { "id": "interface", "name": "Interface", "gainDb": -2 }
  ],
  "cues": [
    {
      "id": "c042",
      "lane": "interface",
      "t": 12.0, "len": 0.35, "shift": 0.0,
      "shot": "s05", "note": "Cut to Studio, card lands",
      "generator": { "type": "recipe", "recipe": "ui.click.soft", "params": { "pitch": "D5", "brightness": 0.3 } },
      "takes": [ { "id": "a", "seed": 1101, "file": "takes/c042/a.wav" }, { "id": "b", "seed": 1102, "file": "takes/c042/b.wav" } ],
      "take": "a",
      "gainDb": -3, "fadeIn": 0.0, "fadeOut": 0.05, "mute": false
    }
  ],
  "music": { "generator": { "type": "recipe", "recipe": "music.deephouse.bed", "params": { "warmth": 0.8 } }, "seed": 7, "file": "takes/music/bed.wav", "gainDb": -4 },
  "fx": { "busses": [] },
  "master": { "gainDb": 0, "targetLufs": -14, "limiter": { "ceiling": 0.84 } }
}
```

- **Generator types:** `recipe` (built-in DSP), `provider` (for example ElevenLabs, a local Stable Audio Open), `file` (imported).
- **Takes** are cached renders. Deleting the `takes/` folder must never lose work: they re-render from seed and params.

## 5. Recipes

- A recipe is a named DSP function plus a parameter schema: `ui.click.soft`, `ui.hover`, `whoosh.slide`, `whoosh.swoop`, `impact.sub`, `riser`, `orb.hum`, `shockwave`, `chord.resolve`, `music.deephouse.bed`.
- Each schema has defaults, ranges and a `variation` setting that seeds use to make takes differ.
- The trailer's 89 cues become the first library. Recipes are data plus code, so other people can add packs.

## 6. Engine API (JSON-RPC)

| Method | Does |
|---|---|
| `describe` | name, version, recipes, providers available |
| `session.open(path)` / `session.create(params)` / `session.get` | load, start, read |
| `session.patch(ops)` | JSON Patch on the session. Every UI edit uses this, so undo and redo are a stack of patches |
| `analyze.video` | duration, fps, scene cuts, motion peaks → candidate markers |
| `cues.suggest({storyboard?, markers?, brief?})` | proposes a cue list (rules + LLM), returned as a draft patch |
| `cue.render(id, {takes: n})` | renders takes, emits `take_rendered` |
| `music.render` | renders the bed to tempo and markers |
| `preview.render({from, to})` | quick mix of a range for playback |
| `render.mix` / `render.stems` / `export.cuesheet` | write to `out/mix/`, `out/stems/`, `out/cuesheet/` and update `outputs.json` |
| `job.status(id)` / `job.cancel(id)` | long jobs |

Events: `progress`, `take_rendered`, `artifact_written`, `needs_you`, `log`.

**Actions for the Orchestrator** (in the manifest): `generate_cues`, `regenerate_cue`, `adjust` (a sentence such as "whooshes 5 dB quieter" → a patch you can review), `render_mix`.

## 7. The bridge and the standalone shim

- The UI calls only `window.orchestra`: `getContext`, `readState` / `writeState`, `writeArtifact`, `engine.call` / `engine.on`, `setStatus`, `requestApproval`, `onThemeChange`.
- **In Orchestra:** the host provides it and starts the engine over stdio.
- **Standalone:** `shim/` provides it:
  - `engine.call` goes to the local HTTP engine.
  - State and artifacts are read and written through engine file methods in the opened folder.
  - `requestApproval` shows a simple built-in dialog.
  - `getContext` reads inputs from `inputs/`.
- Write the shim first and build the UI against it. Then the UI never has to learn there's a difference.

## 8. UI (v1)

- **Transport:** play, pause, scrub, loop range, frame-accurate time, and the video preview synced.
- **Timeline:**
  - one lane per sound group; cues as blocks with waveforms
  - drag to nudge (`shift`) and edge-drag for `len`
  - sync markers and beat grid
  - zoom
- **Inspector:** take picker with Regenerate, gain, fades, length, recipe parameters, note and shot link.
- **Mixer:** lane faders, mute and solo, music and master; LUFS and peak meter.
- **Cue list view:** a table of all cues, the thing you approve.
- **Export:** mix, stems and cue sheet, and optionally muxed onto the video.

This is the trailer's sound editor artifact, rebuilt on the session model and the bridge.

## 9. Inputs and outputs

| Port | Type | Use |
|---|---|---|
| in `video` | `video/mp4` | preview, scene-cut analysis, mux |
| in `storyboard` | `storyboard/json` | shots and actions with times → cue suggestions (the trailer's "timestamped timeline of every action") |
| in `brand` | `brand/tokens` | an optional `sound` block: `{bpm, key, mood, palette}` |
| in `research` | `research/md` | tone words for suggestions |
| out `mix` | `audio/wav` | 48 kHz / 24-bit, loudness-normalized |
| out `stems` | `audio/stems` | one WAV per lane plus music, and `stems.json` |
| out `cuesheet` | `audio/cuesheet+json` | every cue with time, lane, recipe and take |

**Proposed addition to the shared types:** a `sound` block in `brand/tokens`, so the Brand Kit can set sonic identity the same way it sets colour.

## 10. Milestones

| # | Milestone | Done when |
|---|---|---|
| M0 | Core from the trailer scripts | `dsp.py`, `sfx.py`, `music.py` and `build.py` split into `core/` and recipes; the trailer's cues are written as `session.json` |
| M1 | CLI render | `audio-engine render` reproduces the approved trailer mix exactly |
| M2 | Engine | JSON-RPC over stdio and HTTP; patch, render and events |
| M3 | Shim and UI | the sound editor rebuilt against `window.orchestra`; runs with `audio-engine serve` |
| M4 | Suggestions | `analyze.video` and `cues.suggest` from a storyboard |
| M5 | Providers | ElevenLabs and one local model as optional generator adapters |
| M6 | Load in Orchestra | the manifest is valid; Create loads it in a slot and the Orchestrator can call `render_mix` |

M0 to M3 is a useful open-source product on its own. M6 should need no changes to `ui/` or `core/`, only the host side.

## 11. Before starting

- **Find the trailer build scripts.** They lived in the Nov 23 session's workspace. If they weren't saved, rebuild them from `trailer-storyboard.md` first, since they're the seed for M0.
- **Pick a license.** MIT or Apache-2.0 suit a plugin ecosystem.
- **Repo name.** Something that reads well both alone and as "the Audio plugin" in Orchestra.

## 12. Open questions

- Does music stay a single generated bed, or become its own lanes (drums, bass, pads) that you can edit?
- Should vocals and VO be in scope for v1, or a separate plugin later?
- Should a lightweight mini waveform show on the Orchestra seat (`ui/seat.html`)?
