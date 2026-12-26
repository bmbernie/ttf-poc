"""Orbit Loom: build a 3D point renderer and a vertical-only raster effect in TrueType."""

from math import cos, sin, sqrt, tau
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import newTable
from fontTools.ttLib.tables.ttProgram import Program

from build import build_timestamp

ROOT = Path(__file__).resolve().parent
FONT = ROOT / "OrbitLoom.ttf"
LAYERS = "ABC"
INKS = ("#36ede2", "#9181ff", "#ff5499")
FACES = ("#40f6d9", "#705cff", "#ff457c", "#ffbc59")
STEPS = 128
COLS = 96
BASE = 0xE000
WIDTH, HEIGHT = 768, 448


def program(lines):
    result = Program()
    result.fromAssembly(lines)
    return result


def contour(pen, points):
    pen.moveTo(points[0])
    for p in points[1:]:
        pen.lineTo(p)
    pen.closePath()


def prep():
    # Storage layout:
    #   S[0..255]   = round(4096 * sin(tau * i / 128)) (expanded from 31 quarter-wave deltas)
    #   S[256..257] = cos(yaw), sin(yaw) for 128..255 ppem
    #   S[260]      = point index cursor during cloud glyph execution
    #   S[261]      = 1 when 128 <= vertical MPPEM < 256 (knot active), else 0
    #   S[262]      = 1 when 80 <= vertical MPPEM < 144 (strip active), else 0
    #   S[263]      = (MPPEM - 80) * 2 for strips
    #   S[264]      = 30080 * 64 = 1,925,120 (numerator for single-DIV perspective)
    #   S[265..270] = combined 3x3 rotation matrix rows 1 & 2:
    #                 (-sy*sp, cp, -cy*sp, sy*cp, sp, cy*cp) in Q12
    sines = [round(4096 * sin(tau * i / STEPS)) for i in range(33)]
    deltas = [sines[i] - sines[i - 1] for i in range(1, 32)]
    return program(
        [
            "SVTCA[0]",
            "PUSH[] 261 0 WS[] PUSH[] 262 0 WS[]",
            "MPPEM[] PUSH[] 80 GTEQ[] MPPEM[] PUSH[] 256 LT[] AND[] IF[]",
            "PUSH[] 0 0 WS[] PUSH[] 64 0 WS[] PUSH[] 128 0 WS[] PUSH[] 192 0 WS[]",
            "PUSH[] 32 4096 WS[] PUSH[] 96 -4096 WS[] PUSH[] 160 4096 WS[] PUSH[] 224 -4096 WS[]",
            "PUSH[] "
            + " ".join(map(str, reversed(deltas)))
            + " 1 0 31 3 LOOPCALL[] POP[] POP[]",
            "MPPEM[] PUSH[] 128 GTEQ[] IF[]",
            "PUSH[] 261 1 WS[]",
            "PUSH[] 264 30080 4096 MUL[] WS[]",
            "MPPEM[] PUSH[] 128 SUB[]",
            "PUSH[] 256 PUSH[] 2 CINDEX[] PUSH[] 32 ADD[] RS[] WS[]",
            "DUP[] RS[] DUP[] PUSH[] 257 SWAP[] WS[]",
            "PUSH[] 20 MUL[] PUSH[] 4096 DIV[] PUSH[] 128 ADD[]",
            "PUSH[] 266 PUSH[] 2 CINDEX[] PUSH[] 32 ADD[] RS[] WS[]",
            "PUSH[] 269 SWAP[] RS[] WS[] POP[]",
            "PUSH[] 265 PUSH[] 257 RS[] PUSH[] 269 RS[] MUL[] PUSH[] 1 MUL[] NEG[] WS[]",
            "PUSH[] 267 PUSH[] 256 RS[] PUSH[] 269 RS[] MUL[] PUSH[] 1 MUL[] NEG[] WS[]",
            "PUSH[] 268 PUSH[] 257 RS[] PUSH[] 266 RS[] MUL[] PUSH[] 1 MUL[] WS[]",
            "PUSH[] 270 PUSH[] 256 RS[] PUSH[] 266 RS[] MUL[] PUSH[] 1 MUL[] WS[]",
            "EIF[]",
            "MPPEM[] PUSH[] 144 LT[] IF[]",
            "PUSH[] 262 1 WS[]",
            "PUSH[] 263 MPPEM[] PUSH[] 80 SUB[] DUP[] ADD[] WS[]",
            "EIF[]",
            "EIF[]",
        ]
    )


def _project_one(k):
    # Consume (x, y, z) on stack in 26.6 px, rotate by the combined 3x3 matrix
    # in S[256..257, 265..270], project with a single DIV via S[264], and place
    # diamond points p+4k .. p+4k+3.
    p_load = "PUSH[] 260 RS[]" if k == 0 else f"PUSH[] 260 RS[] PUSH[] {4 * k} ADD[]"
    return [
        "PUSH[] 3 CINDEX[] PUSH[] 256 RS[] MUL[] PUSH[] 2 CINDEX[] PUSH[] 257 RS[] MUL[] SUB[] PUSH[] 1 MUL[]",
        "PUSH[] 4 CINDEX[] PUSH[] 265 RS[] MUL[] PUSH[] 4 CINDEX[] PUSH[] 266 RS[] MUL[] ADD[] PUSH[] 3 CINDEX[] PUSH[] 267 RS[] MUL[] ADD[] PUSH[] 1 MUL[]",
        "PUSH[] 5 MINDEX[] PUSH[] 268 RS[] MUL[] PUSH[] 5 MINDEX[] PUSH[] 269 RS[] MUL[] ADD[] PUSH[] 4 MINDEX[] PUSH[] 270 RS[] MUL[] ADD[] PUSH[] 1 MUL[]",
        "PUSH[] 30080 ADD[] PUSH[] 264 RS[] SWAP[] DIV[]",
        "DUP[] PUSH[] 156 MUL[] PUSH[] 1 MUL[] SWAP[]",
        f"DUP[] PUSH[] 4 MINDEX[] MUL[] PUSH[] 1 MUL[] PUSH[] {HEIGHT // 2 * 64} ADD[] SWAP[]",
        f"PUSH[] 4 MINDEX[] MUL[] PUSH[] 1 MUL[] PUSH[] {WIDTH // 2 * 64} ADD[]",
        f"SVTCA[1] {p_load}",
        "DUP[] PUSH[] 3 CINDEX[] PUSH[] 6 CINDEX[] SUB[] SCFS[]",
        "PUSH[] 1 ADD[] DUP[] PUSH[] 3 CINDEX[] SCFS[]",
        "PUSH[] 1 ADD[] DUP[] PUSH[] 3 CINDEX[] PUSH[] 6 CINDEX[] ADD[] SCFS[]",
        "PUSH[] 1 ADD[] DUP[] PUSH[] 3 CINDEX[] SCFS[]",
        "SWAP[] POP[] SVTCA[0]",
        "DUP[] PUSH[] 3 CINDEX[] PUSH[] 5 CINDEX[] SUB[] SCFS[]",
        "PUSH[] 1 SUB[] DUP[] PUSH[] 3 CINDEX[] SCFS[]",
        "PUSH[] 1 SUB[] DUP[] PUSH[] 3 CINDEX[] PUSH[] 5 CINDEX[] ADD[] SCFS[]",
        "PUSH[] 1 SUB[] SWAP[] SCFS[] POP[]",
    ]


def projector():
    unroll = 8
    return program(
        [
            # FDEF 0: project 8 consecutive dots (straight-line, no LOOPCALL cap)
            "PUSH[] 0 FDEF[]",
            *[line for k in range(unroll) for line in _project_one(k)],
            f"PUSH[] 260 DUP[] RS[] PUSH[] {4 * unroll} ADD[] WS[]",
            "ENDF[]",
            # FDEF 1: vertical-only twisting prism slice; stack: (column, phase)
            "PUSH[] 1 FDEF[]",
            "PUSH[] 262 RS[] IF[] SVTCA[0]",
            "SWAP[] PUSH[] 263 RS[] ADD[] RS[]",
            "DUP[] PUSH[] 18 MUL[] PUSH[] 4864 ADD[]",
            "SWAP[] PUSH[] 14 MUL[] PUSH[] 4096 DIV[]",
            "ROLL[] ADD[] PUSH[] 263 RS[] ADD[]",
            "DUP[] PUSH[] 0 LT[] IF[] PUSH[] 128 ADD[] EIF[]",
            "DUP[] PUSH[] 128 GTEQ[] IF[] PUSH[] 128 SUB[] EIF[]",
            "DUP[] RS[] PUSH[] 54 MUL[] PUSH[] 3 CINDEX[] ADD[]",
            "SWAP[] PUSH[] 32 ADD[] RS[] PUSH[] 54 MUL[] ROLL[] ADD[]",
            "DUP[] PUSH[] 3 CINDEX[] LT[] IF[] POP[] DUP[] EIF[]",
            "PUSH[] 1 PUSH[] 2 CINDEX[] SCFS[]",
            "PUSH[] 2 SWAP[] SCFS[]",
            "PUSH[] 0 PUSH[] 2 CINDEX[] SCFS[]",
            "PUSH[] 3 SWAP[] SCFS[]",
            "ELSE[] POP[] POP[] EIF[] ENDF[]",
            # FDEF 2: project 1 dot (remainder when count % 8 != 0)
            "PUSH[] 2 FDEF[]",
            *_project_one(0),
            "PUSH[] 260 DUP[] RS[] PUSH[] 4 ADD[] WS[]",
            "ENDF[]",
            # FDEF 3: quarter-wave expansion step for 256-entry Q12 sine table
            "PUSH[] 3 FDEF[]",
            "ROLL[] ADD[]",
            "PUSH[] 2 CINDEX[] PUSH[] 2 CINDEX[] WS[]",
            "PUSH[] 64 PUSH[] 3 CINDEX[] SUB[] PUSH[] 2 CINDEX[] WS[]",
            "PUSH[] 64 PUSH[] 3 CINDEX[] ADD[] PUSH[] 2 CINDEX[] NEG[] WS[]",
            "PUSH[] 128 PUSH[] 3 CINDEX[] SUB[] PUSH[] 2 CINDEX[] NEG[] WS[]",
            "PUSH[] 128 PUSH[] 3 CINDEX[] ADD[] PUSH[] 2 CINDEX[] WS[]",
            "PUSH[] 192 PUSH[] 3 CINDEX[] SUB[] PUSH[] 2 CINDEX[] WS[]",
            "PUSH[] 192 PUSH[] 3 CINDEX[] ADD[] PUSH[] 2 CINDEX[] NEG[] WS[]",
            "PUSH[] 256 PUSH[] 3 CINDEX[] SUB[] PUSH[] 2 CINDEX[] NEG[] WS[]",
            "SWAP[] PUSH[] 1 ADD[] SWAP[]",
            "ENDF[]",
        ]
    )


def curve(t):
    return (
        50 * (sin(t) + 2 * sin(2 * t)),
        50 * (cos(t) - 2 * cos(2 * t)),
        -62 * sin(3 * t),
    )


def unit(v):
    length = sqrt(sum(x * x for x in v))
    return [x / length for x in v]


def knot(rings):
    # Sample one static trefoil tube. The radial basis is perpendicular
    # to the tangent, so the cross sections stay round around each bend.
    clouds = [[] for _ in LAYERS]
    for i in range(rings):
        t = tau * i / rings
        x, y, z = curve(t)
        a, b, c = unit([u - v for u, v in zip(curve(t + 0.001), curve(t - 0.001))])
        nx, ny, _ = unit((-b, a, 0))
        for j in range(12):
            angle = tau * j / 12 + 4 * t
            u, v = 28 * cos(angle), 28 * sin(angle)
            clouds[j // 4].append(
                (
                    x + nx * u - c * ny * v,
                    y + ny * u + c * nx * v,
                    z + (a * ny - b * nx) * v,
                )
            )
    return clouds


CLOUD_ANCHORS = [(290, 140), (470, 140), (290, 310), (470, 310)]


def cloud_glyph(glyphs, points):
    # Composite references to four anchored diamonds keep every component offset
    # within signed 8-bit (-128..127) while WE_HAVE_INSTRUCTIONS projects all
    # flattened points at 128..255 ppem.
    pen = TTGlyphPen(glyphs)
    for x, y, z in points:
        px, py = (
            round(WIDTH / 2 + x * 470 / (470 + z)),
            round(HEIGHT / 2 + y * 470 / (470 + z)),
        )
        best = min(
            range(len(CLOUD_ANCHORS)),
            key=lambda i: max(
                abs(px - CLOUD_ANCHORS[i][0]), abs(py - CLOUD_ANCHORS[i][1])
            ),
        )
        ax, ay = CLOUD_ANCHORS[best]
        pen.addComponent(f"d{best}", (1, 0, 0, 1, px - ax, py - ay))
    # Orientation matrix lives in S[256..257, 265..270], computed once per size in prep.
    lines = ["PUSH[] 261 RS[] IF[] PUSH[] 260 0 WS[]"]
    for start in range(0, len(points), 16):
        chunk = points[start : start + 16]
        flat = [
            v
            for x, y, z in reversed(chunk)
            for v in (round(64 * x), round(64 * y), round(64 * z))
        ]
        lines.append("PUSH[] " + " ".join(map(str, flat)))
        q, rem = divmod(len(chunk), 8)
        for _ in range(q):
            lines.append("PUSH[] 0 CALL[]")
        for _ in range(rem):
            lines.append("PUSH[] 2 CALL[]")
    glyph = pen.glyph()
    glyph.program = program(lines + ["EIF[]"])
    return glyph


def strip(glyphs, column, face):
    # A vertical slice through a twisting square prism; geometry shares one base
    # bar via composite reference and logic lives in FDEF 1.
    pen = TTGlyphPen(glyphs)
    pen.addComponent("bar", (1, 0, 0, 1, 0, 0))
    phase = (column * 2 + 32 * face) % 128
    glyph = pen.glyph()
    glyph.program = program([f"PUSH[] {column} {phase} 1 CALL[]"])
    return glyph


def layers(chunks=1):
    for name in LAYERS:
        for part in range(chunks):
            yield (
                name,
                part,
                ord(name) if not part else 0xF000 + LAYERS.index(name) * 256 + part,
            )


def build(path=FONT, rings=144, chunks=1):
    glyphs = {".notdef": TTGlyphPen(None).glyph()}
    for i, (ax, ay) in enumerate(CLOUD_ANCHORS):
        p = TTGlyphPen(None)
        contour(p, [(ax - 2, ay), (ax, ay + 2), (ax + 2, ay), (ax, ay - 2)])
        glyphs[f"d{i}"] = p.glyph()
    bar = TTGlyphPen(None)
    contour(bar, [(0, 44), (0, 90), (13, 90), (13, 44)])
    glyphs["bar"] = bar.glyph()
    cmap = {}
    clouds = knot(rings)
    for name, part, code in layers(chunks):
        cloud = clouds[LAYERS.index(name)]
        start = part * len(cloud) // chunks
        end = (part + 1) * len(cloud) // chunks
        key = name if part == 0 else f"{name}{part}"
        cmap[code] = key
        glyphs[key] = cloud_glyph(glyphs, cloud[start:end])
    for face in range(4):
        for x in range(COLS):
            code = BASE + face * COLS + x
            name = f"strip{face}_{x}"
            cmap[code] = name
            glyphs[name] = strip(glyphs, x, face)
    fb = FontBuilder(128, isTTF=True)
    fb.setupGlyphOrder(list(glyphs))
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    for g in fb.font["glyf"].glyphs.values():
        if not g.isComposite():
            g.recalcBounds(fb.font["glyf"])
    for g in fb.font["glyf"].glyphs.values():
        if g.isComposite():
            g.recalcBounds(fb.font["glyf"])
    fb.setupHorizontalMetrics(
        {
            k: (
                0
                if k in ("bar", "d0", "d1", "d2", "d3")
                else WIDTH
                if k[0] in LAYERS
                else 32,
                getattr(fb.font["glyf"][k], "xMin", 0),
            )
            for k in glyphs
        }
    )
    fb.setupHorizontalHeader(ascent=128, descent=0)
    fb.setupNameTable(
        {
            "familyName": "Orbit Loom",
            "styleName": "Regular",
            "fullName": "Orbit Loom",
            "psName": "OrbitLoom",
            "uniqueFontIdentifier": "OrbitLoom-1",
        },
        mac=False,
    )
    fb.setupOS2(sTypoAscender=128, sTypoDescender=0, usWinAscent=128, usWinDescent=0)
    fb.setupPost(keepGlyphNames=False)
    fb.setupMaxp()
    prep_prog = prep()
    fpgm_prog = projector()
    for tag, code in [("prep", prep_prog), ("fpgm", fpgm_prog)]:
        fb.font[tag] = newTable(tag)
        fb.font[tag].program = code
    gasp = newTable("gasp")
    gasp.version = 1
    gasp.gaspRange = {0xFFFF: 0x000F}
    fb.font["gasp"] = gasp
    m = fb.font["maxp"]
    m.maxStorage, m.maxStackElements, m.maxFunctionDefs = 271, 80, 4
    m.maxSizeOfInstructions = max(
        len(prep_prog.getBytecode()),
        len(fpgm_prog.getBytecode()),
        *(
            len(g.program.getBytecode())
            for g in glyphs.values()
            if hasattr(g, "program")
        ),
    )
    head = fb.font["head"]
    head.flags |= 4
    head.created = head.modified = build_timestamp()
    fb.save(path)


if __name__ == "__main__":
    build()
