"""Play Phase Coast or export a preview with --export."""
import ctypes
import os
import sys
from functools import cache
from pathlib import Path

os.environ.setdefault("FREETYPE_PROPERTIES", "truetype:interpreter-version=35")
import freetype as ft
from PIL import Image, ImageFilter

root = Path(__file__).resolve().parent


@cache
def _face():
    return ft.Face(str(root / "PhaseCoast.ttf"))


@cache
def _palette():
    palette = Image.new("RGB", (1, 450))
    for start, end, a, b in [(0, 228, (255, 229, 122), (255, 56, 112)),
                             (228, 330, (255, 56, 112), (154, 79, 255)),
                             (330, 450, (154, 79, 255), (47, 244, 255))]:
        for y in range(start, end):
            palette.putpixel((0, y), tuple(round(p + (q - p) * (y - start) / (end - start)) for p, q in zip(a, b)))
    return palette.resize((800, 450))


def render(frame, hinted=True):
    face = _face()
    palette = _palette()
    face.set_pixel_sizes(512, 512 + frame)
    flags = ft.FT_LOAD_NO_AUTOHINT | ft.FT_LOAD_PEDANTIC
    face.load_char("A", flags if hinted else ft.FT_LOAD_NO_HINTING)
    slot = face.glyph
    points = slot.outline.points
    slot.render(ft.FT_RENDER_MODE_NORMAL)
    bmp = slot.bitmap
    mask = Image.new("L", (800, 450))
    if bmp.width and bmp.rows:
        raw = ctypes.string_at(bmp._FT_Bitmap.buffer, abs(bmp.pitch) * bmp.rows)
        glyph_img = Image.frombytes("L", (bmp.width, bmp.rows), raw, "raw", "L", bmp.pitch)
        mask.paste(glyph_img, (slot.bitmap_left, 450 - slot.bitmap_top))
    halo = mask.filter(ImageFilter.GaussianBlur(5)).point(lambda x: x * .24)
    bg = Image.composite(palette, Image.new("RGB", mask.size, "#0b0721"), halo)
    return Image.composite(palette, bg, mask), points


def main():
    if "--export" in sys.argv:
        from math import sin, tau
        frames = []
        shapes = set()
        for i in range(96):
            img, pts = render(i)
            # Centre of the first row has phase zero and amplitude 12.
            centre = len(pts) - 23 * 130 + 32
            expected = 414 * 32 + round(1024 * sin(tau * i / 96)) * 24 / 64
            assert abs(pts[centre][1] - expected) <= 1
            assert pts[0] == (1152, 22560)
            shapes.add(tuple(pts))
            frames.append(img)
        assert len(shapes) == 96
        unhinted = render(24, False)[1]
        assert abs(unhinted[centre][1] - 414 * 536 / 1024 * 64) <= 1
        assert tuple(unhinted) not in shapes
        frames[0].save(root / "assets/coast.gif", save_all=True, append_images=frames[1:],
                       duration=50, loop=0, optimize=False)
        print("96 distinct outlines rendered")
    else:
        import tkinter as tk

        from PIL import ImageTk
        window = tk.Tk()
        window.title("Phase Coast   /   Space to pause   /   Esc to close")
        screen = tk.Label(window, borderwidth=0)
        screen.pack()
        window.bind("<Escape>", lambda _: window.destroy())
        paused = tk.BooleanVar()
        window.bind("<space>", lambda _: paused.set(not paused.get()))

        def tick(i=0):
            if not paused.get():
                screen.image = ImageTk.PhotoImage(render(i)[0])
                screen.configure(image=screen.image)
                i = (i + 1) % 96
            window.after(50, tick, i)

        tick()
        window.mainloop()


if __name__ == "__main__":
    main()
