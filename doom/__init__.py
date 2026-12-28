"""DoomType demos and their shared local data paths."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent
WAD = ROOT / "doom1.wad"
CACHE = ROOT.parent / ".venv/doom"
SAVES = ROOT.parent / ".doomtype"
