"""Run a separate, offline Chrome session with opt-in input diagnostics."""

import json
import os
import time
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

from doom import ROOT as DOOM_ROOT, SAVES

ROOT = Path(__file__).resolve().parent
PAGE = DOOM_ROOT / "live/doom-live.html"
LOGS = SAVES / "diagnostics"
CONTROLS = (*"wasdfqe", "Space", "PageUp", "PageDown", "Mouse")
MAX_TRACE_EVENTS = 10000


def _control_list(value, label):
    if not isinstance(value, list) or any(
        not isinstance(k, str) or k not in CONTROLS for k in value
    ):
        raise ValueError(f"Invalid {label}")
    return value


def replay_plan(data):
    """Extract the last control sequence from a version 1 rolling trace."""
    if not isinstance(data, dict):
        raise ValueError("Invalid diagnostic trace")
    end = data.get("t")
    if data.get("version") != 1 or type(end) is not int or end < 0:
        raise ValueError("Invalid diagnostic trace")
    raw_events = data.get("events")
    raw_samples = data.get("samples")
    if (
        not isinstance(raw_events, list)
        or not isinstance(raw_samples, list)
        or len(raw_events) > MAX_TRACE_EVENTS
    ):
        raise ValueError("Invalid diagnostic trace")
    start = max(0, end - 20000)
    events = []
    for event in raw_events:
        if not isinstance(event, dict):
            raise ValueError("Invalid control event")
        t = event.get("t")
        if type(t) is not int or not start <= t <= end:
            raise ValueError("Invalid event time")
        start = t
        kind = event.get("type")
        if kind == "blur":
            events.clear()
            continue
        if kind not in ("down", "up") or event.get("key") not in (
            *CONTROLS,
            "x",
            "m",
            "r",
        ):
            raise ValueError("Invalid control event")
        _control_list(event.get("before"), "before controls")
        events.append(event)
    if not events or not any(e["type"] == "down" or e["before"] for e in events):
        raise ValueError("No controls to replay in this capture")
    # An idle sample after a release is a safe boundary. Keep adjacent
    # repeats and the entire chain of actions affected by a stuck key.
    idle = -1
    for s in raw_samples:
        if (
            not isinstance(s, dict)
            or type(s.get("t")) is not int
            or not isinstance(s.get("physical"), list)
            or not isinstance(s.get("observed"), list)
            or not isinstance(s.get("state"), dict)
        ):
            raise ValueError("Invalid sample entry")
        if (
            not s["physical"]
            and not s["observed"]
            and not s["state"].get("chord")
            and s["t"] < events[-1]["t"]
        ):
            idle = max(idle, s["t"])
    first = next(
        (
            i
            for i, e in enumerate(events)
            if e["t"] >= idle and e["type"] == "down" and not e["before"]
        ),
        0,
    )
    events = events[first:]
    held = _control_list(events[0]["before"], "held control")
    expected = set(_control_list(data.get("expected"), "expected control"))
    # A long hold can start before the rolling window.
    plan = [(0, "down", key) for key in held]
    origin = events[0]["t"] - (180 if held else 0)
    plan.extend((e["t"] - origin, e["type"], e["key"]) for e in events)
    return plan, end - origin, expected


STYLE = """
<style>
main{width:min(94vw,110vh,1184px)}
#diagnostics{display:flex;align-items:center;justify-content:space-between;gap:10px;
  margin-top:14px;background:#141412;border:1px solid #575047;padding:10px 12px;
  font:12px Consolas,monospace;color:#cebfaa;flex-wrap:wrap}
#diagnostics strong{color:#9bd977;letter-spacing:1px}
#diagnostics b{color:white}
#diagnostics.alert{border-color:#ef9d43}
#diagnostics.alert #status{color:#ffb45c}
@media(max-height:620px){main{width:min(94vw,96vh)}}
</style>
"""


def instrument(html):
    """Return a private copy. The original CSP and game on disk stay untouched."""
    nonce = token_hex(16)
    source = (ROOT / "debug_live.js").read_text(encoding="utf8")
    if html.count("default-src 'none';") != 1 or html.count("</main>") != 1:
        raise ValueError(
            "Unexpected game page. Rebuild with python -m doom.live.doom_live."
        )
    return (
        html.replace(
            "default-src 'none';", f"default-src 'none'; script-src 'nonce-{nonce}';"
        )
        .replace("<title>Hangar / Live", "<title>Hangar / Local diagnostics")
        .replace("</style>", "</style>" + STYLE, 1)
        .replace("</main>", f'</main><script nonce="{nonce}">{source}</script>')
    )


def write_json(path, data):
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{token_hex(4)}.tmp")
    try:
        tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf8")
        for attempt in range(5):
            try:
                tmp.replace(path)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.02 * (attempt + 1))
    finally:
        tmp.unlink(missing_ok=True)


def open_game(browser, temp, logs, page_path=PAGE):
    source = page_path.read_bytes()
    debug = (temp / "diagnostics.html").resolve()
    debug.write_text(instrument(source.decode("utf8")), encoding="utf8")
    logs.mkdir(parents=True, exist_ok=True)
    context = browser.new_context(offline=True, no_viewport=True)
    page = context.new_page()
    session = token_hex(4)
    build = sha256(source).hexdigest()
    client = context.new_cdp_session(page)
    debug_uri = debug.as_uri()

    # Allow tab switches to cause real focus loss.
    def focus():
        client.send("Emulation.setFocusEmulationEnabled", {"enabled": False})

    def record(origin, kind, payload):
        if origin["frame"] != page.main_frame or page.url != debug_uri:
            return False
        if kind not in ("status", "trace"):
            return False
        data = json.loads(payload)
        stamp = datetime.now(UTC)
        data.update(
            session=session, utc=stamp.isoformat(), build=build, chrome=browser.version
        )
        target = logs / "live.json"
        if kind == "trace":
            target = logs / f"trace-{stamp:%Y%m%d-%H%M%S-%f}-{session}.json"
        write_json(target, data)
        return True

    page.expose_binding("hangarDiagnostic", record)
    page.on("load", focus)
    page.goto(debug_uri)
    page.bring_to_front()
    page._diagnostic_session = session
    return page


def main():
    from playwright.sync_api import sync_playwright

    if not PAGE.exists():
        raise SystemExit(
            "Build doom-live.html first with python -m doom.live.doom_live."
        )
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel="chrome",
            headless=False,
            ignore_default_args=["--enable-automation"],
        )
        session = None
        try:
            page = open_game(browser, Path(tmp), LOGS)
            session = getattr(page, "_diagnostic_session", None)
            page.wait_for_event("close", timeout=0)
        finally:
            live = LOGS / "live.json"
            try:
                if live.is_file() and (
                    session is None
                    or json.loads(live.read_text(encoding="utf8")).get("session")
                    == session
                ):
                    live.unlink(missing_ok=True)
            except (OSError, json.JSONDecodeError):
                pass
            browser.close()


if __name__ == "__main__":
    main()
