# TrueType demos

Two experiments in making fonts draw animated scenes. Download the repository and open the HTML files locally. No JavaScript, server or font installation is required.

## Winter Wonderland

![FreeType rendering of Winter Wonderland](assets/winter.gif)

Save [winter.html](https://raw.githubusercontent.com/bmbernie/ttf-poc/master/winter.html) as an HTML file and open it locally to compare a FreeType reference GIF with live HTML text rendered using [WinterWonderland.ttf](WinterWonderland.ttf). The font and GIF are embedded in this single file. The live scene works independently of the GIF. If the scene shows letters or the test squares contain literal P characters, check that your browser allows custom fonts. Try Windows Chromium at 100% zoom and 100% display scaling first.

The tree, sky and gifts are static glyphs. CSS changes only the snow text's font size, stepping from 112 to 143 px over 3.2 seconds. Each snow glyph reads the size with MPPEM, calculates the fall and wrap of each flake, and places its points with SCFS. The browser version splits the field into 16 columns and three rows so it can use untransformed text with small glyph bounds. The reference uses one full-height snow glyph, so the wrap points differ.

The title uses [Berkshire Swash](assets/BerkshireSwash-Regular.ttf) by Brian J. Bonislawsky, embedded under the [SIL Open Font License](assets/BerkshireSwash-OFL.txt).

### Checking native hinting

The P glyph is a control. Its outline puts a bar at the bottom of a square. Its instructions move that bar to the top. The page tests six sizes with three text rendering settings.

In the Windows Chromium 152 preview at device pixel ratio 1, the bars moved to the top. From 112 to 120 px a slow flake fell 32 pixels and a fast one wrapped by 64 pixels. This is a result for that renderer. Other browsers, zoom settings and screen densities may change the effective size, skip instructions or show ordinary scaling. The scene crops horizontally on narrow screens to preserve the pixel grid.

After installing the dependencies below, run `.venv/bin/python winter.py` (or `.\.venv\Scripts\python.exe winter.py` on Windows) to rebuild the font, GIF and standalone page from [winter.template.html](winter.template.html). The script checks every snow cell at all 32 sizes and compares the control glyph with hinting enabled and disabled.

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

The player loads A through FreeType with the native TrueType interpreter. Horizontal size stays at 512 pixels per em. Vertical size steps from 512 through 607, providing a clock via MPPEM. Within that range the glyph program pins the stars and sun in place, writes a sine table to storage and calculates both edges of each wave using RS, ADD, MUL and SCFS. Outside that range the program leaves the original outline alone.

FreeType rasterizes a grayscale mask. Python applies a fixed gradient and glow, and requests the next size. An ordinary font viewer has no playback clock and may skip hinting entirely.

Export checks the centre wave against a sine calculation at every frame, verifies a stationary star and 96 distinct outlines, and checks the unhinted control before writing the GIF.

### Phase Coast in the browser

Open [index.html](index.html) directly in a modern browser (supporting CSS `:has()` and trigonometric functions such as `sin()`/`cos()`/`tan()`/`atan2()`). Keep `assets/fonts.css` and `assets/icon.svg` alongside it in the `assets` folder. No server, JavaScript or font installation is required.

CSS animates the SVG group's font size in 96 steps over 4.8 seconds. The child
text reads its inherited size in em units and applies an inverse scale so the
scene stays framed. The default web font uses two variation axes. Each point
follows a sinusoid, so four quarter-cycle outlines sampled from FreeType are
enough to reconstruct the motion with CSS sine and cosine, up to rounding.

Select **Test original TTF** to bypass the variation axes. Browser hinting,
zoom, transforms and display scaling can change or prevent bytecode execution.
For guaranteed native instruction playback use the Python player.

After rebuilding PhaseCoast.ttf, regenerate PhaseCoastWeb.ttf and the embedded
font stylesheet with `.venv/bin/python webfont.py` (or `.\.venv\Scripts\python.exe webfont.py` on Windows).
