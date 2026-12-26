# TrueType demos

Two experiments in making fonts draw animated scenes. Download the repository and open the HTML files locally. No JavaScript, server or font installation is required.

## Winter Wonderland

![FreeType rendering of Winter Wonderland](assets/winter.gif)

Save [winter.html](https://raw.githubusercontent.com/bmbernie/ttf-poc/master/winter.html) as an HTML file and open it locally to compare a FreeType reference GIF with live HTML text rendered using [WinterWonderland.ttf](WinterWonderland.ttf). The font and GIF are embedded in this single file. The live scene works independently of the GIF. If the scene shows letters or the test squares contain literal P characters, check that your browser allows custom fonts. Try Windows Chromium at 100% zoom and 100% display scaling first.

The tree, sky and gifts are static glyphs. CSS changes only the snow text's font size, stepping from 112 to 143 px. Each snow glyph reads the size with `MPPEM`, calculates the fall and wrap of each flake, and places its points with `SCFS`. The browser version splits the field into 16 columns and three rows so it can use untransformed text with small glyph bounds. The reference uses one full-height snow glyph, so the wrap points differ.

## Phase Coast

A TrueType demo in the letter A. The font contains one scene and a program that deforms it.

![FreeType output with a gradient and glow](assets/coast.gif)

## Run Directly in Python

From this checkout with Python 3.12+, Tk and `uv` (or `venv`/`pip`) installed, run

    uv venv
    uv pip install -r requirements.txt
    .venv/bin/python demo.py        # Windows: .\.venv\Scripts\python.exe demo.py

Space pauses or resumes playback. Esc closes the window. No system font installation is needed.

To rebuild the font and verify the animation, run

    .venv/bin/python build.py
    .venv/bin/python demo.py --export

## How the animation works

The player loads A through FreeType with the native TrueType interpreter. Horizontal size stays at 512 pixels per em. Vertical size steps from 512 through 607, providing a clock via `MPPEM`. Within that range the glyph program pins the stars and sun in place, writes a sine table to storage and calculates both edges of each wave using `RS`, `ADD`, `MUL` and `SCFS`. Outside that range the program leaves the original outline alone.

FreeType rasterizes a grayscale mask. Python applies a fixed gradient and glow, and requests the next size. An ordinary font viewer has no playback clock and may skip hinting entirely.

Export checks the centre wave against a sine calculation at every frame before writing the GIF.

### Phase Coast in the browser

Open [index.html](index.html) directly in a modern browser (supporting CSS `:has()` and trigonometric functions such as `sin()`/`cos()`/`tan()`/`atan2()`). Keep `assets/fonts.css` and `assets/icon.svg` alongside it in the `assets` folder. 

Select **Test original TTF** to bypass the variation axes. Browser hinting,
zoom, transforms and display scaling can change or prevent bytecode execution.
For guaranteed native instruction playback use the Python player.

After rebuilding PhaseCoast.ttf, regenerate PhaseCoastWeb.ttf and the embedded
font stylesheet with `.venv/bin/python webfont.py` (or `.\.venv\Scripts\python.exe webfont.py` on Windows).

## Orbit Loom

One [TrueType font](OrbitLoom.ttf) drives two original demoscene effects. Download [orbit.html](https://raw.githubusercontent.com/bmbernie/ttf-poc/master/orbit.html) and open it locally. It embeds the font and a recording of the 3D effect.

![Twisting ribbon rendered by FreeType](assets/twister.gif)

**Twister** runs live in the browser. Four rows of glyphs represent the sides of a square prism. CSS steps the font size from 80 to 143 px. At each of 96 columns, TrueType instructions calculate a twist angle and centre line, project two corners vertically, then collapse any back-facing side. The CSS clock requests 30 steps per second or 60 at double speed. Actual rendering depends on browser hinting, pixel density and zoom. The GIF here shows the FreeType reference.

![Rotating trefoil knot rendered by FreeType](assets/orbit.gif)

**Trefoil** runs live in the Python player. The browser shows a GIF because the effect needs full horizontal and vertical hinting. Python generates a static tube once when building the font. Three glyphs store XYZ coordinates for 1,728 dots. At playback the TrueType VM reads the current size, looks up sine and cosine, rotates each dot in two axes and divides by camera depth to project its position and radius. FreeType rasterizes the three masks. Python supplies the clock, colour and display. The layers have a fixed paint order, so dots at crossings can show through.

With the [Python dependencies](#run-directly-in-python) installed, run these commands from the project directory using the virtual environment's Python.

    python orbit.py                       # live knot, 60 updates/s target
    python orbit.py --dots 3456 --fps 60  # denser temporary font
    python orbit.py --dots 6912 --fps 30  # stress test
    python orbit.py --benchmark           # median and 95th percentile times
    python orbit_font.py                  # rebuild OrbitLoom.ttf
    python orbit.py --verify --export     # check poses and rebuild the GIFs and HTML

Space pauses playback and Esc closes the player. Changing the FPS target also changes the rotation speed. The benchmark runs eight warm-up frames and 128 timed poses per configuration. It measures FreeType alone and then FreeType plus RGB compositing. It excludes window updates, display refresh and browser timing.

## Afterglow · 64K intro

Save [afterglow.html](https://raw.githubusercontent.com/bmbernie/ttf-poc/master/afterglow.html) and open it in a modern browser. This one file contains a silent 48-second loop, controls and a compressed copy of [Afterglow.ttf](Afterglow.ttf). It works offline without JavaScript, WebAssembly, canvas or recorded frames. Use **Auto** for the full sequence, a numbered chapter to loop an effect, or the pause control to freeze playback.

| Time | Scene | How it works |
| --- | --- | --- |
| 0–8 s | Title | The logo, sunset and mountains are custom glyphs. CSS adds chrome lettering, stars and a moving perspective grid. |
| 8–16 s | Trefoil | Three glyphs contain 960 particles. CSS supplies five coefficients of a rotation matrix to the variable font, which projects the points onto the screen. |
| 16–24 s | Helix | A shared TrueType function reads the pixel size and projects two corners of each strip. A sixth variation axis supplies approximate motion if the browser skips hinting. |
| 24–32 s | Tunnel | CSS staggers 20 instances of a single segmented ring glyph along a curved path. |
| 32–40 s | Orca | The font projects two sides of a swimming orca from one set of 3D points. Two variation axes send a wave from the body to the flukes as the orca turns. |
| 40–48 s | Credits | The sunset returns with a masked text scroll. |

The intro needs CSS typed custom properties, trigonometric functions and variable fonts. The ribbon can look different depending on renderer, zoom and display scaling. Seeing it move alone does not establish that hinting ran.

To rebuild and test with the [Python dependencies](#run-directly-in-python), run

    python afterglow.py
    python verify_afterglow.py

The build enforces a 65,536-byte ceiling on both the complete HTML file and the separate uncompressed TTF. The verifier checks the embedded font against the standalone one, tests 4,096 ribbon slices with and without hinting and checks the 3D projection at 48 orientations.
