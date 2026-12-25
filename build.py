import os
from math import acos, cos, hypot, sin, tau
from pathlib import Path
from random import Random

from fontTools.fontBuilder import FontBuilder
from fontTools.misc.timeTools import epoch_diff
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables.ttProgram import Program

root = Path(__file__).resolve().parent


def build_timestamp():
    return int(os.environ.get("SOURCE_DATE_EPOCH", 1767225600)) - epoch_diff


def main():
    # 1024 design units at 512 horizontal ppem gives two units per pixel.
    pen = TTGlyphPen(None)
    asm = []
    point = 0

    def push(*numbers):
        asm.append("PUSH[] " + " ".join(map(str, numbers)))

    def polygon(points):
        nonlocal point
        pen.moveTo(points[0])
        for xy in points[1:]:
            pen.lineTo(xy)
        pen.closePath()
        point += len(points)

    # Restrict the program to the player's 96 sizes. Outside, keep the poster.
    asm.extend(["SVTCA[0]", "MPPEM[]", "PUSH[] 512", "GTEQ[]",
                "MPPEM[]", "PUSH[] 608", "LT[]", "AND[]", "IF[]"])
    # Two periods avoid a modulo operation when adding the phase offset.
    for i in range(192):
        push(i, round(1024 * sin(tau * i / 96)))
        asm.append("WS[]")
    asm.extend(["PUSH[] 192", "MPPEM[]", "PUSH[] 512", "SUB[]", "WS[]"])

    def fixed(points):
        for i, (_, y) in enumerate(points):
            push(point + i, y * 32)
            asm.append("SCFS[]")
        polygon(points)

    rng = Random(31)
    for _ in range(110):
        x, y = rng.randrange(12, 1588), rng.randrange(465, 890)
        if hypot(x - 800, y - 634) > 194:
            r = rng.choice([1, 2, 2, 3, 4])
            fixed([(x - r, y), (x, y + r), (x + r, y), (x, y - r)])

    # Slice a disc into horizontal bands with widening gaps.
    for low, high in [(466, 477), (494, 509), (524, 543), (556, 578),
                      (589, 612), (621, 646), (653, 680), (685, 714), (717, 814)]:
        a, b = [acos((y - 634) / 180) for y in (low, high)]
        arc = [(round(800 + 180 * sin(t)), round(634 + 180 * cos(t)))
               for t in [a + (b - a) * i / 16 for i in range(17)]]
        fixed([(1600 - x, y) for x, y in arc] + [(x, y) for x, y in reversed(arc) if x != 800])

    # Each ribbon has two edges. Compute y once per pair of vertices.
    n = 65
    for row in range(23):
        z = row / 22
        y = round(414 - 382 * z**1.45)
        thickness = round(2 + 5 * z)
        top = []
        for j in range(n):
            x = j * 25
            u = (x - 800) / 800
            phase = round(96 * (hypot(u * 1.35, z * 1.6) - z * .58 + .12 * sin(5 * u))) % 96
            amplitude = round((34 + 92 * sin(z * 3.1)) * (.68 - .32 * cos(7 * u + 3 * z)))
            # RS[192] = frame. RS[frame + phase] = sine scaled by 1024.
            # TrueType MUL divides by 64. SCFS consumes 26.6 pixel coordinates.
            push(192)
            asm.append("RS[]")
            push(phase)
            asm.extend(["ADD[]", "RS[]"])
            push(amplitude * 2)
            asm.append("MUL[]")
            push(y * 32)
            asm.extend(["ADD[]", "DUP[]"])
            push(point + j)
            asm.extend(["SWAP[]", "SCFS[]"])
            push(thickness * 32)
            asm.append("SUB[]")
            push(point + 2 * n - 1 - j)
            asm.extend(["SWAP[]", "SCFS[]"])
            top.append((x, y + round(amplitude * sin(tau * phase / 96))))
        polygon(top + [(x, h - thickness) for x, h in reversed(top)])

    asm.append("EIF[]")
    glyph = pen.glyph()
    glyph.program = Program()
    glyph.program.fromAssembly(asm)
    size = len(glyph.program.getBytecode())
    assert size < 65536 and point == len(glyph.coordinates)
    fb = FontBuilder(1024, isTTF=True)
    fb.setupGlyphOrder([".notdef", "sunset"])
    fb.setupCharacterMap({65: "sunset"})
    fb.setupGlyf({".notdef": TTGlyphPen(None).glyph(), "sunset": glyph})
    fb.setupHorizontalMetrics({".notdef": (512, 0), "sunset": (1600, 0)})
    fb.setupHorizontalHeader(ascent=900, descent=-124)
    fb.setupNameTable(dict(familyName="Phase Coast", styleName="Regular",
                           psName="PhaseCoast-Regular", fullName="Phase Coast Regular",
                           uniqueFontIdentifier="PhaseCoast-Regular-1.0"))
    fb.setupOS2(sTypoAscender=900, sTypoDescender=-124, usWinAscent=900, usWinDescent=124)
    fb.setupPost()
    fb.setupMaxp()
    m = fb.font["maxp"]
    m.maxStorage, m.maxStackElements, m.maxSizeOfInstructions = 193, 16, size
    head = fb.font["head"]
    head.flags |= 4
    head.created = head.modified = build_timestamp()
    fb.save(root / "PhaseCoast.ttf")
    print(point, "points,", size, "instruction bytes")


if __name__ == "__main__":
    main()
