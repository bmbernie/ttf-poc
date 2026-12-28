"""Exercise all five TrueType programs independently of the C player."""

import io
import os
import re
from random import Random
from zipfile import ZipFile

os.environ.setdefault("FREETYPE_PROPERTIES", "truetype:interpreter-version=35")

import freetype as ft

from doom.native.doom import FONT, read_font


def main():
    font, _, name = read_font(FONT)
    assert name is None and "IWAD" not in font
    with ZipFile(io.BytesIO(font.getTableData("DSRC"))) as src:
        info = (
            src.read("info.c")
            .decode("latin1")
            .split("states[NUMSTATES] = {")[1]
            .split("};")[0]
        )
        header = src.read("info.h").decode("latin1")
        states = re.findall(
            r"\bS_\w+", header[header.index("S_NULL,") : header.index("NUMSTATES")]
        )
        edges = re.findall(r"\},(S_\w+),", info)

        def table(file, label):
            text = src.read(file).decode("latin1").split(label)[1].split("}")[0]
            return [int(v) for v in re.findall(r"-?\d+", text)]

        sine = table("tables.c", "const int finesine[10240] =")
        rolls = table("m_random.c", "rndtable[256] =")
    assert len(states) == len(edges) == 967 and len(rolls) == 256 and len(sine) == 10240

    face = ft.Face(str(FONT))
    face.set_pixel_sizes(64, 64)

    def run(key, *args):
        face.set_var_blend_coords([arg / 16384 for arg in args] + [0] * (9 - len(args)))
        face.load_char(key, ft.FT_LOAD_PEDANTIC | ft.FT_LOAD_NO_AUTOHINT)
        # Read only the first answer for the large lookup-table glyphs.
        outline = face.glyph.outline
        if key in "MRT":
            point = outline._FT_Outline.points[0]
            return point.x, point.y
        return [y for x, y in outline.points]

    for i in range(256):
        j = (i + 1) % 256
        assert run("R", i) == (rolls[j], j)
    for i, edge in enumerate(edges):
        for t in (-1, 0, 1, 8):
            remaining = t - 1 if t > 0 else t
            assert run("T", i, t) == (
                states.index(edge) if remaining == 0 else -1,
                remaining,
            )
    rng = Random(1993)
    for angle in range(8192):
        cmd = rng.choice([-50, -40, -25, -24, 24, 25, 40, 50])
        assert run("M", angle, cmd * 64) == (
            cmd * sine[angle + 2048] // 32,
            cmd * sine[angle] // 32,
        )
    print("256 random draws, 967 states and all 8192 movement angles passed.")

    def check_column(start, step, dy, count):
        words = [part for n in (start, step) for part in (n & 4095, n >> 12 & 2047)]
        assert run("D", *words, dy, count)[:count] == [
            ((start + (dy + i) * step) >> 16) & 127 for i in range(count)
        ], (start, step, dy, count)

    def check_span(start, step, count):
        parts = [n >> shift & 255 for n in (start, step) for shift in (16, 24, 0, 8)]
        packed = [(start + i * step) & 0xFFFFFFFF for i in range(count)]
        assert run("S", *parts, count)[:count] == [
            n >> 26 | ((n >> 4) & 4032) for n in packed
        ], (start, step, count)

    for _ in range(256):
        start, step = rng.getrandbits(32), rng.getrandbits(32)
        dy = rng.randint(-100, 99)
        check_column(start, step, dy, 200)
        check_span(start, step, 320)

    # Exercise no-wrap fast paths (including all 4 signed dx/dy quadrants),
    # 1-pixel tails, exact wrap boundaries, and y->x carry wrap.
    for count in (1, 15, 16, 17, 19, 20, 21, 31, 33, 199, 200):
        check_column(0, 65536, 0, count)
        check_column((1 << 23) - 20 * 4096, 4096, 0, count)
        check_column((1 << 23) - 1, (1 << 23) - 1, -5, count)
    for count in (1, 15, 16, 17, 31, 33, 319, 320):
        check_span(0x00100020, 0x01000200, count)
        check_span(0x80008000, ((-300 << 16) + 500) & 0xFFFFFFFF, count)
        check_span(0x80008000, ((300 << 16) - 500) & 0xFFFFFFFF, count)
        check_span(0x80008000, ((-300 << 16) - 500) & 0xFFFFFFFF, count)
        check_span(0x80008000, 0x00008000, count)
        check_span(0xFFFFF800, 0x00000100, count)
        check_span(0xFFFFFFFF, 0xFFFFFFFF, count)
    print("133120 random + boundary column and span texture coordinates passed.")


if __name__ == "__main__":
    main()
