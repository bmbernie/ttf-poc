"""FreeType player, correctness tests and benchmarks for Orbit Loom."""

import argparse
import os
import statistics
import tempfile
import time
from base64 import b64encode
from math import cos, sin, tau
from pathlib import Path

os.environ.setdefault("FREETYPE_PROPERTIES", "truetype:interpreter-version=35")
import freetype as ft
from PIL import Image

from shared.common import bitmap_to_image

from .orbit_font import (
    BASE,
    COLS,
    FACES,
    FONT,
    HEIGHT,
    INKS,
    LAYERS,
    ROOT,
    STEPS,
    WIDTH,
    build,
    knot,
    layers,
)

FLAGS = ft.FT_LOAD_PEDANTIC | ft.FT_LOAD_NO_AUTOHINT
BG = "#050717"


def render(face, frame, raster_only=False, chunks=1):
    face.set_pixel_sizes(128, 128 + frame)
    if not raster_only:
        canvas = Image.new("RGB", (WIDTH, HEIGHT), BG)
    for letter, _, code in layers(chunks):
        color = INKS[LAYERS.index(letter)]
        face.load_char(code, FLAGS)
        slot = face.glyph
        slot.render(ft.FT_RENDER_MODE_NORMAL)
        if not raster_only:
            mask = bitmap_to_image(slot.bitmap)
            canvas.paste(color, (slot.bitmap_left, HEIGHT - slot.bitmap_top), mask)
    if not raster_only:
        return canvas


def render_strip(face, frame):
    face.set_pixel_sizes(80 + frame, 80 + frame)
    canvas = Image.new("RGB", (WIDTH, 152), BG)
    for side, color in enumerate(FACES):
        for col in range(COLS):
            face.load_char(BASE + COLS * side + col, FLAGS)
            slot = face.glyph
            slot.render(ft.FT_RENDER_MODE_NORMAL)
            mask = bitmap_to_image(slot.bitmap)
            if mask.width and mask.height:
                canvas.paste(color, (col * 8, 152 - slot.bitmap_top), mask)
    return canvas


def verify(face):
    clouds = knot(144)
    worst = 0
    poses = set()
    for frame in range(STEPS):
        face.set_pixel_sizes(128, 128 + frame)
        yaw = tau * frame / STEPS
        pitch = tau * int(20 * sin(yaw)) / STEPS
        for name, cloud in zip(LAYERS, clouds):
            face.load_char(name, FLAGS)
            pts = face.glyph.outline.points
            assert len(pts) == 4 * len(cloud)
            if name == "A":
                poses.add(tuple(pts[:16]))
            # Compare the VM with a floating-point camera, allowing Q12
            # quantisation and the integer pitch lookup at phase boundaries.
            for i, (x, y, z) in enumerate(cloud):
                u = x * cos(yaw) - z * sin(yaw)
                w = x * sin(yaw) + z * cos(yaw)
                v = y * cos(pitch) - w * sin(pitch)
                scale = 470 / (470 + y * sin(pitch) + w * cos(pitch))
                left, top, right, bottom = pts[i * 4 : i * 4 + 4]
                assert left[0] < right[0] and top[1] > bottom[1]
                error = max(
                    abs(top[0] / 64 - WIDTH / 2 - u * scale),
                    abs(left[1] / 64 - HEIGHT / 2 - v * scale),
                    abs((right[0] - left[0]) / 128 - 156 / 64 * scale),
                )
                worst = max(worst, error)
    face.set_pixel_sizes(128, 192)
    face.load_char("A", ft.FT_LOAD_NO_HINTING)
    assert tuple(face.glyph.outline.points[:16]) not in poses
    print(f"{len(poses)} knot poses, worst error {worst:.3f} px")
    assert len(poses) == STEPS and worst < 0.15
    for frame in range(64):
        face.set_pixel_sizes(80 + frame, 80 + frame)
        for x in range(COLS):
            heights = []
            for side in range(4):
                face.load_char(BASE + side * COLS + x, FLAGS)
                pts = face.glyph.outline.points
                y0, y1 = pts[0][1], pts[1][1]
                assert 0 <= y0 <= y1 <= 152 * 64
                if y1 > y0:
                    heights.append((y0, y1))
            heights.sort()
            assert len(heights) in (1, 2)
            assert heights[0][1] == heights[-1][0] or len(heights) == 1
            assert 76 <= (heights[-1][1] - heights[0][0]) / 64 <= 108
    print("64 ribbon poses, 24,576 face slices validated")


def benchmark():
    print("FreeType", ft.version(), "interpreter 35, 768 x 448, milliseconds per frame")
    with tempfile.TemporaryDirectory() as tmp:
        for rings, chunks in [
            (36, 1),
            (144, 1),
            (288, 1),
            (288, 2),
            (576, 1),
            (576, 4),
        ]:
            path = Path(tmp) / f"orbit{rings}_{chunks}.ttf"
            build(path, rings, chunks)
            face = ft.Face.from_bytes(path.read_bytes())
            results = []
            for raster_only in [True, False]:
                samples = []
                for i in range(-8, 128):
                    start = time.perf_counter_ns()
                    render(face, i % STEPS, raster_only, chunks)
                    if i >= 0:
                        samples.append((time.perf_counter_ns() - start) / 1e6)
                results.extend(
                    (
                        statistics.median(samples),
                        statistics.quantiles(samples, n=100, method="inclusive")[94],
                    )
                )
            print(
                f"{12 * rings:5} dots {chunks * 3} glyphs   raster p50/p95 {results[0]:.2f}/{results[1]:.2f}   with RGB p50/p95 {results[2]:.2f}/{results[3]:.2f}"
            )
            del face


def play(face, fps, chunks):
    import tkinter as tk

    from PIL import ImageTk

    window = tk.Tk()
    window.title("Orbit Loom   /   Space to pause   /   Esc to close")
    label = tk.Label(window, borderwidth=0)
    label.pack()
    window.bind("<Escape>", lambda e: window.destroy())
    paused = tk.BooleanVar()
    window.bind("<space>", lambda e: paused.set(not paused.get()))
    tick = 0
    deadline = time.perf_counter()

    def draw():
        nonlocal tick, deadline
        if not paused.get():
            label.image = ImageTk.PhotoImage(render(face, tick % STEPS, chunks=chunks))
            label.configure(image=label.image)
        now = time.perf_counter()
        advance = max(1, int((now - deadline) * fps) + 1)
        if not paused.get():
            tick += advance
        deadline += advance / fps
        window.after(max(1, round((deadline - now) * 1000)), draw)

    draw()
    window.mainloop()


def export(face):
    frames = [render(face, i) for i in range(STEPS)]
    palette = frames[0].quantize(colors=128)
    indexed = [
        img.quantize(palette=palette, dither=Image.Dither.NONE) for img in frames
    ]
    gif = ROOT / "assets/orbit.gif"
    indexed[0].save(
        gif, save_all=True, append_images=indexed[1:], loop=0, duration=40, disposal=1
    )
    ribbon = [render_strip(face, i) for i in range(64)]
    ribbon[0].save(
        ROOT / "assets/twister.gif",
        save_all=True,
        append_images=ribbon[1:],
        loop=0,
        duration=40,
        disposal=1,
    )
    strips = []
    for side, color in enumerate(FACES):
        text = "".join(f"&#{BASE + side * COLS + i};" for i in range(COLS))
        strips.append(f'<span style="color:{color}">{text}</span>')
    page = (ROOT / "orbit.template.html").read_text(encoding="utf-8")
    page = page.replace("{{STRIPS}}", "\n".join(strips))
    page = page.replace("{{FONT}}", b64encode(FONT.read_bytes()).decode())
    page = page.replace("{{KNOT}}", b64encode(gif.read_bytes()).decode())
    (ROOT / "orbit.html").write_text(page, encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dots",
        type=int,
        choices=(432, 1728, 3456, 6912),
        default=1728,
        help="point count for interactive playback",
    )
    parser.add_argument("--fps", type=int, choices=(24, 30, 60, 90, 120), default=60)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--export", action="store_true")
    args = parser.parse_args()
    face = None

    def default_face():
        nonlocal face
        if face is None:
            face = ft.Face(str(FONT))
        return face

    if args.verify:
        verify(default_face())
    if args.benchmark:
        benchmark()
    if args.export:
        export(default_face())
    if not (args.verify or args.benchmark or args.export):
        if args.dots == 1728:
            play(default_face(), args.fps, 1)
        else:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "preview.ttf"
                chunks = max(1, args.dots // 1728)
                build(path, args.dots // 12, chunks)
                preview = ft.Face.from_bytes(path.read_bytes())
            play(preview, args.fps, chunks)


if __name__ == "__main__":
    main()
