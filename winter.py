"""Winter Wonderland. Each colour is a glyph, laid over the same origin."""

import ctypes
import os
from base64 import b64encode
from math import cos, sin, tau
from pathlib import Path
from random import Random

os.environ["FREETYPE_PROPERTIES"] = "truetype:interpreter-version=35"
import freetype as ft
from fontTools.fontBuilder import FontBuilder
from fontTools.misc.timeTools import epoch_diff
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables.ttProgram import Program
from PIL import Image, ImageFilter

root = Path(__file__).resolve().parent
sky = "#082e30"
colors = dict(
    F="#15534a",
    T="#0c603d",
    B="#21975a",
    L="#ffed9a",
    R="#ee2440",
    G="#ffc44d",
    W="#fff6da",
    S="#fffdf4",
)
# Keep x drift small on renderers that only hint vertically.
columns = "abcdefghijklmnop"
strips = columns + "qrstuvwxyz012345" + "6789!#$%&()*+,-."


def build_timestamp():
    return int(os.environ.get("SOURCE_DATE_EPOCH", 1767225600)) - epoch_diff


def bitmap_to_image(bmp):
    if not bmp.width or not bmp.rows:
        return Image.new("L", (bmp.width, bmp.rows))
    raw = ctypes.string_at(bmp._FT_Bitmap.buffer, abs(bmp.pitch) * bmp.rows)
    return Image.frombytes("L", (bmp.width, bmp.rows), raw, "raw", "L", bmp.pitch)


def main():
    rng = Random(2026)
    glyphs = {".notdef": TTGlyphPen(None).glyph()}
    pen = TTGlyphPen(None)
    asm = []
    count = 0

    def begin():
        nonlocal pen, asm, count
        pen, asm, count = TTGlyphPen(None), [], 0

    def finish(name):
        glyph = pen.glyph()
        if asm:
            glyph.program = Program()
            glyph.program.fromAssembly(asm)
            assert len(glyph.coordinates) == count
        glyphs[name] = glyph

    def shape(points):
        nonlocal count
        pts = [(round(x), round(450 - y)) for x, y in points]
        pen.moveTo(pts[0])
        for p in pts[1:]:
            pen.lineTo(p)
        pen.closePath()
        count += len(pts)

    def box(x, y, w, h):
        shape([(x, y), (x + w, y), (x + w, y + h), (x, y + h)])

    def star(x, y, r, n=4, ratio=0.32):
        shape(
            [
                (
                    x + sin(i * tau / (2 * n)) * r * (ratio if i % 2 else 1),
                    y - cos(i * tau / (2 * n)) * r * (ratio if i % 2 else 1),
                )
                for i in range(2 * n)
            ]
        )

    def clock():
        # Storage[0] holds the size modulo 32 for 16..175 ppem.
        asm.append("SVTCA[0] PUSH[] 0 MPPEM[] PUSH[] 16 SUB[]")
        for _ in range(4):
            asm.append("DUP[] PUSH[] 32 GTEQ[] IF[] PUSH[] 32 SUB[] EIF[]")
        asm.append("WS[]")

    def move_y(index):
        # Stack top is a design coordinate. Convert to 26.6 pixels at 128 UPM.
        asm.append(f"PUSH[] 2048 MUL[] MPPEM[] MUL[] PUSH[] {index} SWAP[] SCFS[]")

    begin()
    for x in range(0, 815, 27):
        y = rng.randint(230, 351)
        for j in range(3):
            w = (400 - y) * (0.16 + 0.07 * j)
            h = y + j * (400 - y) * 0.26
            shape([(x, h), (x + w, h + (400 - y) * 0.55), (x - w, h + (400 - y) * 0.55)])
    shape([(0, 363), (230, 406), (610, 373), (800, 353), (800, 450), (0, 450)])
    finish("F")

    for layer in "TB":
        begin()
        if layer == "T":
            box(382, 330, 36, 69)
        for i in range(5):
            y, w = 71 + 47 * i, 51 + 24 * i
            h = 100 + 6 * i
            if layer == "B":
                h -= 14
                w -= 10
            shape(
                [
                    (400, y),
                    (400 + w, y + h - 14),
                    (400 + w * 0.56, y + h - 19),
                    (400 + w * 0.64, y + h - 6),
                    (400 + w * 0.18, y + h - 14),
                    (400, y + h),
                    (400 - w * 0.27, y + h - 14),
                    (400 - w * 0.63, y + h - 5),
                    (400 - w * 0.53, y + h - 18),
                    (400 - w, y + h - 14),
                ]
            )
        finish(layer)

    # Four scalloped strands of warm lights on the tree.
    begin()
    for row in range(4):
        width = 35 + row * 23
        for j in range(-width, width + 1, 8):
            h = 146 + 49 * row + 12 * cos(j * 2 / width)
            star(400 + j, h, 2, 4, 1)
    finish("L")

    presents = [
        (273, 359, 59, 43),
        (342, 368, 43, 39),
        (431, 348, 52, 54),
        (487, 372, 47, 34),
    ]
    for layer in "RG":
        begin()
        for i, (x, y, w, h) in enumerate(presents):
            if (i % 2 == 0) == (layer == "R"):
                # Leave a gap in the wrapping so the other glyph's ribbon shows through.
                center = x + w // 2
                for edge, width in [(x, center - 4 - x), (center + 4, x + w - center - 4)]:
                    box(edge, y, width, h)
                    box(edge - (4 if edge == x else 0), y - 3, width + 4, 10)
            else:
                box(x + w // 2 - 4, y - 3, 8, h + 3)
                for d in [-1, 1]:
                    a = x + w // 2
                    shape([(a, y), (a + 17 * d, y - 11), (a + 10 * d, y - 18)])
        for j in range(5):
            for i in range(j + 2):
                if ((i + j) % 2 == 0) == (layer == "R"):
                    star(
                        400 + (i - (j + 1) / 2) * 36,
                        135 + 52 * j + 9 * sin(i * 3 + j),
                        7,
                        7,
                        0.93,
                    )
        if layer == "G":
            star(400, 57, 32, 5, 0.48)
        finish(layer)

    begin()
    star(647, 92, 42, 24, 0.996)
    for x, y, r in [
        (52, 119, 8),
        (177, 87, 13),
        (239, 196, 8),
        (547, 123, 10),
        (710, 206, 13),
        (325, 59, 7),
    ]:
        star(x, y, r)
    shape([(0, 392), (150, 401), (360, 414), (560, 410), (800, 381), (800, 450), (0, 450)])
    finish("W")

    flakes = [
        (rng.randrange(6, 795), rng.randrange(384), rng.choice([2, 2, 3, 4, 5]))
        for _ in range(94)
    ]
    pen_y, pen_r = flakes[0][1:]
    for k in "S" + strips:
        begin()
        asm.append("MPPEM[] PUSH[] 16 GTEQ[] MPPEM[] PUSH[] 176 LT[] AND[] IF[]")
        clock()
        for i, (x, y, r) in enumerate(flakes):
            if k != "S":
                if x // 50 != strips.index(k) % 16:
                    continue
                x = x % 50 - 25
            period = 384 if k == "S" else 128
            if k != "S":
                if y // 128 != strips.index(k) // 16:
                    continue
                y %= 128
            speed = period // 32 * (2 if i % 4 == 0 else 1)
            asm.append(
                f"PUSH[] 1 {period - y} PUSH[] 0 RS[] PUSH[] {speed * 64} MUL[] SUB[]"
            )
            for _ in range(speed * 32 // period):
                asm.append(f"DUP[] PUSH[] 0 LTEQ[] IF[] PUSH[] {period} ADD[] EIF[]")
            asm.append("WS[]")
            for j, dy in enumerate([r, 0, -r, 0]):
                asm.append(f"PUSH[] 1 RS[] PUSH[] {dy + (38 if k == 'S' else 0)} ADD[]")
                if k == "S":
                    move_y(count + j)
                else:
                    # Absolute pixels keep the snowfield the same height as size changes.
                    asm.append(f"PUSH[] 4096 MUL[] PUSH[] {count + j} SWAP[] SCFS[]")
            star(x, y + (28 if k == "S" else 322), r, 2, 1)
        asm.append("EIF[]")
        if not count:
            asm.clear()
        finish(k)

    # Diagnostic bar moves from the bottom to the top whenever hints run.
    begin()
    box(0, 418, 128, 32)
    asm.append("SVTCA[0]")
    for i, h in enumerate([128, 128, 96, 96]):
        asm.append(f"PUSH[] {h}")
        move_y(i)
    finish("P")

    fb = FontBuilder(128, isTTF=True)
    fb.setupGlyphOrder(list(glyphs))
    fb.setupCharacterMap({ord(k): k for k in glyphs if len(k) == 1})
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(
        {k: (128 if k == "P" else 800, getattr(g, "xMin", 0)) for k, g in glyphs.items()}
    )
    fb.setupHorizontalHeader(ascent=128, descent=0)
    fb.setupNameTable(
        dict(
            familyName="Winter Wonderland",
            styleName="Regular",
            fullName="Winter Wonderland",
            psName="WinterWonderland",
            uniqueFontIdentifier="WinterWonderland-1",
        )
    )
    fb.setupOS2(sTypoAscender=128, sTypoDescender=0, usWinAscent=128, usWinDescent=0)
    fb.setupPost()
    fb.setupMaxp()
    m = fb.font["maxp"]
    m.maxStorage, m.maxStackElements, m.maxSizeOfInstructions = (
        2,
        16,
        max(len(g.program.getBytecode()) for g in glyphs.values() if hasattr(g, "program")),
    )
    head = fb.font["head"]
    head.flags |= 4
    head.created = head.modified = build_timestamp()
    path = root / "WinterWonderland.ttf"
    fb.save(path)

    face = ft.Face(str(path))
    flags = ft.FT_LOAD_NO_AUTOHINT | ft.FT_LOAD_PEDANTIC
    for size in [16, 24, 32, 48, 64, 96, 128]:
        face.set_pixel_sizes(size, size)
        face.load_char("P", flags)
        assert face.glyph.outline.points[0][1] == size * 64
        face.load_char("P", ft.FT_LOAD_NO_HINTING)
        assert face.glyph.outline.points[0][1] == size * 16

    # Check every browser glyph against its expected device coordinates.
    for frame in range(32):
        face.set_pixel_sizes(112 + frame, 112 + frame)
        for cell, k in enumerate(strips):
            face.load_char(k, flags)
            expected = []
            for i, (x, y, r) in enumerate(flakes):
                if (y // 128) * 16 + x // 50 != cell:
                    continue
                speed = 8 if i % 4 == 0 else 4
                h = 128 - (y + frame * speed) % 128
                expected.extend((h + d) * 64 for d in (r, 0, -r, 0))
            assert [y for x, y in face.glyph.outline.points] == expected, (
                frame,
                k,
                face.glyph.outline.points,
                expected,
            )

    frames = []
    for i in range(32):
        canvas = Image.new("RGB", (800, 450), sky)
        for k, color in colors.items():
            size = 144 + i if k == "S" else 128
            face.set_pixel_sizes(128, size)
            face.load_char(k, flags)
            slot = face.glyph
            if k == "S":
                assert (
                    abs(
                        slot.outline.points[0][1]
                        - (384 - (pen_y + i * 24) % 384 + 38 + pen_r) * size / 2
                    )
                    <= 1
                )
            slot.render(ft.FT_RENDER_MODE_NORMAL)
            mask = bitmap_to_image(slot.bitmap)
            layer = Image.new("L", (800, round(450 * size / 128)))
            layer.paste(mask, (slot.bitmap_left, layer.height - slot.bitmap_top))
            layer = layer.resize(canvas.size)
            if k in "LGW":
                canvas.paste(
                    color,
                    mask=layer.filter(ImageFilter.GaussianBlur(10)).point(
                        lambda v: v * 0.25
                    ),
                )
            canvas.paste(color, mask=layer)
        frames.append(canvas)
    frames[0].save(
        root / "assets/winter.gif",
        save_all=True,
        append_images=frames[1:],
        duration=100,
        loop=0,
    )
    print("32 frames and 7 probe sizes passed")

    # Package the actual font and the separate reference animation for offline use.
    page = (root / "winter.template.html").read_text(encoding="utf-8")
    # Share the palette between the reference render and live glyphs.
    for layer, color in dict(colors, sky=sky).items():
        page = page.replace("{{" + layer + "}}", color)
    snow_spans = "\n".join(
        f'<span class="snow" style="--x:{(cell % 16) * 50}px;--y:{294 - (cell // 16) * 128}px">&#{ord(k)};</span>'
        for cell, k in enumerate(strips)
    )
    page = page.replace("{{SNOW}}", snow_spans)
    page = page.replace(
        "{{LICENSE}}", (root / "assets/BerkshireSwash-OFL.txt").read_text(encoding="utf-8")
    )
    for token, source in [
        ("{{ICON}}", root / "assets/icon.svg"),
        ("{{FONT}}", path),
        ("{{TITLE_FONT}}", root / "assets/BerkshireSwash-Regular.ttf"),
        ("{{GIF}}", root / "assets/winter.gif"),
    ]:
        assert page.count(token) == 1
        page = page.replace(token, b64encode(source.read_bytes()).decode("ascii"))
    assert "{{" not in page
    (root / "winter.html").write_text(page, encoding="utf-8")


if __name__ == "__main__":
    main()
