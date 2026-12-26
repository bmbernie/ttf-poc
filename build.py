import os
from math import acos, cos, hypot, sin, tau
from pathlib import Path
from random import Random

from fontTools.fontBuilder import FontBuilder
from fontTools.misc.timeTools import epoch_diff
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import newTable
from fontTools.ttLib.tables.ttProgram import Program

root = Path(__file__).resolve().parent


def build_timestamp():
    return int(os.environ.get("SOURCE_DATE_EPOCH", 1767225600)) - epoch_diff


def main():
    # 1024 design units at 512 horizontal ppem gives two units per pixel.
    pen = TTGlyphPen(None)
    point = 0

    def polygon(points):
        nonlocal point
        pen.moveTo(points[0])
        for xy in points[1:]:
            pen.lineTo(xy)
        pen.closePath()
        point += len(points)

    rng = Random(31)
    for _ in range(110):
        x, y = rng.randrange(12, 1588), rng.randrange(465, 890)
        if hypot(x - 800, y - 634) > 194:
            r = rng.choice([1, 2, 2, 3, 4])
            polygon([(x - r, y), (x, y + r), (x + r, y), (x, y - r)])

    # Slice a disc into horizontal bands with widening gaps.
    for low, high in [(466, 477), (494, 509), (524, 543), (556, 578),
                      (589, 612), (621, 646), (653, 680), (685, 714), (717, 814)]:
        a, b = [acos((y - 634) / 180) for y in (low, high)]
        arc = [(round(800 + 180 * sin(t)), round(634 + 180 * cos(t)))
               for t in [a + (b - a) * i / 16 for i in range(17)]]
        polygon([(1600 - x, y) for x, y in arc] + [(x, y) for x, y in reversed(arc) if x != 800])

    fixed_count = point

    # Each ribbon has two edges. Store only (amplitude * 2, phase) per vertex pair.
    n = 65
    rows = []
    for row in range(23):
        z = row / 22
        y = round(414 - 382 * z**1.45)
        thickness = round(2 + 5 * z)
        top = []
        pairs = []
        for j in range(n):
            x = j * 25
            u = (x - 800) / 800
            phase = round(96 * (hypot(u * 1.35, z * 1.6) - z * .58 + .12 * sin(5 * u))) % 96
            amplitude = round((34 + 92 * sin(z * 3.1)) * (.68 - .32 * cos(7 * u + 3 * z)))
            pairs.append((amplitude * 2, phase))
            top.append((x, y + round(amplitude * sin(tau * phase / 96))))
        polygon(top + [(x, h - thickness) for x, h in reversed(top)])
        rows.append((y, thickness, pairs))

    # Storage layout:
    #   S[0..95] = round(1024 * sin(tau * (frame + phase) / 96)) (frame-shifted in prep)
    #   S[96]    = 1 when 512 <= vertical MPPEM < 608, else 0
    #   S[97]    = frame during prep; row base y * 32 during glyph wave pass
    #   S[98]    = row thickness * 32
    #   S[99]    = top-edge point index cursor
    #   S[100]   = bottom-edge point index cursor
    #   S[101]   = DIV(32768, MPPEM), used to unscale fixed points back to exact 512 ppem
    pin_one = [
        "DUP[] DUP[] GC[1]",
        "PUSH[] 4 CINDEX[] MUL[] PUSH[] 1 MUL[] ROUND[00] SCFS[]",
        "PUSH[] 1 ADD[]",
    ]

    def wave_chunk(count):
        out = []
        for k in range(count):
            # RS[phase] = sine scaled by 1024. TrueType MUL divides by 64.
            out.append("RS[] MUL[] PUSH[] 97 RS[] ADD[] DUP[]")
            if k == 0:
                out.append("PUSH[] 99 RS[] SWAP[] SCFS[]")
            else:
                out.append(f"PUSH[] 99 RS[] PUSH[] {k} ADD[] SWAP[] SCFS[]")
            out.append("PUSH[] 98 RS[] SUB[]")
            if k == 0:
                out.append("PUSH[] 100 RS[] SWAP[] SCFS[]")
            else:
                out.append(f"PUSH[] 100 RS[] PUSH[] {k} SUB[] SWAP[] SCFS[]")
        out.append(f"PUSH[] 99 DUP[] RS[] PUSH[] {count} ADD[] WS[]")
        out.append(f"PUSH[] 100 DUP[] RS[] PUSH[] {count} SUB[] WS[]")
        return out

    fpgm_asm = [
        # FDEF 0: write S[(angle - S[97]) mod 96] = val; stack: (val, angle)
        "PUSH[] 0 FDEF[]",
        "PUSH[] 97 RS[] SUB[]",
        "DUP[] PUSH[] 0 LT[] IF[] PUSH[] 96 ADD[] EIF[]",
        "SWAP[] WS[]",
        "ENDF[]",
        # FDEF 1: quarter-wave symmetry step; stack: (..., delta, i, val) -> (..., i+1, val+delta)
        "PUSH[] 1 FDEF[]",
        "ROLL[] ADD[]",
        "DUP[] PUSH[] 3 CINDEX[] PUSH[] 0 CALL[]",
        "DUP[] PUSH[] 48 PUSH[] 4 CINDEX[] SUB[] PUSH[] 0 CALL[]",
        "DUP[] NEG[] PUSH[] 48 PUSH[] 4 CINDEX[] ADD[] PUSH[] 0 CALL[]",
        "DUP[] NEG[] PUSH[] 96 PUSH[] 4 CINDEX[] SUB[] PUSH[] 0 CALL[]",
        "SWAP[] PUSH[] 1 ADD[] SWAP[]",
        "ENDF[]",
        # FDEF 2: pin 16 consecutive fixed points using unscaled GC[1]; stack: (inv, p) -> (inv, p+16)
        "PUSH[] 2 FDEF[]",
        *(pin_one * 16),
        "ENDF[]",
        # FDEF 3: place 13 wave vertex pairs (unrolled to stay well below FreeType LOOPCALL caps)
        "PUSH[] 3 FDEF[]",
        *wave_chunk(13),
        "ENDF[]",
        # FDEF 4: place one full wave row (5 * 13 = 65 pairs); stack: (..., thick*32, y*32)
        "PUSH[] 4 FDEF[]",
        "PUSH[] 97 SWAP[] WS[]",
        "PUSH[] 98 SWAP[] WS[]",
        "PUSH[] 100 PUSH[] 99 RS[] PUSH[] 129 ADD[] WS[]",
        "PUSH[] 5 3 LOOPCALL[]",
        "PUSH[] 99 DUP[] RS[] PUSH[] 65 ADD[] WS[]",
        "ENDF[]",
    ]

    # Expand 23 quarter-wave differences into a frame-shifted 96-entry sine table once per size.
    sines = [round(1024 * sin(tau * i / 96)) for i in range(25)]
    deltas = [sines[i] - sines[i - 1] for i in range(1, 24)]
    prep_asm = [
        "SVTCA[0]",
        "PUSH[] 96 PUSH[] 0 WS[]",
        "MPPEM[] PUSH[] 512 SUB[]",
        "DUP[] PUSH[] 0 GTEQ[] PUSH[] 2 CINDEX[] PUSH[] 96 LT[] AND[] IF[]",
        "PUSH[] 96 PUSH[] 1 WS[]",
        "PUSH[] 101 PUSH[] 16384 DUP[] ADD[] MPPEM[] DIV[] WS[]",
        "PUSH[] 97 SWAP[] WS[]",
        "PUSH[] 0 0 0 CALL[]",
        "PUSH[] 1024 24 0 CALL[]",
        "PUSH[] 0 48 0 CALL[]",
        "PUSH[] -1024 72 0 CALL[]",
        "PUSH[] " + " ".join(map(str, reversed(deltas))) + " 1 0 23 1",
        "LOOPCALL[] POP[] POP[]",
        "ELSE[] POP[] EIF[]",
    ]

    # Restrict the program to the player's 96 sizes. Outside, keep the poster.
    q, rem = divmod(fixed_count, 16)
    asm = [
        "PUSH[] 96 RS[] IF[]",
        "SVTCA[0]",
        # At 512 ppem fixed points are already at y * 32; unscale only at 513..607 ppem.
        "MPPEM[] PUSH[] 512 NEQ[] IF[]",
        "PUSH[] 8 SROUND[]",
        f"PUSH[] 101 RS[] PUSH[] 0 {q} 2 LOOPCALL[]",
        *(pin_one * rem),
        "POP[] POP[]",
        "EIF[]",
        f"PUSH[] 99 {fixed_count} WS[]",
    ]
    for y, thickness, pairs in rows:
        flat = []
        for amp2, phase in reversed(pairs):
            flat.extend([amp2, phase])
        flat.append(thickness * 32)
        asm.append("PUSH[] " + " ".join(map(str, flat)))
        asm.append(f"PUSH[] {y * 32}")
        asm.append("PUSH[] 4 CALL[]")
    asm.append("EIF[]")

    glyph = pen.glyph()
    glyph.program = Program()
    glyph.program.fromAssembly(asm)
    fpgm_prog = Program()
    fpgm_prog.fromAssembly(fpgm_asm)
    prep_prog = Program()
    prep_prog.fromAssembly(prep_asm)
    glyf_size = len(glyph.program.getBytecode())
    fpgm_size = len(fpgm_prog.getBytecode())
    prep_size = len(prep_prog.getBytecode())
    total_size = glyf_size + fpgm_size + prep_size
    assert glyf_size < 65536 and point == len(glyph.coordinates)

    fb = FontBuilder(1024, isTTF=True)
    fb.setupGlyphOrder([".notdef", "sunset"])
    fb.setupCharacterMap({65: "sunset"})
    fb.setupGlyf({".notdef": TTGlyphPen(None).glyph(), "sunset": glyph})
    fb.setupHorizontalMetrics({".notdef": (512, 0), "sunset": (1600, 0)})
    fb.setupHorizontalHeader(ascent=900, descent=-124)
    fb.setupNameTable(dict(familyName="Phase Coast", styleName="Regular",
                           psName="PhaseCoast-Regular", fullName="Phase Coast Regular",
                           uniqueFontIdentifier="PhaseCoast-Regular-1.0"), mac=False)
    fb.setupOS2(sTypoAscender=900, sTypoDescender=-124, usWinAscent=900, usWinDescent=124)
    fb.setupPost()
    fb.setupMaxp()
    fpgm = newTable("fpgm")
    fpgm.program = fpgm_prog
    fb.font["fpgm"] = fpgm
    prep = newTable("prep")
    prep.program = prep_prog
    fb.font["prep"] = prep
    gasp = newTable("gasp")
    gasp.version = 1
    gasp.gaspRange = {0xFFFF: 0x000F}
    fb.font["gasp"] = gasp
    m = fb.font["maxp"]
    m.maxStorage = 102
    m.maxFunctionDefs = 5
    m.maxStackElements = 160
    m.maxSizeOfInstructions = max(glyf_size, fpgm_size, prep_size)
    head = fb.font["head"]
    head.flags |= 4
    head.created = head.modified = build_timestamp()
    fb.save(root / "PhaseCoast.ttf")
    print(f"{point} points, {total_size} instruction bytes (fpgm {fpgm_size}, prep {prep_size}, glyf {glyf_size})")


if __name__ == "__main__":
    main()
