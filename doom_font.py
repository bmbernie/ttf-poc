"""Build DoomType from a pinned doomgeneric checkout and TrueType programs."""

import hashlib
import io
import math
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


# At 64 ppem each design unit is four 26.6 units. The VM reads the RNG,
# thinker and sine tables directly from unhinted coordinates with GC[1],
# packing two entries per outline point (x and y) to halve point counts.
def random_glyph(table):
    half = len(table) // 2
    assert len(table) == 256 and half == 128
    return glyph(
        [(table[i], table[i + half]) for i in range(half)],
        [
            "PUSH[] 1 ADD[] PUSH[] 0 MAX[] DUP[] PUSH[] 256 GTEQ[] IF[] POP[] PUSH[] 0 EIF[]",
            "DUP[] DUP[] PUSH[] 128 GTEQ[] IF[] PUSH[] 128 SUB[] SVTCA[0] ELSE[] SVTCA[1] EIF[]",
            "GC[1] PUSH[] 256 DIV[] SVTCA[1] PUSH[] 0 SWAP[] SCFS[]",
            "SVTCA[0] PUSH[] 0 SWAP[] SCFS[]",
        ],
        1,
    )


def thinker_glyph():
    # The ordering of the state enum and states[] in info.c is significant.
    # Two outgoing edges are packed per point (x for 0..483, y for 484..966).
    # The timer is an input because actions and skill settings can change it.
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
    edges = [ids[line.split(",")[4]] for line in rows]
    half = (len(edges) + 1) // 2
    pts = [
        (edges[i], edges[i + half] if i + half < len(edges) else 0)
        for i in range(half)
    ]
    return glyph(
        pts,
        [
            # t < 0 stays dormant. 0 follows an immediate edge. 1 expires now.
            "DUP[] PUSH[] 0 GT[] IF[] PUSH[] 1 SUB[] EIF[]",
            "SVTCA[0] PUSH[] 0 SWAP[] DUP[] PUSH[] 0 SWAP[] WS[] SCFS[]",
            "PUSH[] 0 RS[] PUSH[] 0 EQ[] IF[]",
            f"PUSH[] 0 MAX[] PUSH[] {len(edges) - 1} MIN[]",
            f"DUP[] PUSH[] {half} GTEQ[] IF[] PUSH[] {half} SUB[] SVTCA[0] ELSE[] SVTCA[1] EIF[]",
            "GC[1] PUSH[] 256 DIV[]",
            "ELSE[] POP[] PUSH[] -1 EIF[] SVTCA[1] PUSH[] 0 SWAP[] SCFS[]",
        ],
        2,
    )


Q26 = 1 << 26
_P4 = math.pi / 4
_SIN_COEFFS = [
    round(Q26 * (((-1) ** k) * (_P4 ** (2 * k + 1)) / math.factorial(2 * k + 1)))
    for k in range(4)
]
_COS_COEFFS = [
    round(Q26 * (((-1) ** k) * (_P4 ** (2 * k)) / math.factorial(2 * k)))
    for k in range(5)
]


def _vm_mul(a, b):
    p = a * b
    return (p + 32) // 64 if p >= 0 else -((-p + 32) // 64)


def _vm_div(a, b):
    num = a * 64
    return num // b if (num >= 0) == (b >= 0) else -((-num) // b)


def _poly_exceptions(sine):
    # Compute the exact 1-LSB deviations between the Q26 Horner evaluator
    # (in signed 32-bit TrueType arithmetic) and Doom's 1993 finesine[10240].
    def step(a, u):
        return _vm_div(_vm_mul(a, u), 2048)

    exceptions = []
    for idx, want in enumerate(sine):
        a = idx & 8191
        q = a & 4095
        i = 4095 - q if q >= 2048 else q
        if i < 1024:
            u = 2 * i + 1
            acc = _SIN_COEFFS[3]
            for k in (2, 1, 0):
                acc = _SIN_COEFFS[k] + step(step(acc, u), u)
            v = step(acc, u)
        else:
            u = 4095 - 2 * i
            acc = _COS_COEFFS[4]
            for k in (3, 2, 1, 0):
                acc = _COS_COEFFS[k] + step(step(acc, u), u)
            v = acc
        base = min(65535, _vm_div(v, 65536))
        pred = -base if a >= 4096 else base
        if want != pred:
            exceptions.append((idx, want - pred))
    return exceptions


def _emit_const(slot, v):
    # S[17] = 131072 -> MUL(hi, S[17]) == hi * 2048.
    if v == Q26:
        return f"PUSH[] {slot} 7 RS[] DUP[] ADD[] DUP[] ADD[] DUP[] ADD[] WS[]"
    if -32768 <= v <= 32767:
        return f"PUSH[] {slot} {v} WS[]"
    hi, lo = divmod(v, 2048)
    if lo > 1024:
        hi += 1
        lo -= 2048
    if lo == 0:
        return f"PUSH[] {slot} {hi} 17 RS[] MUL[] WS[]"
    return f"PUSH[] {slot} {hi} 17 RS[] MUL[] PUSH[] {lo} ADD[] WS[]"


def thrust_glyph():
    # Zero-table 2-point glyph: FDEF 4 evaluates Q26 Horner sin/cos in 32-bit
    # fixed-point plus O(1) bucket fixups for Doom's 1993 finesine[10240].
    # cmd * 2048 * trig >> 16 == floor(cmd * trig / 32).
    body = [
        "PUSH[] 32 MUL[]",  # host supplies 64 * cmd
        "PUSH[] 0 SWAP[] WS[] PUSH[] 0 MAX[] PUSH[] 8191 MIN[] PUSH[] 1 SWAP[] WS[]",
        "PUSH[] 0 PUSH[] 1 RS[] PUSH[] 2048 ADD[] PUSH[] 4 CALL[] PUSH[] 0 RS[] MUL[] FLOOR[] PUSH[] 4096 DIV[] SVTCA[1] SCFS[]",
        "PUSH[] 0 PUSH[] 1 RS[] PUSH[] 4 CALL[] PUSH[] 0 RS[] MUL[] FLOOR[] PUSH[] 4096 DIV[] SVTCA[0] SCFS[]",
    ]
    return glyph([(0, 0), (1, 0)], body, 2)


# Storage layout:
#   S[0..4]   = per-glyph cursor / step / scratch (S[2] = step in D, dx+1 in S, idx in M)
#   S[5]      = 65536   (2^16: span wrap & DIV(x, S[5]) == x >> 10)
#   S[6]      = 4194304 (2^22: DIV(frac, S[6]) == frac >> 16)
#   S[7]      = 8388608 (2^23: column wrap period)
#   S[8..11]  = Q26 sin Horner coefficients on [0, pi/4]
#   S[12..16] = Q26 cos Horner coefficients on [0, pi/4]
#   S[17]     = 131072  (2^17: constant builder multiplier)
#   S[18..20] = 16*step (D) / 16*dx, 16*dy, chunk counter (S)
PREP = [
    "PUSH[] 256 16384 MUL[] DUP[] PUSH[] 5 SWAP[] WS[] DUP[] ADD[] PUSH[] 17 SWAP[] WS[]",
    "PUSH[] 16384 16384 MUL[] DUP[] PUSH[] 6 SWAP[] WS[] DUP[] ADD[] PUSH[] 7 SWAP[] WS[]",
    *(_emit_const(8 + i, v) for i, v in enumerate(_SIN_COEFFS)),
    *(_emit_const(12 + i, v) for i, v in enumerate(_COS_COEFFS)),
]


def _col_chunk(n, wrap=True):
    out = []
    for k in range(n):
        p_expr = "PUSH[] 0 RS[]" if k == 0 else f"PUSH[] {k} 0 RS[] ADD[]"
        out.append(f"{p_expr} PUSH[] 2 CINDEX[] PUSH[] 6 RS[] DIV[] SCFS[]")
        if wrap:
            out.append(
                "PUSH[] 2 RS[] ADD[] DUP[] PUSH[] 7 RS[] GTEQ[] IF[] PUSH[] 7 RS[] SUB[] EIF[]"
            )
        else:
            out.append("PUSH[] 2 RS[] ADD[]")
    out.append(f"PUSH[] 0 {n} 0 RS[] ADD[] WS[]")
    return out


def _span_chunk(n, wrap=True):
    out = []
    for k in range(n):
        p_expr = "PUSH[] 0 RS[]" if k == 0 else f"PUSH[] {k} 0 RS[] ADD[]"
        out.append(
            f"{p_expr} PUSH[] 3 CINDEX[] PUSH[] 5 RS[] DIV[] PUSH[] 3 CINDEX[] PUSH[] 1024 DIV[] FLOOR[] ADD[] SCFS[]"
        )
        if wrap:
            out.append(
                "PUSH[] 4 RS[] ADD[] DUP[] PUSH[] 5 RS[] GTEQ[] IF[] PUSH[] 5 RS[] SUB[] SWAP[] PUSH[] 2 RS[] ADD[] ELSE[] SWAP[] PUSH[] 3 RS[] ADD[] EIF[]"
            )
            out.append(
                "DUP[] PUSH[] 5 RS[] GTEQ[] IF[] PUSH[] 5 RS[] SUB[] EIF[] SWAP[]"
            )
        else:
            out.append("PUSH[] 4 RS[] ADD[] SWAP[] PUSH[] 3 RS[] ADD[] SWAP[]")
    out.append(f"PUSH[] 0 {n} 0 RS[] ADD[] WS[]")
    return out


# Dispatch fast/slow paths and exception buckets via CALL (not IF/ELSE) so
# FreeType's SkipCode() never linearly scans untaken instruction blocks.
#   FDEF 0 / 2:   D 16-pixel dispatcher (FDEF 5 wrap / FDEF 6 no-wrap) / 1-pixel tail
#   FDEF 1 / 3:   S 16-pixel dispatcher (FDEF 7 wrap / FDEF 8 no-wrap) / 1-pixel tail
#   FDEF 4:       M exact finesine[idx] (FDEF 9 sin / FDEF 10 cos + FDEF 11..20 fixups)
def build_fpgm(sine):
    st2 = "PUSH[] 2 CINDEX[] MUL[] PUSH[] 2048 DIV[] PUSH[] 2 CINDEX[] MUL[] PUSH[] 2048 DIV[]"
    buckets = [[] for _ in range(10)]
    for idx, diff in _poly_exceptions(sine):
        buckets[idx >> 10].append((idx, diff))
    bucket_fdefs = []
    for bi, items in enumerate(buckets):
        bucket_fdefs.append(f"PUSH[] {11 + bi} FDEF[]")
        for ex_idx, diff in items:
            bucket_fdefs.append(
                f"PUSH[] 2 RS[] PUSH[] {ex_idx} EQ[] IF[] PUSH[] {diff * 4} ADD[] EIF[]"
            )
        bucket_fdefs.append("ENDF[]")
    return [
        "PUSH[] 0 FDEF[] DUP[] PUSH[] 18 RS[] ADD[] PUSH[] 7 RS[] LT[] PUSH[] 5 ADD[] CALL[] ENDF[]",
        "PUSH[] 1 FDEF[] DUP[] PUSH[] 19 RS[] ADD[] PUSH[] 5 RS[] LT[] PUSH[] 3 CINDEX[] PUSH[] 18 RS[] ADD[] PUSH[] 5 RS[] LT[] AND[] PUSH[] 7 ADD[] CALL[] ENDF[]",
        "PUSH[] 2 FDEF[]",
        *_col_chunk(1, wrap=True),
        "ENDF[]",
        "PUSH[] 3 FDEF[]",
        *_span_chunk(1, wrap=True),
        "ENDF[]",
        "PUSH[] 4 FDEF[]",
        "DUP[] PUSH[] 2 SWAP[] WS[]",
        "DUP[] PUSH[] 8192 GTEQ[] IF[] PUSH[] 8192 SUB[] EIF[]",
        "DUP[] PUSH[] 4096 GTEQ[] IF[] PUSH[] 4096 SUB[] PUSH[] 4 1 WS[] ELSE[] PUSH[] 4 0 WS[] EIF[]",
        "DUP[] PUSH[] 2048 GTEQ[] IF[] PUSH[] 4095 SWAP[] SUB[] EIF[]",
        "DUP[] PUSH[] 1024 GTEQ[] PUSH[] 9 ADD[] CALL[]",
        "PUSH[] 5 RS[] DIV[] PUSH[] 5 RS[] PUSH[] 1 SUB[] MIN[] DUP[] ADD[] DUP[] ADD[]",
        "PUSH[] 4 RS[] IF[] NEG[] EIF[]",
        "PUSH[] 2 RS[] PUSH[] 5 RS[] DIV[] PUSH[] 11 ADD[] CALL[]",
        "ENDF[]",
        "PUSH[] 5 FDEF[]",
        *_col_chunk(16, wrap=True),
        "ENDF[]",
        "PUSH[] 6 FDEF[]",
        *_col_chunk(16, wrap=False),
        "ENDF[]",
        "PUSH[] 7 FDEF[]",
        *_span_chunk(16, wrap=True),
        "ENDF[]",
        "PUSH[] 8 FDEF[]",
        *_span_chunk(16, wrap=False),
        "ENDF[]",
        "PUSH[] 9 FDEF[]",
        "DUP[] ADD[] PUSH[] 1 ADD[]",
        f"PUSH[] 11 RS[] {st2} PUSH[] 10 RS[] ADD[] {st2} PUSH[] 9 RS[] ADD[] {st2} PUSH[] 8 RS[] ADD[]",
        "MUL[] PUSH[] 2048 DIV[]",
        "ENDF[]",
        "PUSH[] 10 FDEF[]",
        "DUP[] ADD[] PUSH[] 4095 SWAP[] SUB[]",
        f"PUSH[] 16 RS[] {st2} PUSH[] 15 RS[] ADD[] {st2} PUSH[] 14 RS[] ADD[] {st2} PUSH[] 13 RS[] ADD[] {st2} PUSH[] 12 RS[] ADD[]",
        "SWAP[] POP[]",
        "ENDF[]",
        *bucket_fdefs,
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
            "PUSH[] 4096 MUL[] PUSH[] 1 SWAP[] WS[]",
            f"{join} DUP[] PUSH[] 2 SWAP[] WS[] PUSH[] 1024 MUL[] PUSH[] 18 SWAP[] WS[] {join}",
            "PUSH[] 2 RS[] PUSH[] 1 RS[] MUL[] ADD[]",
            # Positive and negative starting positions repeat every 2^23.
            "DUP[] PUSH[] 0 LT[] IF[] PUSH[] 7 RS[] PUSH[] 8192 MUL[] ADD[] EIF[]",
            "DUP[] PUSH[] 16384 DIV[] PUSH[] 32767 1 ADD[] DIV[] FLOOR[]",
            "PUSH[] 16384 MUL[] PUSH[] 32767 1 ADD[] MUL[] SUB[]",
            "SVTCA[0] PUSH[] 0 0 WS[]",
            # q = count // 16 = DIV(count, 1024), rem = count - q * 16
            "PUSH[] 4 RS[] DUP[] PUSH[] 1024 DIV[] DUP[] PUSH[] 1 SWAP[] WS[] PUSH[] 1024 MUL[] SUB[] PUSH[] 4 SWAP[] WS[]",
            "PUSH[] 1 RS[] DUP[] IF[] PUSH[] 0 LOOPCALL[] ELSE[] POP[] EIF[]",
            "PUSH[] 4 RS[] DUP[] IF[] PUSH[] 2 LOOPCALL[] ELSE[] POP[] EIF[]",
            "POP[]",
        ],
        6,
    )


def span_glyph():
    return glyph(
        [(i, 0) for i in range(320)],
        [
            "PUSH[] 1 MAX[] PUSH[] 320 MIN[] PUSH[] 1 SWAP[] WS[]",
            "PUSH[] 16384 MUL[] ADD[] DUP[] PUSH[] 4 SWAP[] WS[] PUSH[] 1024 MUL[] PUSH[] 19 SWAP[] WS[]",
            "PUSH[] 16384 MUL[] ADD[] DUP[] PUSH[] 3 SWAP[] WS[] DUP[] PUSH[] 1 ADD[] PUSH[] 2 SWAP[] WS[] PUSH[] 1024 MUL[] PUSH[] 18 SWAP[] WS[]",
            "PUSH[] 16384 MUL[] ADD[] PUSH[] 20 SWAP[] WS[]",
            "PUSH[] 16384 MUL[] ADD[] PUSH[] 20 RS[]",
            "SVTCA[0] PUSH[] 0 0 WS[]",
            "PUSH[] 1 RS[] DUP[] PUSH[] 1024 DIV[] DUP[] PUSH[] 20 SWAP[] WS[] PUSH[] 1024 MUL[] SUB[] PUSH[] 1 SWAP[] WS[]",
            "PUSH[] 20 RS[] DUP[] IF[] PUSH[] 1 LOOPCALL[] ELSE[] POP[] EIF[]",
            "PUSH[] 1 RS[] DUP[] IF[] PUSH[] 3 LOOPCALL[] ELSE[] POP[] EIF[]",
            "POP[] POP[]",
        ],
        9,
    )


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
        "M": thrust_glyph(),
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
        },
        mac=False,
    )
    fb.setupOS2(
        sTypoAscender=800, sTypoDescender=-224, usWinAscent=800, usWinDescent=224
    )
    fb.setupPost(keepGlyphNames=False)
    fb.setupMaxp()
    fb.setupFvar([(f"ARG{i}", -1, 0, 1, f"Argument {i}") for i in range(9)], [])
    fb.font["name"].names = [r for r in fb.font["name"].names if r.platformID == 3]
    fb.setupGvar({k: [] for k in glyphs})
    f = fb.font
    fpgm_prog = program(build_fpgm(sine))
    prep_prog = program(PREP)
    f["fpgm"] = newTable("fpgm")
    f["fpgm"].program = fpgm_prog
    f["prep"] = newTable("prep")
    f["prep"].program = prep_prog
    gasp = newTable("gasp")
    gasp.version = 1
    gasp.gaspRange = {0xFFFF: 0x000F}
    f["gasp"] = gasp
    m = f["maxp"]
    m.maxStorage, m.maxStackElements, m.maxFunctionDefs = 21, 96, 21
    m.maxSizeOfInstructions = max(
        len(fpgm_prog.getBytecode()),
        len(prep_prog.getBytecode()),
        *(len(glyphs[k].program.getBytecode()) for k in "DMRST"),
    )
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
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(sources.items()):
            archive.writestr(zipfile.ZipInfo(name), data, zipfile.ZIP_DEFLATED, compresslevel=9)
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
