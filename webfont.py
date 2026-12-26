"""Build browser fonts from the original TrueType VM's quarter-cycle outputs."""
import os
from base64 import b64encode
from fontTools.fontBuilder import FontBuilder
from fontTools.misc.timeTools import epoch_diff
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.ttLib.tables.ttProgram import Program
from demo import render, root


def build_timestamp():
    return int(os.environ.get("SOURCE_DATE_EPOCH", 1767225600)) - epoch_diff


def main():
    font = TTFont(root / "PhaseCoast.ttf", recalcTimestamp=False)
    for tag in ("fpgm", "prep", "cvt ", "gasp"):
        if tag in font:
            del font[tag]
    glyph = font["glyf"]["sunset"]
    glyph.program = Program()
    glyph.program.fromBytecode(b"")
    samples = [render(i)[1] for i in range(0, 96, 24)]
    # Convert 26.6 pixels back to design units. Opposite phases cancel.
    base = [(round(x / 32), round((y + opposite) / 64))
            for (x, y), (_, opposite) in zip(samples[0], samples[2])]
    cos_deltas = [round(y / 32) - h for (_, y), (_, h) in zip(samples[0], base)]
    sin_deltas = [round(y / 32) - h for (_, y), (_, h) in zip(samples[1], base)]
    # Verify exact half-cycle anti-symmetry so two full-span tuples replace four half-span tuples.
    assert [round(y / 32) - h for (_, y), (_, h) in zip(samples[2], base)] == [-d for d in cos_deltas]
    assert [round(y / 32) - h for (_, y), (_, h) in zip(samples[3], base)] == [-d for d in sin_deltas]
    # Place default at (-1, -1) so y(c, s) = (h - dc - ds) + (c+1)/2 * 2*dc + (s+1)/2 * 2*ds = h + c*dc + s*ds.
    glyph.coordinates[:] = [(x, h - dc - ds) for (x, h), dc, ds in zip(base, cos_deltas, sin_deltas)]
    fb = FontBuilder(font=font)
    fb.setupNameTable(
        dict(
            familyName="Phase Coast Web",
            styleName="Regular",
            psName="PhaseCoastWeb-Regular",
            fullName="Phase Coast Web Regular",
            uniqueFontIdentifier="PhaseCoastWeb-Regular-1.0",
        ),
        mac=False,
    )
    axes = [("COSI", -1, -1, 1, "Cosine"), ("SINE", -1, -1, 1, "Sine")]
    fb.setupFvar(axes, [])
    font["name"].names = [r for r in font["name"].names if r.platformID == 3]
    variations = [
        TupleVariation({"COSI": (0, 1, 1)}, [(0, 2 * d) for d in cos_deltas] + [(0, 0)] * 4),
        TupleVariation({"SINE": (0, 1, 1)}, [(0, 2 * d) for d in sin_deltas] + [(0, 0)] * 4),
    ]
    fb.setupGvar({".notdef": [], "sunset": variations})
    fb.setupPost(keepGlyphNames=False)
    m = font["maxp"]
    m.maxStorage = m.maxFunctionDefs = m.maxInstructionDefs = m.maxStackElements = m.maxSizeOfInstructions = 0
    head = font["head"]
    head.flags &= ~4
    head.created = head.modified = build_timestamp()
    fb.save(root / "PhaseCoastWeb.ttf")

    # Data URLs allow opening index.html directly from disk.
    with (root / "assets/fonts.css").open("w", encoding="utf-8", newline="\n") as out:
        for name in ["PhaseCoast", "PhaseCoastWeb"]:
            data = b64encode((root / (name + ".ttf")).read_bytes()).decode()
            print(f"@font-face{{font-family:{name};src:url(data:font/ttf;base64,{data}) format('truetype')}}", file=out)


if __name__ == "__main__":
    main()
