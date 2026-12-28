"""Trefoil geometry shared by Orbit Loom and Afterglow."""

from math import cos, sin, sqrt, tau


def curve(t):
    return (
        50 * (sin(t) + 2 * sin(2 * t)),
        50 * (cos(t) - 2 * cos(2 * t)),
        -62 * sin(3 * t),
    )


def unit(v):
    length = sqrt(sum(x * x for x in v))
    return [x / length for x in v]


def knot(rings):
    # Sample one static trefoil tube. The radial basis is perpendicular
    # to the tangent, so the cross sections stay round around each bend.
    clouds = [[] for _ in range(3)]
    for i in range(rings):
        t = tau * i / rings
        x, y, z = curve(t)
        a, b, c = unit([u - v for u, v in zip(curve(t + 0.001), curve(t - 0.001))])
        nx, ny, _ = unit((-b, a, 0))
        for j in range(12):
            angle = tau * j / 12 + 4 * t
            u, v = 28 * cos(angle), 28 * sin(angle)
            clouds[j // 4].append(
                (
                    x + nx * u - c * ny * v,
                    y + ny * u + c * nx * v,
                    z + (a * ny - b * nx) * v,
                )
            )
    return clouds
