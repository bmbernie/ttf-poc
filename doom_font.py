"""Build DoomType from a pinned doomgeneric checkout and TrueType programs."""

import hashlib
import io
import re
import subprocess
import zipfile
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import newTable
from fontTools.ttLib.tables.ttProgram import Program

from build import build_timestamp

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / ".venv/doom"
ENGINE = CACHE / "doomgeneric"
SOURCE = ENGINE / "doomgeneric"
REV = "e257a09527062bfb986b6e5e0780839b6cbd5b71"
UPSTREAM = "https://github.com/ozkl/doomgeneric.git"
FONT = ROOT / "DoomType.ttf"


def program(lines):
    p = Program()
    p.fromAssembly(lines)
    return p


def glyph(points, body, inputs):
    pen = TTGlyphPen(None)
    pen.moveTo(points[0])
    for point in points[1:]:
        pen.lineTo(point)
    pen.closePath()
    g = pen.glyph()
    assert len(g.coordinates) == len(points)
    g.program = program(
        [
            "MPPEM[] PUSH[] 64 EQ[] IF[] GETVARIATION[]",
            *(["POP[]"] * (9 - inputs)),
            *body,
            "EIF[]",
        ]
    )
    return g


# At 64 ppem each design unit is four 26.6 units. The VM reads the
# RNG and sine tables directly from the unhinted coordinates with GC[1].
def random_glyph(table):
    return glyph(
        [(value, i) for i, value in enumerate(table)],
        [
            "PUSH[] 1 ADD[] PUSH[] 0 MAX[] DUP[] PUSH[] 256 GTEQ[] IF[] POP[] PUSH[] 0 EIF[]",
            "DUP[] SVTCA[1] GC[1] PUSH[] 256 DIV[] PUSH[] 0 SWAP[] SCFS[]",
            "SVTCA[0] PUSH[] 0 SWAP[] SCFS[]",
        ],
        1,
    )


def thinker_glyph():
    # The ordering of the state enum and states[] in info.c is significant.
    # A point's x coordinate is its outgoing edge. The timer is an input
    # because actions and skill settings can change it during play.
    header = (SOURCE / "info.h").read_text()
    names = [
        "S_NULL",
        *re.findall(r"S_\w+", header.split("S_NULL,")[1].split("NUMSTATES")[0]),
    ]
    ids = {name: i for i, name in enumerate(names)}
    info = (
        (SOURCE / "info.c").read_text().split("states[NUMSTATES] = {")[1].split("};")[0]
    )
    rows = info.strip().splitlines()
    assert len(ids) == len(rows) == 967
    edges = [(ids[line.split(",")[4]], i) for i, line in enumerate(rows)]
    return glyph(
        edges,
        [
            # t < 0 stays dormant. 0 follows an immediate edge. 1 expires now.
            "DUP[] PUSH[] 0 GT[] IF[] PUSH[] 1 SUB[] EIF[]",
            "SVTCA[0] PUSH[] 0 SWAP[] DUP[] PUSH[] 0 SWAP[] WS[] SCFS[]",
            "SVTCA[1] PUSH[] 0 RS[] PUSH[] 0 EQ[] IF[]",
            f"PUSH[] 0 MAX[] PUSH[] {len(edges) - 1} MIN[] GC[1] PUSH[] 256 DIV[]",
            "ELSE[] POP[] PUSH[] -1 EIF[] PUSH[] 0 SWAP[] SCFS[]",
        ],
        2,
    )


def thrust_glyph(sine):
    # cmd * 2048 * trig >> 16 == floor(cmd * trig / 32).
    # Multiply by 2, then FLOOR on the VM's 26.6 grid for signed rounding.
    body = [
        "PUSH[] 32 MUL[]",  # host supplies 64 * cmd
        "PUSH[] 0 SWAP[] WS[] PUSH[] 0 MAX[] PUSH[] 8191 MIN[] PUSH[] 1 SWAP[] WS[]",
    ]
    for offset, axis in [(2048, 1), (0, 0)]:
        body += [
            f"PUSH[] 0 1 RS[] PUSH[] {offset} ADD[] DUP[]",
            "SVTCA[1] GC[1] PUSH[] 16384 MUL[] SWAP[] SVTCA[0] GC[1] ADD[]",
            f"PUSH[] 0 RS[] MUL[] FLOOR[] PUSH[] 4096 DIV[] SVTCA[{axis}] SCFS[]",
        ]
    return glyph([divmod(v, 256) for v in sine], body, 2)


# CALL 0 emits a texture coordinate in the next point's y coordinate.
# 0 = cursor, 1 = unsigned 7.16 fraction, 2 = step, 3 = wrap period.
PIXEL = [
    "PUSH[] 0 FDEF[]",
    "PUSH[] 0 RS[] PUSH[] 1 RS[] PUSH[] 16384 DIV[] PUSH[] 16384 DIV[] SCFS[]",
    "PUSH[] 0 DUP[] RS[] PUSH[] 1 ADD[] WS[]",
    "PUSH[] 1 DUP[] RS[] PUSH[] 2 RS[] ADD[]",
    "DUP[] PUSH[] 3 RS[] GTEQ[] IF[] PUSH[] 3 RS[] SUB[] EIF[] WS[]",
    "ENDF[]",
]


def column_glyph():
    # GETVARIATION supplies [altLo, altHi, stepLo, stepHi, y-center, count].
    # Reassemble 23-bit fixed-point words from 12 + 11 bits. Higher bits
    # cannot affect a repeating 128-texel column.
    join = "PUSH[] 4096 MUL[] PUSH[] 4096 MUL[] ADD[]"
    return glyph(
        [(i, 0) for i in range(200)],
        [
            "PUSH[] 1 MAX[] PUSH[] 200 MIN[] PUSH[] 4 SWAP[] WS[]",
            "PUSH[] 4096 MUL[] PUSH[] 5 SWAP[] WS[]",
            f"{join} PUSH[] 2 SWAP[] WS[] {join}",
            "PUSH[] 2 RS[] PUSH[] 5 RS[] MUL[] ADD[]",
            "PUSH[] 3 16384 16384 MUL[] DUP[] ADD[] WS[]",
            # Positive and negative starting positions repeat every 2^23.
            "DUP[] PUSH[] 0 LT[] IF[] PUSH[] 3 RS[] PUSH[] 8192 MUL[] ADD[] EIF[]",
            "DUP[] PUSH[] 16384 DIV[] PUSH[] 32767 1 ADD[] DIV[] FLOOR[]",
            "PUSH[] 16384 MUL[] PUSH[] 32767 1 ADD[] MUL[] SUB[] PUSH[] 1 SWAP[] WS[]",
            "SVTCA[0] PUSH[] 0 0 WS[] PUSH[] 4 RS[] PUSH[] 0 LOOPCALL[]",
        ],
        6,
    )


# CALL 1 reproduces Doom's packed 6.10 span stepping, including the
# carry from the low (y) word to the high (x) word.
# Cells 1..4 = x, y, dx, dy. Cell 5 = 65536. Cell 6 = length.
FLAT = [
    "PUSH[] 1 FDEF[]",
    "PUSH[] 0 RS[] PUSH[] 1 RS[] PUSH[] 16384 DIV[] PUSH[] 256 DIV[]",
    "PUSH[] 2 RS[] PUSH[] 1024 DIV[] FLOOR[] ADD[] SCFS[]",
    "PUSH[] 0 DUP[] RS[] PUSH[] 1 ADD[] WS[]",
    "PUSH[] 2 DUP[] RS[] PUSH[] 4 RS[] ADD[]",
    "DUP[] PUSH[] 5 RS[] GTEQ[] IF[] PUSH[] 5 RS[] SUB[]",
    "PUSH[] 1 DUP[] RS[] PUSH[] 1 ADD[] WS[] EIF[] WS[]",
    "PUSH[] 1 DUP[] RS[] PUSH[] 3 RS[] ADD[]",
    "DUP[] PUSH[] 5 RS[] GTEQ[] IF[] PUSH[] 5 RS[] SUB[] EIF[] WS[]",
    "ENDF[]",
]


def span_glyph():
    body = ["PUSH[] 1 MAX[] PUSH[] 320 MIN[] PUSH[] 6 SWAP[] WS[]"]
    for cell in range(4, 0, -1):
        body.append(f"PUSH[] 16384 MUL[] ADD[] PUSH[] {cell} SWAP[] WS[]")
    body += [
        "SVTCA[0] PUSH[] 0 0 WS[] PUSH[] 5 256 16384 MUL[] WS[]",
        "PUSH[] 6 RS[] PUSH[] 1 LOOPCALL[]",
    ]
    return glyph([(i, 0) for i in range(320)], body, 9)


def numbers(path, field):
    src = (SOURCE / path).read_text(encoding="utf-8-sig")
    body = src.split(" " + field + " =", 1)[1].split("{", 1)[1].split("}", 1)[0]
    return [int(n) for n in re.findall(r"-?\d+", body)]


def make_font(payload):
    rng = numbers("m_random.c", "rndtable[256]")
    sine = numbers("tables.c", "finesine[10240]")
    assert len(rng) == 256 and len(sine) == 10240
    glyphs = {
        ".notdef": TTGlyphPen(None).glyph(),
        "D": column_glyph(),
        "S": span_glyph(),
        "M": thrust_glyph(sine),
        "R": random_glyph(rng),
        "T": thinker_glyph(),
    }
    fb = FontBuilder(1024, isTTF=True)
    fb.setupGlyphOrder(list(glyphs))
    fb.setupCharacterMap({ord(k): k for k in "DMRST"})
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(
        {k: (1024, getattr(g, "xMin", 0)) for k, g in glyphs.items()}
    )
    fb.setupHorizontalHeader(ascent=800, descent=-224)
    fb.setupNameTable(
        {
            "familyName": "DoomType",
            "styleName": "Regular",
            "fullName": "DoomType",
            "psName": "DoomType",
            "uniqueFontIdentifier": "DoomType-1",
            "licenseDescription": "GPL-2.0-or-later. See DSRC for source and COPYING.",
        }
    )
    fb.setupOS2(
        sTypoAscender=800, sTypoDescender=-224, usWinAscent=800, usWinDescent=224
    )
    fb.setupPost()
    fb.setupMaxp()
    fb.setupFvar([(f"ARG{i}", -1, 0, 1, f"Argument {i}") for i in range(9)], [])
    fb.setupGvar({k: [] for k in glyphs})
    f = fb.font
    f["fpgm"] = newTable("fpgm")
    f["fpgm"].program = program(PIXEL + FLAT)
    m = f["maxp"]
    m.maxStorage, m.maxStackElements, m.maxFunctionDefs = 7, 24, 2
    m.maxSizeOfInstructions = max(len(glyphs[k].program.getBytecode()) for k in "DMRST")
    f["head"].flags |= 4
    f["head"].created = f["head"].modified = build_timestamp()
    for tag, data in payload.items():
        f[tag] = newTable(tag)
        f[tag].data = data
    fb.save(FONT)


def patch(name, src):
    """Replace specific loops in the pinned engine, keeping the original setup."""
    if name == "m_random.c":
        for index in ("rndindex", "prndindex"):
            old = f"{index} = ({index}+1)&0xff;\n    return rndtable[{index}];"
            assert src.count(old) == 1
            src = src.replace(old, f"return font_roll(&{index}, rndtable);")
    elif name == "d_iwad.c":
        src = src.replace(
            "result = D_FindWADByName(iwadfile);",
            'result = !strncmp(iwadfile, ":font:", 6) ? iwadfile : D_FindWADByName(iwadfile);',
        )
    elif name == "w_file.c":
        # A virtual file backed by FreeType's SFNT reader. Only the bundled
        # IWAD takes this path. External WADs still use doomgeneric's stdio.
        marker = "wad_file_t *W_OpenFile(char *path)\n{"
        src = src.replace(
            marker,
            """
#include <string.h>
static void close_font_wad(wad_file_t *wad) {}
static size_t read_font_wad(wad_file_t *wad, unsigned offset, void *buf, size_t len)
{
    if (offset > wad->length || len > wad->length - offset) return 0;
    return font_wad_read(offset, buf, len);
}
static wad_file_class_t font_io = {NULL, close_font_wad, read_font_wad};
static wad_file_t embedded = {&font_io, NULL, 0};

"""
            + marker
            + """
    if (!strncmp(path, ":font:", 6)) {
        embedded.length = font_wad_size();
        return &embedded;
    }""",
        )
    elif name == "p_mobj.c":
        src = src.replace(
            "state = st->nextstate;",
            "if (!mobj->tics) state = font_tick((int)(st - states), NULL, st->nextstate);",
        )
        start = src.index("mobj->tics--;", src.index("void P_MobjThinker"))
        end = src.index("\n    }", start)
        src = (
            src[:start]
            + """int next = font_tick((int)(mobj->state - states), &mobj->tics, mobj->state->nextstate);
        if (next >= 0 && !P_SetMobjState(mobj, next)) return;"""
            + src[end:]
        )
    elif name == "p_pspr.c":
        src = src.replace(
            "stnum = psp->state->nextstate;",
            "if (!psp->tics) stnum = font_tick((int)(psp->state - states), NULL, psp->state->nextstate);",
        )
        start = src.index("psp->tics--;", src.index("void P_MovePsprites"))
        end = src.index(";", src.index("P_SetPsprite", start)) + 1
        src = (
            src[:start]
            + """int next = font_tick((int)(state - states), &psp->tics, state->nextstate);
                if (next >= 0) P_SetPsprite(player, i, next);"""
            + src[end:]
        )
    elif name == "p_user.c":
        start = src.index("player->mo->momx += FixedMul(move")
        end = src.index("\n}", start)
        src = (
            src[:start]
            + "font_thrust(angle, move, &player->mo->momx, &player->mo->momy, finesine);"
            + src[end:]
        )
    elif name == "r_draw.c":
        for low in (0, 1):
            suffix = "Low" if low else ""
            func = src.index(f"void R_DrawColumn{suffix} (void)")
            start = src.index("fracstep = dc_iscale;", func)
            end = src.index("\n}", start)
            src = (
                src[:start]
                + f"""font_column(dest, dc_colormap, dc_source, dc_texturemid, dc_iscale,
                dc_yl - centery, count + 1, SCREENWIDTH, {low});"""
                + src[end:]
            )
            func = src.index(f"void R_DrawSpan{suffix} (void)")
            start = src.index("\n    do", func)
            end = src.index("\n}", start)
            src = (
                src[:start]
                + f"""
    font_span(dest, ds_colormap, ds_source, position, step, count + 1, {low});"""
                + src[end:]
            )
    else:
        return src
    return '// Modified for DoomType. See glyphs.c.\n#include "glyphs.h"\n' + src


def source_zip():
    project = (SOURCE / "doomgeneric.vcxproj").read_text(encoding="utf-8-sig")
    files = set(re.findall(r'<ClCompile Include="(\w+\.c)"', project))
    files.remove("doomgeneric_win.c")
    files.update(p.name for p in SOURCE.glob("*.h"))
    sources = {
        name: patch(name, (SOURCE / name).read_text(encoding="latin1")).encode("latin1")
        for name in files
    }
    for name in ("glyphs.h", "glyphs.c", "platform.c", "COPYING"):
        sources[name] = (ROOT / "doom" / name).read_bytes().replace(b"\r\n", b"\n")
    sources["UPSTREAM"] = f"{UPSTREAM}\n{REV}\n".encode()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, data in sorted(sources.items()):
            archive.writestr(zipfile.ZipInfo(name), data, zipfile.ZIP_DEFLATED)
    return out.getvalue()


def build():
    if not (ENGINE / ".git").exists():
        subprocess.run(["git", "init", "-q", str(ENGINE)], check=True)

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(ENGINE), *args], text=True
        ).strip()

    if not SOURCE.exists():
        git("fetch", "--depth=1", UPSTREAM, REV)
        git("checkout", "--detach", "FETCH_HEAD")
    if git("rev-parse", "HEAD") != REV or git("status", "--porcelain"):
        raise RuntimeError(f"Expected clean doomgeneric revision {REV} in {ENGINE}")
    make_font({"DSRC": source_zip()})
    digest = hashlib.sha256(FONT.read_bytes()).hexdigest()
    (ROOT / "doom/font.sha256").write_text(digest + "\n")
    print(f"{FONT.name} {FONT.stat().st_size:,} bytes")


if __name__ == "__main__":
    build()
