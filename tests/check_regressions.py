"""Run the repository checks in offline Chrome, with optional local E1M1 data."""

import argparse
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from doom.live.doom_live import WAD, Level, build_level
from tests.hangar_fixture import Arena
from tests.verify_doom_live import (
    verify_browser,
    verify_diagnostics,
    verify_font,
)
from tests.verify_font_state import verify as verify_primitives

SUITES = ("core", "signals", "navigation", "switches", "actions")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wad", action="store_true", help=f"require and test {WAD}")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--suite", choices=SUITES, help="run one suite in isolation")
    selection.add_argument(
        "--quick",
        action="store_true",
        help="omit the longer switch, navigation and action matrices",
    )
    args = parser.parse_args()
    if not __debug__:
        parser.error("Tests need assertions. Disable Python optimization.")
    if args.wad and not WAD.is_file():
        parser.error(f"Missing {WAD}")

    suites = ("core", "signals") if args.quick else SUITES
    if args.suite:
        suites = (args.suite,)
    if "core" in suites:
        subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", ".", "-v"],
            cwd=Path(__file__).resolve().parents[1],
            check=True,
        )
        verify_primitives()
    with TemporaryDirectory() as tmp:
        level = Level(WAD) if args.wad else Arena()
        print("Testing", "local E1M1" if args.wad else "synthetic arena", flush=True)
        build_level(level, Path(tmp))
        page = Path(tmp) / "doom-live.html"
        for suite in suites:
            if suite == "core":
                verify_font(page, level)
                verify_browser(page_path=page)
                verify_diagnostics(page)
            else:
                verify_browser(page_path=page, **{suite: True})


if __name__ == "__main__":
    main()
