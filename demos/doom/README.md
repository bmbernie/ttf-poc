# Doom

<img width="1474" height="999" alt="image" src="https://github.com/user-attachments/assets/ec6062ca-bfd7-4144-b4cb-310016d0784c" />

This is will run the shareware version of Doom as a TTF with **NO** JavaScript.  Yes, it is an abomination.

You will the WAD file for the shareware version: [doom1.wad](https://deb.debian.org/debian/pool/non-free/d/doom-wad-shareware/doom-wad-shareware_1.9.fixed.orig.tar.gz)

Put it in `demos/doom/doom1.wad`

Run commands from the repository root in a Python environment with `requirements-test.txt` installed. 

| Demo | Build or run | Output |
| --- | --- | --- |
| [Hangar Live](live/) | `python -m demos.doom.live.doom_live` | Open `demos/doom/live/doom-live.html` in Chrome |
| [Turn-based Hangar](hangar/) | `python -m demos.doom.hangar.doom_web` | Open `demos/doom/hangar/doom.html` |
| [Native DoomType](native/) | `python -m demos.doom.native.doom` | Windows x64 player |

The native player and the turn-based scene capture require an x64 C compiler. The native player accepts an IWAD path and optional `-file` add-ons. The browser builds target E1M1 (doom1.wad -- shareware version).

## Controls

WASD movement, Q/E turn, mouse1 or F to shoot, and Space to open doors. M pauses on the map. X clears input. F5 to restart.

Run [Debug-Hangar.cmd](live/Debug-Hangar.cmd) for the separate instrumented session. Its local traces are stored under `.doomtype/diagnostics` at the repository root. See [regression testing](../../TESTING.md).

## Magic (Hidden Communication Channel)

We use the browser's text rendering pipeline as a bi directional communication channel.

- **Browser → Font:** Keyboard input changes editable text. CSS passes game state through OpenType font-feature settings.
- **Font processing:** OpenType substitution tables (GSUB) perform lookups and state transitions, encoding results as glyph widths.
- **Font → Browser:** CSS view timelines measure those widths and convert them into numeric CSS variables.
- **Feedback loop:** CSS feeds those variables back into the font on subsequent rendering frames.

Native HTML and SVG events provide additional input signals, including key releases.

**The browser’s layout engine effectively becomes the execution loop, with glyph widths acting as data registers.** No JavaScript is required.
