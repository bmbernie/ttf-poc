# Regression testing

Use Python 3.13 and installed Google Chrome. In a virtual environment at the repository root, run

```sh
python -m pip install -r tests/requirements.txt
python -m tests.check_regressions
```

On pushes and pull requests, Windows runners execute the five suites independently so that one failure cannot hide another. To reproduce a single job, append `--suite core`, `--suite signals`, `--suite navigation`, `--suite switches` or `--suite actions` to the command above. A missing browser or disabled Python assertions also fail the run.

- Unit tests cover the font programs, diagnostics, native pack loading and demo links. The animation tests rebuild each demo in isolation and compare its shipped assets, ignoring text line endings.
- A generated arena supplies synthetic level data and one-pixel graphics. The check builds the production Live font and HTML in a temporary directory. It verifies the font tables, every height and sight lookup, the route to the exit and the script-free page.
- Offline Chrome tests exercise delayed font loading, the visible spawn, stairs, doors, combat, death, pickups and the exit. Input checks cover 355 press orders, 54 action combinations, reversals, repeats, release orders, focus loss, pointer and page keys. One session plays 24 rapid three-key releases without a reset and checks that movement and firing stop while the clock keeps ticking.
- The diagnostic test enables JavaScript only in a separate recorder copy, injects a known fault and replays the captured input with JavaScript disabled. It uses temporary traces.

For a shorter edit loop, `python -m tests.check_regressions --quick` omits the navigation, switch and action matrices. Run the full suite before pushing. When local [game data](../doom/README.md) is available, run `python -m tests.check_regressions --wad` as well. This requires the real E1M1 level and artwork and leaves the playable build untouched. CI cannot check the original artwork or every machine's keyboard timing.

To replay a captured issue after rebuilding Hangar Live, run `python -m tests.verify_doom_live --replay latest`. Turn a reproducible failure into a small test with explicit expected actions and recovery. Keep personal traces local.
