"""Play a classic Doom IWAD with the DoomType TrueType programs."""

import argparse
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import freetype as ft
from fontTools.ttLib import TTFont, newTable
from PIL import Image

ROOT = Path(__file__).resolve().parent
FONT = ROOT / "DoomType.ttf"
LOCAL = ROOT / "DoomType-Local.ttf"
CACHE = ROOT / ".venv/doom"


def toolchain():
    if shutil.which("cl"):
        return os.environ.copy()
    where = (
        Path(os.environ["ProgramFiles(x86)"])
        / "Microsoft Visual Studio/Installer/vswhere.exe"
    )
    if not where.is_file():
        sys.exit("Install Visual Studio Build Tools with Desktop development with C++.")
    vs = subprocess.check_output(
        [
            where,
            "-latest",
            "-products",
            "*",
            "-requires",
            "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
            "-property",
            "installationPath",
        ],
        text=True,
    ).strip()
    if not vs:
        sys.exit("Visual Studio's x64 C compiler is required for the first run.")
    setup = Path(vs) / "VC/Auxiliary/Build/vcvars64.bat"
    settings = subprocess.check_output(
        f'call "{setup}" >nul && set',
        shell=True,
        text=True,
        env=dict(os.environ, PATH=str(where.parent) + os.pathsep + os.environ["PATH"]),
    )
    return dict(
        line.split("=", 1)
        for line in settings.splitlines()
        if "=" in line and not line.startswith("=")
    )


def pack(base, output):
    if output.suffix.lower() != ".ttf":
        sys.exit("Choose a .ttf output file.")
    if output.exists():
        sys.exit(f"Already exists: {output}")
    font = TTFont(FONT, recalcTimestamp=False)
    for tag, data in [("IWAD", base.read_bytes()), ("INAM", base.name.encode())]:
        font[tag] = newTable(tag)
        font[tag].data = data
    font.save(output)
    print(f"Packed {base.name} into {output} ({output.stat().st_size:,} bytes)")


def read_font(path):
    if not path.is_file():
        sys.exit(f"Missing font: {path}")
    data = path.read_bytes()
    font = TTFont(io.BytesIO(data), recalcTimestamp=False)
    name = None
    if "IWAD" in font and "INAM" in font:
        name = font.getTableData("INAM").decode()
        if Path(name).name != name or not name.lower().endswith(".wad"):
            sys.exit("Invalid bundled IWAD name.")
        del font["IWAD"], font["INAM"]
        normalized = io.BytesIO()
        font.save(normalized)
        data = normalized.getvalue()
    # Only compile the known engine and programs. The game data can vary.
    digest = hashlib.sha256(data).hexdigest()
    if digest != (ROOT / "doom/font.sha256").read_text().strip():
        sys.exit("DoomType.ttf does not match the project manifest.")
    return font, digest, name


def compile_player(font, digest):
    directory = CACHE / digest[:16]
    player = directory / "DoomType.exe"
    if player.is_file():
        return player
    directory.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(font.getTableData("DSRC"))) as archive:
        archive.extractall(directory)
        sources = [name for name in archive.namelist() if name.endswith(".c")]
    print("Compiling doomgeneric from DoomType.ttf...", flush=True)
    compile_sources(player, sources)
    return player


def compile_sources(player, sources):
    """Compile an extracted source tree, also used by the browser font builder."""
    flags = [
        "/nologo",
        "/O2",
        "/MT",
        "/MP",
        "/D_CRT_SECURE_NO_WARNINGS",
        "/DDOOMGENERIC_RESX=320",
        "/DDOOMGENERIC_RESY=200",
        f"/DSLOT_OFFSET={ft.FT_FaceRec.glyph.offset}",
        f"/DOUTLINE_OFFSET={ft.FT_GlyphSlotRec.outline.offset}",
        f"/DPOINTS_OFFSET={ft.FT_Outline.points.offset}",
    ]
    env = toolchain()
    compiler = shutil.which("cl", path=env.get("PATH", env.get("Path")))
    if not compiler:
        sys.exit("Could not locate the Visual Studio compiler cl.exe.")
    result = subprocess.run(
        [
            compiler,
            *flags,
            *sources,
            f"/Fe:{player.name}",
            "/link",
            "user32.lib",
            "gdi32.lib",
            "advapi32.lib",
        ],
        check=False,
        cwd=player.parent,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if result.returncode:
        sys.exit(result.stdout.decode(errors="replace"))


def wad(path, kinds):
    path = path.resolve()
    if not path.is_file():
        sys.exit(f"Missing WAD: {path}")
    with path.open("rb") as f:
        if f.read(4) not in kinds:
            sys.exit(f"Expected {' or '.join(k.decode() for k in kinds)}: {path}")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "iwad", type=Path, nargs="?", help="base IWAD or packed DoomType font"
    )
    parser.add_argument(
        "--pack", type=Path, help="create a TTF with this IWAD and exit"
    )
    parser.add_argument(
        "-file",
        "--file",
        type=Path,
        nargs="+",
        default=[],
        help="add-on WADs in load order",
    )
    parser.add_argument(
        "-warp",
        "--warp",
        type=int,
        nargs="+",
        help="episode map, or just map for Doom II",
    )
    parser.add_argument("-skill", "--skill", type=int, choices=range(1, 6))
    parser.add_argument(
        "--verify",
        action="store_true",
        help="exercise gameplay and check the TrueType results",
    )
    parser.add_argument(
        "--snapshot", type=Path, help="also save the verified starting frame as PNG"
    )
    args = parser.parse_args()
    if sys.platform != "win32" or sys.maxsize <= 2**32:
        sys.exit("DoomType uses the Windows x64 doomgeneric backend.")
    base = args.iwad or (
        LOCAL if LOCAL.exists() and not args.pack else ROOT / "doom1.wad"
    )
    if args.pack:
        if args.file or args.warp or args.skill or args.verify or args.snapshot:
            parser.error("--pack only takes a base IWAD")
        pack(wad(base, (b"IWAD",)), args.pack)
        return
    bundled = base.suffix.lower() == ".ttf"
    path = base.resolve() if bundled else FONT
    font, digest, name = read_font(path)
    if bundled and not name:
        sys.exit("This font has no IWAD. Pass a .wad file instead.")
    iwad = ":font:\\" + name if name else str(wad(base, (b"IWAD",)))
    options = ["-iwad", iwad, "-nogui", "-nosound"]
    if args.file:
        options.extend(["-file", *(str(wad(p, (b"PWAD", b"IWAD"))) for p in args.file)])
    if args.skill:
        options.extend(["-skill", str(args.skill)])
    verify = args.verify or args.snapshot is not None
    if args.warp or verify:
        warp = args.warp or [1, 1]
        if len(warp) > 2 or min(warp) < 1:
            parser.error("use --warp EPISODE MAP or --warp MAP")
        options.extend(["-warp", *map(str, warp)])
    player = compile_player(font, digest)
    command = [
        player,
        path,
        ft.raw._lib._name,
        "verify" if verify else "play",
        *options,
    ]
    env = dict(os.environ, FREETYPE_PROPERTIES="truetype:interpreter-version=35")
    if verify:
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(command, cwd=tmp, env=env, check=False, timeout=60)
            if result.returncode:
                sys.exit("DoomType verification failed.")
            frames = [
                (Path(tmp) / name).read_bytes()
                for name in ("start.bgra", "action.bgra")
            ]
            assert frames[0] != frames[1] and all(len(set(b)) > 20 for b in frames)
            if args.snapshot:
                Image.frombytes("RGB", (320, 200), frames[0], "raw", "BGRX").save(
                    args.snapshot
                )
    else:
        saved = ROOT / ".doomtype" / Path(name or base).stem
        saved.mkdir(exist_ok=True, parents=True)
        sys.exit(subprocess.call(command, cwd=saved, env=env))


if __name__ == "__main__":
    main()
