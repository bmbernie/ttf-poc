# TrueType demos

Open the [demo index](index.html) locally to choose a scene. The four animations run without JavaScript, a server or a font installation.

| Demo | Entry point | Rebuild from the repository root |
| --- | --- | --- |
| Phase Coast | [index.html](demos/phase_coast/index.html) | `python -m demos.phase_coast.build` followed by `python -m demos.phase_coast.webfont` |
| Winter Wonderland | [winter.html](demos/winter_wonderland/winter.html) | `python -m demos.winter_wonderland.winter` |
| Orbit Loom | [orbit.html](demos/orbit_loom/orbit.html) | `python -m demos.orbit_loom.orbit_font` followed by `python -m demos.orbit_loom.orbit --export` |
| Afterglow | [afterglow.html](demos/afterglow/afterglow.html) | `python -m demos.afterglow.afterglow` |
| DoomType | [Setup and entry points](demos/doom/README.md) | `python -m demos.doom.live.doom_live` for Hangar Live (requires a local `doom1.wad`) |

## Winter Wonderland

![FreeType rendering of Winter Wonderland](demos/winter_wonderland/assets/winter.gif)

The tree, sky and gifts are static glyphs. CSS changes only the snow text's font size, stepping from 112 to 143 px. Each snow glyph reads the size with `MPPEM`, calculates the fall and wrap of each flake, and places its points with `SCFS`. The browser version splits the field into 16 columns and three rows so it can use untransformed text with small glyph bounds. The reference uses one full-height snow glyph, so the wrap points differ.

## Phase Coast

![FreeType output with a gradient and glow](demos/phase_coast/assets/coast.gif)

A TrueType demo in the letter A. The font contains one scene and a program that deforms it.

The player loads A through FreeType with the native TrueType interpreter. Horizontal size stays at 512 pixels per em. Vertical size steps from 512 through 607, providing a clock via `MPPEM`. Within that range the glyph program pins the stars and sun in place, writes a sine table to storage and calculates both edges of each wave using `RS`, `ADD`, `MUL` and `SCFS`.


## Orbital Loom

## Doom


