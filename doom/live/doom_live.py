"""A TrueType map lookup and clock driven by CSS view timelines."""

import io
import math
import re
from base64 import b64encode
from pathlib import Path

from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.ttLib import sfnt
from fontTools.ttLib.tables.otBase import USE_HARFBUZZ_REPACKER
from PIL import Image, ImageDraw

from shared.common import build_timestamp
from shared.font_state import (
    EM,
    FontProgram,
    Lookup,
    Registers,
    event_counter,
    event_phase,
    event_ramp,
    event_values,
    event_window,
)

from .. import WAD
from ..hangar.doom_web import Art
from .doom_level import MAX_STEP_UP, Level, name

ROOT = Path(__file__).resolve().parent

# The same lookup primitive maps an input and a previous state into
# the next state for heading, damage, inventory and enemy hit counters.
HEADING = Lookup(
    0xF000,
    "dirn",
    "turn",
    tuple(tuple((i + d) % 120 for i in range(120)) for d in (-1, 0, 1)),
)
COUNTER = Lookup(
    0xF001,
    "oper",
    "incr",
    tuple(tuple(max(0, min(50, i + d)) for i in range(51)) for d in (0, 1, -1, -10)),
)

BANK = 64


def machine(level, art, codes):
    program = FontProgram()
    widths, cmap, features = program.widths, program.cmap, program.features
    feature, value = program.feature, program.value
    widths.update(blank=0, grid=EM, timer=EM)
    cmap.update({0xF004: "grid", 0xF005: "timer"})
    # Key-up events lack a letter. Encode a rolling three-key history
    # plus the length modulo three so repeated letters also change its width.
    # Each digit uses three bits. Missing older letters are ignored by CSS.
    keys = "xwasdfqerm"
    prev_glyphs = []
    older_glyphs = []
    for i, k in enumerate(keys):
        slot = i if i < 8 else 0
        for phase in range(3):
            widths[f"k{phase}{k}"] = EM - (1 + 512 * phase + slot + 7 * 8 + 7 * 64)
        if slot == 7:
            # Width (7 - 7) * 8 == (7 - 7) * 64 == 0, so reuse blank.
            prev_glyphs.append("blank")
            older_glyphs.append("blank")
        elif i >= 8:
            # Use and map commands share the neutral history slot.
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

    # Terminal use and map commands have their own widths for each phase.
    cmap[32] = "k0r"
    for n in range(3):
        widths[f"use{n}"] = EM - 1537 - n
        widths[f"mapcmd{n}"] = EM - 1540 - n
    features.extend(
        [
            *(
                f"@k{p} = [" + " ".join(f"k{p}{k}" for k in keys) + "];"
                for p in range(3)
            ),
            "@prev = [" + " ".join(prev_glyphs) + "];",
            "@older = [" + " ".join(older_glyphs) + "];",
        ]
    )
    features.append("""
        @allkeys = [@k0 @k1 @k2];
        @use = [use0 use1 use2];
        @action = [k0r k1r k2r];
        @mapkey = [k0m k1m k2m];
        @mapcmd = [mapcmd0 mapcmd1 mapcmd2];
        @reserved = [@use @mapcmd];
        feature calt {
            lookup sequence {
                sub @k0 @k0' by @k1;
                sub @k1 @k0' by @k2;
            } sequence;
            lookup action {
                ignore sub [@action @mapkey]' @allkeys;
                sub @action' by @use;
                sub @mapkey' by @mapcmd;
            } action;
            lookup history {
                sub @allkeys' @allkeys @allkeys @reserved by blank;
                sub @allkeys' @allkeys @reserved by blank;
                sub @allkeys' @reserved by blank;
                sub @allkeys' @allkeys @allkeys @allkeys by blank;
                sub @allkeys' @allkeys @allkeys by [@older @older @older];
                sub @allkeys' @allkeys by [@prev @prev @prev];
            } history;
        } calt;
    """)

    feature("tick", {"timer": [value((i + 1) % 105) for i in range(105)]})
    cmap.update({0xF002: "rounds", 0xF003: "health"})
    for table in (HEADING, COUNTER):
        table.compile(program)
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
    # Cells with height == mask already have advance EM - mask and need no sght rule;
    # reuse out{height} directly instead of allocating a separate cell glyph.
    def cell_glyph(pair):
        height, mask = pair
        if height == mask:
            return value(height)
        return results.setdefault(pair, f"cell{len(results)}")

    feature(
        "xpos",
        {
            key: [cell_glyph(n) for n in strip]
            for strip, key in chunks.items()
        },
    )
    for (height, mask), key in results.items():
        widths[key] = EM - height
    # sght is a boolean 0/1 feature: SingleSubst is smaller and faster than AlternateSubst.
    sght_rules = [
        f"sub {key} by {value(mask)};"
        for (height, mask), key in results.items()
    ]
    if sght_rules:
        features.append("feature sght {\n" + "\n".join(sght_rules) + "\n} sght;")
    widths["rounds"] = widths["health"] = 0
    widths.update(dict.fromkeys(art.glyphs, 0))
    cmap.update(codes)
    f = program.build("Hangar Engine", art.glyphs)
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


# The later set wins when a quick tap begins and ends in one animation
# sample. Blur clears the hold even if the page misses a key release.
KEY_SENSOR = event_values([("keys.keypress", 1), ("keys.keyup;keys.blur", 0)])
# Chrome can merge several releases into one SMIL instant. A survivor
# inferred from that instant has no positive hold signal until another
# press or repeat. Bound only that inference, never an uninterrupted hold.
RELEASE_GRACE = (
    f'<svg width="{EM}" height="1" aria-hidden="true">'
    f'<set attributeName="width" to="{EM - 1}" begin="keys.keyup" '
    'dur="1s" end="keys.blur"/></svg>'
)
RELEASE_SENSOR = event_ramp("keys.keyup;keys.blur", duration=0.30)
COUNT_SENSOR = event_counter("releaseStage", "keys.keyup", "keys.keydown;keys.blur", 7)
PHASE_SENSOR = event_phase("releasePhase", "keys.keyup", range(8))
CADENCE_SENSOR = event_window(
    "keyPulse", "keys.keypress", 0.210, reset="keys.keyup;keys.blur"
)
# Space activates a native button. Its click coincides with keyup, while
# a pointer click follows mouseup. Keep mouse fire independent of Space.
SENSORS = {
    # Page keys scroll different ancestors. Their scrollend events
    # identify releases while the editable text stream continues.
    "upScroll": event_ramp("pageUp.scroll", duration=0.16),
    "downScroll": event_ramp("pageDown.scroll", duration=0.16),
    "scrollEnd": event_ramp(
        "pageUp.scrollend;pageDown.scrollend;keys.blur", duration=0.18
    ),
    # Remember the keyboard origin even when a letter arrives before
    # Chrome emits the first scroll. Wheel gestures use the same ancestors.
    "keyboardScroll": event_values(
        [
            ("keys.keydown", 1),
            (
                "pageUp.wheel;pageDown.wheel;keys.blur;pageUp.scrollend;pageDown.scrollend",
                0,
            ),
        ]
    ),
    "endPhase": event_phase(
        "pageStop", "pageUp.scrollend;pageDown.scrollend", range(8)
    ),
    "nonText": event_values(
        [
            ("keys.keydown", 1),
            (
                "keys.keypress;keys.input;keys.blur;pageUp.scrollend;pageDown.scrollend;pageUp.wheel",
                0,
            ),
        ]
    ),
    "held": KEY_SENSOR,
    "releaseGrace": RELEASE_GRACE,
    "release": RELEASE_SENSOR,
    "releases": COUNT_SENSOR,
    "upPhase": PHASE_SENSOR,
    "cadence": CADENCE_SENSOR,
    "activated": event_phase("activation", "keys.click", range(4)),
    "pointer": event_values([("keys.mousedown", 1), ("keys.mouseup;keys.blur", 0)]),
    "clickPulse": event_ramp("keys.mousedown", duration=0.08),
    "keyOrigin": event_values([("keys.keyup", 1), ("keys.mouseup", 0)]),
    "blurPhase": event_phase("focusLoss", "keys.blur", range(4)),
}
ACTIONS = "wasdfqe"
OPPOSITE = {"w": "s", "s": "w", "a": "d", "d": "a", "q": "e", "e": "q"}


def keyboard(regs):
    regs.add(
        "rawCmd",
        overlay=True,
        content='<details class="holder"><summary id="keys" autofocus contenteditable="plaintext-only" spellcheck="false" aria-label="Game controls"></summary></details>',
    )
    # Sample the width one layout later to align it with SMIL events.
    regs.add("cmd", "round(var(--rawCmd),1)")
    regs.add("prior", "var(--packet)")
    regs.add("inset", "var(--inserted)")
    regs.add("lastKey", "var(--latest)")
    # The font identifies typed letters. SMIL observes the interval from
    # keypress to keyup without a script or waiting for keyboard auto-repeat.
    for signal, sensor in SENSORS.items():
        regs.add(signal, content=sensor)
    # The input width can arrive one layout after the two pulses overlap.
    regs.add("lastCadence", "var(--cadence)")
    regs.add("armed", "var(--pressed)")
    regs.add("priorClick", "var(--activated)")
    regs.add("lastRelease", "var(--release)")
    regs.add("lastUpPhase", "var(--upPhase)")
    regs.add("lastCount", "var(--releases)")
    # A blur and refocus can both happen while rendering is suspended.
    regs.add("lastBlur", "var(--blurPhase)")
    # Scrolling begins asynchronously. Re-arm both containers only after
    # the reset scroll has settled. A wheel alone cannot start movement.
    regs.add("priorEnd", "var(--endPhase)")
    regs.add("lastNav", "var(--nav)")
    regs.add("waiting", "var(--defer)")
    for direction in ("up", "down"):
        regs.add(
            direction + "Held",
            f"var(--navEnabled)*max(round(var(--{direction}Held),1),round(var(--keyboardScroll),1)*min(1,round(var(--{direction}Scroll),1)))",
        )
    # The keyboard provides press identities but anonymous releases. Give
    # each held key a priority. Pressing a second key pushes it, releasing
    # it reveals the previous action during releaseGrace. Auto-repeat never pushes.
    # Opposite directions replace each other and their old release is spent.
    members = []
    swaps = []
    rules = [
        """
--fresh:min(1,var(--arrivals));
--down:clamp(0,round(var(--held),1),1);
--lostFocus:min(1,abs(round(var(--blurPhase),1) - round(var(--lastBlur),1)));
--spaceUp:calc(round(var(--keyOrigin),1)*min(1,abs(round(var(--activated),1) - round(var(--priorClick),1))));
--rawUps:max(mod(round(var(--upPhase),1) - round(var(--lastUpPhase),1),8),round(var(--releases),1) - round(var(--lastCount),1));
--anonymous:max(0,max(var(--rawUps),clamp(0,round(var(--release),1) - round(var(--lastRelease),1),1)) - var(--spaceUp));
--resetScroll:max(var(--pageEnd),min(1,round(var(--scrollEnd),1)));
--nav:clamp(0,round(var(--nonText),1),1);
--navStart:max(var(--nav),round(var(--lastNav),1));
--navEnabled:calc(var(--focused)*var(--playing)*(1 - var(--lostFocus))*(1 - var(--map))*(1 - var(--resetScroll))*(1 - var(--fresh)*(1 - min(1,var(--digit0)))));
--paging:max(round(var(--upHeld),1),round(var(--downHeld),1));
--pageEnd:min(1,abs(round(var(--endPhase),1) - round(var(--priorEnd),1)));
--unmatched:max(0,var(--anonymous) + round(var(--waiting),1) - var(--pageEnd));
--movingScroll:min(1,round(max(var(--upScroll),var(--downScroll)),1));
/* Before the first scroll, allow the full release ramp for Chrome to
   dispatch it. Only defer when there is a held action to protect. A
   stray navigation release must not cancel a later press from idle. */
--defer:calc((1 - var(--resetScroll))*max(var(--navStart),var(--paging))*min(1,var(--unmatched),var(--top))*clamp(0,round(var(--release),1) - 1050*var(--paging)*(1 - var(--movingScroll)),1));
--ups:calc(var(--unmatched) - var(--defer));
--edge:min(1,var(--ups));
--lead:round(var(--lastKey),1);
--repeat:calc(var(--fresh)*max(0,1 - abs(var(--lead) - var(--digit0)))*min(1,round(var(--chord),1)));
--previousMask:round(var(--chord),1);"""
    ]
    for i, key in enumerate(ACTIONS, 1):
        matches = [
            f"max(0,1 - abs(var(--digit{j}) - {i}))*(1 + {2 - j}*min(1,var(--previousMask)))"
            for j in range(3)
        ]
        competing = f"var(--rank{OPPOSITE[key]})" if key in OPPOSITE else "0"
        rules.append(f"""
--rank{key}:max({",".join(matches)});
--new{key}:clamp(0,var(--rank{key}) - {competing},1);
--old{key}:min(1,round(var(--order{key}),1));""")
        if key in OPPOSITE:
            other = OPPOSITE[key]
            swaps.append(
                f"var(--new{key})*max(var(--old{other}),min(1,var(--rank{other})))"
            )
    # A tap wholly inside this update gets a brief action without removing
    # the previous hold. An immediate repeat of the apparent victim is
    # evidence that a different key was released. In that case pop one
    # extra action and restore the repeating key, preserving older holds.
    rules.append(f"""
--top:max({",".join(f"round(var(--order{k}),1)" for k in ACTIONS)});
--stackSize:calc({" + ".join(f"var(--old{k})" for k in ACTIONS)});
--swap:calc({" + ".join(swaps)});
--alreadyHeld:max({",".join(f"var(--new{k})*var(--old{k})" for k in ACTIONS)});
--tap:calc(var(--edge)*(1 - var(--down))*var(--fresh)*(1 - min(1,var(--swap)))*(1 - var(--alreadyHeld))*(1 - min(1,round(var(--retired),1))));
--drop:max(0,var(--ups) - var(--tap) - var(--swap) - round(var(--retired),1));
/* A repeat can share a timestamp with the release. The held sensor
   favours up on ties, but the new cadence pulse survives the reset.
   Never revive a lone key on its own final repeat. */
--continuing:max(var(--down),min(1,round(var(--cadence),1),max(0,var(--stackSize) - var(--drop))));
--reassert:calc(var(--continuing)*var(--repeat)*min(1,max(var(--drop),round(var(--lastDrop),1))));
--fast:clamp(0,round(max(var(--cadence),var(--lastCadence)),1) - 1,1);
--batchRepeat:max(0,1 - abs(var(--digit1) - var(--digit0)));
/* Two matching letters in one packet already prove a burst, even if
   SMIL merged the pulses. Separate packets still need the timing check. */
--confirm:calc(var(--repeat)*var(--down)*max(round(var(--candidate),1)*var(--fast),round(var(--pending),1)*var(--batchRepeat)));
--remove:max(var(--drop) + var(--reassert),var(--confirm)*(1 + round(var(--candidate),1)));
--activeInput:max(var(--down),min(1,var(--top))*(1 - var(--tap))*(1 - var(--repeat)*max(var(--edge),round(var(--pending),1))));
""")
    # Key-up has no letter. Keep the previous inference revisable until
    # another press. Two closely spaced identical presses after that up
    # are evidence of auto-repeat. The first one may have already put
    # the repeating key back on the stack, so remove it before correcting.
    # A delayed font packet from before the release must not cancel the
    # correction. Even a repeat inferred from a tie stays provisional
    # until a distinct press arrives.
    regs.store(
        "unconfirmed",
        [
            ("max(1 - var(--enable),var(--fresh)*var(--down))", 0),
            # Space clicks and Page scroll ends have their own release
            # signals and must not shorten a normal letter hold.
            ("var(--edge)", "min(1,var(--top))"),
        ],
    )
    regs.store(
        "pending",
        [
            # A distinct packet accepted on the surviving stack consumes
            # the pending release even if keyup won the held sensor. Otherwise
            # repeats of the new direction can pop a second, unrelated key.
            (
                "max(1 - var(--enable),var(--fresh)*var(--activeInput),var(--reassert))",
                0,
            ),
            ("var(--edge)", "min(1,var(--drop))"),
        ],
    )
    regs.store(
        "candidate",
        [
            ("max(1 - var(--enable),var(--edge),var(--reassert),var(--confirm))", 0),
            ("var(--fresh)", "var(--repeat)*round(var(--pending),1)"),
        ],
    )
    regs.add(
        "lastDrop",
        "(1 - max(var(--fresh),var(--reassert)))*max(0,3*min(1,var(--drop)),round(var(--lastDrop),1) - 1)",
    )
    regs.add(
        "retired",
        "var(--enable)*clamp(0,var(--swap) + round(var(--retired),1) - var(--ups),3)",
    )
    for i, key in enumerate(ACTIONS, 1):
        keep = f"(1 - var(--new{OPPOSITE[key]}))" if key in OPPOSITE else "1"
        # Compact surviving priorities to 1..4. New keys get 5..7 in
        # chronological order, so replacements can happen indefinitely.
        below = " + ".join(
            f"var(--old{k})*clamp(0,round(var(--order{key}),1) - round(var(--order{k}),1),1)"
            for k in ACTIONS
            if k != key
        )
        above = " + ".join(
            f"clamp(0,round(var(--order{k}),1) - round(var(--order{key}),1),1)"
            for k in ACTIONS
            if k != key
        )
        age = (
            "max("
            + ",".join(
                f"{3 - j}*max(0,1 - abs(var(--digit{j}) - {i}))" for j in range(3)
            )
            + ")"
        )
        rules.append(f"""
--pop{key}:clamp(0,var(--remove) - ({above}),1);
--stay{key}:calc(var(--old{key})*{keep}*(1 - var(--pop{key})));
--member{key}:calc(var(--enable)*max(var(--stay{key}),var(--new{key})*var(--activeInput),var(--reassert)*max(0,1 - abs(var(--lead) - {i}))));
--life{key}:calc(var(--enable)*max({keep}*round(var(--ttl{key}),1),3*var(--new{key}),var(--member{key})));
--press{key}:min(1,var(--life{key}));""")
        regs.store(
            "order" + key,
            [
                (f"1 - var(--member{key})", 0),
                (f"var(--stay{key})", f"1 + {below}"),
                ("1", f"4 + {age}"),
            ],
        )
        members.append(f"{1 << (i - 1)}*var(--member{key})")
        regs.add("ttl" + key, f"max(0,var(--life{key}) - var(--pulse))")
    regs.add("chord", " + ".join(members))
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
    regs.mapped("ang", HEADING, row="1 + var(--turn)")
    regs.add("oldX", "var(--px)", scale=4, initial=x)
    regs.add("oldY", "var(--py)", scale=4, initial=y)
    # Zero means that the first floor lookup has not arrived yet.
    regs.add("oldZ", "var(--pz)")
    regs.add("eyeZ", "var(--eye)")
    regs.add("newX", "var(--nx)", scale=4, initial=x)
    regs.add("newY", "var(--ny)", scale=4, initial=y)
    for key, flag in (("cell", 0), ("seen", 1)):
        regs.add(
            key,
            content=f"""<span style='font-feature-settings:"ybnk" calc(1 + round(down,var(--gy)/64,1)),"ypos" calc(1 + mod(var(--gy),64)),"xbnk" calc(1 + round(down,var(--gx)/64,1)),"xpos" calc(1 + mod(var(--gx),64)),"sght" {flag}'>&#xf004;</span>""",
        )
    regs.add("prevSeen", "var(--mask)")
    regs.add(
        "cool",
        "mod(round(var(--cool),1) + var(--pulse)*min(1,round(var(--cool),1) + var(--firing)),15)",
    )
    regs.store("won", [("var(--exit)", 1)])
    return regs


def counter(regs, key, event):
    regs.mapped(key, COUNTER, row=event)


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
--near{i}:clamp(0,98 - round(hypot(max(0,{l} - var(--px),var(--px) - {r}),max(0,{t} - var(--py),var(--py) - {b})),1),1);
--inside{i}:clamp(0,min(var(--newX) - {l - 14},{r + 14} - var(--newX),var(--newY) - {t - 14},{b + 14} - var(--newY)),1);
--open{i}:clamp(0,round(var(--lift{i}),1) - 55,1);
--request{i}:calc(var(--near{i})*max(var(--use)*var(--fresh),var(--spaceUp),var(--space))*var(--playing)*(1 - var(--map)));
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
        f"max(round(var(--started),1),var(--firing),var(--enable),var(--paging),min(1,hypot(var(--px) - {sx},var(--py) - {sy})))",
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
    taken_ids = []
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
        prior = [e for e in events[key] if e != "0"]
        if not prior:
            earlier = ""
        elif len(prior) == 1:
            earlier = f"*(1 - {prior[0]})"
        else:
            earlier = f"*(1 - max({','.join(prior)}))"
        rules.append(f"""
--take{n}:calc(var(--playing)*(1 - round(var(--taken{n}),1))*min(1,round(var(--{key}),1))*clamp(0,36 - round(hypot({x} - var(--px),{y} - var(--py)),1),1){earlier});
""")
        regs.store(f"taken{n}", [(f"var(--take{n})", 1)])
        taken_ids.append(n)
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
--exit:calc(clamp(0,62 - round(hypot({x} - var(--px),{y} - var(--py)),1),1)*var(--playing));
--nearest:min({",".join(targets)});
--kills:calc({" + ".join(kills)});
--hurt:calc(var(--pulse)*var(--playing)*min(1,{" + ".join(attacks)}));
""")
    # A pickup takes precedence over damage or a shot on the same tick.
    for key, event, op in (("wounds", "hurt", 2), ("used", "shoot", 3)):
        counter(regs, key, f"max(var(--{event}),{op}*max({','.join(events[key])}))")
    return "".join(sprites), "".join(rules), taken_ids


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
    for key in referenced.copy():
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


def scope_registers(style, descendants):
    """Only propagate values read by the view or a feedback bus.

    A change to an inherited register can invalidate styles on every wall,
    floor and sprite, even for an internal counter such as the clock.
    """
    exported = set(re.findall(r"var\(\s*--([\w-]+)", descendants))

    def scope(match):
        if match[1] in exported:
            return match[0]
        return match[0].replace("inherits:true", "inherits:false")

    return re.sub(r"@property --([\w-]+)\{[^}]+\}", scope, style)


def build_level(level, output):
    art = Art(level.wad)
    regs = controls(level)
    world = scene(level, art)
    art.hud(first_ammo=0, max_hp=4)
    art.sprites(monsters=False)
    sprites, rules, taken_ids = combat(level, art, regs)
    rules += doors(level, regs)
    # Compute shared values once, instead of expanding the entire CSS
    # expression tree into every combat, movement and rendering rule.
    derived = [
        "map",
        "special",
        "spaceUp",
        "space",
        "rawUps",
        "lostFocus",
        "anonymous",
        "resetScroll",
        "nav",
        "navStart",
        "navEnabled",
        "paging",
        "pageEnd",
        "unmatched",
        "movingScroll",
        "defer",
        "forward",
        "backward",
        "use",
        "packet",
        "p1",
        "pr",
        "phase",
        "previous",
        "arrivals",
        "tail",
        "middle",
        "oldest",
        "priorTail",
        "sameTail",
        "single",
        "inserted",
        "latest",
        "digit0",
        "digit1",
        "digit2",
        "clk",
        "dead",
        "playing",
        "fresh",
        "edge",
        "lead",
        "previousMask",
        "tap",
        "alreadyHeld",
        "ups",
        "repeat",
        "top",
        "stackSize",
        "continuing",
        "swap",
        "drop",
        "reassert",
        "activeInput",
        "fast",
        "batchRepeat",
        "confirm",
        "remove",
        "down",
        "enable",
        "blocked",
        "ok",
        "tooHigh",
        "px",
        "py",
        "pz",
        "eye",
        "nx",
        "ny",
        "gx",
        "gy",
        "sy",
        "cy",
        "mask",
        "pulse",
        "run",
        "turn",
        "side",
        "firing",
        "shoot",
        "flash",
        "nearest",
        "hurt",
        "exit",
        "prompt",
        "kills",
    ]
    for key in ACTIONS:
        derived.extend(
            f"{prefix}{key}"
            for prefix in (
                "rank",
                "new",
                "old",
                "pop",
                "stay",
                "member",
                "life",
                "press",
            )
        )
    for door in level.panels:
        derived.extend(
            f"{prefix}{door.sector}"
            for prefix in ("near", "inside", "open", "request", "target")
        )
    for n in taken_ids:
        derived.append(f"take{n}")
    for i in range(len(level.guards)):
        derived.extend(
            f"{key}{i}"
            for key in (
                "dx",
                "dy",
                "sight",
                "depth",
                "across",
                "aim",
                "range",
                "attack",
                "chase",
                "walk",
                "alive",
            )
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
    logic.save(output / "DoomType-Live.ttf")
    for k, v in {
        "BUS": "".join(regs.html),
        "KEYS": regs.overlay,
        "STEP": str(level.step),
        "MAX_STEP_UP": str(MAX_STEP_UP),
        "WORLD": world + sprites,
        "COMBAT": rules,
        "MAP": map_style,
        "TOTAL": str(len(level.guards)),
        "MACHINE": encode(logic),
    }.items():
        page = page.replace("{{" + k + "}}", v)
    _, descendants = page.split("/* View */")
    page = page.replace("{{REGS}}", scope_registers(regs.style(), descendants))
    for c, k in codes.items():
        page = page.replace("@" + k + "@", chr(c))
    (output / "doom-live.html").write_text(page, encoding="utf8")
    print(f"Generated {len(page):,} characters")


def build():
    build_level(Level(WAD), ROOT)


if __name__ == "__main__":
    build()
