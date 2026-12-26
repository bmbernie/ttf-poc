# DoomType

Run commands from the repository root in a Python environment with `requirements-test.txt` installed. Place your own E1M1 IWAD at `demos/doom/doom1.wad`. The WAD, generated browser builds, packed fonts, saves and traces stay local.

| Demo | Build or run | Output |
| --- | --- | --- |
| [Hangar Live](live/) | `python -m demos.doom.live.doom_live` | Open `demos/doom/live/doom-live.html` in Chrome |
| [Turn-based Hangar](hangar/) | `python -m demos.doom.hangar.doom_web` | Open `demos/doom/hangar/doom.html` |
| [Native DoomType](native/) | `python -m demos.doom.native.doom` | Windows x64 player |

The native player and the turn-based scene capture require an x64 C compiler. The native player accepts an IWAD path and optional `-file` add-ons. The browser builds target E1M1. The Windows launchers use the repository's `.venv`.

## Hangar Live controls

W/S or Page Up/Down move, A/D strafe, Q/E turn, F or the mouse fires, and Space opens doors. M pauses on the map. X clears input. Reload to restart.

Chrome can combine several key releases into one anonymous signal. An inferred remaining key expires after one second without another press or repeat. This can briefly continue motion or cut short a genuine hold after a partner key is released. Page Up/Down offer independently tracked movement.

Run [Debug-Hangar.cmd](live/Debug-Hangar.cmd) for the separate instrumented session. Its local traces are stored under `.doomtype/diagnostics` at the repository root. See [regression testing](../../TESTING.md).
