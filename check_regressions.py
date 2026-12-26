"""Run the repository checks in offline Chrome, with optional local E1M1 data."""

import argparse
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from demos.doom.live.doom_live import WAD, Level, build_level
from demos.doom.live.hangar_fixture import Arena
from demos.doom.live.verify_doom_live import (
    verify_browser,
    verify_diagnostics,
    verify_font,
)
from demos.verify_font_state import verify as verify_primitives


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wad", action="store_true", help=f"require and test {WAD}")
    parser.add_argument(
        "--quick",
        action="store_true",
        help="omit the longer switch, navigation and action matrices",
    )
    args = parser.parse_args()
    if not __debug__:
        parser.error("Tests need assertions. Disable Python optimization.")
    if args.wad and not WAD.is_file():
        parser.error(f"Missing {WAD}")

    subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-v"],
        cwd=Path(__file__).resolve().parent,
        check=True,
    )
    verify_primitives()
    with TemporaryDirectory() as tmp:
        level = Level(WAD) if args.wad else Arena()
        print("Testing", "local E1M1" if args.wad else "synthetic arena", flush=True)
        build_level(level, Path(tmp))
        page = Path(tmp) / "doom-live.html"
        verify_font(page, level)
        verify_browser(page_path=page)
        verify_diagnostics(page)
        verify_browser(page_path=page, signals=True)
        if not args.quick:
            verify_browser(page_path=page, navigation=True)
            verify_browser(page_path=page, switches=True)
            verify_browser(page_path=page, actions=True)


if __name__ == "__main__":
    main()
