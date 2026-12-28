"""Compare observable browser signals with scripts disabled, independently of Doom."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from shared.font_state import Registers, event_phase

CONTROLS = {
    "text": '<input id=k placeholder="keys" pattern=".*[wW]">',
    "area": "<textarea id=k></textarea>",
    "editable": "<div id=k contenteditable=plaintext-only></div>",
    "editable-button": "<button id=k contenteditable=plaintext-only></button>",
    "button": "<button id=k>Test</button>",
    "summary": "<details id=d><summary id=k>Test</summary>Open</details>",
    "editable-summary": "<details id=d><summary id=k contenteditable>Test</summary>Open</details>",
    "accesskey": "<input id=k accesskey=w>",
    "select": "<select id=k><option>Empty<option>Walk<option>Door</select>",
    "list": "<select id=k multiple><option>Walk<option>Door</select>",
    "datalist": "<input id=k list=opts><datalist id=opts><option value=w><option value=d></datalist>",
    "link": '<a id=k href="#end">Link</a>',
    "svg": "<svg id=k tabindex=0></svg>",
    "video": "<video id=k controls tabindex=0></video>",
    "audio": "<audio id=k controls tabindex=0></audio>",
    "scroll": '<div id=k tabindex=0 style="overflow:auto;height:60px"><p style="height:1200px">Test</p></div>',
    **{
        kind: f"<input id=k type={kind}>"
        for kind in (
            "checkbox",
            "radio",
            "date",
            "number",
            "range",
            "password",
            "search",
            "color",
        )
    },
}
EVENTS = [
    "keydown",
    "keypress",
    "keyup",
    "beforeinput",
    "input",
    "textInput",
    "selectionchange",
    "select",
    "change",
    "click",
    "DOMActivate",
    "focus",
    "blur",
    "focusin",
    "focusout",
    "mousedown",
    "mouseup",
    "pointerdown",
    "pointerup",
    "beforetoggle",
    "toggle",
    "scroll",
    "scrollend",
]
STATES = [
    "active",
    "focus",
    "focus-visible",
    "focus-within",
    "checked",
    "user-valid",
    "user-invalid",
    "valid",
    "invalid",
    "placeholder-shown",
    "open",
    "read-only",
    "read-write",
    "indeterminate",
    "hover",
]


def fixture(control):
    regs = Registers()
    has_details = "id=d" in control
    for event in EVENTS:
        target = f"k.{event};d.{event}" if has_details and event in ("beforetoggle", "toggle") else f"k.{event}"
        regs.add(event, content=event_phase("cycle" + event, target, range(4)))
    styles = "".join(
        f"main:has(#k:{s},#d:{s}){{--css-{s}:1}}"
        if has_details and s == "open"
        else f"main:has(#k:{s}){{--css-{s}:1}}"
        for s in STATES
    )
    return f"""<!doctype html>
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
<style>{regs.style()}{styles}</style>
<main>{control}<button id=end>End</button>{"".join(regs.html)}</main>"""


def trace(page, client, path, sequence):
    page.goto(path.as_uri())
    root = client.send("DOM.getDocument")["root"]["nodeId"]

    def node(selector):
        return client.send("DOM.querySelector", {"nodeId": root, "selector": selector})[
            "nodeId"
        ]

    main = node("main")
    client.send("DOM.focus", {"nodeId": node("#k")})

    def read():
        page.wait_for_timeout(90)
        props = client.send("CSS.getComputedStyleForNode", {"nodeId": main})[
            "computedStyle"
        ]
        values = {}
        for v in props:
            if v["name"].startswith("--"):
                try:
                    values[v["name"][2:]] = round(float(v["value"]))
                except ValueError:
                    pass
        return values

    previous = read()
    changes = []
    held = set()
    try:
        for token in sequence:
            if token == "blur":
                client.send("DOM.focus", {"nodeId": node("#end")})
            elif token == "click":
                page.locator("#k").click(timeout=1500)
            elif token.startswith("-") and len(token) > 1:
                page.keyboard.up(token[1:])
                held.discard(token[1:])
            else:
                page.keyboard.down(token)
                held.add(token)
            current = read()
            events = [e for e in EVENTS if previous.get(e) != current.get(e)]
            states = [
                ("+" if "css-" + s in current else "-") + ":" + s
                for s in STATES
                if ("css-" + s in current) != ("css-" + s in previous)
            ]
            changes.append(events + states)
            previous = current
    finally:
        for key in sorted(held):
            page.keyboard.up(key)
    return changes


def main():
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--control", choices=CONTROLS, action="append")
    parser.add_argument(
        "--trace",
        help='Space-separated key names, -key for up, click or blur. Example "w Space d -d -Space -w"',
    )
    args = parser.parse_args()
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page(offline=True, java_script_enabled=False)
            client = page.context.new_cdp_session(page)
            client.send("DOM.enable")
            client.send("CSS.enable")
            print("Offline Chrome", browser.version, flush=True)
            for control in args.control or CONTROLS:
                path = Path(tmp) / f"{control}.html"
                path.write_text(fixture(CONTROLS[control]), encoding="utf8")
                if args.trace:
                    sequence = args.trace.split()
                    print(control)
                    for token, changes in zip(
                        sequence, trace(page, client, path, sequence)
                    ):
                        print(f"  {token:10}", *changes)
                else:
                    # At the final D-down only the first sequence is a repeat.
                    a = trace(page, client, path, ["w", "d", "-w", "d"])
                    b = trace(page, client, path, ["w", "d", "-d", "d"])
                    up, repeat = (sorted(set(a[i]) ^ set(b[i])) for i in (2, 3))
                    print(
                        control,
                        "release differences",
                        up,
                        "repeat differences",
                        repeat,
                        flush=True,
                    )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
