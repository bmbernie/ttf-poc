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
    glyph = font["glyf"]["sunset"]
    glyph.program = Program()
    glyph.program.fromBytecode(b"")
    samples = [render(i)[1] for i in range(0, 96, 24)]
    # Convert 26.6 pixels back to design units. Opposite phases cancel.
    base = [(round(x / 32), round((y + opposite) / 64))
            for (x, y), (_, opposite) in zip(samples[0], samples[2])]
    glyph.coordinates[:] = base
    fb = FontBuilder(font=font)
    axes = [("COSI", -1, 0, 1, "Cosine"), ("SINE", -1, 0, 1, "Sine")]
    fb.setupFvar(axes, [])
    variations = []
    for i, sample in enumerate(samples):
        tag = axes[i % 2][0]
        sign = 1 if i < 2 else -1
        support = (0, 1, 1) if sign == 1 else (-1, -1, 0)
        deltas = [(0, round(y / 32) - h) for (_, y), (_, h) in zip(sample, base)]
        variations.append(TupleVariation({tag: support}, deltas + [(0, 0)] * 4))
    fb.setupGvar({".notdef": [], "sunset": variations})
    fb.setupNameTable(
        dict(
            familyName="Phase Coast Web",
            styleName="Regular",
            psName="PhaseCoastWeb-Regular",
            fullName="Phase Coast Web Regular",
            uniqueFontIdentifier="PhaseCoastWeb-Regular-1.0",
        )
    )
    head = font["head"]
    head.created = head.modified = build_timestamp()
    fb.save(root / "PhaseCoastWeb.ttf")

    # Data URLs allow opening index.html directly from disk.
    with (root / "assets/fonts.css").open("w", encoding="utf-8") as out:
        for name in ["PhaseCoast", "PhaseCoastWeb"]:
            data = b64encode((root / (name + ".ttf")).read_bytes()).decode()
            print(f"@font-face{{font-family:{name};src:url(data:font/ttf;base64,{data}) format('truetype')}}", file=out)


if __name__ == "__main__":
    main()
