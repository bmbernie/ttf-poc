"""Winter Wonderland. Each colour is a glyph, laid over the same origin."""

import ctypes
import os
from base64 import b64encode
from math import cos, sin, tau
from pathlib import Path
from random import Random

os.environ.setdefault("FREETYPE_PROPERTIES", "truetype:interpreter-version=35")
import freetype as ft
from fontTools.fontBuilder import FontBuilder
from fontTools.misc.timeTools import epoch_diff
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import newTable
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent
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

    # Four scalloped strands of warm lights on the tree (deduplicated via composite glyph).
    light_shapes = {}
    light_components = []
    for row in range(4):
        width = 35 + row * 23
        for j in range(-width, width + 1, 8):
            h = 146 + 49 * row + 12 * cos(j * 2 / width)
            pts = [
                (
                    round(400 + j + sin(i * tau / 8) * 2),
                    round(450 - (h - cos(i * tau / 8) * 2)),
                )
                for i in range(8)
            ]
            x0, y0 = pts[0]
            rel = tuple((px - x0, py - y0) for px, py in pts)
            cname = light_shapes.get(rel)
            if cname is None:
                cname = f"_l{len(light_shapes)}"
                light_shapes[rel] = cname
                cp = TTGlyphPen(None)
                cp.moveTo(rel[0])
                for p in rel[1:]:
                    cp.lineTo(p)
                cp.closePath()
                glyphs[cname] = cp.glyph()
            comp = GlyphComponent()
            comp.glyphName = cname
            comp.x, comp.y = x0, y0
            comp.flags = 0x0002  # ARGS_ARE_XY_VALUES
            light_components.append(comp)
    lights_glyph = Glyph()
    lights_glyph.numberOfContours = -1
    lights_glyph.components = light_components
    glyphs["L"] = lights_glyph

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

    # Storage layout:
    #   S[0] = (MPPEM - 16) % 32 for 16..175 ppem
    #   S[1] = 1 when 16 <= MPPEM < 176, else 0
    #   S[2..5] = frame * (4, 8, 12, 24) precomputed once per size in prep
    #   S[6] = point cursor during snow glyph execution
    prep_asm = [
        "SVTCA[0]",
        "PUSH[] 1 0 WS[]",
        "MPPEM[] PUSH[] 16 SUB[]",
        "DUP[] PUSH[] 0 GTEQ[] PUSH[] 2 CINDEX[] PUSH[] 160 LT[] AND[] IF[]",
        "PUSH[] 1 1 WS[]",
        "DUP[] PUSH[] 64 GTEQ[] IF[] PUSH[] 64 SUB[] EIF[]",
        "DUP[] PUSH[] 64 GTEQ[] IF[] PUSH[] 64 SUB[] EIF[]",
        "DUP[] PUSH[] 32 GTEQ[] IF[] PUSH[] 32 SUB[] EIF[]",
        "DUP[] PUSH[] 0 SWAP[] WS[]",
        "DUP[] DUP[] ADD[] DUP[] ADD[]",
        "DUP[] PUSH[] 2 SWAP[] WS[]",
        "DUP[] ADD[]",
        "DUP[] PUSH[] 3 SWAP[] WS[]",
        "PUSH[] 2 RS[] ADD[]",
        "DUP[] PUSH[] 4 SWAP[] WS[]",
        "DUP[] ADD[] PUSH[] 5 SWAP[] WS[]",
        "ELSE[] POP[] EIF[]",
    ]

    fpgm_asm = [
        # FDEF 0: browser strip flake (period 128, absolute pixels); stack: (128-y, r + 16*fast)
        "PUSH[] 0 FDEF[]",
        "DUP[] PUSH[] 16 GTEQ[] IF[]",
        "PUSH[] 16 SUB[] SWAP[] PUSH[] 3 RS[] SUB[]",
        "DUP[] PUSH[] 0 LTEQ[] IF[] PUSH[] 128 ADD[] EIF[]",
        "DUP[] PUSH[] 0 LTEQ[] IF[] PUSH[] 128 ADD[] EIF[]",
        "ELSE[]",
        "SWAP[] PUSH[] 2 RS[] SUB[]",
        "DUP[] PUSH[] 0 LTEQ[] IF[] PUSH[] 128 ADD[] EIF[]",
        "EIF[]",
        "PUSH[] 4096 MUL[] SWAP[] PUSH[] 4096 MUL[]",
        "PUSH[] 6 RS[] DUP[] PUSH[] 4 ADD[] PUSH[] 6 SWAP[] WS[]",
        "DUP[] PUSH[] 4 CINDEX[] PUSH[] 4 CINDEX[] ADD[] SCFS[]",
        "PUSH[] 1 ADD[] DUP[] PUSH[] 4 CINDEX[] SCFS[]",
        "PUSH[] 1 ADD[] DUP[] PUSH[] 4 CINDEX[] PUSH[] 4 CINDEX[] SUB[] SCFS[]",
        "PUSH[] 1 ADD[] PUSH[] 3 CINDEX[] SCFS[]",
        "POP[] POP[]",
        "ENDF[]",
        # FDEF 1: reference S flake (period 384, scaled by MPPEM/128);
        # stack: ((384-y)&255, r + 16*fast + 32*((384-y)>=256))
        "PUSH[] 1 FDEF[]",
        "DUP[] PUSH[] 32 GTEQ[] IF[] PUSH[] 32 SUB[] SWAP[] PUSH[] 256 ADD[] SWAP[] EIF[]",
        "DUP[] PUSH[] 16 GTEQ[] IF[]",
        "PUSH[] 16 SUB[] SWAP[] PUSH[] 5 RS[] SUB[]",
        "DUP[] PUSH[] 0 LTEQ[] IF[] PUSH[] 384 ADD[] EIF[]",
        "DUP[] PUSH[] 0 LTEQ[] IF[] PUSH[] 384 ADD[] EIF[]",
        "ELSE[]",
        "SWAP[] PUSH[] 4 RS[] SUB[]",
        "DUP[] PUSH[] 0 LTEQ[] IF[] PUSH[] 384 ADD[] EIF[]",
        "EIF[]",
        "PUSH[] 38 ADD[]",
        "PUSH[] 6 RS[] DUP[] PUSH[] 4 ADD[] PUSH[] 6 SWAP[] WS[]",
        "DUP[] PUSH[] 3 CINDEX[] PUSH[] 5 CINDEX[] ADD[] PUSH[] 2048 MUL[] MPPEM[] MUL[] SCFS[]",
        "DUP[] PUSH[] 2 ADD[] PUSH[] 3 CINDEX[] PUSH[] 5 CINDEX[] SUB[] PUSH[] 2048 MUL[] MPPEM[] MUL[] SCFS[]",
        "SWAP[] PUSH[] 2048 MUL[] MPPEM[] MUL[]",
        "SWAP[] PUSH[] 1 ADD[] DUP[] PUSH[] 3 CINDEX[] SCFS[]",
        "PUSH[] 2 ADD[] SWAP[] SCFS[]",
        "POP[]",
        "ENDF[]",
    ]

    flakes = [
        (rng.randrange(6, 795), rng.randrange(384), rng.choice([2, 2, 3, 4, 5]))
        for _ in range(94)
    ]
    pen_y, pen_r = flakes[0][1:]
    for k in "S" + strips:
        begin()
        data = []
        for i, (x, y, r) in enumerate(flakes):
            if k != "S":
                if x // 50 != strips.index(k) % 16:
                    continue
                x = x % 50 - 25
                if y // 128 != strips.index(k) // 16:
                    continue
                y %= 128
                data.append((128 - y, r + (16 if i % 4 == 0 else 0)))
            else:
                v = 384 - y
                data.append((v & 255, r + (16 if i % 4 == 0 else 0) + (32 if v >= 256 else 0)))
            star(x, y + (28 if k == "S" else 322), r, 2, 1)
        if data:
            fn = 1 if k == "S" else 0
            asm.append("PUSH[] 1 RS[] IF[] SVTCA[0] PUSH[] 6 0 WS[]")
            # Split S into two 47-flake chunks to keep stack depth low.
            chunk_size = 47
            for start in range(0, len(data), chunk_size):
                chunk = data[start : start + chunk_size]
                flat = [val for pair in reversed(chunk) for val in pair]
                asm.append("PUSH[] " + " ".join(map(str, flat)) + f" {len(chunk)} {fn} LOOPCALL[]")
            asm.append("EIF[]")
        finish(k)

    # Diagnostic bar moves from the bottom to the top whenever hints run.
    begin()
    box(0, 418, 128, 32)
    asm.append(
        "SVTCA[0] PUSH[] 128 2048 MUL[] MPPEM[] MUL[] DUP[] PUSH[] 0 SWAP[] SCFS[] PUSH[] 1 SWAP[] SCFS[] "
        "PUSH[] 96 2048 MUL[] MPPEM[] MUL[] DUP[] PUSH[] 2 SWAP[] SCFS[] PUSH[] 3 SWAP[] SCFS[]"
    )
    finish("P")

    fb = FontBuilder(128, isTTF=True)
    fb.setupGlyphOrder(list(glyphs))
    fb.setupCharacterMap({ord(k): k for k in glyphs if len(k) == 1})
    fb.setupGlyf(glyphs)
    fb.font["glyf"]["L"].recalcBounds(fb.font["glyf"])
    fb.setupHorizontalMetrics(
        {
            k: (0 if k.startswith("_") else (128 if k == "P" else 800), getattr(g, "xMin", 0))
            for k, g in glyphs.items()
        }
    )
    fb.setupHorizontalHeader(ascent=128, descent=0)
    fb.setupNameTable(
        dict(
            familyName="Winter Wonderland",
            styleName="Regular",
            fullName="Winter Wonderland",
            psName="WinterWonderland",
            uniqueFontIdentifier="WinterWonderland-1",
        ),
        mac=False,
    )
    fb.setupOS2(sTypoAscender=128, sTypoDescender=0, usWinAscent=128, usWinDescent=0)
    fb.setupPost(keepGlyphNames=False)
    fb.setupMaxp()
    fpgm_prog = Program()
    fpgm_prog.fromAssembly(fpgm_asm)
    prep_prog = Program()
    prep_prog.fromAssembly(prep_asm)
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
    m.maxStorage = 7
    m.maxFunctionDefs = 2
    m.maxStackElements = 128
    m.maxSizeOfInstructions = max(
        len(fpgm_prog.getBytecode()),
        len(prep_prog.getBytecode()),
        *(len(g.program.getBytecode()) for g in glyphs.values() if hasattr(g, "program") and g.program),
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
    (root / "winter.html").write_text(page, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
