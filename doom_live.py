"""A TrueType map lookup and clock driven by CSS view timelines."""

import io
import math
from base64 import b64encode

from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib.tables._g_l_y_f import Glyph
from fontTools.ttLib.tables.otBase import USE_HARFBUZZ_REPACKER
from PIL import Image

from build import build_timestamp
from doom_level import Level, name
from doom_web import ROOT, WAD, Art

EM = 1600
BANK = 64


def machine(level, art, codes):
    widths = {".notdef": 0, "blank": 0, "grid": EM, "timer": EM}
    cmap = {ord("@"): "grid", ord("#"): "timer"}
    keys = []
    for i, k in enumerate("xwasdfqe"):
        key = "key" + k
        widths[key] = EM - (i + 1) * 100
        cmap[ord(k)] = cmap[ord(k.upper())] = key
        keys.append(key)
    for i in range(32, 127):
        cmap.setdefault(i, "keyx")

    def value(n):
        key = f"out{n}"
        widths[key] = EM - n
        return key

    features = [
        "@keys = [" + " ".join(keys) + "];",
        "feature calt { sub @keys' @keys by blank; } calt;",
    ]

    def feature(tag, rows):
        features.append(f"feature {tag} {{")
        for src, dests in rows.items():
            widths.setdefault(src, EM)
            features.append(f"sub {src} from [{' '.join(dests)}];")
        features.append(f"}} {tag};")

    feature("tick", {"timer": [value((i + 1) % 105) for i in range(105)]})
    # Decode y then x, in 6-bit banks. Share identical column strips.
    chunks = {}
    rows = {}
    for y in range(level.height):
        row = []
        for x in range(0, level.width, BANK):
            strip = tuple(
                level.grid.getpixel((j, y))
                for j in range(x, min(x + BANK, level.width))
            )
            row.append(chunks.setdefault(strip, f"strip{len(chunks)}"))
        rows[f"row{y}"] = row
    blocks = {f"bank{i}": list(rows)[i : i + BANK] for i in range(0, len(rows), BANK)}
    feature("ybnk", {"grid": list(blocks)})
    feature("ypos", blocks)
    feature("xbnk", rows)
    feature("xpos", {key: [value(n) for n in strip] for strip, key in chunks.items()})
    widths.update(dict.fromkeys(art.glyphs, 0))
    cmap.update(codes)
    glyphs = {k: Glyph() for k in widths}
    glyphs.update(art.glyphs)
    fb = FontBuilder(EM, isTTF=True)
    fb.setupGlyphOrder(list(widths))
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(
        {k: (val, getattr(glyphs[k], "xMin", 0)) for k, val in widths.items()}
    )
    fb.setupHorizontalHeader(ascent=EM, descent=0)
    fb.setupNameTable(
        {
            "familyName": "Hangar Engine",
            "styleName": "Regular",
            "fullName": "Hangar Engine",
            "psName": "HangarEngine",
        }
    )
    fb.setupOS2(sTypoAscender=EM, sTypoDescender=0, usWinAscent=EM, usWinDescent=0)
    fb.setupPost()
    fb.setupMaxp()
    addOpenTypeFeaturesFromString(fb.font, "\n".join(features))
    f = fb.font
    f["CPAL"] = buildCPAL([[(*[v / 255 for v in rgb], 1) for rgb in art.palette]])
    f["COLR"] = buildCOLR(art.layers, version=0, glyphMap=f.getReverseGlyphMap())
    f.cfg[USE_HARFBUZZ_REPACKER] = False
    f["head"].created = f["head"].modified = build_timestamp()
    return f


def encode(font):
    font["head"].created = font["head"].modified = build_timestamp()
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

    def add(self, k, expr=None, *, content="", scale=1, initial=0):
        self.names.append(k)
        self.css.append(f"""@property --{k}{{syntax:"<number>";inherits:true;initial-value:{initial}}}
@keyframes read-{k}{{from{{--{k}:0}}to{{--{k}:{(EM + 1) * scale}}}}}""")
        if expr is not None:
            content = f'<b style="width:calc({EM}px - ({expr})*1px/{scale})"></b>'
        self.html.append(
            f'<div class="bus">{content}<i style="view-timeline:--v{k} x"></i></div>'
        )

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


def controls(level):
    regs = Registers()
    regs.add(
        "cmd",
        content='<input id="keys" autofocus placeholder="x" spellcheck="false" autocomplete="off" aria-label="Motion command">',
    )
    regs.add(
        "clock",
        content="<span style='font-feature-settings:\"tick\" calc(1 + round(var(--clock),1))'>#</span>",
    )
    x, y = level.xy(level.spawn)
    regs.add("ang", "mod(round(var(--ang),1) + var(--turn),120)")
    regs.add("oldX", "var(--px)", scale=4, initial=x)
    regs.add("oldY", "var(--py)", scale=4, initial=y)
    regs.add("oldZ", "var(--pz)", initial=1024)
    regs.add("newX", "var(--nx)", scale=4, initial=x)
    regs.add("newY", "var(--ny)", scale=4, initial=y)
    regs.add(
        "cell",
        content="""<span style='font-feature-settings:"ybnk" calc(1 + round(down,var(--gy)/64,1)),"ypos" calc(1 + mod(var(--gy),64)),"xbnk" calc(1 + round(down,var(--gx)/64,1)),"xpos" calc(1 + mod(var(--gx),64))'>@</span>""",
    )
    return regs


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
            f'<div class="wall" style="width:{w + 0.2:.2f}px;height:{h}px;transform:translate3d({x}px,{-high}px,{y}px) rotateY({angle:.6f}rad);--shade:{max(0, (205 - light) / 300):.2f}"><b style="transform:scale({(w + 0.2) / tw:.5f},{h / th:.5f})">@wall{key}@</b></div>'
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
        shape = ",".join(f"{u - x:.2f}px {v - y:.2f}px" for u, v in points)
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
                f'<div class="flat" style="width:{w:.2f}px;height:{h:.2f}px;clip-path:polygon({shape});transform:translate3d({x:.2f}px,{-height}px,{y:.2f}px) rotateX(90deg);background-color:rgb({rgb});background-position:{-x:.2f}px {-y:.2f}px"></div>'
            )
    return "\n".join(walls)


def build():
    level = Level(WAD)
    art = Art(level.wad)
    regs = controls(level)
    world = scene(level, art)
    art.hud()
    art.sprites()
    codes = {0xE000 + i: k for i, k in enumerate(art.layers)}
    logic = machine(level, art, codes)
    logic.save(ROOT / "DoomType-Live.ttf")
    page = (ROOT / "doom_live.template.html").read_text(encoding="utf8")
    for k, v in {
        "REGS": regs.style(),
        "BUS": "".join(regs.html),
        "STEP": str(level.step),
        "WORLD": world,
        "MACHINE": encode(logic),
    }.items():
        page = page.replace("{{" + k + "}}", v)
    for c, k in codes.items():
        page = page.replace("@" + k + "@", chr(c))
    (ROOT / "doom-live.html").write_text(page, encoding="utf8")
    print(f"Generated {len(page):,} characters")


if __name__ == "__main__":
    build()
