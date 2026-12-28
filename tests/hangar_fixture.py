"""Small synthetic arena for running the Live checks without any WAD assets."""

import struct
from collections import defaultdict

from PIL import Image

from doom.live.doom_level import Door


class Arena:
    # Use the same checkpoints as the real-map tests. Everything between
    # them is open ground, with a solid border for collision and flood fill.
    width, height, step = 512, 384, 8
    spawn = (1856, 1600, 0)
    switches = ((3744, 2752),)
    things = ((3680, 2400, 0, 2011, 2),)
    lines = ()
    sectors = ((0, 128, b"BLUE", b"F_SKY1", 216),)
    ceils = (128,)
    floor = ((0, ((1600, 1280), (2112, 1280), (2112, 1580), (1600, 1580))),)

    def __init__(self):
        # A valid one-pixel patch stands in for each sprite and HUD graphic.
        patch = struct.pack("<HHhhI", 1, 1, 0, 0, 12) + bytes([0, 1, 0, 1, 0, 255])
        palette = b"\0\0\xff" + bytes(c for c in range(1, 256) for _ in range(3))
        self.wad = defaultdict(lambda: patch, PLAYPAL=palette, BLUE=b"\0")
        self.grid = Image.new("I", (self.width, self.height), 0)
        self.grid.paste(1024, (1, 1, self.width - 1, self.height - 1))
        # Seven 16-unit steps beside a 112-unit drop at x=920.
        self.grid.paste(1016, (115, 140, 160, 160))
        self.grid.paste(1128, (100, 140, 115, 160))
        for i in range(7):
            self.grid.paste(1128 - 16 * i, (115 + 3 * i, 150, 118 + 3 * i, 160))
        self.panels = [
            Door(n, 0, travel, [((x - 32, y), (x + 32, y), "PANEL")])
            for n, x, y, travel in (
                (4, 2288, 416, 84),
                (68, 3808, 1760, 196),
                (76, 3808, 2016, 68),
                (81, 3808, 2496, 68),
            )
        ]
        # Preserve the guard indices used for sight, chase and combat checks.
        points = [(256 + 128 * i, 256) for i in range(9)]
        points[1:4] = [(3712, 704), (3808, 1880), (3920, 2112)]
        points[8] = (1856, 1136)
        self.guards = [(*p, 0, 3004, 7) for p in points]
        self.visibility = Image.new("I", self.grid.size, 0)
        for i, guard in enumerate(self.guards):
            self.visibility.putpixel(self.cell(guard), 1 << i)
        self.visibility.paste(256, (200, 128, 264, 224))
        self.visibility.paste(2, (448, 80, 480, 128))
        self.visibility.paste(12, (456, 224, 496, 272))

    def xy(self, point):
        return point[:2]

    def cell(self, point):
        return tuple(v // self.step for v in self.xy(point))

    def sight(self):
        return self.visibility

    def patrol(self, guard):
        x, y = self.xy(guard)
        return x - 256, y - 256, x + 256, y + 256

    def textures(self, art):
        return [("PANEL", Image.new("I", (8, 8), 1))]

    def wall_faces(self):
        return []
