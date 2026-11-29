# Orchestra trailer sound: build scripts (Nov 23 2026)

Procedural sound for the 71.5 s trailer cut. Seed for the Audio Engine (see audio-engine-spec.md, milestone M0).

- `dsp.py`: filters, oscillators, reverb, panning, smooth noise, modulated delay.
- `sfx.py`: the sound recipes (clicks, plucks, whooshes, book open, orb sounds; `orb_hum2` is the v3 ethereal hum).
- `music.py`: v1 music bed (arrangement, chords, sync points). `music2.py`: v3 bed with analog-style instruments and the tape "shader" chain (`tape_chain`). Writes music2.wav.
- `build.py`: the 89-cue manifest, 4 takes per cue, editor sprites, and the mix. `python3 build.py` renders the default mix; `python3 build.py settings.json` renders a mix from the sound editor's saved settings.
- `mix.py`: the older v1 one-pass mixer (superseded by build.py).
- `final_settings.json`: the approved final mix (saved from the sound editor on Nov 23); `python3 build.py final_settings.json` reproduces it.

Order: `python3 music2.py && python3 build.py`, then limit with
`ffmpeg -i mix_default.wav -af "alimiter=limit=0.84:attack=4:release=80:level=disabled" mix.wav`
and mux onto the cut. Paths are hard-coded to /root/snd; change them first.
Needs numpy, scipy, soundfile, ffmpeg (libmp3lame for sprites).
