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

Save [winter.html](https://raw.githubusercontent.com/bmbernie/ttf-poc/master/demos/winter_wonderland/winter.html) as an HTML file and open it locally to compare a FreeType reference GIF with live HTML text rendered using [WinterWonderland.ttf](demos/winter_wonderland/WinterWonderland.ttf). The font and GIF are embedded in this single file. The live scene works independently of the GIF. If the scene shows letters or the test squares contain literal P characters, check that your browser allows custom fonts. Try Windows Chromium at 100% zoom and 100% display scaling first.

The tree, sky and gifts are static glyphs. CSS changes only the snow text's font size, stepping from 112 to 143 px. Each snow glyph reads the size with `MPPEM`, calculates the fall and wrap of each flake, and places its points with `SCFS`. The browser version splits the field into 16 columns and three rows so it can use untransformed text with small glyph bounds. The reference uses one full-height snow glyph, so the wrap points differ.

## Phase Coast

A TrueType demo in the letter A. The font contains one scene and a program that deforms it.

![FreeType output with a gradient and glow](demos/phase_coast/assets/coast.gif)

## Run Directly in Python

From this checkout with Python 3.12+, Tk and `uv` (or `venv`/`pip`) installed, run

    uv venv
    uv pip install -r requirements.txt
    .venv/bin/python -m demos.phase_coast.demo        # Windows: .\.venv\Scripts\python.exe -m demos.phase_coast.demo

Space pauses or resumes playback. Esc closes the window. No system font installation is needed.

To rebuild the font and verify the animation, run

    .venv/bin/python -m demos.phase_coast.build
    .venv/bin/python -m demos.phase_coast.demo --export

## How the animation works

The player loads A through FreeType with the native TrueType interpreter. Horizontal size stays at 512 pixels per em. Vertical size steps from 512 through 607, providing a clock via `MPPEM`. Within that range the glyph program pins the stars and sun in place, writes a sine table to storage and calculates both edges of each wave using `RS`, `ADD`, `MUL` and `SCFS`. Outside that range the program leaves the original outline alone.

FreeType rasterizes a grayscale mask. Python applies a fixed gradient and glow, and requests the next size. An ordinary font viewer has no playback clock and may skip hinting entirely.

Export checks the centre wave against a sine calculation at every frame before writing the GIF.

### Phase Coast in the browser

Open [index.html](demos/phase_coast/index.html) directly in a modern browser (supporting CSS `:has()` and trigonometric functions such as `sin()`/`cos()`/`tan()`/`atan2()`). Keep `assets/fonts.css` and `assets/icon.svg` alongside it in the `assets` folder.

Select **Test original TTF** to bypass the variation axes. Browser hinting,
zoom, transforms and display scaling can change or prevent bytecode execution.
For guaranteed native instruction playback use the Python player.

After rebuilding PhaseCoast.ttf, regenerate PhaseCoastWeb.ttf and the embedded
font stylesheet with `.venv/bin/python -m demos.phase_coast.webfont` (or `.\.venv\Scripts\python.exe -m demos.phase_coast.webfont` on Windows).
