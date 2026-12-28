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
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


class TestLayout(unittest.TestCase):
    def test_readme_links_previews_and_commands(self):
        for folder in (ROOT, ROOT / "doom", ROOT / "tests"):
            doc = folder / "README.md"
            text = doc.read_text(encoding="utf8")
            for link in re.findall(r"\]\(([^)]+)\)", text):
                if "://" not in link:
                    self.assertTrue((doc.parent / link).exists(), (doc, link))
            for module in re.findall(r"python -m ([\w.]+)", text):
                if module != "pip":
                    path = ROOT.joinpath(*module.split(".")).with_suffix(".py")
                    self.assertTrue(path.is_file(), module)
        readme = (ROOT / "README.md").read_text(encoding="utf8")
        for folder in ("winter_wonderland", "phase_coast", "orbit_loom", "doom"):
            with self.subTest(folder=folder):
                preview = re.search(rf"!\[.*?\]\(({folder}/[^)]+\.gif)\)", readme)
                self.assertIsNotNone(preview)
                with Image.open(ROOT / preview[1]) as gif:
                    self.assertTrue(gif.is_animated)
                    self.assertEqual(gif.info["loop"], 0)

    def test_doom_local_paths(self):
        from doom import CACHE, SAVES, WAD
        from tests.debug_live import LOGS, PAGE

        self.assertEqual(WAD, ROOT / "doom/doom1.wad")
        self.assertEqual(CACHE, ROOT / ".venv/doom")
        self.assertEqual(SAVES, ROOT / ".doomtype")
        self.assertEqual(LOGS, SAVES / "diagnostics")
        self.assertEqual(PAGE, ROOT / "doom/live/doom-live.html")

    def test_catalog_and_offline_assets(self):
        catalog = (ROOT / "index.html").read_text(encoding="utf8")
        pages = re.findall(r'<a href="([^"]+)"', catalog)
        self.assertEqual(
            sorted(ROOT / p for p in pages),
            sorted(
                p
                for p in ROOT.glob("*/*.html")
                if not p.parent.name.startswith(".")
                and not p.name.endswith(".template.html")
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
        from doom.native.doom import FONT, pack, read_font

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
                scene = Path(tmp) / name
                ignore = shutil.ignore_patterns("__pycache__")
                shutil.copytree(ROOT / name, scene, ignore=ignore)
                shutil.copytree(ROOT / "shared", Path(tmp) / "shared", ignore=ignore)
                for file in files:
                    (scene / file).unlink()
                if name == "winter_wonderland":
                    icon = scene / "assets/icon.svg"
                    icon.write_text(
                        icon.read_text(encoding="utf8"), encoding="utf8", newline="\r\n"
                    )
                for command in commands:
                    subprocess.run(
                        [sys.executable, "-m", *f"{name}.{command}".split()],
                        cwd=tmp,
                        env={
                            **os.environ,
                            "SOURCE_DATE_EPOCH": "1767225600",
                            "FREETYPE_PROPERTIES": "truetype:interpreter-version=35",
                        },
                        check=True,
                    )
                for file in files:
                    original = ROOT / name / file
                    rebuilt = scene / file
                    if original.suffix in (".html", ".css"):
                        same = original.read_text(encoding="utf8") == rebuilt.read_text(
                            encoding="utf8"
                        )
                    else:
                        same = original.read_bytes() == rebuilt.read_bytes()
                    self.assertTrue(same, f"Rebuild differs from {original}")
