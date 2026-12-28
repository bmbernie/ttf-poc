"""Exercise the exact font embedded in the standalone intro."""

import io
import os
import re
from base64 import b64decode
from math import cos, sin, tan, tau

os.environ.setdefault("FREETYPE_PROPERTIES", "truetype:interpreter-version=35")

import freetype as ft
from fontTools.ttLib import TTFont

from shared.trefoil import knot

from afterglow.afterglow import FIRST, PHASES, QUARTER, RINGS, ROOT, SIZE, prism_bounds
from afterglow.orca_cloud import surfaces


def check_ribbons(face):
    native = fallback = 0
    for t in range(PHASES):
        for x in range(PHASES):
            frame = (t + x - x % QUARTER) % PHASES
            if x % QUARTER == 0:
                face.set_pixel_sizes(80 + frame, 80 + frame)
                face.set_var_design_coords([0, 0, 0, 0, 0, frame / PHASES, 0, 0])
            bottom, top = prism_bounds(x, t)
            for hinting in [True, False]:
                flags = (
                    ft.FT_LOAD_NO_AUTOHINT | ft.FT_LOAD_PEDANTIC
                    if hinting
                    else ft.FT_LOAD_NO_HINTING
                )
                face.load_char(FIRST + x % QUARTER, flags)
                points = face.glyph.outline.points
                assert len(points) == 4
                error = max(
                    abs(y / 64 - expected)
                    for (_, y), expected in zip(points, (bottom, top, top, bottom))
                )
                if hinting:
                    native = max(native, error)
                else:
                    fallback = max(fallback, error)
    print(
        f"Ribbon: {PHASES**2} slices, max error {native:.3f}px hinted, {fallback:.3f}px unhinted"
    )
    assert native < 0.05 and fallback < 4


def check_knot(face):
    clouds = knot(RINGS)
    face.set_pixel_sizes(512, 512)
    worst = 0
    for frame in range(48):
        yaw = tau * frame / 48
        pitch = tau * 56 / 360 * sin(yaw + tau / 12)
        face.set_var_design_coords(
            [
                (1 - cos(yaw)) / 2,
                -sin(yaw),
                1 - cos(pitch),
                -sin(yaw) * sin(pitch),
                -cos(yaw) * sin(pitch),
                0,
                0,
                0,
            ]
        )
        for name, cloud in zip("ABC", clouds):
            face.load_char(name, ft.FT_LOAD_NO_HINTING)
            pts = face.glyph.outline.points
            assert len(pts) == 4 * len(cloud)
            for i, p in enumerate(cloud):
                x, y, z = map(round, p)
                sx = 256 + x * cos(yaw) - z * sin(yaw)
                sy = 256 + y * cos(pitch) - (x * sin(yaw) + z * cos(yaw)) * sin(pitch)
                for (u, v), (dx, dy) in zip(
                    pts[4 * i : 4 * i + 4], [(-3, 0), (0, 3), (3, 0), (0, -3)]
                ):
                    worst = max(worst, abs(u / 64 - dx - sx), abs(v / 64 - dy - sy))
    print(
        f"Trefoil: {12 * RINGS} particles x 48 poses, max error {worst:.3f} design units"
    )
    assert worst < 1


def check_orca(face):
    # One design pixel per output pixel, with identical origins for each layer.
    face.set_pixel_sizes(32, 32)
    masks = {}
    for key in "KUVWH":
        face.load_char(key, ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_HINTING)
        slot = face.glyph
        assert slot.advance.x == 32 * 64
        bitmap = slot.bitmap
        masks[key] = frozenset(
            (
                slot.bitmap_left + i % bitmap.pitch,
                32 - slot.bitmap_top + i // bitmap.pitch,
            )
            for i, value in enumerate(bitmap.buffer)
            if value
        )
        assert masks[key] and all(0 <= x < 32 and 0 <= y < 24 for x, y in masks[key])
    assert len({masks[k] for k in "KUV"}) == 3
    for key in "KUV":
        assert (masks["W"] | masks["H"]) <= masks[key]
    print("Orca: all three poses fit the viewport and both markings.")


def check_cloud(face):
    """Compare both sides of the composite glyphs to a travelling sine wave."""
    clouds = surfaces()
    face.set_pixel_sizes(512, 512)
    worst = 0
    count = 0
    for frame in range(48):
        a = tau * frame / 48
        yaw = tan(tau / 10 * sin(a - tau / 24))
        bank = tan(tau / 360 * (-16 + 9 * sin(2 * a)))
        for side, keys in ((1, "LJDEGFI"), (-1, "LIDEF")):
            face.set_var_design_coords(
                [0, side * yaw, 0, 0, side * bank, 0, sin(3 * a), -cos(3 * a)]
            )
            for key in keys:
                face.load_char(key, ft.FT_LOAD_NO_HINTING)
                points = face.glyph.outline.points
                assert len(points) == 4 * len(clouds[key])
                if frame == 0:
                    count += len(clouds[key])
                for (x, y, z), (_, v), (u, _) in zip(
                    clouds[key], points[::4], points[1::4], strict=True
                ):
                    t = max(0, (74 - x) / 315)
                    expected_x = 256 + x + side * z * yaw
                    expected_y = (
                        256 + y + side * z * bank + 55 * t * t * sin(3 * a - 3.5 * t)
                    )
                    worst = max(
                        worst, abs(u / 64 - expected_x), abs(v / 64 - expected_y)
                    )
    print(f"Swimming orca: {count} dots x 48 poses, max error {worst:.3f} design units")
    # Stroke coefficients and component offsets both round to whole design units.
    assert worst < 1.3


def main():
    page = (ROOT / "afterglow.html").read_bytes()
    raw = (ROOT / "Afterglow.ttf").read_bytes()
    assert len(page) <= SIZE and len(raw) <= SIZE
    assert not re.search(
        rb"<(script|img|video|canvas|iframe|object|link)\b|@import|javascript:",
        page,
        re.IGNORECASE,
    )
    urls = re.findall(rb"url\(([^)]*)\)", page)
    assert len(urls) == 1 and urls[0].startswith(b"data:font/woff;base64,")
    packed = b64decode(urls[0].split(b",")[1], validate=True)
    font = TTFont(io.BytesIO(packed), recalcTimestamp=False)
    original = TTFont(io.BytesIO(raw))
    for table in ("fpgm", "prep", "glyf", "gvar", "fvar", "cmap"):
        assert font.getTableData(table) == original.getTableData(table)
    # Decode WOFF here so this also works with FreeType builds lacking zlib.
    font.flavor = None
    out = io.BytesIO()
    font.save(out)
    face = ft.Face.from_bytes(out.getvalue())
    check_orca(face)
    check_ribbons(face)
    check_knot(face)
    check_cloud(face)
    print(f"Standalone HTML {len(page)} bytes. No external assets.")


if __name__ == "__main__":
    main()
