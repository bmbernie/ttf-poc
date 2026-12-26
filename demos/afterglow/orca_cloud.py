"""Sample one side of an orca. The opposite side reuses the same glyphs at negative depth."""

from math import cos, pi, sin, sqrt

from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables.TupleVariation import TupleVariation


def profile(stations, t):
    """Interpolate neighbouring cross sections along a body or fin."""
    i = min(int(t), len(stations) - 2)
    u = t - i
    a, b, c, d = (
        stations[max(0, min(len(stations) - 1, j))] for j in (i - 1, i, i + 1, i + 2)
    )
    return tuple(
        y
        + 0.5
        * u
        * ((z - x) + u * ((2 * x - 5 * y + 4 * z - w) + u * (3 * (y - z) + w - x)))
        for x, y, z, w in zip(a, b, c, d)
    )


def surfaces():
    # X runs from flukes to snout, Y points up, Z points toward the viewer.
    layers = {k: [] for k in "DEFGIJL"}

    def dot(key, x, y, z):
        layers[key].append((round(x), round(y), round(z)))

    # X, centreline, vertical radius, half-width.
    body = [
        (-196, 0, 4, 6),
        (-170, 0, 9, 7),
        (-140, 3, 12, 9),
        (-110, 6, 16, 14),
        (-78, 8, 23, 20),
        (-45, 8, 33, 27),
        (-10, 7, 43, 33),
        (26, 5, 49, 40),
        (60, 2, 52, 43),
        (95, 0, 51, 42),
        (130, -1, 48, 40),
        (163, -3, 43, 36),
        (192, -5, 36, 30),
        (212, -9, 26, 23),
        (224, -13, 16, 15),
        (228, -14, 2, 2),
    ]
    for row in range(76):
        x, center, radius, width = profile(body, row / 5)
        n = max(3, round(pi * (radius + width) / 14))
        for j in range(n + 1):
            theta = pi * j / n
            y = center + radius * cos(theta)
            z = width * sin(theta)
            # White jaw, belly blaze and upswept patch near the tail.
            belly = y < center - radius * (0.56 + 0.16 * cos((x - 90) / 39)) and x > -97
            flank = ((x + 39) / 48) ** 2 + ((y + 23 + 0.29 * x) / 9) ** 2 < 1
            jaw = x > 137 and y < -25 + 0.11 * (x - 137)
            saddle = ((x + 31) / 25) ** 2 + ((y - 30 + 0.39 * (x + 31)) / 11) ** 2 < 1
            patch = ((x - 151) / 23) ** 2 + ((y - 11 + 0.15 * (x - 151)) / 10) ** 2 < 1
            if patch:
                continue
            key = (
                "F"
                if belly or flank or jaw
                else "G"
                if saddle
                else "E"
                if y < center - 6
                else "D"
            )
            dot(key, x, y, z)

    # Denser points make the white eye patch legible at thumbnail size.
    for u in range(-21, 22, 4):
        for v in range(-9, 10, 4):
            if (u / 23) ** 2 + (v / 10) ** 2 < 1:
                h = 11 + v - 0.15 * u
                dot(
                    "F",
                    151 + u,
                    h,
                    (38 - u * 0.15) * sqrt(1 - ((h + 2) / (45 - u * 0.15)) ** 2),
                )
    dot("F", 182, -4, 33)

    # Swept dorsal fin, near pectoral fin and one horizontal fluke.
    # Each pair of 3D edge points defines a row across the surface.
    fins = {
        "J": [
            (-29, 44, 4, 56, 53, 4),
            (-13, 64, 3, 30, 68, 3),
            (-10, 86, 2, 14, 88, 2),
            (-12, 108, 1, 3, 108, 1),
            (-17, 126, 0, -13, 126, 0),
        ],
        "I": [
            (75, -21, 40, 123, -27, 36),
            (63, -43, 54, 110, -49, 51),
            (44, -67, 65, 91, -73, 63),
            (39, -85, 69, 62, -90, 68),
            (41, -88, 69, 50, -91, 69),
        ],
        "L": [
            (-216, 0, 0, -181, 0, 0),
            (-226, 1, 12, -183, 0, 12),
            (-228, 3, 32, -191, 2, 32),
            (-236, 5, 54, -213, 5, 54),
            (-241, 6, 66, -239, 6, 66),
        ],
    }
    for key, edges in fins.items():
        for i in range(17):
            x, y, z, a, b, c = profile(edges, i / 4)
            count = max(1, round((a - x) / 6))
            for j in range(count + 1):
                f = j / count
                dot(key, x + (a - x) * f, y + (b - y) * f, z + (c - z) * f)
    return layers


def stroke(x):
    # Two quadrature weights give a travelling vertical wave. Motion grows
    # toward the peduncle and the tips of the flukes, leaving the head steady.
    t = max(0, (74 - x) / 315)
    return round(55 * t * t * cos(3.5 * t)), round(55 * t * t * sin(3.5 * t))


DIAMOND_ANCHORS = [(12, 256), (256, 256), (436, 256), (256, 146)]


def add_cloud(glyphs, cmap, variations):
    # Four anchored diamond glyphs keep every component offset within signed
    # 8-bit (-128..127), and symmetric axes use one full-span tuple.
    for i, (ax, ay) in enumerate(DIAMOND_ANCHORS):
        dot = TTGlyphPen(None)
        dot.moveTo((ax - 2, ay))
        for p in [(ax, ay + 2), (ax + 2, ay), (ax, ay - 2)]:
            dot.lineTo(p)
        dot.closePath()
        name = f"d2_{i}"
        glyphs[name] = dot.glyph()
        variations[name] = []
    for key, points in surfaces().items():
        strokes = [stroke(x) for x, y, z in points]
        axis_deltas = {
            "YAWZ": [(2 * z, 0) for x, y, z in points],
            "PITZ": [(0, 2 * z) for x, y, z in points],
            "WAVE": [(0, 2 * a) for a, b in strokes],
            "BEAT": [(0, 2 * b) for a, b in strokes],
        }
        active = {
            ax: d for ax, d in axis_deltas.items() if any(dx or dy for dx, dy in d)
        }
        pen = TTGlyphPen(glyphs)
        for (x, y, z), (a, b) in zip(points, strokes):
            bx = x - (z if "YAWZ" in active else 0)
            by = (
                y
                - (z if "PITZ" in active else 0)
                - (a if "WAVE" in active else 0)
                - (b if "BEAT" in active else 0)
            )
            best = min(
                range(len(DIAMOND_ANCHORS)),
                key=lambda i: max(
                    abs(bx - (DIAMOND_ANCHORS[i][0] - 256)),
                    abs(by - (DIAMOND_ANCHORS[i][1] - 256)),
                ),
            )
            ax, ay = DIAMOND_ANCHORS[best]
            pen.addComponent(f"d2_{best}", (1, 0, 0, 1, bx - (ax - 256), by - (ay - 256)))
        glyphs[key] = pen.glyph()
        cmap[ord(key)] = key
        variations[key] = [
            TupleVariation({ax: (0, 1, 1)}, d + [(0, 0)] * 4)
            for ax, d in active.items()
        ]
