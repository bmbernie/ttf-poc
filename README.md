# TrueType demos

Experiments in animation and games using TrueType fonts. The HTML demos open locally without JavaScript, a server or font installation. The full DoomType engine uses a Windows player.

## Hangar Live · real-time browser experiment

Put the shareware `doom1.wad` beside [doom_live.py](doom_live.py), install the [Python dependencies](#run-directly-in-python) and run `python doom_live.py`. Open the generated `doom-live.html` in desktop Chrome. The page embeds a WOFF copy of `DoomType-Live.ttf`. Both generated files contain WAD art and stay local. The live build needs no C compiler.

Press **F** twice to take down the first guard. Tap a key for a short action or hold **W + D** to move and turn continuously. Hold the left mouse button on the view to keep firing while you move. Walk across the blue floor and turn right toward the passage. Reach the green exit marker to finish.

| Keys | Action |
| --- | --- |
| W / S or Page Up / Page Down | Walk forward or back |
| A / D | Turn left or right |
| Q / E | Strafe left or right |
| F / left mouse button | Fire at the nearest enemy in your sights |
| Space / R | Open a nearby door when the prompt appears |
| X | Cancel keyboard actions or close the map |
| M | Pause and show the automap. Press X or a movement key to resume |
| F5 | Restart |

Keys light up while their actions are active. A quick letter tap lasts three ticks (about 86 ms at full speed). Walking, turning, strafing and firing can all stay active together.

Hold **W**, turn with **A**, switch to **D**, then let go of **D**. Forward movement continues until you release **W**, even if the keyboard sends no more repeats. You can release the old direction first or press its opposite before letting go. The same handling applies to **W/S** and **Q/E** reversals.

For a separate release signal, hold **Page Up** to walk forward or **Page Down** to back up. Try **Page Up + D**. Release Page Up first to turn in place, or release D first to keep walking straight. Use one Page key at a time. Chrome can take a fraction of a second to finish scrolling after a tap or repeated presses, so these controls can feel slower than W and S.

You can hold **Space** to open a door while moving. Releasing **Space** leaves the movement keys alone. Changing tabs or moving focus away clears the keyboard state, including when you release the keys in another tab.

The page sees the letters you press. For letter releases Chrome provides a shared signal. The game initially assumes the newest action came up. It can revise that choice when a key continues repeating, including after the system's initial repeat delay. An older key released without a surviving repeat, a very quick re-press, or releases that Chrome merges at the same animation time can still leave the wrong action active. **X** clears all keyboard actions.

### How the live loop works

[doom_level.py](doom_level.py) reads the map's BSP, linedefs, textures and things. [doom_live.py](doom_live.py) turns the walls, sprites and HUD into colour glyphs. It builds OpenType substitutions for the clock, commands, turning, counters and a 580 by 360 grid of floor heights and enemy visibility. A blocked cell returns zero. The `sght` feature selects the visibility mask for that same cell.

[The HTML template](doom_live.template.html) uses a glyph at 1,600 px per em to place a one-pixel marker in a hidden scroll container. A view timeline reads the marker position as a number. On the next layout pass that number selects a new OpenType alternate. CSS computes movement, targeting, perspective and state updates around these font lookups. A stepped CSS animation caps the loop at 35 ticks per second. Slow layout can reduce the rate.

An editable inline HTML `summary` receives typed letters. The input font packs the last three letters and a sequence number into its width. **M** and **R** have reserved widths. Space sets the summary's `:active` state and generates a click on release. The page compares the click with key and pointer events to distinguish use from mouse fire. A blur counter catches focus changes even while Chrome suspends layout.

The editor sits in two nested scroll containers. The outer one starts at the bottom and the inner one at the top. Page Up scrolls the outer container and Page Down scrolls the inner one. The control watches which element scrolls and matches its `scrollend` to a pending key release. CSS briefly collapses the extra scroll space to reset both containers. A wheel event alone cannot start movement.

Hidden SVG timing elements measure event order and timing without drawing graphics. Each held action has an order register. Opposite directions replace each other. A counter remembers how many replaced keys still need to come up when several axes change together. A tap within one update gets its own three ticks. After an ambiguous release, the next two presses of the same letter can correct the held order if they arrive within 210 ms of each other. This window measures repeat cadence and does not limit how long you can keep walking.

Four vertical doors block movement and line of fire until raised. Doors stay open while you are near them and close about four seconds after you move away. The nine enemies include the six original medium-difficulty placements, two shotgunners from the harder setting and a guard added to the opening view. They pursue the player within local, level-floor bounds. Visibility uses a two-dimensional grid computed at each enemy's starting position plus a live check against the door panels.

This is a partial E1M1 implementation with simplified weapon, damage, enemy and pickup rules. It has no sound. The browser runs no JavaScript, WebAssembly, native Doom code or TrueType hinting program for the game logic. Use the Windows player below for doomgeneric and other supported WADs.

The player can step up 24 map units and drop from higher open ledges. Solid walls and gaps with less than 56 units of headroom block both directions. The camera catches up to the new floor over several ticks. Collision checks always use the actual floor height.

### Reuse the state machine

[font_state.py](font_state.py) has no dependency on Doom or a WAD. Its Python builders emit a TrueType font and declarative HTML and CSS. [verify_font_state.py](verify_font_state.py) builds a standalone example with a six-event history, a four-state machine and a separate lookup that maps the latest three event bits to eight arbitrary numbers.

- `event_values` assigns numbers to named events. `event_ramp` measures elapsed time. `event_counter` counts up to a limit and resets on another event. `event_window` uses a rotating set of timed pulses to count recent events. `event_phase` cycles through a supplied list of numbers. `event_history` shifts in one bit per event, newest bit first. Use distinct SVG ID prefixes for independent chains.
- `Registers.store` accepts ordered pairs of CSS expressions for a condition and a value. The first active condition writes the value. Otherwise the register holds its previous value. A write can read any register, including itself.
- `Lookup` compiles a rectangular table into two OpenType features. `Registers.mapped` selects a row and column using CSS expressions. By default the previous output selects the column. For example, an event can choose a transition row while the register remembers the current state.
- Each table supports up to 255 rows and 255 columns, with integer outputs from 0 to 1,600. Use separate registers for additional values. A history holds up to ten bits. The live loop uses the same primitives for steering, health, ammunition, pickups and the exit.

### Check the live build

    uv pip install uharfbuzz==0.57.0
    python verify_doom_live.py

The verifier compares the embedded font to the TTF and checks all 208,800 cell pairs with HarfBuzz. For an offline browser test with JavaScript disabled, install Playwright and have desktop Chrome available.

    uv pip install playwright==1.66.1
    python verify_font_state.py
    python verify_doom_live.py --browser
    python verify_doom_live.py --profile
    python verify_doom_live.py --switches --actions --signals --navigation

`--switches` checks the camera through 24 turn reversals and the return to straight walking. It also tests six batched repeats with direction changes, 54 movement and fire combinations including idle, and 108 reversals with only the newest key repeating.

`--actions` enumerates all 355 nonempty press orders with at most one action per axis plus fire. It checks the held mask after each press and each reverse-order release, then checks 36 double taps during holds and four cases where the newest key repeats as the preceding one is released. This longer input test keeps the player active through death or level completion. It does not establish that arbitrary release orders are distinguishable.

`--signals` tests delayed auto-repeat against fresh presses, Space and pointer actions during movement, and fast and slow tab switches where the other tab receives the releases. It also checks six repeat bursts interrupted by a release and a caret displaced one letter from the end. Both cases came from local play sessions.

`--navigation` checks both Page keys with a turn in both press and release orders, closely spaced presses, taps, repeats, wheel input and overlapping direction changes on two or three axes.

[probe_dom.py](probe_dom.py) compares the visible event and CSS changes from releasing W or D first across 24 control types. Use `--trace` to inspect each step of a different interaction. A key name presses the key, a leading minus releases it, and `click` and `blur` trigger pointer and focus changes.

    python probe_dom.py
    python probe_dom.py --control editable-button --trace "w Space d -d -Space -w click blur"

The browser checks cover taps, sustained combinations with and without system repeats, mouse fire, all four doors and combat. They walk the west stairs in both directions at the centre and edge, then check the drop from the landing. They seed individual encounters and the exit in temporary copies of the page. The route from spawn to the exit is checked separately on the collision grid.

`--profile` traces a 4.5-second turn on the west landing in offline Chrome. It reports main-thread frame intervals and the time spent updating styles, laying out elements and painting. Run it separately from other browser tests to compare builds under similar load.

### Capture and replay a control bug

With the live page built and Playwright installed, run [Debug-Hangar.cmd](Debug-Hangar.cmd) on Windows or `python debug_live.py`. This opens a temporary offline Chrome page with a JavaScript observer. The normal page stays script-free.

**Keys** shows the game controls held in the focused editor. **Game** shows the actions read from CSS. If an unexpected or missing action lasts 450 ms during play, the observer saves the preceding 20 seconds of control events and game state. Press **X** to save manually before clearing movement. Close the window to stop recording.

Captures stay in the Git-ignored `.doomtype/diagnostics/` directory. Each JSON file includes the build hash, Chrome version, control timing and sampled registers. During play, `live.json` shows the current status. Delete the trace files when you are finished with them.

While a control is held, the recorder also saves frame gaps of at least 150 ms and movement that leaves the player stationary for 650 ms. These reports include the proposed and accepted positions, floor and camera heights, door blocking, step rejection and the longest frame interval since the last sample. Walking into a wall intentionally can trigger a report. These reports share a 10-second cooldown.

    python verify_doom_live.py --replay latest
    python verify_doom_live.py --replay all
    python verify_doom_live.py --replay .doomtype/diagnostics/trace-example.json
    python verify_doom_live.py --diagnostics
    python -m unittest test_regressions

`latest` selects the newest control mismatch and `all` checks every control mismatch, reporting all failures together. Both skip frame and collision reports. Use a specific filename for manual captures. Replay sends the last control sequence with its recorded timing to offline Chrome with JavaScript disabled. It keeps the player alive and compares the settled actions with the expected controls. It starts from a fresh editor and cannot reproduce a previous caret position or guarantee that Chrome batches the same events together. For example, a W press and D release 4 ms apart can still look like a quick W tap.

`--diagnostics` forces a spurious D in a temporary copy, verifies automatic and manual recording and replays the saved input against the regular build. The WAD-free unit suite checks the page isolation, timing, held keys, focus boundaries and control filtering.

## Hangar · Doom in a browser font

Open `doom.html` in desktop Chrome and press **F** to shoot the first guard. The entire turn-based game travels in that one offline HTML file. Click the scene if the keyboard is inactive. The gold prompt suggests the next action. Uncheck **Hints** to navigate on your own.

| Keys | Action |
| --- | --- |
| W / S | Step forward or back |
| A / D | Turn a quarter turn |
| F | Fire at the guard ahead |
| E | Open a door or activate the exit |
| M | Toggle the automap |
| Backspace / R | Undo one command or restart |

There are eight encounters on a route through E1M1. You can turn freely during a fight. Trying to move, use a door or shoot in the wrong direction while a guard is alive costs 25 points of armour or health. After clearing the first guard, look west from the blue pool for the armour detour. Cleared checkpoints limit backtracking.

### How the browser runs it

The command history is the value of one HTML text input. OpenType contextual substitutions (`GSUB`) walk the text from left to right. Each letter reads the preceding state and becomes a new state glyph. A second pass hides the history. The final state expands to overlapping colour glyphs for the view, enemies, weapon, compass, prompts and HUD. CSS switches stylistic sets for idle poses and hints. Deleting a letter makes the browser shape the shorter history again.

The browser uses the font's layout engine and TrueType outlines. It runs no native Doom code, TrueType hinting program, JavaScript or WebAssembly. At build time, doomgeneric renders the empty scenery in four directions from 31 fixed locations. The builder converts the scenery and WAD sprites into coloured outline layers. This version has discrete movement and simplified combat. For continuous movement, full game rules or different WADs, use the Windows player below.

### Build and check the standalone page

On Windows x64, use the same Python and C++ setup as the native player. Put the shareware `doom1.wad` beside [doom_web.py](doom_web.py). The build uses [DoomType.ttf](DoomType.ttf) for its pinned engine sources. The generated `DoomType-Hangar.ttf` and `doom.html` contain art from the local WAD.

    .\.venv\Scripts\python.exe doom_web.py
    uv pip install uharfbuzz==0.57.0
    .\.venv\Scripts\python.exe verify_doom_web.py

Only the verifier needs uharfbuzz. It checks the embedded WOFF against the TTF and uses HarfBuzz to exercise each reachable state and each command, including the no-op for unassigned letters.

## DoomType

Play classic Doom with [DoomType.ttf](DoomType.ttf) and a compatible IWAD. The Windows x64 player uses the [Python dependencies](#run-directly-in-python) and Visual Studio's **Desktop development with C++** tools. The first launch compiles the C source stored inside the font and caches the player. No network access, .NET or font installation is needed to play.

Double-click [Play-Doom.cmd](Play-Doom.cmd) with `doom1.wad` or a packed `DoomType-Local.ttf` in the project directory. The packed font takes priority. You can also drop a base WAD onto the launcher. Use the arrow keys to navigate the menus and Enter to select. Move with WASD, turn with the left and right arrows, hold Shift to run, fire with Ctrl and use doors or switches with Space. Press Tab for the map and Esc for the menu. The player is silent.

From a PowerShell prompt in the checkout, you can also run

    .\.venv\Scripts\python.exe doom.py doom1.wad --warp 1 1
    .\.venv\Scripts\python.exe doom.py doom2.wad --file example.wad --warp 1
    .\.venv\Scripts\python.exe doom.py doom1.wad --pack DoomType-Local.ttf
    .\.venv\Scripts\python.exe doom.py DoomType-Local.ttf

Use a classic Doom or Doom II IWAD. Add compatible PWADs in load order with `--file`. The shareware game disallows add-ons. Other games' WADs and mods that need newer source ports are outside this version's scope. Saves are under `.doomtype` by IWAD name. Keep packed fonts private if you lack redistribution rights to the data. Git ignores `*.wad` and `DoomType-*.ttf`.

### What runs in TrueType

The player loads five glyphs at 64 ppem using FreeType's native TrueType interpreter. Nine variation axes pass integers to `GETVARIATION`. The bytecode reads tables from the original outline with `GC` and returns answers in moved points with `SCFS`. These programs run during gameplay.

| Glyph | Work done by the font |
| --- | --- |
| D | Scale and wrap texture coordinates down wall, sprite and sky columns. |
| S | Step across floor and ceiling spans using Doom's packed fixed-point coordinates. |
| M | Look up sine and cosine and calculate signed player thrust. |
| R | Advance the gameplay and visual random sequences using Doom's 256-entry table. |
| T | Count down actor and weapon timers and follow edges in the 967-state graph. |

The `DSRC` table is a ZIP of the modified [doomgeneric source](https://github.com/ozkl/doomgeneric/tree/e257a09527062bfb986b6e5e0780839b6cbd5b71) and [GPL license](doom/COPYING). Native C handles the rest, including the game loop, map traversal, collision, action callbacks, pixel lookup, menus, input and display. Packed fonts also contain the unmodified base game data in an `IWAD` table. FreeType reads it directly without extracting a WAD to disk. A normal font viewer cannot run the game.

### Rebuild and verify

    .\.venv\Scripts\python.exe doom_font.py
    .\.venv\Scripts\python.exe verify_doom.py
    .\.venv\Scripts\python.exe doom.py doom1.wad --verify --snapshot hangar.png

The first rebuild fetches the pinned doomgeneric source with Git. It generates the reusable font and its checksum. Repack local fonts after changing the engine or glyphs. The independent glyph tests need no WAD. The headless player test loads a level, moves, turns and fires, checks the glyph results against the C calculations and compares two rendered frames. Use `--warp` to select a different level.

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
