# Orchestra · Audio generator

A full plugin for [Orchestra](https://github.com/ggraingerstudio/orchestra): drop in a video, and it scores a background track that follows the cut, with sound effects layered on top. Research, Create and Refine run inside one window, and you can drive it by talking to the Orchestrator or by clicking.

- **Generator:** Claude by default (it reads the video and a prompt, then writes and renders the sound design). ElevenLabs and other generators can be plugged in.
- **Libraries:** bring your own (a folder of files, or a service with an API) alongside open libraries such as Freesound.
- **Runs alone or inside Orchestra:** inside Orchestra it shares the project's prerequisites (brand kit, references); running alone, it has its own onboarding.

## Status

Spec stage. Spec: Audio plugin · Spec v0.1 (Claude Docs).

`reference/` holds the trailer sound editor the UI starts from (`trailer-editor.html`) and its cue manifest (`trailer-manifest.json`). It is reference only: the plugin UI is being rebuilt in Orchestra's Nocturne style.

## Licences of sounds

Each sound shows its licence as a flag (CC0, CC-BY, non-commercial, unknown, own library). The tool does not check or enforce rights; which sounds you use, and how, is up to you.
