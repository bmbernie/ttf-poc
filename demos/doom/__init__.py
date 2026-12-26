"""DoomType demos and their shared local data paths."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent
WAD = ROOT / "doom1.wad"
CACHE = ROOT.parents[1] / ".venv/doom"
SAVES = ROOT.parents[1] / ".doomtype"
