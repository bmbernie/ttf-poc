"""Exercise the script-free primitives offline without a game or WAD."""

import io
from base64 import b64encode
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from font_state import (
    FontProgram,
    Lookup,
    Registers,
    event_counter,
    event_history,
    event_phase,
    event_values,
)


def fixture():
    table = Lookup(0xF012, "bank", "addr", ((839, 6, 22, 0), (42, 911, 23, 1600)))
    program = FontProgram()
    table.compile(program)
    data = io.BytesIO()
    program.build().save(data)
    font = b64encode(data.getvalue()).decode()

    regs = Registers()
    down, up = "probe.keydown", "probe.keyup"
    regs.add("events", content=event_history("bit", down, up, 6))
    regs.add("phase", content=event_phase("cycle", up, [0, 173, 581, 3]))
    regs.add("count", content=event_counter("stage", up, down, 4))
    regs.add("signal", content=event_values([(down, 37), (up, 911), ("probe.blur", 0)]))
    regs.mapped(
        "word",
        table,
        row="mod(round(down,var(--events)/4,1),2)",
        column="mod(round(var(--events),1),4)",
    )
    pressed = "max(0,1 - abs(round(var(--signal),1) - 37))"
    released = "max(0,1 - abs(round(var(--signal),1) - 911))"
    regs.store("sample", [(pressed, "var(--signal)*7 + 5"), (pressed, 17)], initial=123)
    regs.store("other", [(released, "var(--sample) + 2048")], initial=19, scale=2)
    html = f"""<!doctype html>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; font-src data:">
<style>
@font-face{{font-family:Engine;src:url(data:font/ttf;base64,{font})}}
{regs.style()}
</style>
<input autofocus id="probe"><button>Blur</button>
<main>{"".join(regs.html)}</main>"""
    return html, table


def verify():
    html, table = fixture()
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        path = Path(tmp) / "state.html"
        path.write_text(html, encoding="utf8")
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(java_script_enabled=False, offline=True)
        page.goto(path.as_uri())
        client = page.context.new_cdp_session(page)
        client.send("DOM.enable")
        client.send("CSS.enable")
        root = client.send("DOM.getDocument")["root"]["nodeId"]
        main = client.send("DOM.querySelector", {"nodeId": root, "selector": "main"})[
            "nodeId"
        ]
        expected = {
            "phase": 0,
            "events": 0,
            "count": 0,
            "signal": 0,
            "sample": 123,
            "other": 19,
        }
        visited = set()

        def check(label):
            address = expected["events"] % 8
            visited.add(address)
            expected["word"] = table.rows[address // 4][address % 4]
            for delay in (120, 200):
                page.wait_for_timeout(delay)
                props = client.send("CSS.getComputedStyleForNode", {"nodeId": main})[
                    "computedStyle"
                ]
                got = {
                    p["name"][2:]: round(float(p["value"]))
                    for p in props
                    if p["name"][2:] in expected
                }
                if got == expected:
                    return
            raise AssertionError((label, expected, got))

        check("initial")
        for sequence in (
            "Aa",
            "ABba",
            "ABCcba",
            "ABCDdcba",
            "ABab",
            "AaBbCc",
            "ABaCbDcd",
        ):
            for key in sequence:
                down = key.isupper()
                (page.keyboard.down if down else page.keyboard.up)(key.lower())
                expected["events"] = (expected["events"] * 2 + int(down)) % 64
                if down:
                    expected.update(signal=37, sample=264, count=0)
                else:
                    expected["phase"] = {0: 173, 173: 581, 581: 3, 3: 0}[
                        expected["phase"]
                    ]
                    expected.update(
                        signal=911, other=2312, count=min(4, expected["count"] + 1)
                    )
                check((sequence, key))
        assert len(visited) == 8, visited
        page.get_by_role("button").click()
        expected.update(signal=0)
        check("hold after blur")
        browser.close()
    print(
        "Passed offline Chrome register writes, event histories, release counts and all eight table addresses."
    )


if __name__ == "__main__":
    verify()
