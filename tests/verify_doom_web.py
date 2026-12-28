"""Check the embedded E1M1 font and exercise the actual OpenType state machine."""

import io
import re
from base64 import b64decode
from collections import deque

import uharfbuzz as hb
from fontTools.ttLib import TTFont

from doom.hangar.doom_web import COMMANDS, INITIAL, PAGE, WEB, WIN, layers, step

SOLUTION = "fwwwdwawwdweffwwwdwafwwdwwfffwawdwffwwefwwfffwedffe"


def main():
    page = PAGE.read_bytes()
    assert b"default-src 'none'" in page
    assert not re.search(
        rb"<(script|img|canvas|svg|video|iframe|object|link)\b|javascript:|@import",
        page,
        re.IGNORECASE,
    )
    urls = re.findall(rb"url\(([^)]*)\)", page)
    assert len(urls) == 1 and urls[0].startswith(b"data:font/woff;base64,")
    raw = b64decode(urls[0].split(b",")[1], validate=True)
    ttf = TTFont(io.BytesIO(raw), recalcTimestamp=False)
    original = TTFont(WEB)
    assert not {"DSRC", "IWAD", "CBDT", "sbix", "SVG "} & set(ttf.keys())
    for tag in ("glyf", "loca", "cmap", "COLR", "CPAL", "GSUB", "hmtx"):
        assert ttf.getTableData(tag) == original.getTableData(tag)
    ttf.flavor = None
    buf = io.BytesIO()
    ttf.save(buf)
    font = hb.Font(hb.Face(buf.getvalue()))
    names = ttf.getGlyphOrder()

    def shape(word, **features):
        b = hb.Buffer()
        b.add_str(word)
        b.guess_segment_properties()
        hb.shape(font, b, {"calt": True, **features})
        return [
            names[i.codepoint] for i in b.glyph_infos if names[i.codepoint] != "blank"
        ]

    # Reach every state via ordinary command text, including terminal states,
    # then verify the painted glyph sequence for each possible next command.
    todo = deque([(INITIAL, "")])
    visited = {INITIAL}
    output = ttf["COLR"].ColorLayers
    while todo:
        state, history = todo.popleft()
        for key in COMMANDS:
            dest = step(state, key)
            word = history + key
            expected = layers(dest)
            actual = shape(word)
            assert actual == expected, (word, expected, actual)
            assert all(output[g] for g in actual)
            if dest not in visited:
                visited.add(dest)
                todo.append((dest, word))
    print(
        f"{len(visited)} reachable states, {len(visited) * len(COMMANDS)} transitions verified with HarfBuzz."
    )
    assert shape(SOLUTION)[0] == "won"
    assert "EEXIT" in shape(SOLUTION[:-1])
    assert "life3" in shape("w")
    assert "dead" in shape("wwww")
    assert "life6" in shape("fwwawwww")
    assert shape("fwwm")[0] == "map"
    assert shape("fwwmm") == shape("fww")
    assert shape("FWWR") == layers(INITIAL)
    assert "rest" in shape("r", ss01=True)
    assert "FFIRE" not in shape("r", ss02=True)
    assert any(s.pos == WIN for s in visited)
    print("Checked victory, undo, damage, death, armour, map, restart, idle and hints.")


if __name__ == "__main__":
    main()
