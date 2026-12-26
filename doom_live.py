"""A TrueType map lookup and clock driven by CSS view timelines."""

import io
import math
from base64 import b64encode

from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import sfnt
from fontTools.ttLib.tables._g_l_y_f import Glyph
from fontTools.ttLib.tables.otBase import USE_HARFBUZZ_REPACKER
from PIL import Image, ImageDraw

from build import build_timestamp
from doom_level import Level, name
from doom_web import ROOT, WAD, Art

EM = 1600
BANK = 64


def machine(level, art, codes):
    widths = {".notdef": 0, "blank": 0, "grid": EM, "timer": EM}
    cmap = {0xF004: "grid", 0xF005: "timer"}
    # CSS cannot read key-up events from the field. Encode a rolling three-key history
    # plus the length modulo three so repeated letters also change its width.
    # Each digit uses three bits. Missing older letters are ignored by CSS.
    keys = "xwasdfqer"
    prev_glyphs = []
    older_glyphs = []
    for i, k in enumerate(keys):
        slot = i % 8
        for phase in range(3):
            widths[f"k{phase}{k}"] = EM - (1 + 512 * phase + slot + 7 * 8 + 7 * 64)
        if slot == 7:
            # Width (7 - 7) * 8 == (7 - 7) * 64 == 0, so reuse blank.
            prev_glyphs.append("blank")
            older_glyphs.append("blank")
        elif i >= 8:
            # Neutral alias ('r' -> slot 0) shares exact widths with 'x'.
            prev_glyphs.append(prev_glyphs[slot])
            older_glyphs.append(older_glyphs[slot])
        else:
            widths[f"prev{k}"] = (7 - slot) * 8
            widths[f"older{k}"] = (7 - slot) * 64
            prev_glyphs.append(f"prev{k}")
            older_glyphs.append(f"older{k}")
        cmap[ord(k)] = cmap[ord(k.upper())] = "k0" + k
    for i in range(32, 127):
        cmap.setdefault(i, "k0x")

    # A use command at the end of the field has a reserved width. When
    # another key follows, it behaves like a neutral key in the history.
    cmap[32] = "k0r"
    for n in range(3):
        widths[f"use{n}"] = EM - 1537 - n
    features = [
        *(f"@k{p} = [" + " ".join(f"k{p}{k}" for k in keys) + "];" for p in range(3)),
        "@prev = [" + " ".join(prev_glyphs) + "];",
        "@older = [" + " ".join(older_glyphs) + "];",
    ]
    features.append("""
        @allkeys = [@k0 @k1 @k2];
        @use = [use0 use1 use2];
        @action = [k0r k1r k2r];
        feature calt {
            lookup sequence {
                sub @k0 @k0' by @k1;
                sub @k1 @k0' by @k2;
            } sequence;
            lookup action {
                ignore sub @action' @allkeys;
                sub @action' by @use;
            } action;
            lookup history {
                sub @allkeys' @allkeys @allkeys @use by blank;
                sub @allkeys' @allkeys @use by blank;
                sub @allkeys' @use by blank;
                sub @allkeys' @allkeys @allkeys @allkeys by blank;
                sub @allkeys' @allkeys @allkeys by [@older @older @older];
                sub @allkeys' @allkeys by [@prev @prev @prev];
            } history;
        } calt;
    """)

    def value(n):
        key = f"out{n}"
        widths[key] = EM - n
        return key

    def feature(tag, rows):
        features.append(f"feature {tag} {{")
        for src, dests in rows.items():
            widths.setdefault(src, EM)
            features.append(f"sub {src} from [{' '.join(dests)}];")
        features.append(f"}} {tag};")

    feature("tick", {"timer": [value((i + 1) % 105) for i in range(105)]})
    # Direction, shot count and damage transitions are indexed by old state.
    cmap.update(
        {0xF000: "bearing", 0xF001: "counter", 0xF002: "rounds", 0xF003: "health"}
    )
    feature("dirn", {"bearing": ["left", "still", "right"]})
    feature(
        "turn",
        {
            k: [value((i + d) % 120) for i in range(120)]
            for d, k in enumerate(("left", "still", "right"), -1)
        },
    )
    feature(
        "incr",
        {
            "counter": [
                value(max(0, min(50, i + step)))
                for step in (0, 1, -1, -10)
                for i in range(51)
            ]
        },
    )
    feature("bull", {"rounds": [f"ammo{50 - i}" for i in range(51)]})
    feature("hlth", {"health": [f"life{4 - i}" for i in range(5)]})
    # Decode y then x, in 6-bit banks. Share identical column strips and rows.
    sight = level.sight()
    results = {}
    chunks = {}
    row_cache = {}
    row_order = []
    row_defs = {}
    for y in range(level.height):
        row = tuple(
            chunks.setdefault(
                tuple(
                    (level.grid.getpixel((j, y)), sight.getpixel((j, y)))
                    for j in range(x, min(x + BANK, level.width))
                ),
                f"strip{len(chunks)}",
            )
            for x in range(0, level.width, BANK)
        )
        rkey = row_cache.get(row)
        if rkey is None:
            rkey = f"row{len(row_cache)}"
            row_cache[row] = rkey
            row_defs[rkey] = list(row)
        row_order.append(rkey)
    blocks = {
        f"bank{i}": row_order[i : i + BANK] for i in range(0, len(row_order), BANK)
    }
    feature("ybnk", {"grid": list(blocks)})
    feature("ypos", blocks)
    feature("xbnk", row_defs)
    feature(
        "xpos",
        {
            key: [results.setdefault(n, f"cell{len(results)}") for n in strip]
            for strip, key in chunks.items()
        },
    )
    for (height, mask), key in results.items():
        widths[key] = EM - height
    # sght is a boolean 0/1 feature: SingleSubst is smaller and faster than AlternateSubst,
    # and cells with height == mask already have advance width EM - mask.
    sght_rules = [
        f"sub {key} by {value(mask)};"
        for (height, mask), key in results.items()
        if height != mask
    ]
    if sght_rules:
        features.append("feature sght {\n" + "\n".join(sght_rules) + "\n} sght;")
    widths["rounds"] = widths["health"] = 0
    widths.update(dict.fromkeys(art.glyphs, 0))
    cmap.update(codes)
    glyphs = {k: Glyph() for k in widths}
    glyphs.update(art.glyphs)
    fb = FontBuilder(EM, isTTF=True)
    fb.setupGlyphOrder(list(widths))
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    for g in fb.font["glyf"].glyphs.values():
        if not g.isComposite():
            g.recalcBounds(fb.font["glyf"])
    for g in fb.font["glyf"].glyphs.values():
        if g.isComposite():
            g.recalcBounds(fb.font["glyf"])
    fb.setupHorizontalMetrics(
        {k: (val, getattr(fb.font["glyf"][k], "xMin", 0)) for k, val in widths.items()}
    )
    fb.setupHorizontalHeader(ascent=EM, descent=0)
    fb.setupNameTable(
        {
            "familyName": "Hangar Engine",
            "styleName": "Regular",
            "fullName": "Hangar Engine",
            "psName": "HangarEngine",
        },
        mac=False,
    )
    fb.setupOS2(sTypoAscender=EM, sTypoDescender=0, usWinAscent=EM, usWinDescent=0)
    fb.setupPost(keepGlyphNames=False)
    fb.setupMaxp()
    addOpenTypeFeaturesFromString(fb.font, "\n".join(features))
    f = fb.font
    f["CPAL"] = buildCPAL([[(*[v / 255 for v in rgb], 1) for rgb in art.palette]])
    f["COLR"] = buildCOLR(art.layers, version=0, glyphMap=f.getReverseGlyphMap())
    f.cfg[USE_HARFBUZZ_REPACKER] = False
    f["head"].created = f["head"].modified = build_timestamp()
    return f


def encode(font):
    sfnt.ZLIB_COMPRESSION_LEVEL = 9
    font.flavor = "woff"
    out = io.BytesIO()
    font.save(out)
    return b64encode(out.getvalue()).decode()


class Registers:
    """Glyph width or CSS length -> marker position -> next frame number."""

    def __init__(self):
        self.names = []
        self.css = []
        self.html = []

    def add(self, k, expr=None, *, content="", scale=1, initial=0, overlay=False):
        self.names.append(k)
        self.css.append(f"""@property --{k}{{syntax:"<number>";inherits:true;initial-value:{initial}}}
@keyframes read-{k}{{from{{--{k}:0}}to{{--{k}:{(EM + 1) * scale}}}}}""")
        if expr is not None:
            content = f'<b style="width:calc({EM}px - ({expr})*1px/{scale})"></b>'
        bus = f'<div class="bus">{content}<i style="view-timeline:--v{k} x"></i></div>'
        if overlay:
            self.overlay = bus
        else:
            self.html.append(bus)

    def style(self):
        timelines = ",".join("--v" + k for k in self.names)
        animations = ",".join(f"read-{k} linear both" for k in self.names)
        return (
            "\n".join(self.css)
            + f"""
main{{timeline-scope:{timelines};animation:{animations};animation-timeline:{timelines}}}
.bus{{width:{EM}px;height:1px;overflow:hidden;white-space:nowrap;display:flex;position:fixed;top:0;left:0;transform:scale(.01);transform-origin:0 0;opacity:0;pointer-events:none}}
.bus>*{{flex:none;height:1px;font:{EM}px/1 Engine;display:block;padding:0;margin:0;border:none;outline:0}}
.bus i{{width:1px}}
.bus input{{field-sizing:content;appearance:none;min-width:1px;max-width:{EM}px;font-feature-settings:"calt" 1}}
"""
        )


# The later set wins when a quick tap begins and ends in one animation
# sample. Blur clears the hold even if the page misses a key release.
KEY_SENSOR = (
    '<svg width="1600" height="1" aria-hidden="true">'
    '<set attributeName="width" to="1599" begin="keys.keypress"/>'
    '<set attributeName="width" to="1600" begin="keys.keyup;keys.blur"/>'
    "</svg>"
)


# Capture a release even when the next repeat arrives before another frame.
RELEASE_SENSOR = (
    '<svg width="1600" height="1" aria-hidden="true">'
    '<animate attributeName="width" from="1" to="1600" begin="keys.keyup;keys.blur" dur="1s"/>'
    "</svg>"
)


def keyboard(regs):
    regs.add(
        "cmd",
        overlay=True,
        content='<input id="keys" autofocus placeholder="x" pattern=".*[mM]" spellcheck="false" autocomplete="off" aria-label="Game controls">',
    )
    regs.add("prior", "var(--packet)")
    # The font identifies typed letters. SMIL observes the interval from
    # keypress to keyup without a script or waiting for keyboard auto-repeat.
    regs.add("held", content=KEY_SENSOR)
    regs.add("release", content=RELEASE_SENSOR)
    regs.add("lastRelease", "var(--release)")
    # SMIL reports the release edge but not its key. Keep the mask from
    # before a release so a following opposite direction can replace just
    # that axis. In the other order, consume the displaced key's release.
    opposite = {"w": "s", "s": "w", "a": "d", "d": "a", "q": "e", "e": "q"}
    members = []
    swaps = []
    rules = [
        """
--fresh:min(1,var(--arrivals));
--down:clamp(0,round(var(--held),1),1);
--edge:clamp(0,round(var(--release),1) - round(var(--lastRelease),1),1);
--recent:clamp(0,round(var(--release),1) - 480,1);
--lead:mod(var(--pr) - 1,8);
--previousMask:round(var(--chord),1);
--repeat:calc(var(--fresh)*max(0,1 - abs(var(--lead) - var(--digit0)))*min(1,var(--previousMask)));
--survivor:max(var(--down),round(var(--justRepeated),1));
--savedMask:round(var(--saved),1);
--lookup:calc(var(--recent)*(1 - var(--edge))*min(1,var(--savedMask)));
--source:calc((1 - var(--lookup))*var(--previousMask) + var(--lookup)*var(--savedMask));"""
    ]
    for i, key in enumerate("wasdfqe", 1):
        # Browser layout can batch an old direction's auto-repeat with its
        # replacement. Rank newer letters higher while changing a chord.
        # Simultaneous opposite taps from rest still cancel each other.
        matches = [
            f"max(0,1 - abs(var(--digit{j}) - {i}))*(1 + {2 - j}*min(1,var(--previousMask)))"
            for j in range(3)
        ]
        competing = f"var(--rank{opposite[key]})" if key in opposite else "0"
        bit = 1 << (i - 1)
        rules.append(f"""
--rank{key}:max({",".join(matches)});
--new{key}:clamp(0,var(--rank{key}) - {competing},1);
--old{key}:mod(round(down,var(--previousMask)/{bit},1),2);
--base{key}:mod(round(down,var(--source)/{bit},1),2);""")
        if key in opposite:
            swaps.append(
                f"var(--new{key})*max(var(--base{opposite[key]}),min(1,var(--rank{opposite[key]})))"
            )
    rules.append(f"""
--swap:max({",".join(swaps)});
--overlap:max(var(--swap)*var(--edge),round(var(--retired),1)*var(--edge));
--drop:calc(var(--edge)*(1 - var(--overlap)));
--resume:calc(var(--swap)*var(--lookup));
--pending:max(var(--swap)*(1 - var(--lookup)),round(var(--retired),1));
--coast:max(0,round(var(--grace),1) - var(--pulse));
--remaining:max(0,round(var(--bridge),1) - var(--pulse));
--carry:max(var(--down),var(--overlap),min(1,var(--remaining)));
--rebuild:calc(var(--fresh)*(1 - var(--swap))*max(var(--drop),var(--lookup)));
""")
    regs.add(
        "saved",
        "var(--enable)*(1 - var(--fresh))*(var(--drop)*var(--previousMask) + (1 - var(--edge))*var(--recent)*var(--savedMask))",
    )
    regs.add("justRepeated", "var(--repeat)")
    regs.add("retired", "var(--enable)*(1 - var(--edge))*var(--pending)")
    # Briefly keep the other axes moving while the new key arrives. A
    # bounded bridge also covers a keyup arriving after the replacement
    # keydown, until auto-repeat takes over. A second keyup cancels both.
    regs.add(
        "grace",
        "var(--enable)*max(1 - var(--fresh),var(--repeat))*(var(--drop)*6 + (1 - var(--edge))*var(--coast))",
    )
    regs.add(
        "bridge",
        "var(--enable)*max(42*max(var(--overlap),var(--resume)),(1 - var(--edge))*(1 - var(--down))*var(--remaining))",
    )
    # The field can reflect a repeat one layout before SMIL reports the
    # preceding keyup. If the hold is already back on, the newest letter
    # is the survivor. Otherwise it is the likely released direction.
    for i, key in enumerate("wasdfqe", 1):
        bit = 1 << (i - 1)
        keep = f"(1 - var(--new{opposite[key]}))" if key in opposite else "1"
        rules.append(f"""
--retain{key}:max(var(--resume)*var(--base{key}),var(--old{key})*(1 - var(--rebuild))*max(var(--carry)*(1 - var(--drop)),var(--drop)*abs(var(--survivor) - min(1,abs(var(--lead) - {i}))),(1 - var(--edge))*min(1,var(--coast))));
--member{key}:max(var(--new{key}),{keep}*var(--retain{key}));
--life{key}:calc(var(--enable)*max({keep}*round(var(--ttl{key}),1),3*var(--new{key}),var(--member{key})));
--press{key}:min(1,var(--life{key}));""")
        members.append(f"{bit}*var(--member{key})")
        regs.add(f"ttl{key}", f"max(0,var(--life{key}) - var(--pulse))")
    regs.add("chord", "var(--enable)*(" + " + ".join(members) + ")")
    regs.css.append("main{" + "".join(rules) + "}")


def controls(level):
    regs = Registers()
    keyboard(regs)
    regs.add("last", "var(--beat)")
    regs.add(
        "clock",
        content="<span style='font-feature-settings:\"tick\" calc(1 + mod(var(--clk) + var(--pulse) - 1,105))'>&#xf005;</span>",
    )
    x, y = level.xy(level.spawn)
    regs.add(
        "ang",
        content="""<span style='font-feature-settings:"dirn" calc(2 + var(--turn)),"turn" calc(1 + round(var(--ang),1))'>&#xf000;</span>""",
    )
    regs.add("oldX", "var(--px)", scale=4, initial=x)
    regs.add("oldY", "var(--py)", scale=4, initial=y)
    regs.add("oldZ", "var(--pz)", initial=1024)
    regs.add("newX", "var(--nx)", scale=4, initial=x)
    regs.add("newY", "var(--ny)", scale=4, initial=y)
    for key, flag in (("cell", 0), ("seen", 1)):
        regs.add(
            key,
            content=f"""<span style='font-feature-settings:"ybnk" calc(1 + round(down,var(--gy)/64,1)),"ypos" calc(1 + mod(var(--gy),64)),"xbnk" calc(1 + round(down,var(--gx)/64,1)),"xpos" calc(1 + mod(var(--gx),64)),"sght" {flag}'>&#xf004;</span>""",
        )
    regs.add("prevSeen", "var(--mask)")
    regs.add("cool", "mod((round(var(--cool),1) + var(--pulse))*var(--firing),15)")
    regs.add("won", "max(round(var(--won),1),var(--exit))")
    return regs


def counter(regs, key, event):
    regs.add(
        key,
        content=f"""<span style='font-feature-settings:"incr" calc(1 + round(var(--{key}),1) + 51*({event}))'>&#xf001;</span>""",
    )


def doors(level, regs):
    """Door heights drive panel translation, movement and line of fire."""
    rules = []
    blocked = []
    prompts = []
    for door in level.panels:
        i = door.sector
        l, t, r, b = door.bounds
        # Test the same proposed position as the font's floor lookup.
        rules.append(f"""
--near{i}:clamp(0,98 - hypot(max(0,{l} - var(--px),var(--px) - {r}),max(0,{t} - var(--py),var(--py) - {b})),1);
--inside{i}:clamp(0,min(var(--newX) - {l - 14},{r + 14} - var(--newX),var(--newY) - {t - 14},{b + 14} - var(--newY)),1);
--open{i}:clamp(0,round(var(--lift{i}),1) - 55,1);
--request{i}:calc(var(--near{i})*var(--use)*var(--fresh)*var(--playing));
--target{i}:max(var(--request{i}),min(1,round(var(--wait{i}),1)));
""")
        regs.add(
            f"wait{i}",
            f"max(140*var(--request{i}),round(var(--wait{i}),1) - var(--pulse)*(1 - var(--near{i})),0)",
        )
        regs.add(
            f"lift{i}",
            f"clamp(0,round(var(--lift{i}),1) + 4*var(--pulse)*(2*var(--target{i}) - 1),{door.travel})",
        )
        blocked.append(f"var(--inside{i})*(1 - var(--open{i}))")
        prompts.append(f"var(--near{i})*(1 - var(--target{i}))")
    rules.append(f"""
--blocked:max({",".join(blocked)});
--prompt:calc(var(--playing)*(1 - var(--map))*max({",".join(prompts)}));
""")
    return "".join(rules)


def door_sight(level, t, n):
    """Clip a player-to-monster segment against closed door center lines."""
    factors = ["1"]
    x, y = level.xy(t)
    for door in level.panels:
        l, top, r, b = door.bounds
        if math.hypot(x - (l + r) / 2, y - (top + b) / 2) > 850:
            continue
        if r - l < b - top:
            axis, other, center, lo, hi = "x", "y", (l + r) // 2, top, b
        else:
            axis, other, center, lo, hi = "y", "x", (top + b) // 2, l, r

        # Cross products at the ends have opposite signs for an intersection.
        def cross(edge, center=center, axis=axis, other=other):
            return f"(({center} - var(--p{axis}))*var(--d{other}{n}) - ({edge} - var(--p{other}))*var(--d{axis}{n}))"

        side = f"(({center} - var(--p{axis}))*({center} - var(--m{axis}{n})))"
        factors.append(
            f"max(var(--open{door.sector}),clamp(0,max({side},{cross(lo)}*{cross(hi)}),1))"
        )
    return "*".join(factors)


def combat(level, art, regs):
    sprites = []
    rules = []
    attacks = []
    kills = []
    targets = []

    sx, sy = level.xy(level.spawn)
    regs.add(
        "started",
        f"max(round(var(--started),1),var(--firing),var(--enable),min(1,hypot(var(--px) - {sx},var(--py) - {sy})))",
    )

    def sprite(t, key, opacity="1", actor=None):
        z = level.grid.getpixel(level.cell(t))
        if not z:
            return
        if key not in art.layers:
            art.add(key, art.patch(key))
        w, h = art.patch(key).size
        x, y = level.xy(t)
        if actor is not None:
            x, y = f"var(--mx{actor})", f"var(--my{actor})"
        op = "" if opacity == "1" else f"opacity:{opacity};"
        sprites.append(
            f'<b style="width:{w}px;height:{h}px;{op}transform:translate3d(calc({x}*1px),{1024 - z - h}px,calc({y}*1px)) rotateY(calc(-1*var(--yaw))) translateX({_num(-w / 2)}px)">@{key}@</b>'
        )

    for t in level.things:
        key = {
            2035: "BAR1A0",
            2028: "COLUA0",
            48: "ELECA0",
            24: "POL5A0",
            15: "PLAYN0",
            10: "PLAYW0",
            12: "PLAYN0",
        }.get(t[3])
        if key in level.wad and t[4] & 2 and not t[4] & 16:
            sprite(t, key)
    pickups = {2011: "STIMA0", 2012: "MEDIA0", 2007: "CLIPA0", 2048: "AMMOA0"}
    events = {"used": ["0"], "wounds": ["0"]}
    for n, t in enumerate(level.things):
        if (
            t[3] not in pickups
            or not t[4] & 2
            or t[4] & 16
            or not level.grid.getpixel(level.cell(t))
        ):
            continue
        key = "used" if t[3] in (2007, 2048) else "wounds"
        x, y = level.xy(t)
        rules.append(f"""
--take{n}:calc(var(--playing)*(1 - round(var(--taken{n}),1))*min(1,round(var(--{key}),1))*clamp(0,36 - hypot({x} - var(--px),{y} - var(--py)),1));
""")
        regs.add(f"taken{n}", f"max(round(var(--taken{n}),1),var(--take{n}))")
        events[key].append(f"var(--take{n})")
        sprite(t, pickups[t[3]], f"calc(1 - round(var(--taken{n}),1))")
    for n, t in enumerate(level.guards):
        x, y = level.xy(t)
        kind = {3001: "TROO", 3004: "POSS", 9: "SPOS"}[t[3]]
        hits = 3 if kind == "TROO" else 2
        left, top, right, bottom = level.patrol(t)
        for axis, lo, hi, start in (("x", left, right, x), ("y", top, bottom, y)):
            regs.add(
                f"m{axis}{n}",
                f"clamp({lo},round(var(--m{axis}{n}),1) - 2*var(--chase{n})*sign(var(--d{axis}{n})),{hi})",
                scale=4,
                initial=start,
            )
        regs.add(
            f"alert{n}",
            f"var(--sight{n})*mod(round(var(--alert{n}),1) + var(--pulse),105)",
        )
        strike = 85 - (n % 4) * 6
        rules.append(f"""
--alive{n}:clamp(0,{hits} - round(var(--hits{n}),1),1);
--sight{n}:calc(max(round(var(--started),1),var(--firing))*mod(round(down,var(--mask)/{1 << n},1),2)*var(--alive{n})*{door_sight(level, t, n)});
--dx{n}:calc(round(var(--mx{n}),1) - var(--px));
--dy{n}:calc(round(var(--my{n}),1) - var(--py));
--depth{n}:calc(var(--dx{n})*var(--sy) - var(--dy{n})*var(--cy));
--across{n}:calc(var(--dx{n})*var(--cy) + var(--dy{n})*var(--sy));
--aim{n}:calc(var(--sight{n})*clamp(0,var(--depth{n}),1)*clamp(0,24 - abs(var(--across{n})),1));
--range{n}:round(var(--depth{n}) + (1 - var(--aim{n}))*4096,1);
--attack{n}:calc(var(--sight{n})*clamp(0,10 - abs(round(var(--alert{n}),1) - {strike}),1));
--chase{n}:calc(var(--pulse)*var(--playing)*(var(--sight{n}) - var(--attack{n}))*clamp(0,round(hypot(var(--dx{n}),var(--dy{n})),1) - 72,1));
--walk{n}:calc((var(--sight{n}) - var(--attack{n}))*mod(round(down,var(--alert{n})/7,1),2));
""")
        targets.append(f"var(--range{n})")
        kills.append(f"1 - var(--alive{n})")
        attacks.append(
            f"var(--sight{n})*max(0,1 - abs(round(var(--alert{n}),1) - {strike}))"
        )
        counter(
            regs,
            f"hits{n}",
            f"var(--shoot)*var(--aim{n})*max(0,1 - abs(var(--range{n}) - var(--nearest)))",
        )
        sprite(
            t,
            kind + "A1",
            f"calc(var(--alive{n}) - var(--attack{n}) - var(--walk{n}))",
            n,
        )
        sprite(t, kind + "B1", f"var(--walk{n})", n)
        sprite(t, kind + "E1", f"var(--attack{n})", n)
        sprite(
            t,
            kind + ("M0" if kind == "TROO" else "L0"),
            f"calc(1 - var(--alive{n}))",
            n,
        )
    x, y = level.xy(level.switches[0])
    rules.append(f"""
--exit:calc(clamp(0,62 - hypot({x} - var(--px),{y} - var(--py)),1)*var(--playing));
--nearest:min({",".join(targets)});
--kills:calc({" + ".join(kills)});
--hurt:calc(var(--pulse)*var(--playing)*min(1,{" + ".join(attacks)}));
""")
    # A pickup takes precedence over damage or a shot on the same tick.
    for key, event, op in (("wounds", "hurt", 2), ("used", "shoot", 3)):
        counter(regs, key, f"max(var(--{event}),{op}*max({','.join(events[key])}))")
    return "".join(sprites), "".join(rules)


def _num(v, digits=2):
    s = f"{v:.{digits}f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def scene(level, art):
    walls = []
    textures = {}
    for key, img in level.textures(art):
        img = img.resize(
            (max(1, img.width // 2), max(1, img.height // 2)), Image.Resampling.NEAREST
        )
        art.add("wall" + key, img)
        textures[key] = img.size
    for (x, y), (u, v), low, high, key, sector, ox, oy in level.wall_faces():
        w, h = math.hypot(u - x, v - y), high - low
        tw, th = textures[key]
        angle = -math.atan2(v - y, u - x)
        light = level.sectors[sector][4]
        walls.append(
            f'<div class="wall" style="width:{_num(w + 0.2)}px;height:{h}px;transform:translate3d({x}px,{-high}px,{y}px) rotateY({_num(angle, 6)}rad);--shade:{_num(max(0, (205 - light) / 300))}"><b style="transform:scale({_num((w + 0.2) / tw, 5)},{_num(h / th, 5)})">@wall{key}@</b></div>'
        )
    for door in level.panels:
        h = door.travel
        for (x, y), (u, v), key in door.faces:
            w = math.hypot(u - x, v - y)
            tw, th = textures[key]
            angle = -math.atan2(v - y, u - x)
            walls.append(
                f'<div class="wall panel" style="width:{_num(w)}px;height:{h}px;transform:translate3d({x}px,{-door.floor - h}px,{y}px) rotateY({_num(angle, 6)}rad)"><b style="transform:translateY(calc(-1px*var(--lift{door.sector}))) scale({_num(w / tw, 5)},{_num(h / th, 5)})">@wall{key}@</b></div>'
            )
    colors = {}
    for sector, poly in level.floor:
        floor, _, base, lid, light, *_ = level.sectors[sector]
        top = level.ceils[sector]
        if top <= floor:
            continue
        points = [level.xy(p) for p in poly]
        xs, ys = zip(*points)
        x, y = min(xs), min(ys)
        w, h = max(xs) - x, max(ys) - y
        if not w or not h:
            continue
        shape = ",".join(f"{_num(u - x)}px {_num(v - y)}px" for u, v in points)
        for height, flat in [(floor, name(base)), (top, name(lid))]:
            if flat == "F_SKY1":
                continue
            if flat not in colors:
                colors[flat] = tuple(
                    sum(c) / len(c)
                    for c in zip(*(art.palette[i] for i in level.wad[flat]))
                )
            rgb = " ".join(str(round(v * (light + 64) / 280)) for v in colors[flat])
            walls.append(
                f'<div class="flat" style="width:{_num(w)}px;height:{_num(h)}px;clip-path:polygon({shape});transform:translate3d({_num(x)}px,{-height}px,{_num(y)}px) rotateX(90deg);background-color:rgb({rgb});background-position:{_num(-x)}px {_num(-y)}px"></div>'
            )
    return "\n".join(walls)


def prune_art(art, keep):
    # Drop unused COLR layers (e.g. turn-based monster poses) and compact CPAL.
    art.layers = {k: v for k, v in art.layers.items() if k in keep}
    referenced = {".notdef", "blank", *art.layers}
    referenced.update(key for seq in art.layers.values() for key, _ in seq)
    # Preserve base shapes referenced by composite layer glyphs.
    for key in list(referenced):
        g = art.glyphs[key]
        if g.isComposite():
            referenced.update(c.glyphName for c in g.components)
    art.glyphs = {k: v for k, v in art.glyphs.items() if k in referenced}
    art.compact_palette()


def automap(level, art):
    width, height = level.width * level.step, level.height * level.step
    scale = min(300 / width, 154 / height)
    x0, y0 = 160 - width * scale / 2, 84 - height * scale / 2

    def plot(p):
        x, y = level.xy(p)
        return round(x0 + x * scale), round(y0 + y * scale)

    img = Image.new("I", (320, 168), 0)
    pen = ImageDraw.Draw(img)
    for a, b, flags, t, tag, r, l in level.lines:
        if l != 65535 and level.sides[r][-1] == level.sides[l][-1]:
            continue
        pen.line(
            [plot(level.verts[a]), plot(level.verts[b])], 176 if l == 65535 else 96
        )
    x, y = plot(level.switches[0])
    pen.rectangle((x - 2, y - 2, x + 2, y + 2), 112)
    art.add("map", img)
    art.add("logo", art.patch("M_DOOM"))
    return f"--mx:calc(({_num(x0)} + var(--px)*{_num(scale, 6)})*100cqw/320);--my:calc(({_num(y0)} + var(--py)*{_num(scale, 6)})*100cqw/320)"


def build():
    level = Level(WAD)
    art = Art(level.wad)
    regs = controls(level)
    world = scene(level, art)
    art.hud(first_ammo=0, max_hp=4)
    art.sprites(monsters=False)
    sprites, rules = combat(level, art, regs)
    rules += doors(level, regs)
    # Compute shared values once, instead of expanding the entire CSS
    # expression tree into every combat, movement and rendering rule.
    derived = [
        "use",
        "packet",
        "p1",
        "pr",
        "phase",
        "previous",
        "arrivals",
        "digit0",
        "digit1",
        "digit2",
        "clk",
        "dead",
        "playing",
        "fresh",
        "edge",
        "recent",
        "lead",
        "previousMask",
        "survivor",
        "savedMask",
        "lookup",
        "source",
        "swap",
        "overlap",
        "drop",
        "resume",
        "coast",
        "remaining",
        "carry",
        "rebuild",
        "down",
        "enable",
        "blocked",
        "ok",
        "px",
        "py",
        "pz",
        "nx",
        "ny",
        "sy",
        "cy",
        "mask",
        "pulse",
        "run",
        "turn",
        "side",
        "firing",
        "shoot",
        "nearest",
    ]
    for key in "wasdfqe":
        derived.extend(f"{prefix}{key}" for prefix in ("rank", "new", "member", "life", "press"))
    for door in level.panels:
        derived.extend(f"{prefix}{door.sector}" for prefix in ("near", "open", "target"))
    for i in range(len(level.guards)):
        derived.extend(
            f"{key}{i}"
            for key in ("dx", "dy", "sight", "depth", "aim", "range", "attack", "walk", "alive")
        )
    regs.css.extend(
        f'@property --{k}{{syntax:"<number>";inherits:true;initial-value:0}}'
        for k in derived
    )
    map_style = automap(level, art)
    page = (ROOT / "doom_live.template.html").read_text(encoding="utf8")
    keep = {
        *(f"ammo{i}" for i in range(51)),
        *(f"life{i}" for i in range(5)),
        *(
            k
            for k in art.layers
            if f"@{k}@" in page or f"@{k}@" in world or f"@{k}@" in sprites
        ),
    }
    prune_art(art, keep)
    codes = {0xE000 + i: k for i, k in enumerate(art.layers)}
    logic = machine(level, art, codes)
    logic.save(ROOT / "DoomType-Live.ttf")
    for k, v in {
        "REGS": regs.style(),
        "BUS": "".join(regs.html),
        "KEYS": regs.overlay,
        "STEP": str(level.step),
        "WORLD": world + sprites,
        "COMBAT": rules,
        "MAP": map_style,
        "TOTAL": str(len(level.guards)),
        "MACHINE": encode(logic),
    }.items():
        page = page.replace("{{" + k + "}}", v)
    for c, k in codes.items():
        page = page.replace("@" + k + "@", chr(c))
    (ROOT / "doom-live.html").write_text(page, encoding="utf8")
    print(f"Generated {len(page):,} characters")


if __name__ == "__main__":
    build()
