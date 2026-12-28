"""WAD-free regression tests covering font VM, variation, composite, and state invariants."""

import hashlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from base64 import b64decode
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent


def run_in_ft(version, code):
    """Run a Python snippet under a specific FreeType TrueType interpreter version."""
    env = {**os.environ, "FREETYPE_PROPERTIES": f"truetype:interpreter-version={version}"}
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"FreeType v{version} failed (rc={proc.returncode}):\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc.stdout


class TestLiveDiagnostics(unittest.TestCase):
    def test_internal_registers_stay_out_of_scene(self):
        from demos.doom.live.doom_live import scope_registers
        from demos.font_state import Registers

        regs = Registers()
        regs.add("clock", "var(--tick)")
        regs.add("tick", "1")
        regs.add("eye", "1")
        view = ".world{top:calc(1px * var(--eye))}" + "".join(regs.html)
        css = scope_registers(regs.style(), view)
        for name, inherited in (("clock", "false"), ("tick", "true"), ("eye", "true")):
            self.assertIn(
                f'@property --{name}{{syntax:"<number>";inherits:{inherited}', css
            )

    def test_instrumentation_stays_in_private_copy(self):
        from demos.doom.live.debug_live import instrument

        source = (ROOT / "demos/doom/live/doom_live.template.html").read_text(encoding="utf8")
        self.assertNotIn("<script", source)
        self.assertNotIn("script-src", source)
        page = instrument(source)
        nonce = page.split("script-src 'nonce-")[1].split("'")[0]
        self.assertIn(f'<script nonce="{nonce}">', page)
        self.assertNotIn(nonce, instrument(source))
        with self.assertRaises(ValueError):
            instrument("<main></main>")

    def test_replay_preserves_repeat_timing_and_stuck_history(self):
        from demos.doom.live.debug_live import replay_plan

        def event(t, key, before, action="down"):
            return {"t": t, "type": action, "key": key, "before": list(before)}

        data = {
            "version": 1,
            "t": 2000,
            "expected": ["d"],
            "events": [
                event(50, "a", ""),
                event(100, "a", "a", "up"),
                event(500, "w", ""),
                event(750, "d", "w"),
                event(950, "d", "wd"),
                event(955, "w", "wd", "up"),
                event(1265, "d", "d"),
            ],
            "samples": [
                {"t": 400, "physical": [], "observed": [], "state": {"chord": 0}},
                {
                    "t": 1000,
                    "physical": ["d"],
                    "observed": ["w"],
                    "state": {"chord": 1},
                },
            ],
        }
        plan, duration, expected = replay_plan(data)
        self.assertEqual(
            plan,
            [
                (0, "down", "w"),
                (250, "down", "d"),
                (450, "down", "d"),
                (455, "up", "w"),
                (765, "down", "d"),
            ],
        )
        self.assertEqual((duration, expected), (1500, {"d"}))
        data["events"][2]["key"] = "Enter"
        with self.assertRaises(ValueError):
            replay_plan(data)

    def test_replay_focus_boundary_and_truncated_hold(self):
        from demos.doom.live.debug_live import replay_plan

        data = {
            "version": 1,
            "t": 1200,
            "expected": [],
            "samples": [],
            "events": [
                {"t": 0, "type": "down", "key": "w", "before": []},
                {"t": 300, "type": "blur"},
                {"t": 600, "type": "up", "key": "Mouse", "before": ["Mouse"]},
            ],
        }
        plan, _, _ = replay_plan(data)
        self.assertEqual(plan, [(0, "down", "Mouse"), (180, "up", "Mouse")])
        data["events"][-1]["t"] = 200
        with self.assertRaises(ValueError):
            replay_plan(data)


class TestPhaseCoastRegressions(unittest.TestCase):
    def test_post_table_contracts(self):
        # webfont.py looks up font['glyf']['sunset'], so PhaseCoast.ttf must keep post v2.0.
        pc = TTFont(ROOT / "demos/phase_coast/PhaseCoast.ttf")
        self.assertEqual(pc["post"].formatType, 2.0)
        self.assertIn("sunset", pc.getGlyphOrder())
        pcw = TTFont(ROOT / "demos/phase_coast/PhaseCoastWeb.ttf")
        self.assertEqual(pcw["post"].formatType, 3.0)
        name_ids = {r.nameID for r in pcw["name"].names if r.platformID == 3}
        for axis in pcw["fvar"].axes:
            self.assertIn(axis.axisNameID, name_ids, axis.axisTag)

    def test_fixed_points_and_waves_across_ft_versions(self):
        # Catch missing SVTCA[0] / SROUND resets between prep and glyf, plus LOOPCALL limits.
        code = """
import freetype as ft
face = ft.Face("demos/phase_coast/PhaseCoast.ttf")
FLAGS = ft.FT_LOAD_PEDANTIC | ft.FT_LOAD_NO_AUTOHINT
face.set_pixel_sizes(512, 512)
face.load_char("A", FLAGS)
pts0 = face.glyph.outline.points
fixed_count = len(pts0) - 23 * 130
fixed_y0 = [y for _, y in pts0[:fixed_count]]
waves = {tuple(y for _, y in pts0[fixed_count::130])}
for frame in range(1, 96):
    face.set_pixel_sizes(512, 512 + frame)
    face.load_char("A", FLAGS)
    pts = face.glyph.outline.points
    assert [y for _, y in pts[:fixed_count]] == fixed_y0, f"Fixed point drifted at frame {frame}"
    waves.add(tuple(y for _, y in pts[fixed_count::130]))
assert len(waves) == 96, len(waves)
"""
        for ver in (35, 38, 40):
            with self.subTest(ft_version=ver):
                run_in_ft(ver, code)

    def test_webfont_full_span_gvar_matches_vm(self):
        # Verify the 2-tuple (-1, -1, 1) gvar in PhaseCoastWeb.ttf matches PhaseCoast.ttf.
        code = """
import math, freetype as ft
vm = ft.Face("demos/phase_coast/PhaseCoast.ttf")
web = ft.Face("demos/phase_coast/PhaseCoastWeb.ttf")
web.set_pixel_sizes(512, 512)
FLAGS = ft.FT_LOAD_PEDANTIC | ft.FT_LOAD_NO_AUTOHINT
worst = 0.0
for frame in range(0, 96, 6):
    vm.set_pixel_sizes(512, 512 + frame)
    vm.load_char("A", FLAGS)
    vm_pts = vm.glyph.outline.points
    angle = math.tau * frame / 96
    web.set_var_design_coords([math.cos(angle), math.sin(angle)])
    web.load_char("A", ft.FT_LOAD_NO_HINTING)
    web_pts = web.glyph.outline.points
    assert len(vm_pts) == len(web_pts)
    for (x1, y1), (x2, y2) in zip(vm_pts, web_pts):
        worst = max(worst, abs(x1 - x2) / 64, abs(y1 - y2) / 64)
assert worst <= 1.0, worst
"""
        run_in_ft(35, code)


class TestWinterWonderlandRegressions(unittest.TestCase):
    def test_composite_lights_bounds_and_hmtx(self):
        font = TTFont(ROOT / "demos/winter_wonderland/WinterWonderland.ttf")
        glyph_l = font["glyf"]["L"]
        self.assertTrue(glyph_l.isComposite())
        self.assertEqual(font["hmtx"]["L"], (800, glyph_l.xMin))

    def test_probe_and_snow_strips_across_ft_versions(self):
        code = """
import freetype as ft
face = ft.Face("demos/winter_wonderland/WinterWonderland.ttf")
FLAGS = ft.FT_LOAD_PEDANTIC | ft.FT_LOAD_NO_AUTOHINT
for sz in (16, 24, 32, 48, 64, 96, 128):
    face.set_pixel_sizes(sz, sz)
    face.load_char("P", FLAGS)
    assert face.glyph.outline.points[0][1] == sz * 64
for frame in (0, 7, 15, 31):
    face.set_pixel_sizes(112 + frame, 112 + frame)
    for ch in "abcdefghijklmnop":
        face.load_char(ch, FLAGS)
"""
        for ver in (35, 38, 40):
            with self.subTest(ft_version=ver):
                run_in_ft(ver, code)


class TestOrbitLoomRegressions(unittest.TestCase):
    def test_composite_lsb_and_8bit_offsets(self):
        # Catch composite SCFS horizontal drift (lsb must equal xMin) and 16-bit offset regressions.
        font = TTFont(ROOT / "demos/orbit_loom/OrbitLoom.ttf")
        glyf = font["glyf"]
        hmtx = font["hmtx"]
        cmap = font.getBestCmap()
        for ch in "ABC":
            gname = cmap[ord(ch)]
            g = glyf[gname]
            self.assertTrue(g.isComposite())
            self.assertEqual(hmtx[gname][1], g.xMin)
            for comp in g.components:
                self.assertTrue(-128 <= comp.x <= 127 and -128 <= comp.y <= 127)
        for code in range(0xE000, 0xE000 + 4 * 96):
            gname = cmap[code]
            g = glyf[gname]
            self.assertTrue(g.isComposite())
            self.assertEqual(hmtx[gname][1], g.xMin)

    def test_v35_full_verify_and_v38_v40_strips(self):
        run_in_ft(35, 'import freetype as ft; from demos.orbit_loom.orbit import verify; verify(ft.Face("demos/orbit_loom/OrbitLoom.ttf"))')
        strip_code = """
import freetype as ft
from demos.orbit_loom.orbit_font import BASE, COLS
face = ft.Face("demos/orbit_loom/OrbitLoom.ttf")
FLAGS = ft.FT_LOAD_PEDANTIC | ft.FT_LOAD_NO_AUTOHINT
for frame in range(0, 64, 4):
    face.set_pixel_sizes(80 + frame, 80 + frame)
    for col in range(COLS):
        heights = []
        for side in range(4):
            face.load_char(BASE + side * COLS + col, FLAGS)
            pts = face.glyph.outline.points
            y0, y1 = pts[0][1], pts[1][1]
            assert 0 <= y0 <= y1 <= 152 * 64
            if y1 > y0:
                heights.append((y0, y1))
        heights.sort()
        assert len(heights) in (1, 2)
        assert heights[0][1] == heights[-1][0] or len(heights) == 1
        assert 76 <= (heights[-1][1] - heights[0][0]) / 64 <= 108
for ch in "ABC":
    face.set_pixel_sizes(128, 140)
    face.load_char(ch, FLAGS)
    assert len(face.glyph.outline.points) == 2304
"""
        for ver in (38, 40):
            with self.subTest(ft_version=ver):
                run_in_ft(ver, strip_code)

    def test_chunked_build_and_remainder_path(self):
        # Ensure rings != 144 and chunks > 1 (using FDEF 2 remainder path) build and run cleanly.
        from demos.orbit_loom.orbit_font import build

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chunked.ttf"
            build(path, rings=38, chunks=2)
            run_in_ft(
                35,
                f"""
import freetype as ft
from demos.orbit_loom.orbit_font import layers
face = ft.Face({str(path)!r})
face.set_pixel_sizes(128, 150)
FLAGS = ft.FT_LOAD_PEDANTIC | ft.FT_LOAD_NO_AUTOHINT
total = 0
for _, _, code in layers(2):
    face.load_char(code, FLAGS)
    total += len(face.glyph.outline.points)
assert total == 38 * 12 * 4, total
""",
            )


class TestAfterglowRegressions(unittest.TestCase):
    def test_multi_anchor_8bit_offsets_and_budget(self):
        raw = (ROOT / "demos/afterglow/Afterglow.ttf").read_bytes()
        page = (ROOT / "demos/afterglow/afterglow.html").read_bytes()
        self.assertLessEqual(len(raw), 65536)
        self.assertLessEqual(len(page), 65536)
        font = TTFont(io.BytesIO(raw))
        glyf = font["glyf"]
        hmtx = font["hmtx"]
        cmap = font.getBestCmap()
        for ch in "ABCDEFGIJL":
            gname = cmap[ord(ch)]
            g = glyf[gname]
            self.assertTrue(g.isComposite(), ch)
            self.assertEqual(hmtx[gname][1], g.xMin, ch)
            for comp in g.components:
                self.assertTrue(
                    -128 <= comp.x <= 127 and -128 <= comp.y <= 127,
                    (ch, comp.x, comp.y),
                )

    def test_verify_afterglow_across_ft_versions(self):
        check = """
import ctypes
from demos.afterglow import verify_afterglow
import freetype as ft
lib = ft.raw._lib
got = ctypes.c_uint(0)
assert lib.FT_Property_Get(ft.get_handle(), b"truetype", b"interpreter-version", ctypes.byref(got)) == 0
expected = (35,) if {ver} == 35 else ({ver}, 40)
assert got.value in expected, f"expected v{{expected}}, got v{{got.value}}"
verify_afterglow.main()
"""
        for ver in (35, 38, 40):
            with self.subTest(ft_version=ver):
                run_in_ft(ver, check.format(ver=ver))


class TestDoomTypeRegressions(unittest.TestCase):
    def test_sha256_and_zero_table_thrust_glyph(self):
        raw = (ROOT / "demos/doom/native/DoomType.ttf").read_bytes()
        expected = (ROOT / "demos/doom/native/src/font.sha256").read_text().strip()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), expected)
        font = TTFont(io.BytesIO(raw))
        cmap = font.getBestCmap()
        for ch in "MRT":
            self.assertEqual(len(font["glyf"][cmap[ord(ch)]].coordinates), 2, ch)
        self.assertLessEqual(len(font.getTableData("prep")), 16)
        hhea = font["hhea"]
        self.assertTrue(-32768 <= hhea.minRightSideBearing <= 32767)
        self.assertTrue(-32768 <= hhea.xMaxExtent <= 32767)

    def test_verify_doom_v35_and_pedantic_load_v38_v40(self):
        run_in_ft(35, "from demos.doom.native import verify_doom; verify_doom.main()")
        pedantic_load = """
import freetype as ft
face = ft.Face("demos/doom/native/DoomType.ttf")
face.set_pixel_sizes(64, 64)
face.set_var_blend_coords([0] * 9)
FLAGS = ft.FT_LOAD_PEDANTIC | ft.FT_LOAD_NO_AUTOHINT
for ch in "DMRST":
    face.load_char(ch, FLAGS)
"""
        for ver in (38, 40):
            with self.subTest(ft_version=ver):
                run_in_ft(ver, pedantic_load)


class TestDoomWebAndLiveRegressions(unittest.TestCase):
    def test_stop_while_last_move_is_committing(self):
        from demos.doom.live.verify_doom_live import assert_stopped

        # At W+A+F release the camera has already moved to Y=1587.
        released = dict(oldX=1701, oldY=1593, px=1701, py=1587, ang=119, used=1)
        settled = dict(released, oldY=1587)
        assert_stopped(released, settled, "waf")
        # The next strafe can end between layouts on the other axis.
        strafe = dict(settled, px=1707)
        stopped = dict(strafe, oldX=1707)
        assert_stopped(strafe, stopped, "d")
        for key in ("px", "py", "oldX", "oldY", "ang", "used"):
            with self.subTest(key=key), self.assertRaises(AssertionError):
                assert_stopped(strafe, {**stopped, key: stopped[key] + 1}, "d")

    def test_art_tracer_holes_saddles_composite_dedup_and_prune(self):
        # Covers: holes, 4-way saddle vertices, canonical loop rotation, translation-invariant
        # composite deduplication, and prune_art() keeping base glyphs when first owner is dropped.
        from demos.doom.live.doom_live import prune_art
        from demos.doom.hangar.doom_web import SCALE, Art, sheet

        pal = bytes(c for c in range(256) for _ in range(3))
        art = Art({"PLAYPAL": pal})
        imgs = {}

        # 1. Saddle + hole + multi-color shape
        tricky = sheet()
        # Hollow square (hole) in color 40
        ImageDraw.Draw(tricky).rectangle((10, 10, 20, 20), fill=40)
        ImageDraw.Draw(tricky).rectangle((13, 13, 17, 17), fill=-1)
        # 4-way diagonal checkerboard saddle in color 40
        tricky.putpixel((25, 10), 40)
        tricky.putpixel((26, 11), 40)
        tricky.putpixel((26, 10), 80)
        tricky.putpixel((25, 11), 80)
        art.add("tricky", tricky)
        imgs["tricky"] = tricky

        # 2. 6 translated copies of an arrow + detached block (>= 6 points each)
        for i in range(6):
            im = sheet()
            x, y = 20 + i * 22, 40 + (i % 3) * 18
            ImageDraw.Draw(im).polygon(
                [(x, y - 6), (x + 5, y + 4), (x, y + 1), (x - 5, y + 4)],
                fill=112,
                outline=4,
            )
            ImageDraw.Draw(im).rectangle((x + 8, y - 2, x + 10, y + 2), fill=112)
            art.add(f"pin{i}", im)
            imgs[f"pin{i}"] = im

        # 5 translated duplicates x 2 colors = 10 composite glyphs (catches non-canonical loop starts)
        comp_count = sum(1 for g in art.glyphs.values() if g.isComposite())
        self.assertEqual(comp_count, 10)

        # Drop pin0 (which owns the base simple glyphs) and verify pin1..pin5 + tricky stay exact.
        keep = {"tricky", *(f"pin{i}" for i in range(1, 6))}
        prune_art(art, keep)

        fb = FontBuilder(200 * SCALE, isTTF=True)
        fb.setupGlyphOrder(list(art.glyphs))
        fb.setupCharacterMap({})
        fb.setupGlyf(art.glyphs)
        for composite in (False, True):
            for g in fb.font["glyf"].glyphs.values():
                if bool(g.isComposite()) == composite:
                    g.recalcBounds(fb.font["glyf"])
        fb.setupHorizontalMetrics(
            {k: (0, getattr(fb.font["glyf"][k], "xMin", 0)) for k in art.glyphs}
        )
        fb.setupHorizontalHeader(ascent=200 * SCALE, descent=0)
        fb.setupNameTable({"familyName": "T", "styleName": "R"}, mac=False)
        fb.setupOS2()
        fb.setupPost(keepGlyphNames=False)
        fb.setupMaxp()
        buf = io.BytesIO()
        fb.save(buf)

        # Verify pixel-exact rasterization in FreeType at 1x (200 ppem)
        import freetype as ft

        face = ft.Face.from_bytes(buf.getvalue())
        face.set_pixel_sizes(200, 200)
        gmap = fb.font.getReverseGlyphMap()
        for name in sorted(keep):
            im = imgs[name]
            for gname, pal_idx in art.layers[name]:
                face.load_glyph(gmap[gname], ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_HINTING)
                bmp = face.glyph.bitmap
                rendered = {
                    (face.glyph.bitmap_left + rx, 200 - face.glyph.bitmap_top + ry)
                    for ry in range(bmp.rows)
                    for rx in range(bmp.width)
                    if bmp.buffer[ry * bmp.pitch + rx] >= 128
                }
                orig_c = art.palette[pal_idx][0]
                expected = {
                    (x, y)
                    for y in range(im.height)
                    for x in range(im.width)
                    if im.getpixel((x, y)) == orig_c
                }
                self.assertEqual(rendered, expected, f"Mismatch on {name}/{gname}")

    def test_font_state_lookup_and_store_optimizations(self):
        from demos.font_state import FontProgram, Lookup, Registers

        # Row dedup + constant-row collapse
        prog = FontProgram()
        table = Lookup(0xF020, "rowt", "colt", ((7, 7, 7), (1, 2, 3), (1, 2, 3), (4, 5, 6)))
        table.compile(prog)
        font = prog.build()
        order = font.getGlyphOrder()
        self.assertIn("lut61472r0", order)
        self.assertIn("lut61472r1", order)
        self.assertNotIn("lut61472r2", order)

        # All-constant table emits no column lookup
        prog2 = FontProgram()
        Lookup(0xF021, "rtag", "ctag", ((5, 5), (9, 9))).compile(prog2)
        font2 = prog2.build()
        tags = {rec.FeatureTag for rec in font2["GSUB"].table.FeatureList.FeatureRecord}
        self.assertEqual(tags, {"rtag"})

        # Registers.store dead-branch & zero-value elimination
        regs = Registers()
        regs.store(
            "orderw",
            [("1 - var(--memberw)", 0), ("var(--stayw)", "1 + var(--b)"), ("1", "4 + var(--a)")],
        )
        bus = regs.html[0]
        self.assertNotIn("round(var(--orderw),1)", bus)
        self.assertNotIn("clamp(0,round((1),1),1)", bus)
        self.assertNotIn("*(0)", bus)

    def test_doom_live_machine_and_combat_wiring(self):
        from demos.doom.live.doom_level import Door
        from demos.doom.live.doom_live import combat, controls, doors, encode, machine
        from demos.doom.hangar.doom_web import Art

        class DummyLevel:
            width, height, step = 16, 16, 8
            spawn = (64, 64, 0)
            guards = [(96, 32, 0, 3004, 7)]
            switches = [(112, 112)]
            things = [(64, 64, 0, 2011, 2)]
            panels = [Door(4, 0, 84, [((48, 32), (80, 32), "DOOR1")])]
            wad = {}

            def __init__(self):
                self.grid = Image.new("I", (16, 16), 0)
                self.grid.putpixel((8, 8), 1024)
                self._sight = Image.new("I", (16, 16), 0)
                self._sight.putpixel((8, 8), 1)

            def sight(self):
                return self._sight

            def xy(self, p):
                return p[0], p[1]

            def cell(self, p):
                return int(p[0] // self.step), int(p[1] // self.step)

            def patrol(self, t):
                return 32, 16, 112, 64

        lvl = DummyLevel()
        pal = bytes(c for c in range(256) for _ in range(3))
        art = Art({"PLAYPAL": pal})
        for i in range(51):
            art.glyphs[f"ammo{i}"] = art.glyphs["blank"]
            art.layers[f"ammo{i}"] = []
        for i in range(5):
            art.glyphs[f"life{i}"] = art.glyphs["blank"]
            art.layers[f"life{i}"] = []
        # Minimal patch stub for STIMA0 + guard sprites
        stub = Image.new("I", (4, 4), 1)
        for key in ("STIMA0", "POSSA1", "POSSB1", "POSSE1", "POSSL0"):
            art.patches[key] = stub

        f_live = machine(lvl, art, {})
        order = f_live.getGlyphOrder()
        # Neutral aliases 'r' and 'm' reuse prevx/olderx
        for dead in ("prevr", "olderr", "prevm", "olderm"):
            self.assertNotIn(dead, order)
        # Void (0, 0) cells reuse out0 rather than allocating a cell glyph
        self.assertEqual([g for g in order if g.startswith("cell")], ["cell0"])
        # WOFF round-trip preserves post v3.0 and Windows-only name records
        f_rt = TTFont(io.BytesIO(b64decode(encode(f_live))))
        self.assertEqual(f_rt["post"].formatType, 3.0)
        self.assertEqual(sorted({r.platformID for r in f_rt["name"].names}), [3])

        regs = controls(lvl)
        sprites, rules, taken_ids = combat(lvl, art, regs)
        rules += doors(lvl, regs)
        self.assertEqual(taken_ids, [0])
        self.assertIn("--take0:", rules)
        self.assertIn("--chase0:", rules)
        self.assertIn("--request4:", rules)
        self.assertTrue(sprites)

    def test_doom_web_keeps_post_v2_glyph_names(self):
        # verify_doom_web.py indexes glyph names via ttf.getGlyphOrder(), requiring post v2.0.
        src = (ROOT / "demos/doom/hangar/doom_web.py").read_text(encoding="utf-8")
        self.assertIn("fb.setupPost()", src)
        self.assertNotIn("setupPost(keepGlyphNames=False)", src)

    def test_winter_html_embeds_ofl_license(self):
        html = (ROOT / "demos/winter_wonderland/winter.html").read_text(encoding="utf-8")
        self.assertIn("SIL OPEN FONT LICENSE", html)
        self.assertNotIn("{{LICENSE}}", html)

    def test_font_program_build_accepts_unregistered_outlines(self):
        from fontTools.ttLib.tables._g_l_y_f import Glyph
        from demos.font_state import FontProgram

        prog = FontProgram()
        font = prog.build(outlines={"extra": Glyph()})
        self.assertIn("extra", font.getGlyphOrder())
        buf = io.BytesIO()
        font.save(buf)
        rt = TTFont(io.BytesIO(buf.getvalue()))
        self.assertEqual(rt["maxp"].numGlyphs, 2)

    def test_doom_live_pickup_rounding_priority_and_cooldown(self):
        from demos.doom.live.doom_level import Door
        from demos.doom.live.doom_live import combat, controls
        from demos.doom.hangar.doom_web import Art

        class TwoPickupLevel:
            width, height, step = 16, 16, 8
            spawn = (64, 64, 0)
            guards = [(96, 32, 0, 3004, 7)]
            switches = [(112, 112)]
            things = [(64, 64, 0, 2011, 2), (70, 64, 0, 2012, 2)]
            panels = [Door(4, 0, 84, [((48, 32), (80, 32), "DOOR1")])]
            wad = {}

            def __init__(self):
                self.grid = Image.new("I", (16, 16), 0)
                self.grid.putpixel((8, 8), 1024)
                self.grid.putpixel((8, 9), 1024)

            def xy(self, p):
                return p[0], p[1]

            def cell(self, p):
                return int(p[0] // self.step), int(p[1] // self.step)

            def patrol(self, t):
                return 32, 16, 112, 64

        lvl = TwoPickupLevel()
        pal = bytes(c for c in range(256) for _ in range(3))
        art = Art({"PLAYPAL": pal})
        stub = Image.new("I", (4, 4), 1)
        for key in ("STIMA0", "MEDIA0", "POSSA1", "POSSB1", "POSSE1", "POSSL0"):
            art.patches[key] = stub

        regs = controls(lvl)
        _, rules, taken_ids = combat(lvl, art, regs)
        self.assertEqual(taken_ids, [0, 1])
        # Pickups round hypot() and prevent two overlapping pickups from both triggering
        self.assertIn("36 - round(hypot(", rules)
        self.assertNotIn("36 - hypot(", rules)
        self.assertIn("*(1 - var(--take0))", rules)
        # Priority age uses max() rather than sum, and cooldown ticks down after firing drops
        bus_html = "".join(regs.html)
        self.assertIn("4 + max(", bus_html)
        self.assertIn("min(1,round(var(--cool),1) + var(--firing))", bus_html)

        # Offline doom.template.html prevents Enter form submit and isolates #hints from reset
        tpl = (ROOT / "demos/doom/hangar/doom.template.html").read_text(encoding="utf-8")
        self.assertIn('<button type="submit" disabled hidden', tpl)
        self.assertIn('id="hints" form="none"', tpl)

    def test_doom_level_nul_names_single_subsector_sight_and_validation(self):
        import struct
        from demos.doom.live.doom_level import Level, name

        self.assertEqual(name(b"E1M1\x00\xff\xfe\x01"), "E1M1")

        def make_wad(lumps):
            body = bytearray()
            directory = bytearray()
            for lname, data in lumps:
                off = 12 + len(body)
                body.extend(data)
                directory.extend(struct.pack("<II8s", off, len(data), lname))
            header = struct.pack("<4sII", b"IWAD", len(lumps), 12 + len(body))
            return bytes(header + body + directory)

        verts = struct.pack("<8h", 0, 0, 128, 0, 128, 128, 0, 128)
        # 4 one-sided CW linedefs forming a single convex 128x128 room at floor = -900
        lines = b"".join(
            struct.pack("<7H", a, b, 1, 0, 0, i, 65535)
            for i, (a, b) in enumerate(((0, 3), (3, 2), (2, 1), (1, 0)))
        )
        sides = b"".join(
            struct.pack("<hh8s8s8sH", 0, 0, b"-", b"-", b"WALL1", 0) for _ in range(4)
        )
        sectors = struct.pack("<hh8s8shhh", -900, -700, b"FLAT1", b"FLAT2", 160, 0, 0)
        segs = b"".join(
            struct.pack("<6H", a, b, 0, i, 0, 0)
            for i, (a, b) in enumerate(((0, 3), (3, 2), (2, 1), (1, 0)))
        )
        ssectors = struct.pack("<HH", 4, 0)
        things = struct.pack("<5h", 64, 64, 0, 1, 7) + struct.pack("<5h", 80, 64, 0, 3004, 7)
        wad_bytes = make_wad(
            [
                (b"E1M2\x00\xff\xaa\x00", b""),
                (b"THINGS", things),
                (b"LINEDEFS", lines),
                (b"SIDEDEFS", sides),
                (b"VERTEXES", verts),
                (b"SEGS", segs),
                (b"SSECTORS", ssectors),
                (b"NODES", b""),  # Single-subsector map!
                (b"SECTORS", sectors),
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "mini.wad"
            p.write_bytes(wad_bytes)
            lvl = Level(p, level="e1m2")
            self.assertEqual(len(lvl.floor), 1)
            # Negative floor (-900 -> grid value 124) must preserve binary sentry bitmask 1
            cx, cy = lvl.cell((64, 64))
            self.assertEqual(lvl.grid.getpixel((cx, cy)), 124)
            self.assertEqual(lvl.sight().getpixel((cx, cy)), 1)
            # Out-of-bounds patrol must not raise
            self.assertEqual(lvl.patrol((-999, -999)), lvl.xy((-999, -999)) * 2)

            # Truncated WAD raises ValueError cleanly
            bad = Path(tmp) / "bad.wad"
            bad.write_bytes(b"IWAD\x01\x00\x00\x00\xff\x00\x00\x00")
            with self.assertRaises(ValueError):
                Level(bad)

    def test_replay_plan_same_ms_idle_and_schema_validation(self):
        from demos.doom.live.debug_live import replay_plan
        from demos.doom.live.probe_dom import CONTROLS, fixture

        # Same-ms idle sample must not drop the initiating press at t == idle
        data = {
            "version": 1,
            "t": 1500,
            "expected": ["w"],
            "events": [
                {"t": 400, "type": "down", "key": "w", "before": []},
                {"t": 900, "type": "down", "key": "d", "before": ["w"]},
                {"t": 950, "type": "up", "key": "d", "before": ["w", "d"]},
            ],
            "samples": [
                {"t": 400, "physical": [], "observed": [], "state": {"chord": 0}},
            ],
        }
        plan, _, expected = replay_plan(data)
        self.assertEqual(plan[0], (0, "down", "w"))
        self.assertEqual(expected, {"w"})

        # String expected, missing keys, or non-list containers raise ValueError (not KeyError/TypeError)
        for bad in (
            {**data, "expected": "wd"},
            {**data, "events": "not-a-list"},
            {"version": 1},
            {**data, "samples": [{"t": 100}]},
        ):
            with self.assertRaises(ValueError):
                replay_plan(bad)

        # probe_dom summary fixture listens on <details id=d> for toggle/open
        html = fixture(CONTROLS["summary"])
        self.assertIn("d.toggle", html)
        self.assertIn("d.beforetoggle", html)
        self.assertIn("#d:open", html)


if __name__ == "__main__":
    unittest.main()
