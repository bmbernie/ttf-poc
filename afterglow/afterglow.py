"""Build Afterglow, a complete offline intro in less than 64 KiB."""

import io
from base64 import b64encode
from math import cos, pi, sin, sqrt, tau
from pathlib import Path
from random import Random

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import newTable, sfnt
from fontTools.ttLib.tables.TupleVariation import TupleVariation

from shared.common import build_timestamp, contour, program
from shared.trefoil import knot

from .orca_cloud import add_cloud

ROOT = Path(__file__).resolve().parent
SIZE = 65536
PHASES = 64
QUARTER = PHASES // 4
PRISM_BOOST = 2 / (1 + cos(pi / 8))  # Chebyshev minimax factor for 45-degree knots
RINGS = 80
FIRST = 0xE000
AXES = [
    ("YAWX", 0, 0, 1, "Horizontal contraction"),
    ("YAWZ", -1, -1, 1, "Horizontal depth"),
    ("PITY", 0, 0, 1, "Vertical contraction"),
    ("PITX", -1, -1, 1, "Vertical shear"),
    ("PITZ", -1, -1, 1, "Vertical depth"),
    ("TWST", 0, 0, 1, "Twist"),
    ("WAVE", -1, -1, 1, "Body wave"),
    ("BEAT", -1, -1, 1, "Tail beat"),
]


DOT3_ANCHORS = [
    (256 + ax, 256 + ay) for ax in (-112, 112) for ay in (-160, 0, 168)
]


def particle_layer(glyphs, points):
    # Composite references to six anchored diamonds keep every component offset
    # within signed 8-bit (-128..127) and require one variation delta per dot.
    # Symmetric axes use full-span (-1, -1, 1) regions so each needs one tuple.
    pen = TTGlyphPen(glyphs)
    for x, y, z in points:
        ox, oy = x - z, y - x - z
        best = min(
            range(len(DOT3_ANCHORS)),
            key=lambda i: max(
                abs(ox - (DOT3_ANCHORS[i][0] - 256)),
                abs(oy - (DOT3_ANCHORS[i][1] - 256)),
            ),
        )
        ax, ay = DOT3_ANCHORS[best]
        pen.addComponent(f"d3_{best}", (1, 0, 0, 1, ox - (ax - 256), oy - (ay - 256)))
    variations = [
        TupleVariation({"YAWX": (0, 1, 1)}, [(-2 * x, 0) for x, y, z in points] + [(0, 0)] * 4),
        TupleVariation({"YAWZ": (0, 1, 1)}, [(2 * z, 0) for x, y, z in points] + [(0, 0)] * 4),
        TupleVariation({"PITY": (0, 1, 1)}, [(0, -y) for x, y, z in points] + [(0, 0)] * 4),
        TupleVariation({"PITX": (0, 1, 1)}, [(0, 2 * x) for x, y, z in points] + [(0, 0)] * 4),
        TupleVariation({"PITZ": (0, 1, 1)}, [(0, 2 * z) for x, y, z in points] + [(0, 0)] * 4),
    ]
    return pen.glyph(), variations


def prism_function():
    # FDEF 0: calling glyph supplies its phase. S[0..143] hold Q12 sine,
    # S[144] is the active flag for 80..143 ppem, S[145] is MPPEM - 80.
    # FDEF 1: quarter-wave expansion step used once per size in prep.
    return program(
        [
            "PUSH[] 0 FDEF[]",
            "PUSH[] 144 RS[] IF[] SVTCA[0]",
            "PUSH[] 145 RS[] ADD[]",
            "DUP[] RS[] PUSH[] 68 MUL[] PUSH[] 5120 ADD[]",
            "SWAP[] PUSH[] 16 ADD[] RS[] PUSH[] 68 MUL[] PUSH[] 5120 ADD[]",
            "DUP[] PUSH[] 3 CINDEX[] LT[] IF[] POP[] DUP[] EIF[]",
            "PUSH[] 1 PUSH[] 2 CINDEX[] SCFS[]",
            "PUSH[] 2 SWAP[] SCFS[]",
            "PUSH[] 0 PUSH[] 2 CINDEX[] SCFS[]",
            "PUSH[] 3 SWAP[] SCFS[]",
            "ELSE[] POP[] EIF[] ENDF[]",
            "PUSH[] 1 FDEF[]",
            "DUP[] PUSH[] 3 CINDEX[] WS[]",
            "PUSH[] 32 PUSH[] 2 CINDEX[] SUB[] PUSH[] 3 CINDEX[] WS[]",
            "PUSH[] 32 PUSH[] 2 CINDEX[] ADD[] PUSH[] 3 CINDEX[] NEG[] WS[]",
            "PUSH[] 64 PUSH[] 2 CINDEX[] SUB[] PUSH[] 3 CINDEX[] NEG[] WS[]",
            "PUSH[] 64 PUSH[] 2 CINDEX[] ADD[] PUSH[] 3 CINDEX[] WS[]",
            "PUSH[] 96 PUSH[] 2 CINDEX[] SUB[] PUSH[] 3 CINDEX[] WS[]",
            "PUSH[] 96 PUSH[] 2 CINDEX[] ADD[] PUSH[] 3 CINDEX[] NEG[] WS[]",
            "PUSH[] 128 PUSH[] 2 CINDEX[] SUB[] PUSH[] 3 CINDEX[] NEG[] WS[]",
            "PUSH[] 128 PUSH[] 2 CINDEX[] ADD[] PUSH[] 3 CINDEX[] WS[]",
            "SWAP[] POP[] PUSH[] 1 ADD[] ENDF[]",
        ]
    )


def prism_bounds(phase, frame):
    angle = tau * (phase + frame) / PHASES
    bottom = 80 + 68 * sin(angle)
    return bottom, max(bottom, 80 + 68 * cos(angle))


def prism_glyph(phase):
    # A coarse variable-outline version stays animated without hinting.
    # Eight 45-degree knots aligned to the two edge-on angles (8 and 40)
    # with Chebyshev minimax amplitude keep unhinted error under 3 px while
    # cutting TWST tuples by a third and sharing coordinates across phase + 8.
    def coords(frame):
        angle = tau * (phase + frame) / PHASES
        lo = 80 + 68 * PRISM_BOOST * sin(angle)
        hi = max(lo, 80 + 68 * PRISM_BOOST * cos(angle))
        scale = 512 / (80 + frame)
        return [round(h * scale) for h in (lo, hi, hi, lo)]

    base = coords(0)
    if base[0] == base[1]:
        base[1] += 1
        base[2] += 1
    pen = TTGlyphPen(None)
    contour(pen, list(zip((0, 0, 64, 64), base)))
    glyph = pen.glyph()
    glyph.program = program([f"PUSH[] {phase} 0 CALL[]"])
    variations = []
    edge0 = (8 - phase) % PHASES
    knots = {((edge0 + k * 8) % PHASES) / PHASES for k in range(8)}
    keys = sorted({0.0, 1.0, *knots}) + [1.0]
    for support in zip(keys, keys[1:], keys[2:]):
        frame = PHASES * support[1]
        # Maintain ten pixels of width as the ppem clock advances.
        dw = round(5120 / (80 + frame)) - 64
        changes = [
            (dx, new - old) for dx, old, new in zip((0, 0, dw, dw), base, coords(frame))
        ]
        variations.append(TupleVariation({"TWST": support}, changes + [(0, 0)] * 4))
    return glyph, variations


def sun():
    pen = TTGlyphPen(None)
    for low, high in [
        (2, 12),
        (22, 36),
        (46, 63),
        (73, 94),
        (104, 128),
        (137, 165),
        (173, 204),
        (211, 245),
        (251, 288),
        (293, 334),
        (338, 512),
    ]:
        arc = []
        for i in range(13 if high != 512 else 49):
            y = low + (high - low) * i / (12 if high != 512 else 48)
            arc.append((round(sqrt(256**2 - (y - 256) ** 2)), round(y)))
        contour(
            pen,
            [(256 - x, y) for x, y in arc]
            + [(256 + x, y) for x, y in reversed(arc) if x],
        )
    return pen.glyph()


def terrain():
    rng = Random(17)
    pen = TTGlyphPen(None)
    line = []
    for x in range(0, 1025, 8):
        h = (
            30
            + abs(x - 512) * 0.28
            + 28 * sin(x * 0.031)
            + 14 * sin(x * 0.06)
            + rng.random() * 32
        )
        line.append((x, round(max(20, h))))
    contour(pen, [(0, 0), *line, (1024, 0)])
    return pen.glyph()


def portal():
    pen = TTGlyphPen(None)
    for i in range(12):

        def point(j, r):
            a = tau * j / 12
            return round(256 + r * cos(a)), round(256 + r * sin(a))

        contour(
            pen,
            [point(i, 249), point(i + 0.97, 249), point(i + 0.97, 243), point(i, 243)],
        )
        contour(
            pen,
            [point(i, 241), point(i + 0.04, 241), point(i + 0.04, 205), point(i, 205)],
        )
    return pen.glyph()


def logo():
    """Draw the title as one angular display glyph, centred on the em."""
    letters = {
        "A": [
            [
                (0, 100),
                (22, 0),
                (77, 0),
                (99, 100),
                (70, 100),
                (66, 80),
                (33, 80),
                (29, 100),
            ],
            [(38, 58), (61, 58), (53, 23), (46, 23)],
        ],
        "F": [
            [
                (0, 100),
                (0, 0),
                (85, 0),
                (85, 24),
                (29, 24),
                (29, 42),
                (70, 42),
                (70, 65),
                (29, 65),
                (29, 100),
            ]
        ],
        "T": [
            [
                (0, 0),
                (92, 0),
                (92, 24),
                (61, 24),
                (61, 100),
                (31, 100),
                (31, 24),
                (0, 24),
            ]
        ],
        "E": [
            [
                (0, 0),
                (84, 0),
                (84, 24),
                (29, 24),
                (29, 39),
                (73, 39),
                (73, 60),
                (29, 60),
                (29, 76),
                (84, 76),
                (84, 100),
                (0, 100),
            ]
        ],
        "R": [
            [
                (0, 100),
                (0, 0),
                (78, 0),
                (95, 17),
                (95, 52),
                (78, 67),
                (96, 100),
                (63, 100),
                (48, 70),
                (29, 70),
                (29, 100),
            ],
            [(29, 46), (62, 46), (66, 42), (66, 28), (62, 24), (29, 24)],
        ],
        "G": [
            [
                (0, 81),
                (0, 19),
                (19, 0),
                (96, 0),
                (96, 24),
                (34, 24),
                (29, 29),
                (29, 71),
                (34, 76),
                (68, 76),
                (68, 62),
                (48, 62),
                (48, 42),
                (96, 42),
                (96, 100),
                (19, 100),
            ]
        ],
        "L": [[(0, 0), (29, 0), (29, 76), (79, 76), (79, 100), (0, 100)]],
        "O": [
            [
                (0, 19),
                (19, 0),
                (80, 0),
                (99, 19),
                (99, 81),
                (80, 100),
                (19, 100),
                (0, 81),
            ],
            [
                (29, 70),
                (35, 76),
                (64, 76),
                (70, 70),
                (70, 30),
                (64, 24),
                (35, 24),
                (29, 30),
            ],
        ],
        "W": [
            [
                (0, 0),
                (28, 0),
                (38, 69),
                (52, 0),
                (82, 0),
                (96, 69),
                (106, 0),
                (134, 0),
                (117, 100),
                (78, 100),
                (67, 47),
                (56, 100),
                (17, 100),
            ]
        ],
    }
    pen = TTGlyphPen(None)
    pos = 0
    for letter in "AFTERGLOW":
        paths = letters[letter]
        for poly in paths:
            contour(pen, [(pos + x, 306 - y) for x, y in poly])
        pos += max(x for x, y in paths[0]) + 6
    return pen.glyph(), pos - 6


def orca():
    """Three swimming silhouettes plus two shared markings on a 32-pixel grid."""

    def pixels(*paths):
        pen = TTGlyphPen(None)
        for path in paths:
            # Orthogonal steps preserve the chunky outline at every size.
            contour(pen, [(x * 16, (32 - y) * 16) for x, y in path])
        return pen.glyph()

    # fmt: off
    back = [
        (10,11),(12,11),(12,10),(14,10),(14,9),(15,9),
        (15,1),(16,1),(16,2),(17,2),(17,4),(18,4),(18,7),
        (19,7),(19,8),(22,8),(22,9),(26,9),(26,10),(28,10),
        (28,11),(30,11),(30,12),(31,12),(31,14),(32,14),
        (32,16),(31,16),(31,17),(29,17),(29,18),(27,18),
        (27,19),(24,19),(24,20),(23,20),
    ]
    fins = [
        [(23,22),(22,22),(22,23),(20,23),(20,22),(19,22),(19,21),(18,21),(18,20)],
        [(23,21),(22,21),(22,22),(19,22),(19,23),(17,23),(17,22),(16,22),(16,20)],
        [(23,21),(22,21),(22,22),(21,22),(21,24),(19,24),(19,23),(18,23),(18,20)],
    ]
    tails = [
        [(14,20),(14,19),(11,19),(11,18),(9,18),(9,17),(7,17),(7,16),
         (5,16),(5,17),(4,17),(4,19),(1,19),(1,18),(2,18),(2,16),(3,16),
         (3,14),(2,14),(2,12),(1,12),(1,11),(0,11),(0,10),(3,10),(3,11),
         (4,11),(4,12),(5,12),(5,13),(7,13),(7,12),(10,12)],
        [(14,20),(14,19),(11,19),(11,18),(9,18),(9,17),(8,17),(8,16),
         (7,16),(7,15),(6,15),(6,14),(5,14),(5,13),(4,13),(4,14),(2,14),
         (2,15),(0,15),(0,13),(1,13),(1,12),(2,12),(2,11),(4,11),(4,10),
         (3,10),(3,7),(4,7),(4,8),(6,8),(6,9),(7,9),(7,11)],
        [(14,20),(14,19),(11,19),(11,18),(6,18),(6,19),(5,19),(5,21),
         (4,21),(4,22),(2,22),(2,20),(3,20),(3,18),(2,18),(2,17),(0,17),
         (0,15),(3,15),(3,16),(5,16),(5,15),(6,15),(6,14),(7,14),(7,13),
         (8,13),(8,12),(10,12)],
    ]
    shapes = {}
    for key, fin, tail in zip("KUV", fins, tails):
        path = back + fin + tail
        shapes[key] = pixels(path)
    shapes["W"] = pixels(
        [(21,11),(25,11),(25,12),(27,12),(27,14),(26,14),(26,15),
         (22,15),(22,14),(21,14)],
        [(23,20),(23,19),(24,19),(24,18),(26,18),(26,17),(28,17),
         (28,16),(30,16),(30,15),(32,15),(32,16),(31,16),(31,17),
         (29,17),(29,18),(27,18),(27,19),(24,19),(24,20)],
        [(11,17),(15,17),(15,18),(16,18),(16,20),(14,20),(14,19),(11,19)],
        [(28,14),(29,14),(29,15),(28,15)],
    )
    shapes["H"] = pixels(
        [(11,11),(12,11),(12,10),(15,10),(15,11),(16,11),(16,13),
         (15,13),(15,14),(13,14),(13,13),(14,13),(14,12),(13,12),(13,11)],
    )
    # fmt: on
    return shapes


def build():
    glyphs = {
        ".notdef": TTGlyphPen(None).glyph(),
        "sun": sun(),
        "ridge": terrain(),
        "gate": portal(),
    }
    cmap = {ord("S"): "sun", ord("M"): "ridge", ord("O"): "gate"}
    glyphs["title"], advance = logo()
    cmap[ord("T")] = "title"
    for char, glyph in orca().items():
        glyphs[char] = glyph
        cmap[ord(char)] = char
    for i, (ax, ay) in enumerate(DOT3_ANCHORS):
        dot3 = TTGlyphPen(None)
        contour(dot3, [(ax - 3, ay), (ax, ay + 3), (ax + 3, ay), (ax, ay - 3)])
        glyphs[f"d3_{i}"] = dot3.glyph()
    variations = {k: [] for k in glyphs}
    for name, cloud in zip("ABC", knot(RINGS)):
        cmap[ord(name)] = name
        glyphs[name], variations[name] = particle_layer(
            glyphs, [tuple(round(c) for c in p) for p in cloud]
        )
    add_cloud(glyphs, cmap, variations)
    for phase in range(QUARTER):
        name = f"p{phase}"
        cmap[FIRST + phase] = name
        glyphs[name], variations[name] = prism_glyph(phase)
    fb = FontBuilder(512, isTTF=True)
    fb.setupGlyphOrder(list(glyphs))
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    for name, g in fb.font["glyf"].glyphs.items():
        if not g.isComposite():
            g.recalcBounds(fb.font["glyf"])
    for name, g in fb.font["glyf"].glyphs.items():
        if g.isComposite():
            g.recalcBounds(fb.font["glyf"])
    fb.setupHorizontalMetrics(
        {
            k: (
                0
                if k.startswith(("d3_", "d2_"))
                else advance
                if k == "title"
                else 128
                if k.startswith("p")
                else 1024
                if k == "ridge"
                else 512,
                getattr(fb.font["glyf"][k], "xMin", 0),
            )
            for k in glyphs
        }
    )
    fb.setupHorizontalHeader(ascent=512, descent=0)
    fb.setupNameTable(
        {
            "familyName": "Afterglow",
            "styleName": "Regular",
            "fullName": "Afterglow",
            "psName": "Afterglow",
            "uniqueFontIdentifier": "Afterglow-1",
        },
        mac=False,
    )
    fb.setupOS2(sTypoAscender=512, sTypoDescender=0, usWinAscent=512, usWinDescent=0)
    fb.setupPost(keepGlyphNames=False)
    fb.setupMaxp()
    fb.setupFvar(AXES, [])
    fb.font["name"].names = [r for r in fb.font["name"].names if r.platformID == 3]
    fb.setupGvar(variations)
    sines = [round(4096 * sin(tau * i / PHASES)) for i in range(QUARTER)]
    prep = program(
        [
            "SVTCA[0] PUSH[] 144 0 WS[]",
            "MPPEM[] PUSH[] 80 GTEQ[] MPPEM[] PUSH[] 144 LT[] AND[] IF[]",
            "PUSH[] 144 1 WS[] PUSH[] 145 MPPEM[] PUSH[] 80 SUB[] WS[]",
            "PUSH[] 0 0 WS[] PUSH[] 32 0 WS[] PUSH[] 64 0 WS[] PUSH[] 96 0 WS[] PUSH[] 128 0 WS[]",
            "PUSH[] 16 4096 WS[] PUSH[] 48 -4096 WS[] PUSH[] 80 4096 WS[] PUSH[] 112 -4096 WS[]",
            "PUSH[] " + " ".join(map(str, reversed(sines[1:]))) + " 1 15 1 LOOPCALL[] POP[]",
            "EIF[]",
        ]
    )
    fpgm = prism_function()
    for tag, prog in [("fpgm", fpgm), ("prep", prep)]:
        fb.font[tag] = newTable(tag)
        fb.font[tag].program = prog
    gasp = newTable("gasp")
    gasp.version = 1
    gasp.gaspRange = {0xFFFF: 0x000F}
    fb.font["gasp"] = gasp
    m = fb.font["maxp"]
    m.maxStorage, m.maxFunctionDefs, m.maxStackElements = 146, 2, 24
    m.maxSizeOfInstructions = max(len(fpgm.getBytecode()), len(prep.getBytecode()), 4)
    head = fb.font["head"]
    head.flags |= 4
    head.created = head.modified = build_timestamp()
    raw = io.BytesIO()
    fb.save(raw)
    sfnt.ZLIB_COMPRESSION_LEVEL = 9
    buf = io.BytesIO()
    fb.font.flavor = "woff"
    fb.save(buf)
    return raw.getvalue(), buf.getvalue()


def ribbon():
    # Each 16-column block repeats the same glyphs a quarter turn later.
    block = "".join(chr(FIRST + x) for x in range(QUARTER))
    return "".join(
        "<i>"
        + "".join(f'<b style="--q:{(x + j) % 4}">{block}</b>' for x in range(5))
        + "</i>"
        for j in range(4)
    )


def main():
    raw, packed = build()
    page = (ROOT / "afterglow.template.html").read_text(encoding="utf8")
    rng = Random(7)
    stars = ",".join(
        f"{rng.randrange(1000) / 10}cqw {rng.randrange(560) / 10}cqw 0 {rng.choice(['0', '0', '.04cqw'])} {rng.choice(['#fffb', '#aef8', '#fdff'])}"
        for _ in range(116)
    )
    page = page.replace("{{STARS}}", stars)
    page = page.replace("{{FONT}}", b64encode(packed).decode()).replace(
        "{{RIBBON}}", ribbon()
    )
    page = page.replace(
        "{{BUBBLES}}", "".join(f'<b style="--i:{i}"></b>' for i in range(24))
    )
    page = page.replace(
        "{{PORTALS}}", "".join(f'<i style="--i:{i}">O</i>' for i in range(20))
    )
    page = page.replace(
        "{{STARFIELD}}", '<div class="dust distant"></div><div class="dust"></div>'
    )
    page = page.replace(
        "{{RIDGE}}",
        '<i class="sun">S</i>'
        '<i class="ridge far">MMM</i><i class="ridge mid">MMM</i>'
        '<i class="ridge near">MMM</i><div class="floor"></div>',
    )
    page = page.replace(
        "{{ORCA}}",
        '<div class="swimmer"><div class="orca"><i>KUV</i><i>W</i><i>H</i></div></div>',
    )
    page = page.replace("{{TITLE}}", '<div class="logo"><i>T</i><b></b><b></b></div>')
    assert "{{" not in page
    intro = "\n".join(line.strip() for line in page.splitlines()).encode("utf8")
    print(
        f"TTF {len(raw)} B, WOFF {len(packed)} B, offline HTML {len(intro)} B, spare {SIZE - len(intro)} B"
    )
    if max(len(intro), len(raw)) > SIZE:
        raise ValueError("64 KiB budget exceeded")
    (ROOT / "Afterglow.ttf").write_bytes(raw)
    (ROOT / "afterglow.html").write_bytes(intro)


if __name__ == "__main__":
    main()
