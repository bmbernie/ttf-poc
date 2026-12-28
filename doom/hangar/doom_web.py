"""Build the offline, keyboard-driven E1M1 OpenType game."""

import hashlib
import io
import os
import struct
import subprocess
import zipfile
from base64 import b64encode
from collections import deque
from pathlib import Path
from typing import NamedTuple

import freetype as ft
from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import TTFont, sfnt
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent, GlyphCoordinates
from fontTools.ttLib.tables.ttProgram import Program
from PIL import Image, ImageDraw

from shared.common import build_timestamp

from .. import CACHE, WAD
from ..native.doom import FONT, compile_sources, read_font

ROOT = Path(__file__).resolve().parent
WORK = CACHE / "hangar"
WEB = ROOT / "DoomType-Hangar.ttf"
PAGE = ROOT / "doom.html"
N, E, S, W = range(4)
# The walk from the spawn through the computer room, zigzag and exit.
# The final four stations are the west staircase and armour balcony.
PLACES = [
    (1056, -3616),
    (1056, -3456),
    (1056, -3232),
    (1056, -2992),
    (1280, -2992),
    (1304, -2704),
    (1312, -2528),
    (1464, -2496),
    (1616, -2496),
    (1824, -2496),
    (2000, -2496),
    (2080, -2496),
    (2080, -2660),
    (2656, -2660),
    (2864, -2744),
    (2976, -2950),
    (3056, -3112),
    (2912, -3232),
    (3152, -3328),
    (3016, -3520),
    (3008, -3744),
    (3008, -3944),
    (3008, -4112),
    (3008, -4320),
    (3008, -4500),
    (3008, -4570),
    (3008, -4740),
    (752, -3232),
    (392, -3232),
    (124, -3232),
    (-96, -3232),
]


def views():
    # Compile the engine only while producing the scenery. The exported
    # font contains neither the executable nor the DSRC source archive.
    font, digest, _ = read_font(FONT)
    WORK.mkdir(parents=True, exist_ok=True)
    capture = (ROOT / "capture.c").read_bytes()
    poses = "".join(f"{x} {y} {d}\n" for x, y in PLACES for d in range(4))
    key = hashlib.sha256(
        capture + poses.encode() + digest.encode() + WAD.read_bytes()
    ).hexdigest()
    stamp = WORK / "key"
    raw = WORK / "views.bin"
    if not raw.exists() or not stamp.exists() or stamp.read_text() != key:
        with zipfile.ZipFile(io.BytesIO(font.getTableData("DSRC"))) as src:
            src.extractall(WORK)
            sources = [n for n in src.namelist() if n.endswith(".c")]
        platform = WORK / "platform.c"
        text = platform.read_text()
        text = (
            text[: text.index("    if (!verify) for (;;)")]
            + "    extern int capture(void); return capture();\n}\n"
        )
        platform.write_text(text)
        (WORK / "capture.c").write_bytes(capture)
        (WORK / "poses.txt").write_text(poses)
        exe = WORK / "capture.exe"
        compile_sources(exe, [*sources, "capture.c"])
        subprocess.run(
            [
                exe,
                FONT,
                ft.raw._lib._name,
                "verify",
                "-iwad",
                WAD,
                "-nogui",
                "-nosound",
                "-nomonsters",
                "-warp",
                "1",
                "1",
            ],
            cwd=WORK,
            check=True,
            timeout=60,
            env=dict(os.environ, FREETYPE_PROPERTIES="truetype:interpreter-version=35"),
        )
        stamp.write_text(key)
    size = 320 * 168
    data = raw.read_bytes()
    assert len(data) == 4 * len(PLACES) * size
    return [
        Image.frombytes("P", (320, 168), data[i : i + size])
        for i in range(0, len(data), size)
    ]


def lumps():
    data = WAD.read_bytes()
    kind, count, directory = struct.unpack_from("<4sII", data)
    assert kind == b"IWAD"
    return {
        name.rstrip(b"\0").decode(): data[pos : pos + n]
        for pos, n, name in reversed(
            list(struct.iter_unpack("<II8s", data[directory : directory + count * 16]))
        )
    }


# Auto-doors close behind the player. Each encounter is a new checkpoint.
FORWARD = [
    N,
    N,
    N,
    E,
    N,
    N,
    E,
    E,
    E,
    E,
    E,
    S,
    E,
    E,
    S,
    S,
    S,
    E,
    S,
    S,
    S,
    S,
    S,
    S,
    S,
    S,
    W,
]
DOORS = {7, 21, 25, 26}
# Position, target heading, monster and hits to kill.
FIGHTS = {
    0: (N, "POSS", 1),
    8: (E, "SPOS", 2),
    12: (E, "POSS", 1),
    16: (S, "TROO", 3),
    19: (S, "SPOS", 2),
    22: (S, "POSS", 1),
    24: (S, "TROO", 3),
    26: (W, "SPOS", 2),
}
COMMANDS = "wasdfemrx"
STEPS = {}
for i, direction in enumerate(FORWARD[:-1]):
    STEPS[i, direction] = i + 1
    STEPS[i + 1, (direction + 2) % 4] = i
for a, b in [(2, 27), (27, 28), (28, 29), (29, 30)]:
    STEPS[a, W] = b
    STEPS[b, E] = a


class State(NamedTuple):
    pos: int = 0
    facing: int = N
    life: int = 4
    hits: int = 1
    flash: bool = False
    chart: bool = False


INITIAL = State()
WIN = -1


def rounds_left(s):
    # Ammo is consumed only by successful shots. Encounters are ordered
    # and the west staircase branches off after the first guard.
    stop = s.pos if s.pos < 27 else 2
    return 50 - sum(v[2] for n, v in FIGHTS.items() if n <= stop) + s.hits


def step(s, key):
    if key == "r":
        return INITIAL
    if s.pos == WIN or not s.life or key == "x":
        return s
    if key == "m":
        return s._replace(chart=not s.chart)
    s = s._replace(chart=False, flash=False)
    pos, face, hp, hits, _, _ = s
    if key in "ad":
        return s._replace(facing=(face + (-1 if key == "a" else 1)) % 4)
    if hits:
        if key == "f" and face == FIGHTS[pos][0]:
            return s._replace(hits=hits - 1, flash=True)
        return s._replace(life=hp - 1)
    if pos in DOORS and face == FORWARD[pos] and key == "e":
        if pos == 26:
            return State(WIN, life=hp, hits=0)
        dest = pos + 1
    elif key in "ws":
        dest = STEPS.get((pos, (face + 2 * (key == "s")) % 4), pos)
        if pos in DOORS and dest == pos + 1:
            return s
        if pos in FIGHTS and dest == pos - 1:
            return s
    else:
        return s
    if dest == pos:
        return s
    if dest == 30:
        hp = 6
    # Entering an arena from the front wakes its guard. Backtracking
    # inside a cleared room never respawns a defeated guard.
    guard = FIGHTS[dest][2] if dest in FIGHTS and dest > pos else 0
    return State(dest, face, hp, guard)


def graph():
    ids = {INITIAL: 0}
    pending = deque([INITIAL])
    edges = []
    while pending:
        s = pending.popleft()
        row = []
        for key in COMMANDS:
            dest = step(s, key)
            if dest not in ids:
                ids[dest] = len(ids)
                pending.append(dest)
            row.append(ids[dest])
        edges.append(row)
    return list(ids), edges


def play_tables(font, edges, draw):
    """One left-to-right shaping pass, followed by two display lookups."""
    from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
    from fontTools.otlLib.builder import (
        buildCoverage,
        buildLookup,
        buildMultipleSubstSubtable,
        buildSingleSubstSubtable,
    )
    from fontTools.ttLib.tables import otTables as ot

    # Seed the script and language records, then install compact class rules.
    addOpenTypeFeaturesFromString(
        font,
        """
        feature calt {sub w by blank;} calt;
        feature ss01 {sub gun by rest;} ss01;
        feature ss02 {sub WMOVE by blank;} ss02;
    """,
    )
    gsub = font["GSUB"].table
    order = font.getReverseGlyphMap()
    states = [f"g{i}" for i in range(len(edges))]
    lookups = []

    def lookup(*tables):
        lookups.append(buildLookup(tables, table="GSUB"))
        return len(lookups) - 1

    def record(idx):
        item = ot.SubstLookupRecord()
        item.SequenceIndex = 0
        item.LookupListIndex = idx
        return item

    def context(current, index, after=()):
        sub = ot.ChainContextSubst()
        sub.Format = 3
        sub.BacktrackCoverage = []
        sub.InputCoverage = [buildCoverage(current, order)]
        sub.LookAheadCoverage = [buildCoverage(after, order)] if after else []
        sub.SubstLookupRecord = [record(index)]
        return sub

    # Each row is a SingleSubst keyed by the incoming command. The
    # preceding character was shaped already and carries the current state.
    rows = [
        lookup(
            buildSingleSubstSubtable({key: states[n] for key, n in zip(COMMANDS, row)})
        )
        for row in edges
    ]
    parts = []
    for start in range(0, len(states), 900):
        sub = ot.ChainContextSubst()
        sub.Format = 2
        sub.Coverage = buildCoverage(COMMANDS, order)
        sub.InputClassDef = ot.ClassDef()
        sub.InputClassDef.classDefs = {}
        sub.LookAheadClassDef = ot.ClassDef()
        sub.LookAheadClassDef.classDefs = {}
        sub.BacktrackClassDef = ot.ClassDef()
        sub.BacktrackClassDef.classDefs = {}
        group = ot.ChainSubClassSet()
        group.ChainSubClassRule = []
        for i, state in enumerate(states[start : start + 900], 1):
            sub.BacktrackClassDef.classDefs[state] = i
            rule = ot.ChainSubClassRule()
            rule.Backtrack = [i]
            rule.Input = []
            rule.LookAhead = []
            rule.SubstLookupRecord = [record(rows[start + i - 1])]
            group.ChainSubClassRule.append(rule)
        sub.ChainSubClassSet = [group]
        parts.append(sub)
    advance = lookup(*parts, context(COMMANDS, rows[0]))
    hide = lookup(buildSingleSubstSubtable(dict.fromkeys(states, "blank")))
    clear = lookup(context(states, hide, states))
    paint = lookup(buildMultipleSubstSubtable(dict(zip(states, draw))))
    idle = {"gun": "rest"}
    for species in ("TROO", "SPOS", "POSS"):
        idle.update(
            {
                species + "1": species + "3",
                species + "3": species + "1",
                species + "2": species + "4",
            }
        )
    breathe = lookup(buildSingleSubstSubtable(idle))
    hints = lookup(
        buildSingleSubstSubtable(
            dict.fromkeys(
                [
                    "WMOVE",
                    "ALEFT",
                    "DRIGHT",
                    "FFIRE",
                    "FFIREX2",
                    "FFIREX3",
                    "EEXIT",
                    "EOPEN",
                ],
                "blank",
            )
        )
    )
    gsub.LookupList.Lookup = lookups
    for rec in gsub.FeatureList.FeatureRecord:
        rec.Feature.LookupListIndex = {
            "calt": [advance, clear, paint],
            "ss01": [breathe],
            "ss02": [hints],
        }[rec.FeatureTag]


SCALE = 8


def sheet():
    return Image.new("I", (320, 200), -1)


class Art:
    def __init__(self, wad):
        self.wad = wad
        self.patches = {}
        self.glyphs = {".notdef": Glyph(), "blank": Glyph()}
        self.layers = {}
        self.palette = list(struct.iter_unpack("BBB", wad["PLAYPAL"][:768]))
        self._shapes = {}
        self._rel_shapes = {}

    def patch(self, name):
        # Doom patches are sparse column posts with a 255 terminator.
        if name in self.patches:
            return self.patches[name]
        raw = self.wad[name]
        w, h = struct.unpack_from("<HH", raw)
        image = Image.new("I", (w, h), -1)
        for x in range(w):
            offset = struct.unpack_from("<I", raw, 8 + 4 * x)[0]
            while raw[offset] != 255:
                y, n = raw[offset : offset + 2]
                for dy, c in enumerate(raw[offset + 3 : offset + 3 + n]):
                    image.putpixel((x, y + dy), c)
                offset += n + 4
        self.patches[name] = image
        return image

    def put(self, image, name, x, y):
        part = self.patch(name)
        image.paste(
            part,
            (x, y),
            part.point(lambda v: v + 1).convert("L").point([0] + [255] * 255),
        )

    def label(self, img, text, x, y):
        for c in text:
            if c == " ":
                x += 4
            else:
                name = f"STCFN{ord(c):03}"
                self.put(img, name, x, y)
                x += self.patch(name).width

    def add(self, name, image, scale=1, offset=0):
        # Trace exact rectilinear boundary polygons per ink color instead of
        # emitting a rectangle per scanline. Outer loops are clockwise in
        # TrueType Y-up coordinates and holes are counter-clockwise.
        by_color = {}
        if image.mode == "I":
            pixels = list(image.get_flattened_data())
        else:
            pixels = image.tobytes()
        w = image.width
        for y in range(image.height):
            row = pixels[y * w : y * w + w]
            for x, c in enumerate(row):
                if c >= 0:
                    by_color.setdefault(c + offset, set()).add((x, y))
        step_xy = ((0, -1), (1, 0), (0, 1), (-1, 0))
        unit = scale * SCALE
        top0 = 200 * SCALE
        self.glyphs[name] = Glyph()
        self.layers[name] = []
        for c, pts in by_color.items():
            # Directed unit edges around filled pixels; shared internal edges cancel.
            edges = {}
            for x, y in pts:
                if (x - 1, y) not in pts:
                    edges.setdefault((x, y + 1), []).append(0)
                if (x, y - 1) not in pts:
                    edges.setdefault((x, y), []).append(1)
                if (x + 1, y) not in pts:
                    edges.setdefault((x + 1, y), []).append(2)
                if (x, y + 1) not in pts:
                    edges.setdefault((x + 1, y + 1), []).append(3)
            # Turning right ((d + 1) & 3) at 4-way saddle vertices is a bijection
            # on directed edges, decomposing every region into simple loops.
            loops = []
            visited = set()
            for start, out_dirs in edges.items():
                for start_d in out_dirs:
                    if (start, start_d) in visited:
                        continue
                    v, d = start, start_d
                    raw = []
                    while (v, d) not in visited:
                        visited.add((v, d))
                        raw.append((v, d))
                        dx, dy = step_xy[d]
                        v = (v[0] + dx, v[1] + dy)
                        nxt = edges[v]
                        d = nxt[0] if len(nxt) == 1 else (d + 1) & 3
                    prev_d = raw[-1][1]
                    loop = []
                    for (vx, vy), cur_d in raw:
                        if cur_d != prev_d:
                            loop.append((vx * unit, top0 - vy * unit))
                        prev_d = cur_d
                    start_i = min(range(len(loop)), key=loop.__getitem__)
                    loops.append(loop[start_i:] + loop[:start_i])
            # Sort contours spatially to minimize inter-contour glyf delta jumps.
            loops.sort(key=lambda pts: pts[0])
            points = []
            ends = []
            for loop in loops:
                points.extend(loop)
                ends.append(len(points) - 1)
            sig = (tuple(points), tuple(ends))
            key = self._shapes.get(sig)
            if key is None:
                x0, y0 = points[0]
                rel_sig = (
                    tuple((px - x0, py - y0) for px, py in points),
                    tuple(ends),
                )
                base = self._rel_shapes.get(rel_sig)
                key = f"p{len(self.glyphs)}"
                if base is not None and len(points) >= 6:
                    base_key, bx, by = base
                    g = Glyph()
                    g.numberOfContours = -1
                    comp = GlyphComponent()
                    comp.glyphName = base_key
                    comp.x, comp.y = x0 - bx, y0 - by
                    comp.flags = 0x0002  # ARGS_ARE_XY_VALUES
                    g.components = [comp]
                else:
                    g = Glyph()
                    g.coordinates = GlyphCoordinates(points)
                    g.flags = bytearray([1]) * len(points)
                    g.numberOfContours = len(ends)
                    g.endPtsOfContours = ends
                    g.program = Program()
                    g.program.fromBytecode(b"")
                    self._rel_shapes[rel_sig] = (key, x0, y0)
                self.glyphs[key] = g
                self._shapes[sig] = key
            self.layers[name].append((key, c))
        return name

    def compact_palette(self):
        # Drop unused palette entries and remap COLR layers densely.
        used = sorted({c for seq in self.layers.values() for _, c in seq})
        remap = {old: new for new, old in enumerate(used)}
        self.palette = [self.palette[old] for old in used]
        self.layers = {
            name: [(key, remap[c]) for key, c in seq]
            for name, seq in self.layers.items()
        }

    def scenery(self):
        # Use one palette for every station. Leave the sprite palette intact.
        scenes = []
        for img in views():
            img.putpalette(self.wad["PLAYPAL"][:768])
            scene = img.convert("RGB").resize((160, 84), Image.Resampling.BOX)
            scenes.append(
                scene.point([round(255 * (i / 255) ** 0.84) for i in range(256)] * 3)
            )
        sampler = Image.new("RGB", (160, 84 * len(scenes)))
        for i, scene in enumerate(scenes):
            sampler.paste(scene, (0, i * 84))
        reduced = sampler.quantize(colors=96, dither=Image.Dither.NONE)
        self.palette.extend(struct.iter_unpack("BBB", bytes(reduced.getpalette())))
        for i in range(len(scenes)):
            self.add(
                f"room{i}",
                reduced.crop((0, i * 84, 160, i * 84 + 84)),
                scale=2,
                offset=256,
            )

    def hud(self, first_ammo=None, max_hp=6):
        bar = sheet()
        self.put(bar, "STBAR", 0, 168)
        self.put(bar, "STARMS", 104, 168)
        for i in range(6):
            self.put(
                bar,
                ("STYSNUM" if i == 0 else "STGNUM") + str(i + 2),
                111 + i % 3 * 12,
                172 + i // 3 * 10,
            )
        for x in [90, 221]:
            self.put(bar, "STTPRCNT", x, 171)

        def number(img, n, x, y, small=False):
            for digit in reversed(str(n)):
                x -= 4 if small else 14
                self.put(img, ("STYSNUM" if small else "STTNUM") + digit, x, y)

        for i, maxammo in enumerate((200, 50, 300, 50)):
            number(bar, maxammo, 314, 173 + i * 6, True)
            if i:
                number(bar, 0, 288, 173 + i * 6, True)
        self.add("hud", bar)
        for hp in range(max_hp + 1):
            layer = sheet()
            number(layer, min(hp, 4) * 25, 90, 171)
            number(layer, max(hp - 4, 0) * 25, 221, 171)
            face = f"STFST{max(0, 4 - hp)}1" if hp else "STFDEAD0"
            self.put(layer, face, 148, 170)
            self.add(f"life{hp}", layer)
        if first_ammo is None:
            first_ammo = 50 - sum(m[2] for m in FIGHTS.values())
        for ammo in range(first_ammo, 51):
            layer = sheet()
            number(layer, ammo, 44, 171)
            number(layer, ammo, 288, 173, True)
            self.add(f"ammo{ammo}", layer)

    def sprites(self, monsters=True):
        weapons = (
            [("gun", ["PISGA0"]), ("rest", ["PISGA0"]), ("shot", ["PISGB0", "PISFA0"])]
            if monsters
            else [("gun", ["PISGA0"]), ("shot", ["PISGB0", "PISFA0"])]
        )
        for gun, keys in weapons:
            img = sheet()
            for key in keys:
                x, y = struct.unpack_from("<hh", self.wad[key], 4)
                self.put(img, key, -x, -y + int(gun == "rest"))
            self.add(gun, img)
        if not monsters:
            return
        for species in ("TROO", "POSS", "SPOS"):
            for i, pose in enumerate(
                ["M0" if species == "TROO" else "L0", "A1", "E1", "B1", "C1"]
            ):
                img = sheet()
                name = species + pose
                part = self.patch(name)
                size = 1.55 if species == "TROO" else 1.35
                part = part.resize(
                    (round(part.width * size), round(part.height * size)),
                    Image.Resampling.NEAREST,
                )
                x = 160 - part.width // 2
                y = 132 - part.height
                ImageDraw.Draw(img).ellipse((131, 126, 189, 135), fill=0)
                img.paste(
                    part,
                    (x, y),
                    part.point(lambda v: v + 1).convert("L").point([0] + [255] * 255),
                )
                self.add(f"{species}{i}", img)
        img = sheet()
        draw = ImageDraw.Draw(img)
        for x, y in [(155, 84), (164, 84), (160, 79), (160, 88)]:
            draw.rectangle((x, y, x + 1, y + 1), fill=160)
        self.add("sight", img)

    def automap(self):
        img = sheet()
        draw = ImageDraw.Draw(img)
        draw.rectangle((0, 0, 319, 167), fill=0)

        def xy(x, y):
            return (round((x + 768) / 19 + 42), round((-y - 2048) / 19 + 10))

        vertices = [xy(*p) for p in struct.iter_unpack("<hh", self.wad["VERTEXES"])]
        for a, b, flags, special, tag, right, left in struct.iter_unpack(
            "<7H", self.wad["LINEDEFS"]
        ):
            draw.line(
                (vertices[a], vertices[b]),
                fill=231 if special in (1, 11) else 178 if left == 65535 else 106,
            )
        for (index, d), target in STEPS.items():
            draw.line((xy(*PLACES[index]), xy(*PLACES[target])), fill=91)
        for pos in PLACES:
            x, y = xy(*pos)
            draw.rectangle((x - 1, y - 1, x + 1, y + 1), fill=160)
        self.label(img, "EXIT", 187, 151)
        self.label(img, "ARMOR", 4, 68)
        self.add("map", img)
        for i, pos in enumerate(PLACES):
            x, y = xy(*pos)
            for d, (a, b) in enumerate([(0, -1), (1, 0), (0, 1), (-1, 0)]):
                layer = sheet()
                pts = [
                    (x + a * 6, y + b * 6),
                    (x - a * 3 + b * 4, y - b * 3 - a * 4),
                    (x - a, y - b),
                    (x - a * 3 - b * 4, y - b * 3 + a * 4),
                ]
                ImageDraw.Draw(layer).polygon(pts, fill=112, outline=4)
                self.add(f"pin{i * 4 + d}", layer)

    def ui(self):
        for i, d in enumerate(("NORTH", "EAST", "SOUTH", "WEST")):
            img = sheet()
            self.label(img, d, 7, 7)
            self.add(f"heading{i}", img)
        for hint in [
            "F  FIRE",
            "E  OPEN",
            "E  EXIT",
            "A  LEFT",
            "D  RIGHT",
            "W  MOVE",
            "M  CLOSE",
            "F  FIRE X2",
            "F  FIRE X3",
        ]:
            img = sheet()
            w = sum(
                4 if c == " " else self.patch(f"STCFN{ord(c):03}").width for c in hint
            )
            self.label(img, hint, 313 - w, 7)
            # Warm highlights distinguish action prompts from the compass.
            self.add(hint.replace(" ", ""), self.highlight(img))
        for key, title in [("won", "HANGAR CLEARED"), ("dead", "YOU DIED")]:
            img = sheet()
            ImageDraw.Draw(img).rectangle((0, 0, 319, 167), fill=0)
            self.put(img, "M_DOOM", 98, 22)
            for y, text in [(95, title), (121, "R  RESTART")]:
                w = sum(
                    4 if c == " " else self.patch(f"STCFN{ord(c):03}").width
                    for c in text
                )
                self.label(img, text, 160 - w // 2, y)
            self.add(key, img)
        logo = sheet()
        self.put(logo, "M_DOOM", 0, 0)
        self.add("logo", logo)

    def highlight(self, img):
        for y in range(7, 20):
            for x in range(200, 320):
                c = img.getpixel((x, y))
                if c >= 0:
                    red = self.palette[c][0]
                    img.putpixel((x, y), 160 if red > 180 else 215 if red > 90 else 0)
        return img


def layers(s):
    if s.pos == WIN or not s.life:
        ammo = (
            50 - sum(v[2] for v in FIGHTS.values()) if s.pos == WIN else rounds_left(s)
        )
        return [
            "won" if s.pos == WIN else "dead",
            "hud",
            f"life{s.life}",
            f"ammo{ammo}",
        ]
    i = s.pos * 4 + s.facing
    pos = s.pos
    if s.chart:
        out = ["map", f"pin{i}", "MCLOSE"]
    else:
        out = [f"room{i}"]
        if pos in FIGHTS and FIGHTS[pos][0] == s.facing:
            out.append(FIGHTS[pos][1] + str(s.hits))
        out += ["shot" if s.flash else "gun", "sight"]
        heading = FIGHTS[pos][0] if s.hits else FORWARD[pos] if pos < 27 else E
        turn = (heading - s.facing) % 4
        if turn:
            hint = "ALEFT" if turn == 3 else "DRIGHT"
        elif s.hits:
            hint = "FFIRE" + (f"X{s.hits}" if s.hits > 1 else "")
        elif pos in DOORS:
            hint = "EEXIT" if pos == 26 else "EOPEN"
        else:
            hint = "WMOVE"
        out.append(hint)
    ammo = rounds_left(s)
    return [*out, f"heading{s.facing}", "hud", f"life{s.life}", f"ammo{ammo}"]


def build():
    art = Art(lumps())
    art.scenery()
    art.hud()
    art.sprites()
    art.ui()
    art.automap()
    art.compact_palette()
    states, edges = graph()
    draw = [layers(s) for s in states]
    for seq in draw:
        for name in seq:
            assert name in art.glyphs, name
    for name in [*COMMANDS, *(f"g{i}" for i in range(len(states)))]:
        art.glyphs[name] = Glyph()
    fb = FontBuilder(200 * SCALE, isTTF=True)
    fb.setupGlyphOrder(list(art.glyphs))
    cmap = {
        n: chr(n).lower() if chr(n).lower() in COMMANDS else "x" for n in range(32, 127)
    }
    cmap[0xE000] = "logo"
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(art.glyphs)
    for g in fb.font["glyf"].glyphs.values():
        if not g.isComposite():
            g.recalcBounds(fb.font["glyf"])
    for g in fb.font["glyf"].glyphs.values():
        if g.isComposite():
            g.recalcBounds(fb.font["glyf"])
    fb.setupHorizontalMetrics(
        {k: (0, getattr(fb.font["glyf"][k], "xMin", 0)) for k in art.glyphs}
    )
    fb.setupHorizontalHeader(ascent=200 * SCALE, descent=0)
    fb.setupNameTable(
        {
            "familyName": "Hangar",
            "styleName": "Regular",
            "fullName": "Hangar",
            "psName": "Hangar",
            "uniqueFontIdentifier": "Hangar-1",
        },
        mac=False,
    )
    fb.setupOS2(
        sTypoAscender=200 * SCALE,
        sTypoDescender=0,
        usWinAscent=200 * SCALE,
        usWinDescent=0,
    )
    fb.setupPost()
    fb.setupMaxp()
    f = fb.font
    f["CPAL"] = buildCPAL([[(*[v / 255 for v in rgb], 1) for rgb in art.palette]])
    f["COLR"] = buildCOLR(art.layers, version=0, glyphMap=f.getReverseGlyphMap())
    play_tables(f, edges, draw)
    f["head"].created = f["head"].modified = build_timestamp()
    fb.save(WEB)
    print(
        f"{len(states)} states, {len(art.glyphs)} glyphs, {WEB.stat().st_size:,} bytes"
    )
    page()


def page():
    template = (ROOT / "doom.template.html").read_text(encoding="utf-8")
    sfnt.ZLIB_COMPRESSION_LEVEL = 9
    f = TTFont(WEB, recalcTimestamp=False)
    f.flavor = "woff"
    buf = io.BytesIO()
    f.save(buf)
    PAGE.write_text(
        template.replace("{{FONT}}", b64encode(buf.getvalue()).decode()),
        encoding="utf-8",
    )


if __name__ == "__main__":
    build()
