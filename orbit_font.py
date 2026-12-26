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
    # Sine in Q12, with extra entries for phase offsets. The VM reads this
    # table at the current size. There are no per-frame point positions.
    return program(
        [f"PUSH[] {i} {round(4096 * sin(tau * i / STEPS))} WS[]" for i in range(256)]
    )


def multiply(a, b):
    # Multiply a 26.6 coordinate by a Q12 coefficient via the VM's 26.6 MUL.
    return f"PUSH[] {a} RS[] PUSH[] {b} RS[] MUL[] PUSH[] 4096 DIV[]"


def projector():
    # CALL 0 consumes a diamond's first index and its unrotated XYZ centre.
    # Cells 256..259 are cos/sin of yaw and pitch. 260..270 are scratch.
    lines = ["PUSH[] 0 FDEF[]"]
    for cell in (263, 262, 261, 260):
        lines.append(f"PUSH[] {cell} SWAP[] WS[]")
    for dest, a, b, c, d, op in [
        (264, 261, 256, 263, 257, "SUB"),  # horizontal
        (265, 261, 257, 263, 256, "ADD"),  # intermediate depth
        (266, 262, 258, 265, 259, "SUB"),  # vertical
        (267, 262, 259, 265, 258, "ADD"),  # rotated depth
    ]:
        lines.append(f"PUSH[] {dest} {multiply(a, b)} {multiply(c, d)} {op}[] WS[]")
    lines.append("PUSH[] 267 DUP[] RS[] PUSH[] 30080 ADD[] WS[]")  # camera 470 px away
    for coord, dest, offset in [(264, 268, WIDTH // 2), (266, 269, HEIGHT // 2)]:
        lines.append(
            f"PUSH[] {dest} {coord} RS[] PUSH[] 30080 MUL[] PUSH[] 267 RS[] DIV[] PUSH[] {offset * 64} ADD[] WS[]"
        )
    lines.append("PUSH[] 270 156 30080 MUL[] PUSH[] 267 RS[] DIV[] WS[]")
    for axis, cell, offsets in [(1, 268, (-1, 0, 1, 0)), (0, 269, (0, 1, 0, -1))]:
        lines.append(f"SVTCA[{axis}]")
        for j, direction in enumerate(offsets):
            lines.append(f"PUSH[] 260 RS[] PUSH[] {j} ADD[] PUSH[] {cell} RS[]")
            if direction:
                lines.append(
                    "PUSH[] 270 RS[] " + ("ADD[]" if direction > 0 else "SUB[]")
                )
            lines.append("SCFS[]")
    return program(lines + ["ENDF[]"])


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


def cloud_glyph(points):
    pen = TTGlyphPen(None)
    lines = ["SVTCA[0] MPPEM[] PUSH[] 128 GTEQ[] MPPEM[] PUSH[] 256 LT[] AND[] IF[]"]
    # For each orientation coefficient, index the sine table using MPPEM.
    for dest, phase in enumerate((32, 0, 32, 0), 256):
        lines.append(f"PUSH[] {dest} MPPEM[] PUSH[] 128 SUB[]")
        if dest >= 258:
            # A sinusoidal pitch excursion of 20/128 of a turn.
            lines.append("RS[] PUSH[] 20 MUL[] PUSH[] 4096 DIV[] PUSH[] 128 ADD[]")
        lines.append(f"PUSH[] {phase} ADD[] RS[] WS[]")
    for i, (x, y, z) in enumerate(points):
        px, py = (
            round(WIDTH / 2 + x * 470 / (470 + z)),
            round(HEIGHT / 2 + y * 470 / (470 + z)),
        )
        contour(pen, [(px - 2, py), (px, py + 2), (px + 2, py), (px, py - 2)])
        lines.append(
            f"PUSH[] {4 * i} {round(64 * x)} {round(64 * y)} {round(64 * z)} 0 CALL[]"
        )
    glyph = pen.glyph()
    glyph.program = program(lines + ["EIF[]"])
    return glyph


def strip(column, face):
    # A vertical slice through a twisting square prism. Cull the two
    # back-facing sides by collapsing their rectangles to zero height.
    pen = TTGlyphPen(None)
    contour(pen, [(0, 44), (0, 90), (13, 90), (13, 44)])
    phase = (column * 2 + 32 * face) % 128
    lines = [
        "SVTCA[0] MPPEM[] PUSH[] 80 GTEQ[] MPPEM[] PUSH[] 144 LT[] AND[] IF[]",
        "PUSH[] 256 MPPEM[] PUSH[] 80 SUB[] DUP[] ADD[] WS[]",
        f"PUSH[] 257 256 RS[] PUSH[] {column} ADD[] RS[] WS[]",
        # Centre line and rotating face angle with a travelling twist.
        "PUSH[] 258 257 RS[] PUSH[] 18 MUL[] PUSH[] 4864 ADD[] WS[]",
        f"PUSH[] 259 256 RS[] PUSH[] {phase} ADD[] PUSH[] 257 RS[] PUSH[] 14 MUL[] PUSH[] 4096 DIV[] ADD[]",
        "DUP[] PUSH[] 0 LT[] IF[] PUSH[] 128 ADD[] EIF[]",
        "DUP[] PUSH[] 128 GTEQ[] IF[] PUSH[] 128 SUB[] EIF[] WS[]",
    ]
    for dest, phase in [(260, 0), (261, 32)]:
        lines.append(
            f"PUSH[] {dest} 259 RS[] PUSH[] {phase} ADD[] RS[] PUSH[] 54 MUL[] PUSH[] 258 RS[] ADD[] WS[]"
        )
    lines.extend(
        [
            "PUSH[] 260 RS[] PUSH[] 261 RS[] GT[] IF[] PUSH[] 261 260 RS[] WS[] EIF[]",
            "PUSH[] 0 260 RS[] SCFS[] PUSH[] 1 261 RS[] SCFS[]",
            "PUSH[] 2 261 RS[] SCFS[] PUSH[] 3 260 RS[] SCFS[] EIF[]",
        ]
    )
    glyph = pen.glyph()
    glyph.program = program(lines)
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
    cmap = {}
    clouds = knot(rings)
    for name, part, code in layers(chunks):
        cloud = clouds[LAYERS.index(name)]
        start = part * len(cloud) // chunks
        end = (part + 1) * len(cloud) // chunks
        key = name if part == 0 else f"{name}{part}"
        cmap[code] = key
        glyphs[key] = cloud_glyph(cloud[start:end])
    for face in range(4):
        for x in range(COLS):
            code = BASE + face * COLS + x
            name = f"strip{face}_{x}"
            cmap[code] = name
            glyphs[name] = strip(x, face)
    fb = FontBuilder(128, isTTF=True)
    fb.setupGlyphOrder(list(glyphs))
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(
        {
            k: (WIDTH if k[0] in LAYERS else 32, getattr(g, "xMin", 0))
            for k, g in glyphs.items()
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
        }
    )
    fb.setupOS2(sTypoAscender=128, sTypoDescender=0, usWinAscent=128, usWinDescent=0)
    fb.setupPost()
    fb.setupMaxp()
    for tag, code in [("prep", prep()), ("fpgm", projector())]:
        fb.font[tag] = newTable(tag)
        fb.font[tag].program = code
    m = fb.font["maxp"]
    m.maxStorage, m.maxStackElements, m.maxFunctionDefs = 271, 24, 1
    m.maxSizeOfInstructions = max(
        len(g.program.getBytecode()) for g in glyphs.values() if hasattr(g, "program")
    )
    head = fb.font["head"]
    head.flags |= 4
    head.created = head.modified = build_timestamp()
    fb.save(path)


if __name__ == "__main__":
    build()
