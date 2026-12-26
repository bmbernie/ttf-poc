// Injected into the temporary diagnostics copy only. The game reads no JS state.
(() => {
  "use strict";
  const field = document.querySelector("#keys");
  const main = document.querySelector("main");
  const bar = document.createElement("aside");
  bar.id = "diagnostics";
  bar.innerHTML = `<strong>LOCAL DIAGNOSTICS</strong>
    <span>Keys <b id="actual"></b></span><span>Game <b id="game"></b></span>
    <span id="status"></span><span><kbd>X</kbd> Save + stop</span>`;
  main.append(bar);
  const actual = bar.querySelector("#actual");
  const game = bar.querySelector("#game");
  const status = bar.querySelector("#status");
  const actions = [..."wasdfqe"];
  const controls = [...actions, "Space", "PageUp", "PageDown", "Mouse"];
  const opposite = {w:"s", s:"w", a:"d", d:"a", q:"e", e:"q"};
  const fields = ("clock oldX oldY ang cmd rawCmd prior chord held release releases " +
    "upPhase ups edge retired arrivals inset lastKey repeat cadence candidate pending lastDrop " +
    "reassert confirm remove waiting upHeld downHeld space mouse focused map playing " +
    "blurPhase scrollEnd forward backward").split(" ");
  for (const key of actions) fields.push("order" + key, "press" + key);
  const held = new Set();
  const intended = new Set();
  const events = [], samples = [];
  const now = () => Math.round(performance.now());
  const label = keys => keys.map(k => k.length === 1 ? k.toUpperCase() : k).join(" ") || "—";
  const trim = (items, t) => {
    while (items.length && items[0].t < t - 20000) items.shift();
  };
  let issue = "", since = 0, captured = false;
  let lastSample = -100, lastStatus = -1000, saved = 0, error = false;
  let active = document.hasFocus() && document.activeElement === field;
  function send(kind, data) {
    window.hangarDiagnostic(kind, JSON.stringify(data)).then(ok => {
      if (!ok) error = true;
      else if (kind === "trace") saved++;
    }).catch(() => { error = true; });
  }
  function save(reason) {
    const t = now();
    trim(events, t);
    trim(samples, t);
    send("trace", {version:1, reason, t, events:events.slice(), samples:samples.slice(),
      physical:[...held], expected:[...intended], observed:samples.at(-1)?.observed || []});
  }
  function reset() {
    if (!active) return;
    events.push({t:now(), type:"blur", before:[...held]});
    active = false;
    held.clear();
    intended.clear();
    issue = "";
  }
  field.addEventListener("focus", () => { active = true; });
  field.addEventListener("blur", reset);
  window.addEventListener("blur", reset);
  window.addEventListener("focus", () => { active = document.activeElement === field; });
  function input(type, key, repeat = false) {
    const t = now();
    if (type === "down" && key === "x" && !repeat) save("manual");
    events.push({t, type, key, repeat, before:[...held]});
    trim(events, t);
    if (type === "up") {
      held.delete(key);
      intended.delete(key);
    } else if (key === "x" || key === "m") {
      intended.clear();
    } else if (controls.includes(key)) {
      held.add(key);
      intended.delete(opposite[key]);
      intended.add(key);
    }
  }
  for (const type of ["keydown", "keyup"]) {
    field.addEventListener(type, e => {
      if (!e.isTrusted || !document.hasFocus()) return;
      active = true;
      const key = e.key === " " ? "Space" : e.key.length === 1 ? e.key.toLowerCase() : e.key;
      if (controls.includes(key) || ["r", "x", "m"].includes(key))
        input(type === "keydown" ? "down" : "up", key, e.repeat);
    });
  }
  field.addEventListener("mousedown", e => {
    if (e.isTrusted && e.button === 0) input("down", "Mouse");
  });
  window.addEventListener("mouseup", e => {
    if (e.isTrusted && e.button === 0 && held.has("Mouse")) input("up", "Mouse");
  });
  const style = getComputedStyle(main);
  function sample() {
    requestAnimationFrame(sample);
    const t = now();
    if (t - lastSample < 30) return;
    lastSample = t;
    const state = {};
    for (const name of fields)
      state[name] = Math.round(parseFloat(style.getPropertyValue("--" + name))) || 0;
    const observed = actions.filter(k => state["press" + k]);
    for (const [k, prop] of [["Space","space"], ["PageUp","upHeld"], ["PageDown","downHeld"], ["Mouse","mouse"]])
      if (state[prop]) observed.push(k);
    const physical = [...held], expected = [...intended];
    if (active && state.focused) samples.push({t, physical, expected, observed, state});
    trim(samples,t);
    const enabled = active && state.focused && state.playing && !state.map;
    const extra = observed.filter(k => !intended.has(k));
    const missing = expected.filter(k => !observed.includes(k));
    const mismatch = enabled && (extra.length || missing.length)
      ? JSON.stringify([extra,missing]) : "";
    if (issue !== mismatch) {
      issue = mismatch;
      since = t;
      captured = false;
    }
    if (issue && !captured && t - since >= 450) {
      captured = true;
      save(extra.length ? "extra action" : "missing action");
    }
    const mode = error ? "Save failed" : !active ? "Paused" : captured ? "Mismatch" : "Watching";
    const update = (el, text) => { if (el.textContent !== text) el.textContent = text; };
    update(actual, label(physical));
    update(game, label(observed));
    update(status, mode + " · " + saved + " saved");
    if (bar.classList.contains("alert") !== (captured || error))
      bar.classList.toggle("alert", captured || error);
    if (t - lastStatus >= 750) {
      lastStatus = t;
      send("status", {t, mode, saved, physical, observed, x:state.oldX, y:state.oldY, heading:state.ang});
    }
  }
  requestAnimationFrame(sample);
})();
