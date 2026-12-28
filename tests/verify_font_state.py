"""Exercise the script-free primitives offline without a game or WAD."""

import io
from base64 import b64encode
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from shared.font_state import (
    FontProgram,
    Lookup,
    Registers,
    event_counter,
    event_history,
    event_phase,
    event_values,
    event_window,
)


def fixture():
    table = Lookup(0xF012, "bank", "addr", ((839, 6, 22, 0), (42, 911, 23, 1600)))
    # The second table uses its previous result as the column address.
    fsm = Lookup(0xF013, "mode", "step", ((0, 1, 2, 3), (2, 3, 1, 0), (1, 0, 3, 2)))
    program = FontProgram()
    table.compile(program)
    fsm.compile(program)
    data = io.BytesIO()
    program.build().save(data)
    font = b64encode(data.getvalue()).decode()

    regs = Registers()
    down, up = "probe.keydown", "probe.keyup"
    regs.add("events", content=event_history("bit", down, up, 6))
    regs.add("phase", content=event_phase("cycle", up, [0, 173, 581, 3]))
    regs.add("recent", content=event_window("window", down, 0.5, capacity=3, reset=up))
    regs.add("count", content=event_counter("stage", up, down, 4))
    regs.add("signal", content=event_values([(down, 37), (up, 911), ("probe.blur", 0)]))
    regs.mapped(
        "word",
        table,
        row="mod(round(down,var(--events)/4,1),2)",
        column="mod(round(var(--events),1),4)",
    )
    regs.add("priorSignal", "round(var(--signal),1)")
    regs.mapped(
        "state",
        fsm,
        initial=3,
        row="min(1,abs(round(var(--signal),1) - round(var(--priorSignal),1)))*(1 + min(1,max(0,round(var(--signal),1) - 37)))",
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
    return html, table, fsm


def verify():
    html, table, fsm = fixture()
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
            "state": 3,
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
            # A cold Chrome process can still have the initial (zero)
            # width after 320 ms. Require a real table read before driving
            # any input. Keep the tighter bound on all subsequent updates.
            delays = (120, 200)
            if label == "initial":
                delays += (200,) * 20
            for delay in delays:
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
                if expected["signal"] != (37 if down else 911):
                    expected["state"] = fsm.rows[1 if down else 2][expected["state"]]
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
        expected.update(signal=0, state=fsm.rows[1][expected["state"]])
        check("hold after blur")

        def recent(want):
            props = client.send("CSS.getComputedStyleForNode", {"nodeId": main})[
                "computedStyle"
            ]
            actual = next(
                round(float(p["value"])) for p in props if p["name"] == "--recent"
            )
            assert actual == want, (actual, want)

        page.locator("#probe").focus()
        for i in range(4):
            page.keyboard.down("w")
            page.wait_for_timeout(60)
            recent(min(i + 1, 3))
        page.wait_for_timeout(560)
        recent(0)
        page.keyboard.down("w")
        page.wait_for_timeout(65)
        recent(1)
        page.keyboard.up("w")
        page.wait_for_timeout(65)
        recent(0)
        browser.close()
    print(
        "Passed offline Chrome register writes, event histories, timing windows, release counts and all eight table addresses."
    )


if __name__ == "__main__":
    verify()
