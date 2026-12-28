# TrueType demos

Open the [demo index](index.html) locally to choose a scene. The four animations run without JavaScript, a server or a font installation.

| Demo | Entry point | Rebuild from the repository root |
| --- | --- | --- |
| Phase Coast | [index.html](phase_coast/index.html) | `python -m phase_coast.build` followed by `python -m phase_coast.webfont` |
| Winter Wonderland | [winter.html](winter_wonderland/winter.html) | `python -m winter_wonderland.winter` |
| Orbit Loom | [orbit.html](orbit_loom/orbit.html) | `python -m orbit_loom.orbit_font` followed by `python -m orbit_loom.orbit --export` |
| Afterglow | [afterglow.html](afterglow/afterglow.html) | `python -m afterglow.afterglow` |
| DoomType | [Setup and entry points](doom/README.md) | `python -m doom.live.doom_live` for Hangar Live (requires a local `doom1.wad`) |

## Winter Wonderland

![FreeType rendering of Winter Wonderland](winter_wonderland/assets/winter.gif)

The tree, sky and gifts are static glyphs. CSS changes only the snow text's font size, stepping from 112 to 143 px. Each snow glyph reads the size with `MPPEM`, calculates the fall and wrap of each flake, and places its points with `SCFS`. The browser version splits the field into 16 columns and three rows so it can use untransformed text with small glyph bounds. The reference uses one full-height snow glyph, so the wrap points differ.

## Phase Coast

![FreeType output with a gradient and glow](phase_coast/assets/coast.gif)

A TrueType demo in the letter A. The font contains one scene and a program that deforms it.

The player loads A through FreeType with the native TrueType interpreter. Horizontal size stays at 512 pixels per em. Vertical size steps from 512 through 607, providing a clock via `MPPEM`. Within that range the glyph program pins the stars and sun in place, writes a sine table to storage and calculates both edges of each wave using `RS`, `ADD`, `MUL` and `SCFS`.

## Orbital Loom

![Three colored strands of a trefoil knot rotating in Orbit Loom](orbit_loom/assets/orbit.gif)

The letters A, B and C each draw one color of a trefoil knot. FreeType steps the font’s vertical size from 128 to 255 pixels per em. At each size, the font reads `MPPEM` to pick a rotation angle, turns the points in 3D and projects them onto the screen. Points closer to the viewer grow larger as the knot turns.

## Doom

![Hangar Live moving past the blue pool and turning toward the stairs in E1M1](doom/live/assets/hangar-live.gif)

In Hangar Live, typing a movement key changes the text the browser sends to the font. OpenType substitution tables look up the floor height and what the player can see, then return the results as glyph widths. CSS measures those widths, moves the camera and feeds the new position back into the font for the next frame. The whole loop runs without JavaScript.
