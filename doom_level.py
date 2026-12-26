"""Bake a classic Doom map into walkable cells and CSS 3D surfaces."""

import math
import struct
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw

MAX_STEP_UP = 24


def name(raw):
    return raw.rstrip(b"\0").decode("ascii").upper()


def clip(poly, a, b):
    """Clip a convex polygon to the right side of a directed Doom line."""
    if not poly:
        return []
    x, y = a
    dx, dy = b[0] - x, b[1] - y

    def dist(p):
        return (p[0] - x) * dy - (p[1] - y) * dx

    result = []
    prev = poly[-1]
    d = dist(prev)
    for p in poly:
        e = dist(p)
        if (d < 0) != (e < 0):
            result.append(tuple(u + (v - u) * d / (d - e) for u, v in zip(prev, p)))
        if e >= 0:
            result.append(p)
        prev, d = p, e
    return result


@dataclass
class Door:
    sector: int
    floor: int
    travel: int
    faces: list

    @property
    def bounds(self):
        xs, ys = zip(*(p for a, b, _ in self.faces for p in (a, b)))
        return min(xs), min(ys), max(xs), max(ys)


class Level:
    def __init__(self, wad: Path, level="E1M1"):
        data = wad.read_bytes()
        kind, count, directory = struct.unpack_from("<4sII", data)
        if kind != b"IWAD":
            raise ValueError("Expected a Doom IWAD")
        items = [
            (name(k), data[p : p + n])
            for p, n, k in struct.iter_unpack(
                "<II8s", data[directory : directory + 16 * count]
            )
        ]
        self.wad = dict(items)
        start = [k for k, _ in items].index(level) + 1
        entries = dict(items[start : start + 10])

        def read(key, fmt):
            return list(struct.iter_unpack("<" + fmt, entries[key]))

        self.lines = read("LINEDEFS", "7H")
        self.sides = read("SIDEDEFS", "hh8s8s8sH")
        self.sectors = read("SECTORS", "hh8s8shhh")
        self.verts = read("VERTEXES", "hh")
        self.things = read("THINGS", "hhhhh")
        self.spawn = next(t[:3] for t in self.things if t[3] == 1)
        self.doors = {
            self.sides[l][-1]
            for a, b, flags, t, tag, r, l in self.lines
            if t
            and l != 65535
            and self.sectors[self.sides[l][-1]][0] == self.sectors[self.sides[l][-1]][1]
        }
        self.ceils = [c for f, c, *_ in self.sectors]
        self.switches = []
        for a, b, flags, t, tag, r, l in self.lines:
            if t in (11, 51, 52, 124):
                self.switches.append(
                    tuple((u + v) / 2 for u, v in zip(self.verts[a], self.verts[b]))
                )
            if l == 65535:
                continue
            front, back = self.sides[r][-1], self.sides[l][-1]
            if back in self.doors and front not in self.doors:
                self.ceils[back] = max(self.ceils[back], self.ceils[front] - 4)
        self.floor = []
        nodes = read("NODES", "12h2H")
        segs = read("SEGS", "6H")
        subs = read("SSECTORS", "HH")

        def walk(node, poly):
            if node & 0x8000:
                n, index = subs[node & 32767]
                line, side = segs[index][3:5]
                sector = self.sides[self.lines[line][5 + side]][-1]
                for a, b, *_ in segs[index : index + n]:
                    poly = clip(poly, self.verts[a], self.verts[b])
                if len(poly) > 2:
                    self.floor.append((sector, poly))
                return
            x, y, dx, dy, *_, r, l = nodes[node]
            a, b = (x, y), (x + dx, y + dy)
            walk(r, clip(poly, a, b))
            walk(l, clip(poly, b, a))

        xs, ys = zip(*self.verts)
        x, y = min(xs) - 32, min(ys) - 32
        u, v = max(xs) + 32, max(ys) + 32
        self.origin = (x, v)
        self.panels = []
        for sector in sorted(self.doors):
            faces = []
            for a, b, _, _, _, r, l in self.lines:
                if l != 65535 and self.sides[l][-1] == sector:
                    faces.append(
                        (
                            self.xy(self.verts[a]),
                            self.xy(self.verts[b]),
                            name(self.sides[r][2]),
                        )
                    )
            floor = self.sectors[sector][0]
            self.panels.append(Door(sector, floor, self.ceils[sector] - floor, faces))
        self.step = max(8, math.ceil(max(u - x, v - y) / 900))
        self.width = math.ceil((u - x) / self.step)
        self.height = math.ceil((v - y) / self.step)
        walk(len(nodes) - 1, [(x, y), (u, y), (u, v), (x, v)])
        self.build_cells()
        self.guards = [
            t
            for t in self.things
            if t[3] in (3001, 3004, 9) and t[4] & 2 and not t[4] & 16
        ]
        # Bring two shotgunners from the hard placement set into the west
        # stairwell and computer room. Add a visible opening encounter.
        if level == "E1M1":
            self.guards.extend(
                t
                for t in self.things
                if t[3] == 9 and self.xy(t) in ((1040, 1360), (2496, 672))
            )
            self.guards.append((1056, -3152, 270, 3004, 7))
        if len(self.guards) > 10:
            raise ValueError("Too many sentries for the sight register")

    def xy(self, p):
        return p[0] - self.origin[0], self.origin[1] - p[1]

    def cell(self, p):
        return tuple(int(v / self.step) for v in self.xy(p))

    def build_cells(self):
        # Rasterize walkable heights. Value zero blocks a move. Leave room
        # for the player's radius on both sides of impassable linedefs.
        self.grid = Image.new("I", (self.width, self.height), 0)
        pen = ImageDraw.Draw(self.grid)
        for sector, poly in self.floor:
            floor = self.sectors[sector][0]
            if self.ceils[sector] - floor >= 56:
                pen.polygon([self.cell(p) for p in poly], floor + 1024)
        self.barriers = []
        for a, b, flags, t, tag, r, l in self.lines:
            blocked = l == 65535 or flags & 1
            if not blocked:
                i, j = self.sides[r][-1], self.sides[l][-1]
                floor1, floor2 = self.sectors[i][0], self.sectors[j][0]
                # An open ledge is passable downhill. Check the rise using
                # the player's current floor when taking a step instead.
                blocked = min(self.ceils[i], self.ceils[j]) - max(floor1, floor2) < 56
            if blocked:
                self.barriers.append((self.verts[a], self.verts[b]))
                pen.line(
                    [self.cell(self.verts[a]), self.cell(self.verts[b])],
                    0,
                    width=max(1, round(24 / self.step)),
                )

    def patrol(self, t):
        """Grow a same-floor rectangle around a monster without crossing doors."""
        x, y = self.xy(t)
        left = right = x
        top = bottom = y
        z = self.grid.getpixel(self.cell(t))

        def clear(a, b, c, d):
            if any(
                a <= u and c >= p and b <= v and d >= q
                for p, q, u, v in (door.bounds for door in self.panels)
            ):
                return False
            area = self.grid.crop(
                (a // self.step, b // self.step, c // self.step + 1, d // self.step + 1)
            )
            return area.getextrema() == (z, z)

        for _ in range(12):
            if clear(left - 8, top, right, bottom):
                left -= 8
            if clear(left, top - 8, right, bottom):
                top -= 8
            if clear(left, top, right + 8, bottom):
                right += 8
            if clear(left, top, right, bottom + 8):
                bottom += 8
        return left, top, right, bottom

    def wall_faces(self):
        for a, b, flags, t, tag, r, l in self.lines:
            for p, q, front, back in ((a, b, r, l), (b, a, l, r)):
                if front == 65535:
                    continue
                ox, oy, upper, lower, mid, i = self.sides[front]
                bottom = self.sectors[i][0]
                top = self.ceils[i]
                if back == 65535:
                    pieces = [(bottom, top, mid)]
                else:
                    j = self.sides[back][-1]
                    pieces = [
                        (bottom, self.sectors[j][0], lower),
                        (self.ceils[j], top, upper),
                    ]
                for low, high, key in pieces:
                    if high > low and name(key) != "-":
                        yield (
                            self.xy(self.verts[p]),
                            self.xy(self.verts[q]),
                            low,
                            high,
                            name(key),
                            i,
                            ox,
                            oy,
                        )

    def textures(self, art):
        names = self.wad["PNAMES"]
        patches = [name(p) for (p,) in struct.iter_unpack("<8s", names[4:])]
        needed = {v[4] for v in self.wall_faces()}
        needed.update(key for door in self.panels for _, _, key in door.faces)
        for table in ("TEXTURE1", "TEXTURE2"):
            if table not in self.wad:
                continue
            data = self.wad[table]
            count = struct.unpack_from("<I", data)[0]
            for (offset,) in struct.iter_unpack("<I", data[4 : 4 + 4 * count]):
                key, _, w, h, _, n = struct.unpack_from("<8sIHHIH", data, offset)
                if name(key) not in needed:
                    continue
                img = Image.new("I", (w, h), 0)
                for j in range(n):
                    x, y, index = struct.unpack_from("<hhH", data, offset + 22 + j * 10)
                    art.put(img, patches[index], x, y)
                yield name(key), img

    def sight(self):
        """One bit per sentry. Project opaque line shadows onto the XY grid."""
        masks = Image.new("I", self.grid.size, 0)
        for n, t in enumerate(self.guards):
            x, y = self.cell(t)
            light = Image.new("L", self.grid.size)
            pen = ImageDraw.Draw(light)
            radius = 680 / self.step
            pen.ellipse((x - radius, y - radius, x + radius, y + radius), fill=255)
            for a, b, flags, special, tag, r, l in self.lines:
                if l != 65535:
                    i, j = self.sides[r][-1], self.sides[l][-1]
                    if min(self.ceils[i], self.ceils[j]) > max(
                        self.sectors[i][0], self.sectors[j][0]
                    ):
                        continue
                p, q = self.cell(self.verts[a]), self.cell(self.verts[b])

                def project(point, origin=(x, y)):
                    return tuple(v + 1024 * (v - u) for v, u in zip(point, origin))

                pen.polygon((p, q, project(q), project(p)), fill=0)
            masks.paste(masks.point(lambda v, bit=1 << n: v + bit), mask=light)
        masks.paste(0, mask=self.grid.point(lambda v: 255 - v).convert("L"))
        return masks
