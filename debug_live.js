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
  const opposite = {
    w:"s", s:"w", a:"d", d:"a", q:"e", e:"q",
    PageUp:"PageDown", PageDown:"PageUp"
  };
  const fields = ("clock oldX oldY oldZ eyeZ newX newY cell ok blocked tooHigh ang cmd rawCmd prior chord held release releases " +
    "upPhase ups edge releaseGrace unconfirmed retired arrivals inset lastKey repeat cadence candidate pending lastDrop " +
    "reassert confirm remove waiting upHeld downHeld space mouse focused map playing " +
    "blurPhase scrollEnd forward backward").split(" ");
  for (const key of actions) fields.push("order" + key, "press" + key);
  const held = new Set();
  const intended = new Set();
  const downKeys = new Map();
  const events = [], samples = [];
  const expectedControls = () =>
    [...intended].filter(k => !(k === "Space" && intended.has("Mouse")));
  const now = () => Math.round(performance.now());
  const label = keys => keys.map(k => k.length === 1 ? k.toUpperCase() : k).join(" ") || "—";
  const trim = (items, t) => {
    while (items.length && items[0].t < t - 20000) items.shift();
  };
  let issue = "", since = 0, captured = false;
  let lastSample = -100, lastStatus = -1000, saved = 0, error = false;
  let lastFrame = 0, longestFrame = 0, lastMotion = 0, lastIncident = -10000;
  let active = document.hasFocus() && document.activeElement === field;
  function send(kind, data) {
    window.hangarDiagnostic(kind, JSON.stringify(data)).then(ok => {
      if (!ok) error = true;
      else {
        error = false;
        if (kind === "trace") saved++;
      }
    }).catch(() => { error = true; });
  }
  function save(reason) {
    const t = now();
    trim(events, t);
    trim(samples, t);
    send("trace", {version:1, reason, t, events:events.slice(), samples:samples.slice(),
      physical:[...held], expected:expectedControls(), observed:samples.at(-1)?.observed || []});
  }
  function reset() {
    if (!active) return;
    events.push({t:now(), type:"blur", before:[...held]});
    active = false;
    status.textContent = "Paused";
    held.clear();
    intended.clear();
    downKeys.clear();
    issue = "";
    captured = false;
    send("status", {t:now(), mode:"Paused", saved, physical:[], observed:[]});
    lastFrame = longestFrame = lastMotion = 0;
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
      for (const k of actions) intended.delete(k);
      intended.delete("PageUp");
      intended.delete("PageDown");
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
      let key = e.key === " " ? "Space" : e.key.length === 1 ? e.key.toLowerCase() : e.key;
      if (type === "keydown") {
        if (e.ctrlKey || e.metaKey || e.altKey) return;
        if (!controls.includes(key) && !["r", "x", "m"].includes(key)) return;
        if (e.code) downKeys.set(e.code, key);
        input("down", key, e.repeat);
      } else {
        if (e.code && downKeys.has(e.code)) {
          key = downKeys.get(e.code);
          downKeys.delete(e.code);
        }
        if (controls.includes(key) || ["r", "x", "m"].includes(key))
          input("up", key, e.repeat);
      }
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
    if (!active) return;
    if (lastFrame) longestFrame = Math.max(longestFrame, t - lastFrame);
    lastFrame = t;
    if (t - lastSample < 30) return;
    lastSample = t;
    const frameMs = longestFrame;
    longestFrame = 0;
    const state = {};
    for (const name of fields)
      state[name] = Math.round(parseFloat(style.getPropertyValue("--" + name))) || 0;
    const observed = actions.filter(k => state["press" + k]);
    for (const [k, prop] of [["Space","space"], ["PageUp","upHeld"], ["PageDown","downHeld"], ["Mouse","mouse"]])
      if (state[prop]) observed.push(k);
    const physical = [...held], expected = expectedControls();
    const previous = samples.at(-1)?.state;
    if (state.focused) samples.push({t, frameMs, physical, expected, observed, state});
    trim(samples,t);
    const enabled = active && state.focused && state.playing && !state.map;
    const extra = observed.filter(k => !expected.includes(k));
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
    const moving = state.forward !== state.backward || state.pressa !== state.pressd;
    if (!enabled || !moving || !lastMotion ||
        previous?.oldX !== state.oldX || previous?.oldY !== state.oldY) lastMotion = t;
    // Keep performance and collision reports separate from key replay.
    // A player can intentionally lean on a wall, so limit repeat reports.
    if (enabled && physical.length && !issue && t - lastIncident >= 10000 &&
        (frameMs >= 150 || t - lastMotion >= 650)) {
      lastIncident = t;
      save(frameMs >= 150 ? "frame stall" : "blocked movement");
    }
    const mode = error ? "Save failed" : captured ? "Mismatch" : "Watching";
    const update = (el, text) => { if (el.textContent !== text) el.textContent = text; };
    update(actual, label(physical));
    update(game, label(observed));
    update(status, mode + " · " + saved + " saved");
    if (bar.classList.contains("alert") !== (captured || error))
      bar.classList.toggle("alert", captured || error);
    if (t - lastStatus >= 750) {
      lastStatus = t;
      send("status", {t, mode, saved, physical, observed, frameMs,
        x:state.oldX, y:state.oldY, floor:state.oldZ - 1024, heading:state.ang});
    }
  }
  requestAnimationFrame(sample);
})();
