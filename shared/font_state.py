"""Script-free event, memory and OpenType lookup primitives for HTML pages."""

from dataclasses import dataclass
from html import escape

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib.tables._g_l_y_f import Glyph

EM = 1600


def event_values(bindings):
    """Set a numeric signal on named SMIL events. Later ties take priority."""
    content = []
    for event, value in bindings:
        if not 0 <= value <= EM:
            raise ValueError(value)
        content.append(
            f'<set attributeName="width" to="{EM - value}" begin="{escape(event, quote=True)}"/>'
        )
    return (
        f'<svg width="{EM}" height="1" aria-hidden="true">'
        + "".join(content)
        + "</svg>"
    )


def event_ramp(events, *, duration=0.16, first=False):
    """Report elapsed time as a descending value after the first or latest event."""
    restart = "whenNotActive" if first else "always"
    return (
        f'<svg width="{EM}" height="1" aria-hidden="true">'
        f'<animate attributeName="width" from="1" to="{EM}" begin="{escape(events, quote=True)}" '
        f'dur="{duration}s" restart="{restart}"/></svg>'
    )


def event_history(prefix, one, zero, bits):
    """Shift a one or zero into the low bit on each listed event.

    Restarting an active stage carries its bit into the next stage via
    the end event. A simultaneous begin takes precedence over an end.
    """
    if not 1 <= bits <= 10:
        raise ValueError("History must fit in one marker")
    stages = []
    for i in range(bits):
        begin = one if i == 0 else f"{prefix}{i - 1}.end"
        stages.append(
            f'<animate id="{escape(prefix)}{i}" attributeName="width" '
            f'from="-{1 << i}" to="-{1 << i}" additive="sum" '
            f'begin="{escape(begin)}" end="{escape(one)};{escape(zero)}"/>'
        )
    return (
        f'<svg width="{EM}" height="1" aria-hidden="true">' + "".join(stages) + "</svg>"
    )


def event_phase(prefix, events, values):
    """Advance cyclically through arbitrary numeric states on each event."""
    if len(values) < 2 or any(not 0 <= n <= EM for n in values):
        raise ValueError("Invalid cycle")
    stages = []
    for i, value in enumerate(values):
        begin = ("0s;" if i == 0 else "") + f"{prefix}{(i - 1) % len(values)}.end"
        stages.append(
            f'<animate id="{escape(prefix)}{i}" attributeName="width" '
            f'from="-{value}" to="-{value}" additive="sum" '
            f'begin="{escape(begin)}" end="{escape(events)}"/>'
        )
    return (
        f'<svg width="{EM}" height="1" aria-hidden="true">' + "".join(stages) + "</svg>"
    )


def event_window(prefix, events, duration, *, capacity=2, reset=""):
    """Count events that occurred within a time window, up to capacity.

    Each event advances the ring and fires a timed pulse in the vacated
    slot. A reset ends outstanding pulses without disturbing the ring.
    """
    if not 2 <= capacity <= EM or duration <= 0:
        raise ValueError("Invalid window")
    stages = []
    end = f' end="{escape(reset)}"' if reset else ""
    for i in range(capacity):
        begin = ("0s;" if i == 0 else "") + f"{prefix}{(i - 1) % capacity}.end"
        slot = f"{prefix}{i}"
        stages.append(
            f'<animate id="{escape(slot)}" attributeName="width" from="0" to="0" '
            f'additive="sum" begin="{escape(begin)}" end="{escape(events)}"/>'
            f'<animate attributeName="width" from="-1" to="-1" additive="sum" '
            f'begin="{escape(slot)}.end" dur="{duration}s"{end}/>'
        )
    return (
        f'<svg width="{EM}" height="1" aria-hidden="true">' + "".join(stages) + "</svg>"
    )


def event_counter(prefix, increment, reset, capacity):
    """Saturating event count. Restarting a stage ends its old interval
    and starts the next. Stagger the reset times so an interval triggered by a
    reset also ends, even when all stages are active.
    """
    if not 1 <= capacity <= EM:
        raise ValueError("Invalid counter capacity")
    stages = []
    for i in range(capacity):
        begin = increment if not i else f"{prefix}{i - 1}.end"
        end = ";".join(f"{event}+{i * 0.00002:.6f}s" for event in reset.split(";"))
        stages.append(
            f'<animate id="{escape(prefix)}{i}" attributeName="width" from="-1" to="-1" '
            f'additive="sum" begin="{escape(begin)}" end="{escape(end)}"/>'
        )
    return (
        f'<svg width="{EM}" height="1" aria-hidden="true">' + "".join(stages) + "</svg>"
    )


class FontProgram:
    """Build an OpenType state machine, with optional visible glyphs."""

    def __init__(self):
        self.widths = {".notdef": 0}
        self.features = []
        self.cmap = {}

    def value(self, n):
        key = f"out{n}"
        self.widths[key] = EM - n
        return key

    def feature(self, tag, rows):
        self.features.append(f"feature {tag} {{")
        for src, dests in rows.items():
            self.widths.setdefault(src, EM)
            self.features.append(f"sub {src} from [{' '.join(dests)}];")
        self.features.append(f"}} {tag};")

    def build(self, family="State Engine", outlines=None):
        widths = dict(self.widths)
        glyphs = {k: Glyph() for k in widths}
        if outlines:
            glyphs.update(outlines)
            for k in outlines:
                widths.setdefault(k, 0)
        fb = FontBuilder(EM, isTTF=True)
        fb.setupGlyphOrder(list(widths))
        fb.setupCharacterMap(self.cmap)
        fb.setupGlyf(glyphs)
        # Compute component bounds before composite bearings.
        for composite in (False, True):
            for g in fb.font["glyf"].glyphs.values():
                if bool(g.isComposite()) == composite:
                    g.recalcBounds(fb.font["glyf"])
        fb.setupHorizontalMetrics(
            {
                k: (val, getattr(fb.font["glyf"][k], "xMin", 0))
                for k, val in widths.items()
            }
        )
        fb.setupHorizontalHeader(ascent=EM, descent=0)
        fb.setupNameTable(
            {
                "familyName": family,
                "styleName": "Regular",
                "fullName": family,
                "psName": family.replace(" ", ""),
            },
            mac=False,
        )
        fb.setupOS2(sTypoAscender=EM, sTypoDescender=0, usWinAscent=EM, usWinDescent=0)
        fb.setupPost(keepGlyphNames=False)
        fb.setupMaxp()
        addOpenTypeFeaturesFromString(fb.font, "\n".join(self.features))
        return fb.font


@dataclass(frozen=True)
class Lookup:
    """A rectangular map (selector, state) -> integer encoded as a glyph advance.

    Each dimension uses an alternate substitution. Use separate maps with the
    same address to return several words. Tags and codepoints are caller-owned.
    """

    code: int
    row_tag: str
    column_tag: str
    rows: tuple

    def __post_init__(self):
        if not 1 <= len(self.rows) <= 255 or not 1 <= len(self.rows[0]) <= 255:
            raise ValueError("Lookup dimensions must be in 1..255")
        if any(len(row) != len(self.rows[0]) for row in self.rows):
            raise ValueError("Lookup must be rectangular")
        if any(
            not isinstance(n, int) or not 0 <= n <= EM for row in self.rows for n in row
        ):
            raise ValueError("Lookup outputs must be unsigned integers up to EM")

    def compile(self, program):
        if self.code in program.cmap:
            raise ValueError("Duplicate table codepoint")
        root = f"lut{self.code}"
        program.cmap[self.code] = root
        row_order = []
        row_cache = {}
        rows = {}
        for row in self.rows:
            if len(set(row)) == 1:
                # Constant row needs no second-stage column lookup.
                row_order.append(program.value(row[0]))
                continue
            rkey = row_cache.get(row)
            if rkey is None:
                rkey = f"{root}r{len(row_cache)}"
                row_cache[row] = rkey
                rows[rkey] = [program.value(n) for n in row]
            row_order.append(rkey)
        program.feature(self.row_tag, {root: row_order})
        if rows:
            program.feature(self.column_tag, rows)

    def select(self, row, column):
        return f"""<span style='font-feature-settings:"{self.row_tag}" calc(1 + ({row})),"{self.column_tag}" calc(1 + ({column}))'>&#x{self.code:x};</span>"""


class Registers:
    """Glyph width or CSS length -> marker position -> next frame number."""

    def __init__(self):
        self.names = []
        self.css = []
        self.html = []

    def add(self, k, expr=None, *, content="", scale=1, initial=0, overlay=False):
        if k in self.names or scale <= 0 or not 0 <= initial <= EM * scale:
            raise ValueError(f"Invalid or duplicate register {k!r}")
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

    def store(self, name, writes, *, initial=0, scale=1):
        """Clocked memory. First true gate wins, otherwise hold the last value.

        Pass (gate, value) pairs. Both may be CSS math expressions referring
        to any other registers, including this register's previous value.
        """
        expr = f"round(var(--{name}),1)"
        for gate, value in reversed(writes):
            g = str(gate).strip()
            v = str(value).strip()
            if g == "1":
                expr = v
                continue
            select = f"clamp(0,round(({gate}),1),1)"
            if v == "0":
                expr = f"((1 - {select})*({expr}))"
            else:
                expr = f"({select}*({value}) + (1 - {select})*({expr}))"
        self.add(name, expr, initial=initial, scale=scale)

    def mapped(self, name, table, *, row="0", column=None, initial=0):
        """A table can feed another register or use its own previous state."""
        if column is None:
            column = f"round(var(--{name}),1)"
        self.add(name, content=table.select(row, column), initial=initial)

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
