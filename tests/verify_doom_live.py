"""Verify the Live font with HarfBuzz, optionally exercising Chrome offline."""

import io
import json
import re
import sys
from base64 import b64decode
from collections import deque
from itertools import pairwise, permutations, product
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

import uharfbuzz as hb
from fontTools.ttLib import TTFont
from PIL import Image

from doom.live.doom_level import MAX_STEP_UP
from doom.live.doom_live import EM, ROOT, SENSORS, WAD, Level

PAGE = ROOT / "doom-live.html"


def verify_font(page_path=PAGE, level=None):
    page = page_path.read_bytes()
    assert b"default-src 'none'" in page
    # Only the empty keyboard timing elements may use SVG. All graphics
    # remain font outlines, and the input path must be entirely scriptless.
    without_sensors = page
    for sensor in SENSORS.values():
        assert page.count(sensor.encode()) == 1
        without_sensors = without_sensors.replace(sensor.encode(), b"")
    assert not re.search(
        rb"<(script|img|canvas|svg|video|iframe|object|link)\b|javascript:|@import|{{",
        without_sensors,
        re.IGNORECASE,
    )
    (url,) = re.findall(rb"url\(([^)]*)\)", page)
    assert url.startswith(b"data:font/woff;base64,")
    font = TTFont(
        io.BytesIO(b64decode(url.split(b",")[1], validate=True)), recalcTimestamp=False
    )
    disk = TTFont(page_path.with_name("DoomType-Live.ttf"))
    for tag in ("glyf", "cmap", "loca", "COLR", "CPAL", "hmtx", "GSUB"):
        assert font.getTableData(tag) == disk.getTableData(tag), tag
    disk.close()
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

    # The latest three keys and the repeat phase must be readable even
    # when Chrome batches several changes into one layout pass.
    keys = "xwasdfqe"
    for prefix in ("", "W", "AS"):
        for chord in product(keys, repeat=3):
            text = prefix + "".join(chord)
            digits = sum(keys.index(k) * 8**i for i, k in enumerate(reversed(chord)))
            assert read(text, calt=1) == 1 + 512 * ((len(text) - 1) % 3) + digits, text
    assert read("w", calt=1) == 506
    assert read("WW", calt=1) == 970
    assert read("W" * 300, calt=1) == 1098
    assert read("WASD@#M", calt=1) == 1540
    for phase in range(3):
        for key, base in (("m", 1540), ("r", 1537)):
            assert read("w" * phase + key, calt=1) == base + phase
            assert read(key + "d", calt=1) == read("xd", calt=1)
    for i in range(105):
        assert read("\uf005", tick=1 + i) == (i + 1) % 105
    for i in range(120):
        for delta in (-1, 0, 1):
            assert read("\uf000", dirn=2 + delta, turn=1 + i) == (i + delta) % 120
    for op, delta in enumerate((0, 1, -1, -10)):
        for i in range(51):
            assert read("\uf001", oper=1 + op, incr=1 + i) == min(50, max(0, i + delta))

    if level is None:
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
            assert read("\uf004", **features) == level.grid.getpixel((x, y)), (x, y)
            assert read("\uf004", sght=1, **features) == sight.getpixel((x, y)), (x, y)
    assert sight.getpixel(level.cell(level.spawn)) == 1 << 8
    assert {d.sector for d in level.panels} == {4, 68, 76, 81}
    for key in ("r", "R", " "):
        for i in range(10):
            assert read("w" * i + key, calt=1) == 1537 + i % 3
            assert read("w" * i + key + "d", calt=1) == read("w" * i + "xd", calt=1)

    for i, t in enumerate(level.guards):
        assert sight.getpixel(level.cell(t)) & (1 << i)
    # Verify that the walkable component of spawn includes the exit trigger.
    seen = {level.cell(level.spawn)}
    todo = deque(seen)
    while todo:
        x, y = todo.popleft()
        highest = level.grid.getpixel((x, y)) + MAX_STEP_UP
        for point in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if point not in seen and 0 < level.grid.getpixel(point) <= highest:
                seen.add(point)
                todo.append(point)
    u, v = level.cell(level.switches[0])
    assert min((x - u) ** 2 + (y - v) ** 2 for x, y in seen) * level.step**2 < 60**2
    print(
        f"Verified the embedded font, command and counter transitions, {level.width * level.height:,} height and sight pairs, and exit reachability."
    )


def verify_switches(page, start):
    """Use native key events. Exercise each axis against every other axis."""
    active = set()
    axes = ("ws", "ad", "qe")

    def press(keys):
        for k in keys:
            page.keyboard.down(k)
            active.add(k)

    def release(keys):
        for k in keys:
            page.keyboard.up(k)
            active.remove(k)

    def expect(label, delay=95):
        page.wait_for_timeout(delay)
        want = sum(1 << "wasdfqe".index(k) for k in active)
        state = read()
        # Allow the text field, SMIL and the registered output to pass
        # through separate layouts on slower renderers.
        for extra in (110, 220, 350):
            if state["chord"] == want:
                break
            page.wait_for_timeout(extra)
            state = read()
        # A merged keyup can leave an inferred survivor for one second.
        # Only allow that grace on a final, explicitly provisional release.
        if not want and state["chord"] and state["unconfirmed"]:
            page.wait_for_timeout(300)
            state = read()
        assert state["chord"] == want, (
            label,
            active,
            want,
            {
                k: state[k]
                for k in (
                    "chord",
                    "held",
                    "release",
                    "releases",
                    "retired",
                    "ups",
                    "cmd",
                    "clock",
                    "wounds",
                )
            },
        )
        return state

    # Check real camera movement across both reversal orders, with and
    # without a gap, in the actual level at spawn (not just the key mask).
    for first, last in ("qe", "eq"):
        for overlap, gap in ((False, 0), (True, 0), (False, 105), (True, 105)):
            read = start()
            expect("spawn", 220)
            press("w")
            expect("walk")
            press(first)
            expect("walk + turn")
            for old, new in ((first, last), (last, first), (first, last)):
                if overlap:
                    press(new)
                    page.wait_for_timeout(gap)
                    release(old)
                else:
                    release(old)
                    page.wait_for_timeout(gap)
                    press(new)
                label = ("w", old, new, overlap, gap)
                before = expect(label)
                after = expect(label, 180)
                delta = (after["ang"] - before["ang"] + 60) % 120 - 60
                assert delta * (1 if new == "e" else -1) > 0, (label, delta)
                assert (before["oldX"], before["oldY"]) != (
                    after["oldX"],
                    after["oldY"],
                ), label
            release(last)
            straight = expect("return to W", 195)
            walking = expect("keep walking beyond the old timeout", 425)
            assert walking["ang"] == straight["ang"]
            assert (walking["oldX"], walking["oldY"]) != (
                straight["oldX"],
                straight["oldY"],
            )
            release("w")
            expect("stop", 310)
    print(
        "Passed 24 forward turn reversals, checking movement and heading.", flush=True
    )
    # Coalesce a final auto-repeat with the replacement in one field
    # update. Sending two down() calls can let a layout pass between them.
    for axis, base in (("ad", "w"), ("ws", "d"), ("qe", "w")):
        for old, new in (axis, axis[::-1]):
            read = start()
            expect("spawn", 200)
            press(base + old)
            expect("before batch")
            page.keyboard.insert_text(old + new)
            active.add(new)
            release(old)
            expect(("batch", old, new), 160)
            release(new + base)
            expect("stop", 310)
    print("Passed 6 batched repeat and reversal checks.", flush=True)
    checked = set()
    flips = 0
    for axis in axes:
        other = [pair for pair in axes if pair != axis]
        for i, parts in enumerate(product(*[("", *pair) for pair in other], ("", "f"))):
            # A fresh spawn per group avoids walls, enemy deaths and empty ammo.
            read = start()
            expect("idle", 175)
            base = "".join(parts)
            for key in base:
                press(key)
                expect(("build", base, key), 55)
            checked.add(frozenset(active))
            first, last = axis if i % 2 else axis[::-1]
            press(first)
            expect(("add", base, first))
            checked.add(frozenset(active))
            for old, new, overlap in ((first, last, True), (last, first, False)):
                label = (base, old, new, overlap)
                if overlap:
                    press(new)
                    page.wait_for_timeout(75 if i % 2 else 0)
                    release(old)
                else:
                    release(old)
                    page.wait_for_timeout(0 if i % 2 else 75)
                    press(new)
                expect(label, 125)
                # Only the replacement key repeats, as on Windows.
                for _ in range(3):
                    page.keyboard.down(new)
                    page.wait_for_timeout(30)
                expect(label)
                flips += 1
                checked.add(frozenset(active))
            release(first + base)
            expect(("release", base, first), 315)
        print(
            f"Passed {axis.upper()} switches with each movement and fire combination.",
            flush=True,
        )
    assert len(checked) == 54 and flips == 108
    print(
        f"Passed {len(checked)} movement/fire combinations and {flips} axis changes.",
        flush=True,
    )


def verify_actions(page, start):
    """Visit every press order and unwind each prefix one key at a time."""
    axes = ("ws", "ad", "qe", "f")
    seen = set()

    def expect(stack, label):
        expected = sum(1 << "wasdfqe".index(k) for k in stack)
        for delay in (95, 130, 220, 350):
            page.wait_for_timeout(delay)
            state = read()
            if state["chord"] == expected:
                return
        raise AssertionError(
            (
                label,
                stack,
                expected,
                {
                    k: state[k]
                    for k in ("chord", "held", "releases", "retired", "cmd", "clock")
                },
            )
        )

    def visit(stack, remaining):
        seen.add(stack)
        for axis in remaining:
            for key in axis:
                page.keyboard.down(key)
                expect(stack + key, "press")
                visit(stack + key, [a for a in remaining if a != axis])
                page.keyboard.up(key)
                expect(stack, "release " + key)

    for axis in axes:
        read = start()
        for key in axis:
            page.keyboard.down(key)
            expect(key, "press")
            visit(key, [a for a in axes if a != axis])
            page.keyboard.up(key)
            expect("", "stop")
        print(f"Passed {len(seen)} ordered chords so far.", flush=True)
    # A press and release in one update should leave the held base intact.
    taps = 0
    for base in "wasdfqe":
        read = start()
        page.keyboard.down(base)
        expect(base, "hold")
        for axis in axes:
            if base not in axis:
                for key in axis:
                    for _ in range(2):
                        page.keyboard.press(key)
                        expect(base, ("tap", key))
                    taps += 1
        page.keyboard.up(base)
        expect("", "stop after taps")
    # If the newest key repeats as the penultimate key is released, the
    # earlier actions must still be held after that correction.
    for stack in ("wdf", "wdqf", "fqaw", "sefd"):
        read = start()
        for i, key in enumerate(stack):
            page.keyboard.down(key)
            expect(stack[: i + 1], "build")
        page.keyboard.up(stack[-2])
        page.keyboard.down(stack[-1])
        remaining = stack[:-2] + stack[-1]
        expect(remaining, "repeat after inner release")
        while remaining:
            page.keyboard.up(remaining[-1])
            remaining = remaining[:-1]
            expect(remaining, "unwind")
    assert len(seen) == 355 and taps == 36
    print(
        "Passed 355 press orders, 355 releases, 36 double taps during holds and 4 inner releases."
    )


def assert_stopped(before, after, label):
    # The camera uses the collision-checked px/py immediately. At release
    # oldX/oldY can lag by one layout. They must catch up by the second read.
    for key in ("px", "py", "ang", "used"):
        assert after[key] == before[key], (label, key, before[key], after[key])
    for stored, camera in (("oldX", "px"), ("oldY", "py")):
        assert after[stored] == after[camera], (
            label, stored, after[stored], after[camera]
        )


def verify_recovery(page, start):
    """Play one uninterrupted session. No reload, X or focus change between chords."""
    read = start()
    keys = "wasdfqe"
    idle = ("chord", "held", "retired", "mouse", "space", "upHeld", "downHeld")
    idle += tuple(prefix + k for k in keys for prefix in ("press", "order", "ttl"))

    def expect(label, expected, timeout):
        deadline = monotonic() + timeout
        while True:
            page.wait_for_timeout(40)
            state = read()
            wrong = {k: (v, state[k]) for k, v in expected.items() if state[k] != v}
            if not wrong:
                return state
            if monotonic() >= deadline:
                raise AssertionError((label, "expected/actual", wrong))

    count = 0
    for order in permutations(range(3)):
        for stack in ("saq", "wde", "waf", "sdf"):
            releases = "".join(stack[i] for i in order)
            label = (count, stack, releases)
            for i, key in enumerate(stack):
                page.keyboard.down(key)
                held = stack[: i + 1]
                mask = sum(1 << keys.index(k) for k in held)
                expect(label, {"chord": mask, **{"press" + k: 1 for k in held}}, 0.55)
            for _ in range(3):
                page.keyboard.down(stack[-1])
                page.wait_for_timeout(34)
            for key in releases:
                page.keyboard.up(key)
                if count % 3:
                    page.wait_for_timeout(5 if count % 3 == 1 else 18)
            # Bound recovery even when the renderer merges all three releases.
            stopped = expect(label, dict.fromkeys(idle, 0), 1.35)
            page.wait_for_timeout(180)
            after = read()
            assert after["clock"] != stopped["clock"] and after["focused"], label
            for k in idle:
                assert after[k] == stopped[k], (label, k, stopped[k], after[k])
            assert_stopped(stopped, after, label)
            count += 1
    print(f"Passed {count} rapid releases in one continuous game.", flush=True)


def verify_signals(page, start, client):
    """Drive the DOM through physical keys, focus changes and pointer clicks."""

    def expect(keys, **signals):
        want = sum(1 << "wasdfqe".index(k) for k in keys)
        expected = dict(chord=want, **signals)
        for delay in (130, 140, 260):
            page.wait_for_timeout(delay)
            state = read()
            if all(state[k] == v for k, v in expected.items()):
                return state
        raise AssertionError(
            (
                keys,
                expected,
                {
                    k: state[k]
                    for k in (
                        *expected,
                        "held",
                        "upPhase",
                        "pending",
                        "candidate",
                        "cadence",
                        "cmd",
                        "blurPhase",
                    )
                },
            )
        )

    def hold(stack):
        for i, k in enumerate(stack):
            page.keyboard.down(k)
            expect(stack[: i + 1])

    def unwind(stack):
        while stack:
            page.keyboard.up(stack[-1])
            stack = stack[:-1]
            expect(stack)

    # On a slow frame the S release can win the held sensor while the W
    # packet arrives separately. Reproduce that signal order regardless of
    # display refresh rate. After the swap even W repeats must preserve F.
    read = start()
    hold("efs")
    page.keyboard.up("s")
    expect("ef", pending=1)
    frame = client.send("Page.getFrameTree")["frameTree"]["frame"]["id"]
    sheet = client.send("CSS.createStyleSheet", {"frameId": frame})["styleSheetId"]
    client.send(
        "CSS.setStyleSheetText",
        {"styleSheetId": sheet, "text": "main{--held:0!important}"},
    )
    page.keyboard.down("w")
    expect("efw", held=0)
    client.send("CSS.setStyleSheetText", {"styleSheetId": sheet, "text": ""})
    for _ in range(3):
        page.keyboard.down("w")
        page.wait_for_timeout(34)
    expect("efw", pressf=1, pending=0, candidate=0)
    unwind("efw")
    print("Passed repeated W after S release while holding E and F.", flush=True)

    # A single animation sample can carry both W repeats in the text but
    # only one keypress pulse. Reproduce the split without relying on load.
    hold("fqaw")
    page.keyboard.up("a")
    expect("fqa", pending=1)
    client.send(
        "CSS.setStyleSheetText",
        {
            "styleSheetId": sheet,
            "text": "main{--held:1!important;--cadence:1!important}",
        },
    )
    page.keyboard.insert_text("ww")
    expect("fqw", pending=0, candidate=0, pressa=0)
    client.send("CSS.setStyleSheetText", {"styleSheetId": sheet, "text": ""})
    page.keyboard.down("w")
    expect("fqw")
    unwind("fqw")
    hold("d")
    unwind("d")
    print("Passed batched W repeats after releasing A from F+Q+A+W.", flush=True)

    # Chrome sometimes delivers all three keyups as a single SMIL event.
    # Recreate that observable prefix deterministically by withholding the
    # other two events. First retain the older actions, then clear them if
    # there is no further evidence for either of them.
    read = start()
    hold("saq")
    page.keyboard.up("q")
    expect("sa", unconfirmed=1, releaseGrace=1)
    page.wait_for_timeout(1050)
    expect("", pending=0, retired=0, unconfirmed=0, presss=0, pressa=0)
    page.keyboard.up("a")
    page.keyboard.up("s")
    expect("")
    hold("w")
    page.wait_for_timeout(1200)
    expect("w", unconfirmed=0)
    page.keyboard.down("d")
    expect("wd")
    page.keyboard.up("d")
    expect("w")
    page.keyboard.down("w")
    page.wait_for_timeout(1200)
    expect("w", unconfirmed=0)
    unwind("w")
    print("Passed merged release recovery and long confirmed holds.", flush=True)

    verify_recovery(page, start)

    # A captured W+D trace ended a burst of repeats 5 ms before W came
    # up. D resumed repeating after 310 ms. Check both the corrected
    # action and the next opposite tap, which used to inherit a stale W.
    for stack in ("wd", "wa", "sa", "sd", "wdf", "fqaw"):
        read = start()
        hold(stack)
        key = stack[-1]
        page.keyboard.down(key)
        page.keyboard.up(stack[-2])
        page.wait_for_timeout(310)
        for _ in range(4):
            page.keyboard.down(key)
            page.wait_for_timeout(34)
        remaining = stack[:-2] + key
        expect(remaining)
        unwind(remaining)
        page.keyboard.press("s")
        expect("", retired=0)
    print("Passed six repeat bursts interrupted by a release.", flush=True)

    # Reproduce the captured "dad" -> "aad" history. When the caret is
    # before the final D, each new key used to repeat the D action.
    read = start()
    for key in "dad":
        hold(key)
        unwind(key)
    page.keyboard.press("ArrowLeft")
    expect("")
    for key in "awsdsw":
        hold(key)
        unwind(key)
    page.keyboard.press("End")
    expect("")
    hold("wa")
    unwind("wa")
    print("Passed mid-text insertion and return to the end.", flush=True)

    # Either the older key came up and the newest key is auto-repeating,
    # or the newest came up and was pressed again after a gap.
    for stack in ("wd", "dw", "sa", "wdf", "wdqf", "fqaw"):
        read = start()
        for fresh, gap in ((False, 195), (False, 540), (True, 240)):
            hold(stack)
            newest = stack[-1]
            page.keyboard.up(newest if fresh else stack[-2])
            page.wait_for_timeout(gap)
            page.keyboard.down(newest)
            page.wait_for_timeout(380 if fresh else 38)
            page.keyboard.down(newest)
            remaining = stack if fresh else stack[:-2] + newest
            expect(remaining)
            unwind(remaining)
    print(
        "Passed delayed repeats and fresh re-presses for six ordered chords.",
        flush=True,
    )

    read = start()
    hold("w")
    page.keyboard.press("Space")
    page.wait_for_timeout(1150)
    expect("w", unconfirmed=0)
    page.keyboard.down("Space")
    expect("w", space=1, mouse=0)
    page.keyboard.down("d")
    expect("wd", space=1, mouse=0)
    page.keyboard.up("d")
    expect("w", space=1, mouse=0)
    page.keyboard.up("Space")
    expect("w", space=0, mouse=0, used=0)
    page.keyboard.press("Space")
    expect("w", space=0, mouse=0, used=0)
    page.mouse.move(410, 310)
    page.mouse.down()
    expect("w", mouse=1, space=0)
    page.mouse.up()
    expect("w", mouse=0, space=0)
    unwind("w")
    print("Passed independent Space, mouse and movement signals.", flush=True)

    # Playwright normally keeps a background page artificially focused.
    other = page.context.new_page()
    page.bring_to_front()
    for delay in (0, 700):
        for keys in ("w", "wa", "wdqf"):
            read = start()
            client.send("Emulation.setFocusEmulationEnabled", {"enabled": False})
            page.bring_to_front()
            hold(keys)
            before = read()["blurPhase"]
            other.bring_to_front()
            for k in keys:
                other.keyboard.up(k)
            if delay:
                page.wait_for_timeout(delay)
            page.bring_to_front()
            after = expect("", focused=1)
            assert after["blurPhase"] != before
            hold("s")
            unwind("s")
    other.close()
    print("Passed six tab switches with releases on the other tab.", flush=True)


def verify_navigation(page, start):
    """Observe actual keyups as well as the camera. The game stays offline."""

    def expect(stack="", motion=None, **extra):
        expected = {
            "upHeld": int(motion == "PageUp"),
            "downHeld": int(motion == "PageDown"),
            "chord": sum(1 << "wasdfqe".index(k) for k in stack),
            **extra,
        }
        for delay in (145, 110, 150, 215, 220):
            page.wait_for_timeout(delay)
            state = read()
            if all(state[k] == v for k, v in expected.items()):
                return state
        raise AssertionError(
            (
                stack,
                motion,
                expected,
                {
                    k: state[k]
                    for k in (
                        *expected,
                        "cmd",
                        "waiting",
                        "nav",
                        "resetScroll",
                        "upScroll",
                        "downScroll",
                        "scrollEnd",
                        "retired",
                    )
                },
            )
        )

    for motion in ("PageUp", "PageDown"):
        for first in (True, False):
            for first_up in (True, False):
                read = start()
                initial = expect()
                if first:
                    page.keyboard.down(motion)
                    expect("", motion)
                    page.keyboard.down("e")
                else:
                    page.keyboard.down("e")
                    expect("e")
                    page.keyboard.down(motion)
                both = expect("e", motion)
                moving = expect("e", motion)
                assert (moving["oldY"] - initial["oldY"]) * (
                    1 if motion == "PageDown" else -1
                ) > 0
                assert moving["ang"] != both["ang"]
                if first_up:
                    page.keyboard.up(motion)
                    expect("e")
                    expect("e")
                    page.keyboard.up("e")
                else:
                    page.keyboard.up("e")
                    expect("", motion)
                    expect("", motion)
                    page.keyboard.up(motion)
                expect()
                expect()
        for gap in (0, 30, 70):
            read = start()
            page.keyboard.down(motion)
            page.wait_for_timeout(gap)
            page.keyboard.down("a")
            expect("a", motion)
            page.keyboard.up(motion)
            expect("a")
            page.keyboard.up("a")
            expect()
        read = start()
        page.keyboard.down("a")
        expect("a")
        for repeats in (0, 7, 0, 4):
            page.keyboard.down(motion)
            if repeats:
                expect("a", motion)
                for _ in range(repeats):
                    page.keyboard.down(motion)
                    page.wait_for_timeout(35)
            page.keyboard.up(motion)
            page.wait_for_timeout(420)
            expect("a")
        page.keyboard.up("a")
        expect()
        print(
            f"Passed {motion} in both press and release orders, taps and repeats.",
            flush=True,
        )

    read = start()
    initial = expect()
    page.mouse.move(410, 310)
    for delta in (260, -260):
        page.mouse.wheel(0, delta)
        for _ in range(3):
            expect(oldY=initial["oldY"])
    print("Passed wheel isolation.", flush=True)

    for old, new in (("wa", "sd"), ("sd", "wa"), ("waq", "sde"), ("sde", "waq")):
        for release in (old, old[::-1]):
            read = start()
            for i, key in enumerate(old):
                page.keyboard.down(key)
                expect(old[: i + 1])
            for i, key in enumerate(new):
                page.keyboard.down(key)
                expect(old[i + 1 :] + new[: i + 1], retired=i + 1)
            for i, key in enumerate(release):
                page.keyboard.up(key)
                expect(new, retired=len(old) - i - 1)
            for i, key in enumerate(new[::-1]):
                page.keyboard.up(key)
                expect(new[: len(new) - 1 - i])
    print("Passed eight overlapping two- and three-axis reversals.", flush=True)


def verify_diagnostics(page_path=PAGE):
    """Inject a known extra action into a temporary diagnostic page only."""
    from playwright.sync_api import sync_playwright

    from .debug_live import open_game

    with TemporaryDirectory() as tmp:
        logs = Path(tmp) / "traces"
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            try:
                page = open_game(browser, Path(tmp), logs, page_path=page_path)
                status = page.locator("#status")
                status.filter(has_text="Watching").wait_for(timeout=5000)
                page.keyboard.press("z")
                page.wait_for_timeout(250)
                page.add_style_tag(content="main{--blocked:1!important}")
                page.wait_for_timeout(200)
                page.keyboard.down("w")
                page.locator("#game").filter(has_text="W").wait_for(timeout=5000)
                status.filter(has_text="1 saved").wait_for(timeout=5000)
                page.add_style_tag(content="main{--pressd:1!important}")
                status.filter(has_text="2 saved").wait_for(timeout=5000)
                page.keyboard.press("x")
                status.filter(has_text="3 saved").wait_for(timeout=5000)
                page.keyboard.up("w")
            finally:
                browser.close()
        blocked, auto, manual = sorted(logs.glob("trace-*.json"))
        report = json.loads(blocked.read_text(encoding="utf8"))
        assert report["reason"] == "blocked movement", report["reason"]
        sample = report["samples"][-1]
        assert sample["frameMs"] > 0 and sample["state"]["blocked"]
        assert sample["state"]["oldZ"] == sample["state"]["eyeZ"] == 1024
        data = json.loads(auto.read_text(encoding="utf8"))
        assert data["reason"] == "extra action"
        assert data["expected"] == ["w"] and data["observed"] == ["w", "d"], (
            data["expected"],
            data["observed"],
        )
        assert [e["key"] for e in data["events"]] == ["w"]
        assert json.loads(manual.read_text(encoding="utf8"))["reason"] == "manual"
        verify_browser(replay=auto, page_path=page_path)
    print(
        "Passed movement, frame timing and input capture, control filtering and script-free replay."
    )


def replay_traces(page, start, path):
    from .debug_live import LOGS, replay_plan

    paths = (
        sorted(LOGS.glob("trace-*.json"), reverse=True)
        if path in ("latest", "all")
        else [Path(path)]
    )
    count = 0
    failed = []
    for trace in paths:
        try:
            data = json.loads(trace.read_text(encoding="utf8"))
            if not isinstance(data, dict):
                raise ValueError("Invalid diagnostic trace")
            if path in ("latest", "all") and data.get("reason") not in (
                "extra action",
                "missing action",
            ):
                continue
            count += 1
            replay_trace(page, start, trace, data, *replay_plan(data))
        except (OSError, json.JSONDecodeError, AssertionError, ValueError) as exc:
            if path != "all":
                raise
            print(f"Failed {trace.name} with {exc}", flush=True)
            failed.append(trace.name)
        if path == "latest" and count:
            break
    if not count:
        raise SystemExit("No automatic control mismatches found")
    print(f"Passed {count - len(failed)} of {count} replays.", flush=True)
    if failed:
        raise SystemExit("Failed traces include " + ", ".join(failed))


def replay_trace(page, start, trace, data, plan, duration, expected):
    print(f"Replaying {trace.name} ({len(plan)} events, {duration} ms)", flush=True)
    read = start()
    page.mouse.move(410, 310)
    started = monotonic()

    def wait_until(ms):
        delay = ms - (monotonic() - started) * 1000
        if delay > 0:
            page.wait_for_timeout(delay)

    held = set()
    try:
        for ms, action, key in plan:
            wait_until(ms)
            if key == "Mouse":
                getattr(page.mouse, action)()
            else:
                getattr(page.keyboard, action)(key)
            (held.add if action == "down" else held.discard)(key)
        # Slow CDP dispatch can miss the original deadline. Always let the
        # last real release and the three-tick tap animation settle.
        page.wait_for_timeout(max(180, duration - plan[-1][0]))
        state = read()
    finally:
        for key in held:
            if key == "Mouse":
                page.mouse.up()
            else:
                page.keyboard.up(key)
    observed = {k for k in "wasdfqe" if state["press" + k]}
    for key, prop in (
        ("Space", "space"),
        ("PageUp", "upHeld"),
        ("PageDown", "downHeld"),
        ("Mouse", "mouse"),
    ):
        if state[prop]:
            observed.add(key)
    print(
        f"Expected {sorted(expected)}, captured {data.get('observed', [])}, replayed {sorted(observed)}"
    )
    assert observed == expected, {
        k: state[k] for k in ("chord", "pending", "retired", "upPhase", "focused")
    }


def profile_turn(page, client, start):
    """Measure the same turn on the stair landing without script or DOM polling."""
    page.set_viewport_size({"width": 1366, "height": 850})
    read = start(800, 1220)
    deadline = monotonic() + 5
    state = {}
    while monotonic() < deadline:
        page.wait_for_timeout(70)
        state = read()
        if state.get("oldZ") == 1128 and state.get("focused") == 1:
            break
    assert state.get("oldZ") == 1128 and state.get("focused") == 1, state
    before_ang = state["ang"]
    events = []
    complete = []
    client.on("Tracing.dataCollected", lambda chunk: events.extend(chunk["value"]))
    client.on("Tracing.tracingComplete", lambda _: complete.append(True))
    client.send(
        "Tracing.start",
        {
            "categories": "devtools.timeline,disabled-by-default-devtools.timeline.frame",
            "transferMode": "ReportEvents",
        },
    )
    page.keyboard.down("e")
    page.wait_for_timeout(4500)
    page.keyboard.up("e")
    client.send("Tracing.end")
    deadline = monotonic() + 10
    while not complete and monotonic() < deadline:
        page.wait_for_timeout(30)
    assert complete, "Chrome did not finish tracing"
    assert read()["ang"] != before_ang, "Player did not turn during profile"
    frames = sorted({e["ts"] for e in events if e["name"] == "BeginMainThreadFrame"})
    intervals = sorted((b - a) / 1000 for a, b in pairwise(frames))
    assert intervals, "No main-thread frames in trace"
    for name in ("UpdateLayoutTree", "Layout", "Paint"):
        ms = (
            sum(e["dur"] for e in events if e["name"] == name and e["ph"] == "X") / 1000
        )
        print(f"{name} took {ms:.0f} ms during the turn.")
    print(
        f"{len(frames)} main-thread frames, median {intervals[len(intervals) // 2]:.1f} ms, "
        f"p95 {intervals[int(0.95 * len(intervals))]:.1f} ms, max {intervals[-1]:.1f} ms."
    )


def verify_browser(
    switches=False,
    actions=False,
    signals=False,
    navigation=False,
    replay=None,
    profile=False,
    page_path=PAGE,
):
    from playwright.sync_api import sync_playwright

    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(java_script_enabled=False, offline=True)
        page = context.new_page()
        client = page.context.new_cdp_session(page)
        client.send("DOM.enable")
        client.send("CSS.enable")
        source = page_path.read_text(encoding="utf8")

        if actions or signals or replay or profile:
            # Long input-only traversals can outlive a player.
            source = source.replace("</style>", "main{--playing:1!important}</style>")

        def start(x=1856, y=1600, wounds=0):
            # Only seed the starting registers. Chrome runs the same page and font.
            text = re.sub(
                r"(@property --(?:old|new)X\{[^}]+initial-value:)-?\d+",
                rf"\g<1>{x}",
                source,
            )
            text = re.sub(
                r"(@property --(?:old|new)Y\{[^}]+initial-value:)-?\d+",
                rf"\g<1>{y}",
                text,
            )
            if wounds:
                text = re.sub(
                    r"(@property --wounds\{[^}]+initial-value:)0",
                    rf"\g<1>{wounds}",
                    text,
                )
            path = Path(tmp) / "test.html"
            path.write_text(text, encoding="utf8")
            return load_page(path)

        def load_page(path):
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

        def ready():
            read = start()
            deadline = monotonic() + 5
            while monotonic() < deadline:
                page.wait_for_timeout(70)
                state = read()
                if state["clock"] >= 3 and state["focused"]:
                    assert state["chord"] == 0
                    return read
            raise AssertionError("Game did not settle on the idle input")

        if profile:
            profile_turn(page, client, start)
            browser.close()
            return
        if replay:
            replay_traces(page, ready, replay)
            browser.close()
            return
        if navigation:
            verify_navigation(page, ready)
            browser.close()
            return
        if signals:
            verify_signals(page, ready, client)
            browser.close()
            return
        if switches or actions:
            (verify_switches if switches else verify_actions)(page, ready)
            browser.close()
            return

        def check_spawn():
            state = check(lambda s: s["clock"] >= 3 and s["focused"])
            expected = {
                "oldX": 1856,
                "oldY": 1600,
                "oldZ": 1024,
                "eye": 1024,
                "cell": 1024,
                "ang": 0,
                "wounds": 0,
                "used": 0,
                "started": 0,
            }
            actual = {k: state[k] for k in expected}
            assert actual == expected, actual
            # A live HUD and a valid cell can coexist with a camera under
            # the floor. The blue pool should occupy part of the actual view.
            with Image.open(io.BytesIO(page.screenshot())) as shot:
                pixels = shot.convert("RGB").resize((160, 90))
                blue = sum(
                    n
                    for n, (r, g, b) in pixels.getcolors(160 * 90)
                    if b > 25 and b > 2 * max(r, g)
                )
                assert blue > 75, f"Spawn pool missing ({blue} blue pixels)"

        # Exercise the real local file, then force the fallback font to
        # persist across several layouts and supply Engine via CDP CSS.
        # JavaScript stays disabled, including during the simulated delay.
        read = load_page(page_path)
        check_spawn()
        (face,) = re.findall(r"@font-face\{[^}]+\}", source)
        delayed = Path(tmp) / "delayed.html"
        delayed.write_text(source.replace(face, ""), encoding="utf8")
        read = load_page(delayed)
        page.wait_for_timeout(350)
        waiting = read()
        assert all(waiting[k] == 0 for k in ("clock", "ang", "oldZ", "wounds", "used"))
        frame = client.send("Page.getFrameTree")["frameTree"]["frame"]["id"]
        sheet = client.send("CSS.createStyleSheet", {"frameId": frame})["styleSheetId"]
        client.send("CSS.setStyleSheetText", {"styleSheetId": sheet, "text": face})
        check_spawn()
        print(
            "Passed live and delayed-font launches with the spawn pool visible.",
            flush=True,
        )

        def settled():
            return check(
                lambda s: (
                    all(s["ttl" + k] == 0 for k in "wasdfqe")
                    and s["held"] == s["chord"] == 0
                    and s["mouse"] == 0
                    and s["cool"] == 0
                )
            )

        def stopped():
            before = settled()
            page.wait_for_timeout(350)
            after = read()
            assert_stopped(before, after, "stop")
            return after

        # From a north-facing spawn, strafing changes X only and turning
        # changes the heading only. Each tap lasts three ticks.
        for key, x, angle in (
            ("a", 1838, 0),
            ("d", 1856, 0),
            ("q", 1856, 117),
            ("e", 1856, 0),
        ):
            page.keyboard.press(key)
            check(lambda s, x=x, angle=angle: s["oldX"] == x and s["ang"] == angle)
            state = settled()
            assert (state["oldX"], state["oldY"], state["ang"]) == (x, 1600, angle), key
        print("Passed A/D strafing and Q/E turning in both directions.", flush=True)

        # Keep W physically down through both strafe directions and then
        # release just the strafe. Check the camera before sending a repeat
        # that could hide a dropped W. Exercise overlap and release-first.
        for first, last in ("ad", "da"):
            for overlap in (False, True):
                read = ready()
                page.keyboard.down("w")
                check(lambda s: s["oldY"] < 1600)
                for key in first, last:
                    if key == last and not overlap:
                        page.keyboard.up(first)
                    page.keyboard.down(key)
                    if key == last and overlap:
                        page.keyboard.up(first)
                    mask = 3 if key == "a" else 9
                    before = check(lambda s, mask=mask: s["chord"] == mask, 0.6)
                    direction = -1 if key == "a" else 1
                    check(
                        lambda s, d=direction, b=before: (
                            (s["oldX"] - b["oldX"]) * d >= 12 and s["oldY"] < b["oldY"]
                        ),
                        0.6,
                    )
                page.keyboard.up(last)
                straight = check(
                    lambda s: s["chord"] == 1 and not (s["pressa"] or s["pressd"]),
                    0.6,
                )
                page.wait_for_timeout(300)
                walking = read()
                assert walking["chord"] == 1 and walking["oldY"] < straight["oldY"]
                assert walking["oldX"] == walking["px"] == straight["px"]
                assert walking["ang"] == 0
                page.keyboard.up("w")
                stopped()
        print(
            "Passed W through both strafe reversals and back to straight.", flush=True
        )

        # Walk the west staircase from the landing, both along its centre
        # and at the edge where a player got stuck. Strafe along X to avoid
        # depending on how many frames Chrome spends turning.
        for x, y in ((896, 1216), (923, 1242)):
            read = start(x, y)
            check(lambda s: s["oldZ"] == 1128)
            page.keyboard.down("d")
            check(lambda s: s["oldX"] > 1140 and s["oldZ"] == 1016)
            page.keyboard.up("d")
            settled()
            page.keyboard.down("a")
            check(lambda s: s["oldX"] < 920 and s["oldZ"] == 1128)
            page.keyboard.up("a")
            settled()
        # A second captured position faced the open drop beside the stairs.
        # It should be possible to descend, but not climb the 112-unit face.
        read = start(909, 1162)
        check(lambda s: s["oldZ"] == s["eyeZ"] == 1128)
        page.keyboard.down("d")
        check(lambda s: s["oldZ"] == 1016 and 1016 < s["eyeZ"] < 1128)
        check(lambda s: s["oldX"] > 950 and s["eyeZ"] == 1016)
        page.keyboard.up("d")
        settled()
        page.keyboard.down("a")
        # The rejected look-up only pulses for a layout. Observe the actual
        # blocked position over several ticks, even if polling misses that pulse.
        at_wall = check(lambda s: s["oldX"] < 926 and s["pressa"] == 1)
        assert at_wall["oldZ"] == 1016 and at_wall["oldX"] >= 920
        page.wait_for_timeout(230)
        pushing = read()
        assert pushing["pressa"] and pushing["clock"] != at_wall["clock"]
        page.keyboard.up("a")
        for state in (pushing, settled()):
            assert state["oldX"] == at_wall["oldX"] and state["oldZ"] == 1016
        print("Passed two stair round trips and the one-way landing drop.", flush=True)
        read = ready()
        page.keyboard.press("w")
        check(lambda s: s["oldY"] < 1600)
        assert stopped()["oldY"] == 1582
        assert read()["my8"] > 1136
        page.keyboard.press("w")
        check(lambda s: s["oldY"] < 1582)
        assert stopped()["oldY"] == 1564
        # Send all three letters without a layout pass between them.
        page.keyboard.insert_text("wef")
        check(lambda s: s["ang"] > 0 and s["used"] == 1 and s["oldY"] < 1564)
        pos = stopped()
        assert pos["ang"] == 3
        page.keyboard.insert_text("ad")
        page.wait_for_timeout(250)
        assert stopped()["oldX"] == pos["oldX"]
        # Playwright does not synthesize OS repeats for a held key. Repeated
        # down events exercise the actual text input while the mouse fires.
        page.mouse.move(410, 310)
        page.mouse.down()
        check(lambda s: s["mouse"] == 1 and s["focused"] == 1)
        for _ in range(12):
            page.keyboard.down("w")
            page.wait_for_timeout(40)
        page.keyboard.up("w")
        check(lambda s: s["oldY"] < pos["oldY"] - 42 and s["used"] >= 3)
        page.mouse.up()
        stopped()
        page.keyboard.press("m")
        check(lambda s: s["map"] == 1)
        page.wait_for_timeout(180)
        clock = read()["clock"]
        page.wait_for_timeout(300)
        assert read()["clock"] == clock
        page.keyboard.press("x")
        check(lambda s: s["map"] == 0 and s["clock"] != clock)
        # With W and E held, Windows may emit only E after its repeat delay.
        # Both directions of the chord must keep moving and turning together.
        for first, last in ("we", "ew"):
            read = start()
            check(lambda s: s["clock"] > 1)
            page.keyboard.down(first)
            page.wait_for_timeout(210)
            page.keyboard.down(last)
            check(lambda s: s["chord"] == 65 and s["held"] == 1)
            before = read()
            # No repeat events. Both keys must continue through the delay.
            check(
                lambda s, before=before: (
                    s["ang"] >= before["ang"] + 7 and s["oldY"] < before["oldY"] - 24
                )
            )
            before = read()
            for _ in range(7):
                page.keyboard.down(last)
                page.wait_for_timeout(35)
            after = read()
            assert (
                after["chord"] == 65
                and after["ang"] > before["ang"]
                and after["oldY"] < before["oldY"]
            ), after
            page.keyboard.up(first)
            page.keyboard.down(last)
            check(lambda s, last=last: s["chord"] == (64 if last == "e" else 1))
            page.keyboard.up(last)
            stopped()
        # Both keys remain down beyond the repeat delay, even with no OS
        # repeats. Movement follows a circle and can run into geometry.
        read = start()
        check(lambda s: s["clock"] > 1)
        page.keyboard.down("w")
        page.keyboard.down("e")
        check(lambda s: s["chord"] == 65)
        page.wait_for_timeout(1850)
        angle = read()["ang"]
        check(lambda s: s["chord"] == 65 and s["ang"] != angle)
        page.keyboard.up("e")
        page.keyboard.up("w")
        stopped()
        read = start()
        check(lambda s: s["clock"] > 1)
        page.keyboard.press("f")
        check(lambda s: s["hits8"] == 1)
        stopped()
        page.keyboard.press("f")
        check(lambda s: s["hits8"] == 2)
        for x, y, sector, height in (
            (2288, 480, 4, 84),
            (3808, 1824, 68, 196),
            (3808, 2560, 81, 68),
        ):
            read = start(x, y)
            check(lambda s: s["clock"] > 2)
            page.keyboard.press("Space")
            check(lambda s, k=f"lift{sector}", h=height: s[k] == h)
        # Walk into a closed door facing north. Guard 2 is on the far side.
        read = start(3808, 2060)
        check(lambda s: s["clock"] > 2 and s["seen"] == 12)
        page.keyboard.down("w")
        check(lambda s: s["oldY"] == 2030)
        page.wait_for_timeout(180)
        page.keyboard.up("w")
        assert read()["oldY"] == 2030 and read()["sight2"] == 0
        page.keyboard.press("Space")
        check(lambda s: s["lift76"] == 68 and s["sight2"] == 1)
        page.keyboard.down("w")
        check(lambda s: s["oldY"] < 1980)
        page.keyboard.up("w")
        # Check the other side independently, then confirm retreat closes it.
        read = start(3808, 1960)
        check(lambda s: s["clock"] > 2)
        page.keyboard.press("r")
        check(lambda s: s["lift76"] == 68)
        page.keyboard.down("w")
        check(lambda s: s["oldY"] < 1870)
        page.keyboard.up("w")
        check(lambda s: s["lift76"] == 0, 12)
        read = start(3712, 896)
        check(lambda s: s["seen"] == 2)
        page.keyboard.press("f")
        check(lambda s: s["hits1"] == 1 and s["used"] == 1)
        stopped()
        page.mouse.click(410, 310, delay=65)
        check(lambda s: s["hits1"] == 2 and s["used"] == 2)
        stopped()
        read = start(3712, 896, 3)
        check(lambda s: s["wounds"] == 4, 10)
        read = start(3680, 2400, 2)
        check(lambda s: s["wounds"] == 1)
        read = start(3744, 2752)
        check(lambda s: s["won"] == 1)
        browser.close()
        print(
            "Passed offline Chrome taps, sustained chords, mouse fire, pause, doors, combat, death, medikit and exit checks with JavaScript disabled."
        )


if __name__ == "__main__":
    verify_font()
    if "--profile" in sys.argv:
        verify_browser(profile=True)
    if "--replay" in sys.argv:
        if sys.argv[-1] == "--replay":
            raise SystemExit("Pass a trace path, latest or all after --replay")
        verify_browser(replay=sys.argv[sys.argv.index("--replay") + 1])
    if "--diagnostics" in sys.argv:
        verify_diagnostics()
    if "--browser" in sys.argv:
        verify_browser()
    if "--switches" in sys.argv:
        verify_browser(switches=True)
    if "--actions" in sys.argv:
        verify_browser(actions=True)
    if "--signals" in sys.argv:
        verify_browser(signals=True)
    if "--navigation" in sys.argv:
        verify_browser(navigation=True)
