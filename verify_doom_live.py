"""Verify the Live font with HarfBuzz, optionally exercising Chrome offline."""

import io
import re
import sys
from base64 import b64decode
from collections import deque
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

import uharfbuzz as hb
from fontTools.ttLib import TTFont

from doom_live import EM, ROOT, WAD, Level

PAGE = ROOT / "doom-live.html"


def verify_font():
    page = PAGE.read_bytes()
    assert b"default-src 'none'" in page
    assert not re.search(
        rb"<(script|img|canvas|svg|video|iframe|object|link)\b|javascript:|@import|{{",
        page,
        re.IGNORECASE,
    )
    (url,) = re.findall(rb"url\(([^)]*)\)", page)
    assert url.startswith(b"data:font/woff;base64,")
    font = TTFont(
        io.BytesIO(b64decode(url.split(b",")[1], validate=True)), recalcTimestamp=False
    )
    disk = TTFont(ROOT / "DoomType-Live.ttf")
    for tag in ("glyf", "cmap", "loca", "COLR", "CPAL", "hmtx", "GSUB"):
        assert font.getTableData(tag) == disk.getTableData(tag), tag
    font.flavor = None
    out = io.BytesIO()
    font.save(out)
    hbfont = hb.Font(hb.Face(out.getvalue()))

    def read(text, **features):
        b = hb.Buffer()
        b.add_str(text)
        b.guess_segment_properties()
        hb.shape(hbfont, b, features)
        return EM - sum(g.x_advance for g in b.glyph_positions)

    for i, k in enumerate("xwasdfqem", 1):
        assert read("WASD@#X" + k, calt=1) == i * 100
    for i in range(105):
        assert read("#", tick=1 + i) == (i + 1) % 105
    for i in range(120):
        for delta in (-1, 0, 1):
            assert read("\uf000", dirn=2 + delta, turn=1 + i) == (i + delta) % 120
    for op, delta in enumerate((0, 1, -1, -10)):
        for i in range(51):
            assert read("\uf001", incr=1 + i + 51 * op) == min(50, max(0, i + delta))

    level = Level(WAD)
    sight = level.sight()
    for y in range(level.height):
        # Bound HarfBuzz's per-face cache of distinct feature combinations.
        hbfont = hb.Font(hb.Face(out.getvalue()))
        for x in range(level.width):
            features = {
                "ybnk": 1 + y // 64,
                "ypos": 1 + y % 64,
                "xbnk": 1 + x // 64,
                "xpos": 1 + x % 64,
            }
            assert read("@", **features) == level.grid.getpixel((x, y)), (x, y)
            assert read("@", sght=1, **features) == sight.getpixel((x, y)), (x, y)
    assert sight.getpixel(level.cell(level.spawn)) == 0
    for i, t in enumerate(level.guards):
        assert sight.getpixel(level.cell(t)) & (1 << i)
    # Verify that the walkable component of spawn includes the exit trigger.
    seen = {level.cell(level.spawn)}
    todo = deque(seen)
    while todo:
        x, y = todo.popleft()
        for point in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if point not in seen and level.grid.getpixel(point):
                seen.add(point)
                todo.append(point)
    u, v = level.cell(level.switches[0])
    assert min((x - u) ** 2 + (y - v) ** 2 for x, y in seen) * level.step**2 < 60**2
    print(
        f"Verified the embedded font, command and counter transitions, {level.width * level.height:,} height and sight pairs, and exit reachability."
    )


def verify_browser():
    from playwright.sync_api import sync_playwright

    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(java_script_enabled=False, offline=True)
        client = page.context.new_cdp_session(page)
        client.send("DOM.enable")
        client.send("CSS.enable")
        source = PAGE.read_text(encoding="utf8")

        def start(x=1856, y=1600, wounds=0):
            # Only seed the starting registers. Chrome runs the same page and font.
            text = source.replace("initial-value:1856", f"initial-value:{x}").replace(
                "initial-value:1600", f"initial-value:{y}"
            )
            if wounds:
                text = re.sub(
                    r"(@property --wounds\{[^}]+initial-value:)0",
                    rf"\g<1>{wounds}",
                    text,
                )
            path = Path(tmp) / "test.html"
            path.write_text(text, encoding="utf8")
            page.goto(path.as_uri())
            root = client.send("DOM.getDocument")["root"]["nodeId"]
            main = client.send(
                "DOM.querySelector", {"nodeId": root, "selector": "main"}
            )["nodeId"]

            def read():
                css = client.send("CSS.getComputedStyleForNode", {"nodeId": main})[
                    "computedStyle"
                ]
                return {
                    prop["name"][2:]: round(float(prop["value"]))
                    for prop in css
                    if prop["name"].startswith("--")
                    and re.fullmatch(r"-?[0-9.]+", prop["value"])
                }

            return read

        def check(predicate, seconds=5):
            deadline = monotonic() + seconds
            while monotonic() < deadline:
                page.wait_for_timeout(65)
                state = read()
                if predicate(state):
                    return state
            raise AssertionError(state)

        read = start()
        check(lambda s: s["clock"] > 1 and s["cell"] == 1024)
        page.keyboard.press("w")
        check(lambda s: s["oldY"] < 1520)
        page.keyboard.press("x")
        check(lambda s: s["cmd"] == 100)
        page.wait_for_timeout(180)
        pos = read()["oldY"]
        page.keyboard.press("d")
        check(lambda s: s["ang"] > 1 and s["oldY"] == pos)
        page.keyboard.press("m")
        check(lambda s: s["cmd"] == 900)
        page.wait_for_timeout(180)
        clock = read()["clock"]
        page.wait_for_timeout(300)
        assert read()["clock"] == clock
        read = start(3712, 896)
        check(lambda s: s["seen"] == 2)
        page.keyboard.press("f")
        check(lambda s: s["hits1"] == 2 and s["used"] >= 2)
        page.keyboard.press("x")
        read = start(3712, 896, 3)
        check(lambda s: s["wounds"] == 4, 10)
        read = start(3680, 2400, 2)
        check(lambda s: s["wounds"] == 1)
        read = start(3744, 2752)
        check(lambda s: s["won"] == 1)
        browser.close()
        print(
            "Passed offline Chrome movement, turn, pause, combat, death, medikit and exit checks with JavaScript disabled."
        )


if __name__ == "__main__":
    verify_font()
    if "--browser" in sys.argv:
        verify_browser()
