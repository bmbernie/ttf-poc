"""Packaging regressions for the offline demos."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent
DEMOS = ROOT / "demos"


class TestLayout(unittest.TestCase):
    def test_catalog_and_offline_assets(self):
        catalog = (ROOT / "index.html").read_text(encoding="utf8")
        pages = re.findall(r'<a href="([^"]+)"', catalog)
        self.assertEqual(
            sorted(ROOT / p for p in pages),
            sorted(
                p
                for p in DEMOS.glob("*/*.html")
                if not p.name.endswith(".template.html")
            ),
        )
        for link in pages:
            page = ROOT / link
            html = page.read_text(encoding="utf8")
            self.assertNotIn("{{", html, link)
            self.assertNotRegex(html, r"(?i)<script\b")
            for asset in re.findall(r'(?:href|src)="([^"]+)"', html):
                if asset.startswith(("data:", "#")):
                    continue
                path = (page.parent / asset).resolve()
                self.assertTrue(
                    path.is_relative_to(page.parent) and path.is_file(), path
                )

    def test_native_pack_round_trip(self):
        from demos.doom.native.doom import FONT, pack, read_font

        with tempfile.TemporaryDirectory() as tmp:
            wad = Path(tmp) / "test.wad"
            wad.write_bytes(b"IWAD" + bytes(8))
            packed = Path(tmp) / "local.ttf"
            pack(wad, packed)
            with TTFont(packed) as font:
                self.assertEqual(font.getTableData("IWAD"), wad.read_bytes())
            _, digest, name = read_font(packed)
            self.assertEqual(digest, read_font(FONT)[1])
            self.assertEqual(name, wad.name)

    def test_rebuild_animations_without_other_demo_assets(self):
        # Rebuild each scene in isolation. Missing inputs and stale checked-in
        # outputs must both fail, including when the old layout still exists locally.
        builds = {
            "phase_coast": (
                ("build", "webfont", "demo --export"),
                (
                    "PhaseCoast.ttf",
                    "PhaseCoastWeb.ttf",
                    "assets/fonts.css",
                    "assets/coast.gif",
                ),
            ),
            "winter_wonderland": (
                ("winter",),
                ("WinterWonderland.ttf", "winter.html", "assets/winter.gif"),
            ),
            "orbit_loom": (
                ("orbit_font", "orbit --export"),
                (
                    "OrbitLoom.ttf",
                    "orbit.html",
                    "assets/orbit.gif",
                    "assets/twister.gif",
                ),
            ),
            "afterglow": (("afterglow",), ("Afterglow.ttf", "afterglow.html")),
        }
        for name, (commands, files) in builds.items():
            with self.subTest(demo=name), tempfile.TemporaryDirectory() as tmp:
                demos = Path(tmp) / "demos"
                scene = demos / name
                shutil.copytree(
                    DEMOS / name, scene, ignore=shutil.ignore_patterns("__pycache__")
                )
                for code in ("__init__.py", "common.py", "trefoil.py"):
                    shutil.copyfile(DEMOS / code, demos / code)
                for file in files:
                    (scene / file).unlink()
                if name == "winter_wonderland":
                    icon = scene / "assets/icon.svg"
                    icon.write_text(
                        icon.read_text(encoding="utf8"), encoding="utf8", newline="\r\n"
                    )
                for command in commands:
                    subprocess.run(
                        [sys.executable, "-m", *f"demos.{name}.{command}".split()],
                        cwd=tmp,
                        env={
                            **os.environ,
                            "SOURCE_DATE_EPOCH": "1767225600",
                            "FREETYPE_PROPERTIES": "truetype:interpreter-version=35",
                        },
                        check=True,
                    )
                for file in files:
                    original = DEMOS / name / file
                    rebuilt = scene / file
                    if original.suffix in (".html", ".css"):
                        same = original.read_text(encoding="utf8") == rebuilt.read_text(
                            encoding="utf8"
                        )
                    else:
                        same = original.read_bytes() == rebuilt.read_bytes()
                    self.assertTrue(same, f"Rebuild differs from {original}")
