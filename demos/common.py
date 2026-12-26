"""Font building and bitmap helpers shared by the demos."""

import ctypes
import os

from fontTools.misc.timeTools import epoch_diff
from fontTools.ttLib.tables.ttProgram import Program
from PIL import Image


def build_timestamp():
    return int(os.environ.get("SOURCE_DATE_EPOCH", "1767225600")) - epoch_diff


def bitmap_to_image(bmp):
    if not bmp.width or not bmp.rows:
        return Image.new("L", (bmp.width, bmp.rows))
    raw = ctypes.string_at(bmp._FT_Bitmap.buffer, abs(bmp.pitch) * bmp.rows)
    return Image.frombytes("L", (bmp.width, bmp.rows), raw, "raw", "L", bmp.pitch)


def program(lines):
    result = Program()
    result.fromAssembly(lines)
    return result


def contour(pen, points):
    pen.moveTo(points[0])
    for p in points[1:]:
        pen.lineTo(p)
    pen.closePath()
