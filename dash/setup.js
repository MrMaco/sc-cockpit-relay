// SC Cockpit Relay setup: shows /api/status of the setup server and runs its actions.
// Overview on top (what goes on, what needs you), the core on the left, the plugins on the right, tools below.
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const TOKEN = $('meta[name="setup-token"]').content;

let S = null;            // last status
let job = null;          // last job seen
let jobTimer = null;
let closedJob = null;    // output closed by the user for this job id
let found = null;        // search results
let offline = false;

// ------------------------------------------------------------------ small building blocks
function el(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "text") n.textContent = v;
    else if (k === "data") Object.assign(n.dataset, v);
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false) n.append(kid);
  return n;
}

async function api(path, body) {
  const opts = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Setup-Token": TOKEN },
    body: JSON.stringify(body),
  };
  const r = await fetch(path, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `error ${r.status}`);
  return data;
}

let toastTimer = null;
function toast(msg, bad = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.toggle("bad", bad);
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), bad ? 6000 : 3500);
}

function setAnn(id, s, text) {
  const a = $(`#${id}`);
  a.dataset.s = s;
  $(`#${id}Text`).textContent = text;
}

function lamp(id, s) {
  const l = $(`#${id}`);
  if (s) l.dataset.s = s; else delete l.dataset.s;
}

/** A status light: data-s on, caution, warning; anything else is dark. */
function light(node, s) {
  if (!node) return;
  if (s && s !== "off") node.dataset.s = s; else delete node.dataset.s;
}

function busy() {
  return Boolean(job && job.running);
}

function fact(dl, label, value, mono = false) {
  if (value === null || value === undefined || value === "") return;
  dl.append(el("dt", { text: label }), el("dd", { class: mono ? "mono" : null, text: String(value) }));
}

function check(state, title, detail, button) {
  return el("li", { data: { s: state } },
    el("i", { class: "dot", "aria-hidden": "true" }),
    el("div", { class: "what" }, el("b", { text: title }), el("span", { text: detail })),
    button || el("span"));
}

/** A list of field paths in one line: the first few, then how many more. */
function short(list, max = 6) {
  const head = list.slice(0, max).join(", ");
  return list.length > max ? `${head} and ${list.length - max} more` : head;
}

function key(label, onclick, extra = {}) {
  return el("button", { type: "button", class: "key", onclick, ...extra, text: label });
}

function clock(epoch) {
  if (!epoch) return "";
  const d = new Date(epoch * 1000);
  const today = new Date().toDateString() === d.toDateString();
  const t = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  return today ? t : `${d.toLocaleDateString("en-GB", { day: "numeric", month: "short" })} ${t}`;
}

/** Open a part of the window (a fold, a plugin card or a section) and bring it into view. */
function goto(id) {
  const part = document.getElementById(id);
  if (!part) return;
  const fold = part.matches("details") ? part : part.querySelector("details");
  if (fold) fold.open = true;
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  part.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "start" });
  const focus = part.querySelector("summary") || part;
  focus.focus({ preventScroll: true });
}

// ------------------------------------------------------------------ actions
async function post(path, body, okText) {
  try {
    const res = await api(path, body);
    if (res.job) startJob(res.job);
    if (res.message || okText) toast(res.message || okText);
    await refresh();
    return res;
  } catch (err) {
    toast(err.message, true);
    return null;
  }
}

function armed(btn, label, fn) {
  if (btn.dataset.armed !== undefined) {
    delete btn.dataset.armed;
    btn.textContent = btn.dataset.label;
    fn();
    return;
  }
  btn.dataset.label = btn.textContent;
  btn.dataset.armed = "";
  btn.textContent = label;
  setTimeout(() => {
    if (btn.dataset.armed !== undefined) {
      delete btn.dataset.armed;
      btn.textContent = btn.dataset.label;
    }
  }, 3000);
}

// ------------------------------------------------------------------ jobs
function startJob(j) {
  job = j;
  closedJob = null;
  renderJob();
  pollJob();
}

async function pollJob() {
  clearTimeout(jobTimer);
  try {
    const { job: j } = await api("/api/job");
    const wasRunning = busy();
    job = j;
    renderJob();
    if (j && j.running) {
      jobTimer = setTimeout(pollJob, 700);
    } else if (wasRunning) {
      if (Array.isArray(j.result)) { found = j.result; renderFound(); }
      toast(j.rc === 0 ? `${j.title}: done` : `${j.title}: failed (exit code ${j.rc})`, j.rc !== 0);
      refresh();
      refreshLog();
    }
  } catch {
    jobTimer = setTimeout(pollJob, 2000);
  }
}

function renderJob() {
  const box = $("#output");
  $("#kOutput").hidden = !job || closedJob !== job.id;
  if (!job || closedJob === job.id) { box.hidden = true; return; }
  box.hidden = false;
  $("#outputTitle").textContent = job.title;
  const l = $("#outLamp");
  if (job.running) { l.dataset.s = "caution"; l.textContent = "RUNNING"; }
  else if (job.rc === 0) { l.dataset.s = "on"; l.textContent = "DONE"; }
  else { l.dataset.s = "warning"; l.textContent = "FAILED"; }
  const pre = $("#outText");
  const atEnd = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 8;
  pre.textContent = job.output.join("\n") || "…";
  if (atEnd) pre.scrollTop = pre.scrollHeight;
  for (const b of document.querySelectorAll("[data-job]")) b.disabled = job.running || b.dataset.off === "1";
}

// ------------------------------------------------------------------ render
function render() {
  $("#outdated").hidden = S.outdated === false;      // undefined = a setup process from before this check
  $("#project").textContent = S.project;
  renderStrip();
  renderOverview();
  renderAttention();
  renderChannel();
  renderDevices();
  renderService();
  renderInstall();
  renderCore();
  renderPlugins();
  renderCompanion();
  renderBlackbox();
  renderPanel();
  renderModels();
  renderSticks();
  renderLinks();
  renderRemote();
  renderSettings();
  renderSoftware();
  if (job === null && S.job) { job = S.job; renderJob(); if (job.running) pollJob(); }
  for (const b of document.querySelectorAll("[data-job]")) b.disabled = busy() || b.dataset.off === "1";
}

function current() {
  return S.game.channels.find((x) => x.name === S.config.channel) || null;
}

/** Telemetry in one word for the strip and the overview: [light, WORD, line]. */
function telemetryState() {
  const b = S.bridge, g = S.game;
  if (!b.up) return ["off", "OFF", "The bridge is not running."];
  if (b.connected) {
    const frames = Number(b.frames || 0).toLocaleString("en-GB");
    return ["on", "LIVE", `${frames} frames so far` + (b.game_actions ? `, ${b.game_actions} buttons through the game` : "")];
  }
  if (g.game) return ["caution", "WAITING", "The game runs; data comes once your character has spawned."];
  return ["off", "WAITING", "Starts by itself when you are in the game."];
}

function renderStrip() {
  const b = S.bridge, svc = S.service, g = S.game;
  if (b.up) setAnn("annBridge", "on", `running on ${b.channel || "?"}`);
  else if (svc.state === "activating") setAnn("annBridge", "caution", "starting");
  else if (svc.state === "failed") setAnn("annBridge", "warning", "stopped with an error");
  else setAnn("annBridge", "off", svc.installed ? "stopped" : "not installed");
  if (g.game) setAnn("annGame", "on", `running${g.channel ? ` (${g.channel})` : ""}`);
  else if (g.launcher) setAnn("annGame", "caution", "launcher open");
  else setAnn("annGame", "off", "not running");
  const [s, word] = telemetryState();
  setAnn("annTelemetry", s, word.toLowerCase());
}

// ------------------------------------------------------------------ overview
function bigState(id, s, text) {
  const b = $(`#${id}`);
  light(b, s);
  b.querySelector("span").textContent = text;
}

function renderOverview() {
  const b = S.bridge, svc = S.service, g = S.game;
  const manual = svc.manual_pids && svc.manual_pids.length;
  const active = svc.state === "active" || svc.state === "activating";
  if (b.up) bigState("tBridgeState", "on", "RUNNING");
  else if (svc.state === "activating") bigState("tBridgeState", "caution", "STARTING");
  else if (svc.state === "failed") bigState("tBridgeState", "warning", "FAILED");
  else bigState("tBridgeState", "off", svc.installed ? "STOPPED" : "NOT INSTALLED");
  const bits = [];
  if (b.up && b.started) bits.push(`since ${clock(b.started)}`);
  if (manual) bits.push(`started by hand (PID ${svc.manual_pids.join(", ")})`);
  else if (svc.installed) bits.push(svc.enabled ? "starts at login" : "not at login");
  if (svc.state === "failed") bits.push("the log under Bridge service says why");
  if (!svc.installed && !manual) bits.push("install it under Bridge service");
  $("#tBridgeLine").textContent = bits.join(" · ");
  const keys = $("#tBridgeKeys");
  const can = svc.available && svc.installed && !manual;
  keys.querySelector('[data-op="restart"]').hidden = !(can && active);
  keys.querySelector('[data-op="stop"]').hidden = !(can && active);
  keys.querySelector('[data-op="start"]').hidden = !(can && !active);
  keys.hidden = !can;
  for (const k of keys.querySelectorAll("[data-op]")) k.toggleAttribute("data-job", true);

  const c = current();
  const name = `${S.config.channel}${c && c.version ? ` ${c.version}` : ""}`;
  bigState("tGameState", g.game ? "on" : g.launcher ? "caution" : "off", name);
  $("#tGameLine").textContent = g.game ? `Star Citizen runs${g.channel && g.channel !== S.config.channel ? ` (${g.channel})` : ""}`
    : g.launcher ? "The RSI Launcher is open" : c ? "The game is not running" : "Not installed on this PC";

  const [s, word, line] = telemetryState();
  bigState("tTelState", s, word);
  const pp = c && c.passphrase;
  $("#tTelLine").textContent = line + (pp && pp.source ? ` Passphrase from ${pp.source}.` : "");

  const now = b.now || {};
  $("#tNowShip").textContent = now.ship || "—";
  const parts = [now.doing, now.location].filter(Boolean);
  $("#tNowLine").textContent = b.connected ? (parts.join(" · ") || "No ship or seat yet.")
    : "Fills in once the telemetry comes.";
}

function renderAttention() {
  const list = S.attention || [];
  $("#attCount").textContent = list.length ? String(list.length) : "";
  $("#allGood").hidden = list.length > 0;
  $("#attention").hidden = !list.length;
  $("#attention").replaceChildren(...list.map((a) => {
    const s = a.level === "info" ? "off" : a.level;
    const act = [];
    const acts = a.actions || (a.action ? [a.action] : []);
    acts.forEach((x, i) => {
      if (x.post) {
        act.push(key(x.label, () => post(x.post, x.body || {}), { class: i === 0 ? "key go" : "key", "data-job": "" }));
      } else if (x.copy) {
        const code = el("code", { text: x.copy, tabindex: "0" });
        act.push(el("div", { class: "fix" }, code, key(x.label, () => copy(x.copy, code))));
      }
    });
    const keysBox = act.filter((n) => n.tagName === "BUTTON");
    const fixes = act.filter((n) => n.tagName !== "BUTTON");
    return el("li", { data: { s } },
      el("i", { class: "dot", "aria-hidden": "true" }),
      el("div", { class: "what" }, el("b", { text: a.title }), el("span", { text: a.text })),
      a.goto ? el("button", { type: "button", class: "where-link", "data-goto": a.goto, text: a.where })
        : el("span", { class: "small", text: a.where }),
      keysBox.length ? el("span", { class: "keys" }, ...keysBox) : el("span"),
      ...fixes);
  }));
}

// ------------------------------------------------------------------ game and channel
function channelList() {
  const list = S.game.channels.slice();
  if (!list.some((c) => c.name === S.config.channel)) {
    list.push({ name: S.config.channel, missing: true });
  }
  if (!S.game.channels.length && !list.some((c) => c.name === "PTU")) list.push({ name: "PTU", missing: true });
  return list;
}

function renderChannel() {
  const box = $("#channels");
  box.replaceChildren(...channelList().map((c) => {
    const active = c.name === S.config.channel;
    return el("button", {
      type: "button", class: "chan", "aria-pressed": String(active),
      onclick: () => { if (!active) post("/api/channel", { channel: c.name }); },
    }, el("b", { text: c.name }), el("small", { text: c.missing ? "not installed" : (c.version || "version unknown") }));
  }));

  const b = S.bridge;
  const notice = $("#channelNotice");
  if (b.up && b.channel && b.channel !== S.config.channel) {
    notice.hidden = false;
    $("#channelNoticeText").textContent =
      `The bridge still runs on ${b.channel}. Restart it to switch to ${S.config.channel}.`;
    const can = S.service.installed && S.service.this_project && !S.service.manual_pids.length;
    $("#channelRestart").hidden = !can;
  } else {
    notice.hidden = true;
  }

  const c = S.game.channels.find((x) => x.name === S.config.channel);
  const ul = $("#channelChecks");
  if (!c) {
    ul.replaceChildren(check("warning", "Game files",
      `No ${S.config.channel} folder in the game installation. Install this channel with the RSI Launcher, ` +
      "or check the installation below."));
    return;
  }
  const rows = [];
  rows.push(c.exe
    ? check("on", "Game files", `${c.version || "Version unknown"}, in ${shortDir(c.dir)}`)
    : check("warning", "Game files", `StarCitizen.exe is missing in ${c.dir}. Install this channel with the RSI Launcher.`));
  const gl = c.gamelog || { state: "unknown" };
  const build = gl.build ? ` ${gl.build}` : "";
  if (gl.state === "unknown") { /* older setup process: nothing to show */ }
  else if (gl.state === "running") rows.push(check("on", "Telemetry service in the game",
    `Build${build} started it${gl.closed ? " last time" : ""}.` + (gl.spawned || gl.closed ? "" : " Data starts once your character has spawned.")));
  else if (gl.state === "off") rows.push(check("warning", "Telemetry service in the game",
    `Build${build} did not start it: Game.log says "No services configured". That is on the game's side, ` +
    "nothing to fix on your PC. The bridge connects by itself once a build turns it on again."));
  else if (gl.state === "starting") rows.push(check("caution", "Telemetry service in the game", "The game is starting…"));
  else rows.push(check("off", "Telemetry service in the game", "No Game.log yet: start this channel once."));
  rows.push(c.usercfg.ok
    ? check("on", "Telemetry in user.cfg", "Switched on.")
    : check("warning", "Telemetry in user.cfg",
      (c.usercfg.exists ? `Missing in user.cfg: ${c.usercfg.missing.map((k) => `${k} = 1`).join(", ")}.`
        : "This channel has no user.cfg yet, so the game sends no telemetry.") +
      " Switching on takes effect the next time the game starts.",
      key("Switch on", () => post("/api/usercfg", { channel: c.name }))));
  const pp = c.passphrase;            // 5.0 only: the game asks apps for a passphrase
  if (pp && pp.option_off) rows.push(check("warning", "Game Telemetry in the game's options",
    "Off. Switch it on in the game (Options): that starts the local services server."));
  if (pp) rows.push(pp.source
    ? check("on", "Telemetry passphrase", `Found in ${pp.source}: the bridge sends it by itself.`)
    : check("caution", "Telemetry passphrase",
      "Not made yet. Switch Game Telemetry on in the game's options once: the game then makes a passphrase and " +
      "keeps it in its profile, where the bridge reads it. Nothing to copy or paste."));
  const sc = c.schema;
  const extract = (label) => key(label, () => post("/api/schema", { channel: c.name }), { "data-job": "" });
  if (sc.exists && !sc.stale) rows.push(check("on", "Telemetry schema", `${sc.file}, made ${sc.date}.`, extract("Extract again")));
  else if (sc.exists) rows.push(check("caution", "Telemetry schema", `${sc.file} is older than the game. Extract it again.`, extract("Extract")));
  else if (sc.fallback) rows.push(check("caution", "Telemetry schema", `No ${sc.file} yet: the bridge uses the LIVE schema for now.`, extract("Extract")));
  else rows.push(check("warning", "Telemetry schema", `${sc.file} is missing. The game may be closed while you extract it.`, extract("Extract")));
  if (sc.fallback) rows.push(check("off", "Buttons through the game", `Known once ${sc.file} exists.`));
  else if (sc.actions === true) rows.push(check("on", "Buttons through the game", "This schema has TriggerGameAction (5.0): buttons go straight to the game."));
  else if (sc.actions === false) rows.push(check("off", "Buttons through the game", "Not in this schema: buttons go through the virtual keyboard and joystick."));
  else rows.push(check("off", "Buttons through the game", "Known once the schema exists."));
  if (sc.exists) {
    const power = sc.power || [];
    rows.push(power.length
      ? check("caution", "Power distribution", `This schema has it: ${short(power)}. ` +
        "The panel does not show it yet; update SC Cockpit Relay.")
      : check("off", "Power distribution", "Not in this schema yet: the game only reports on or off per system."));
    const ch = sc.changes;
    if (ch) {
      const parts = [];
      if (ch.added.length) parts.push(`new: ${short(ch.added)}`);
      if (ch.changed.length) parts.push(`changed: ${short(ch.changed.map(([p, a, b]) => `${p} (${a} → ${b})`))}`);
      if (ch.removed.length) parts.push(`removed: ${short(ch.removed)}`);
      rows.push(check("on", "New in this schema", `Since the schema of ${ch.since}, ${parts.join("; ")}.`));
    }
  }
  const r = c.routes;
  if (r.exists) rows.push(check("on", "Razer routes", r.file));
  else rows.push(check("caution", "Razer routes",
    `${r.fallback ? "Uses the LIVE routes for now. " : "Not made yet. "}Run python bindings.py --apply with the game closed.`));
  rows.push(c.actionmaps
    ? check("on", "Key bindings (actionmaps.xml)", "Saved by the game.")
    : check("caution", "Key bindings (actionmaps.xml)", "None saved yet. Change one binding in the game once, then close it."));
  rows.push(c.profile
    ? check("on", "Default key profile", "Extracted from Data.p4k.")
    : check("off", "Default key profile", "Not extracted (optional): python -m bridge.scdata"));
  ul.replaceChildren(...rows);
}

function renderService() {
  const svc = S.service, b = S.bridge;
  const keys = $("#serviceKeys");
  const notice = $("#serviceNotice");
  if (!svc.available) {
    for (const id of ["lInstalled", "lLogin", "lRunning", "lLink"]) lamp(id, null);
    notice.hidden = false;
    notice.textContent = svc.problem || "systemd user services are not available here, so the bridge cannot run as a service.";
    keys.hidden = true;
    return;
  }
  keys.hidden = false;
  lamp("lInstalled", svc.installed ? "on" : null);
  lamp("lLogin", svc.enabled ? "on" : null);
  lamp("lRunning", svc.state === "active" ? "on" : svc.state === "failed" ? "warning"
    : (svc.state === "activating" || svc.state === "deactivating") ? "caution" : null);
  lamp("lLink", b.connected ? "on" : null);

  const msgs = [];
  if (svc.manual_pids.length) msgs.push(`A bridge you started yourself is running (PID ${svc.manual_pids.join(", ")}). ` +
    "Stop it with Ctrl+C in its terminal before you install or start the service.");
  if (svc.installed && !svc.this_project) msgs.push(`The service runs another copy (${svc.workdir}). Install here to switch it to this folder.`);
  if (svc.state === "failed") msgs.push("The bridge stopped with an error. The log below says why.");
  notice.hidden = !msgs.length;
  notice.textContent = msgs.join(" ");

  const dl = $("#serviceFacts");
  dl.replaceChildren();
  fact(dl, "State", svc.installed ? `${svc.state}${svc.sub ? ` (${svc.sub})` : ""}` : "not installed");
  if (svc.state === "active") {
    fact(dl, "Since", svc.since);
    fact(dl, "Memory", svc.memory_mb !== null ? `${svc.memory_mb} MB` : null);
  }
  if (b.up) {
    fact(dl, "Bridge", `version ${b.version}, channel ${b.channel}`);
    fact(dl, "Game link", b.connected ? `connected, ${Number(b.frames || 0).toLocaleString("en-GB")} frames` +
      (b.game_actions ? `, ${b.game_actions} actions through the game` : "") : "waiting for Star Citizen");
  }
  fact(dl, "Runs from", svc.workdir, true);

  const active = svc.state === "active" || svc.state === "activating";
  const set = (op, off) => { const k = keys.querySelector(`[data-op="${op}"]`); k.dataset.off = off ? "1" : "0"; };
  $("#kInstall").textContent = svc.installed && svc.this_project ? "Reinstall" : "Install";
  set("install", svc.manual_pids.length > 0);
  set("start", !svc.installed || active || svc.manual_pids.length > 0);
  set("restart", !svc.installed);
  set("stop", !svc.installed || !active);
  set("remove", !svc.installed);
  for (const k of keys.querySelectorAll("[data-op]")) k.toggleAttribute("data-job", true);
}

function renderInstall() {
  const g = S.game;
  const dl = $("#gameFacts");
  dl.replaceChildren();
  fact(dl, "Wine prefix", g.prefix + (g.prefix_exists ? "" : "  (not found)"), true);
  fact(dl, "Game folder", g.root || "not found under this prefix", true);
  fact(dl, "Running now", g.game ? `Star Citizen${g.channel ? ` (${g.channel})` : ""}` : g.launcher ? "RSI Launcher" : "nothing");
  fact(dl, "Settings file", S.config.file + (S.config.exists ? "" : " (made on the first change)"), true);
  const tbody = $("#channelTable tbody");
  tbody.replaceChildren(...g.channels.map((c) => el("tr", {},
    el("td", { text: c.name }),
    el("td", { text: c.version || "unknown" }),
    el("td", { class: c.exe ? "yes" : "no", text: c.exe ? "present" : "missing" }),
    el("td", { class: c.actionmaps ? "yes" : "no", text: c.actionmaps ? "saved" : "none yet" }))));
  $("#channelTable").hidden = !g.channels.length;
  renderFound();
}

function renderFound() {
  const ul = $("#found");
  if (!found) { ul.hidden = true; return; }
  ul.hidden = false;
  if (!found.length) {
    ul.replaceChildren(el("li", {}, el("span", { text: "No Star Citizen installation found. If it is on a drive that is not mounted, mount it and search again." })));
    return;
  }
  ul.replaceChildren(...found.map((f) => {
    const current = S && f.prefix_short === S.game.prefix;
    return el("li", {},
      el("div", {}, el("code", { text: f.prefix_short }), el("br"),
        el("small", { text: f.channels.length ? `channels: ${f.channels.join(", ")}` : "no channels with game files" })),
      current ? el("small", { text: "in use" })
        : key("Use this", () => post("/api/prefix", { prefix: f.prefix })));
  }));
}

function softwareRow(i) {
  const s = i.ok ? "on" : i.need === "required" ? "warning" : i.need === "recommended" ? "caution" : "off";
  const row = el("div", { class: "sw-row", data: { s } },
    el("i", { class: "dot", "aria-hidden": "true" }),
    el("div", { class: "what" }, el("b", { text: i.name }), el("span", { text: `${capital(i.why)}.` }),
      el("small", { class: "det", text: i.detail })),
    el("span", { class: i.ok ? "yes" : "no", text: i.ok ? "OK" : "Missing" }));
  if (!i.ok && i.fix) {
    const code = el("code", { text: i.fix, tabindex: "0" });
    row.append(el("div", { class: "fix" }, code, key("Copy", () => copy(i.fix, code))));
  }
  if (!i.ok && (i.hint || i.link)) {
    const p = el("p", { class: "hint" }, i.hint || "");
    if (i.link) p.append(i.hint ? " " : "", el("a", { href: i.link, target: "_blank", rel: "noopener", text: i.link }));
    row.append(p);
  }
  return row;
}

// ------------------------------------------------------------------ your setup (bridge/devices.py)
function renderDevices() {
  const ds = S.devices;
  if (!ds) return;
  const real = ds.rows.filter((r) => !r.bridge);
  const counted = real.filter((r) => r.counts);
  $("#sumSetup").textContent = !ds.chosen
    ? (real.some((r) => r.connected) ? "not chosen yet: choose what counts" : "nothing chosen yet")
    : [`${counted.length} ${counted.length === 1 ? "device counts" : "devices count"}`,
      ds.known ? `${counted.filter((r) => r.connected).length} connected` : "",
      ds.missing.length ? `${ds.missing.length} missing` : "",
      ds.new.length ? `${ds.new.length} new` : ""].filter(Boolean).join(" · ");
  light($("#dotSetup"), ds.shift ? "warning" : ds.missing.length ? "caution" : ds.chosen ? "on" : "off");
  const sh = $("#setupShift");
  sh.hidden = !ds.shift;
  if (ds.shift) {
    sh.textContent = `Without ${ds.shift.because.join(" and ")}, the game gives ${ds.bridge} js${ds.shift.next} ` +
      `instead of js${ds.shift.now} at its next start: buttons through the virtual joystick would land on other actions.`;
  }
  $("#devUnknown").hidden = ds.known;
  $("#devEmpty").hidden = !ds.known || ds.rows.length > 0;
  $("#devTable").hidden = !ds.rows.length;
  $("#devTable tbody").replaceChildren(...ds.rows.map((r) => {
    const now = r.connected === true ? ["on", "connected"]
      : r.connected === false ? (r.counts && !r.bridge ? ["warning", "missing"] : ["off", "not connected"])
        : ["off", r.bridge ? "joystick off" : "unknown"];
    const sw = r.bridge ? el("span", { class: "small", text: "always" })
      : el("button", { type: "button", class: "sw", "aria-pressed": String(r.counts === true),
        "aria-label": `${r.name}: ${r.counts ? "counts, stop counting" : "does not count, count it"}`,
        text: r.counts === true ? "YES" : r.counts === false ? "NO" : "?",
        onclick: () => post("/api/devices", { op: r.counts ? "ignore" : "count", name: r.name }) });
    return el("tr", r.counts === null && !r.bridge ? { data: { undecided: "" } } : {},
      el("td", { text: r.name }),
      el("td", { class: "kind", text: r.kind }),
      el("td", {}, el("span", { class: "now", data: { s: now[0] } }, el("i", { class: "dot", "aria-hidden": "true" }), now[1])),
      el("td", { class: "mono", text: r.game_js ? `js${r.game_js}` : "—" }),
      el("td", {}, sw));
  }));
}
$("#kDevLook").addEventListener("click", () => refresh().then(() => toast("Looked again.")));

// ------------------------------------------------------------------ the core's folds: one line each when closed
function setting(path) {
  const all = S.settings || {};
  for (const list of Object.values(all.core || {})) for (const it of list) if (it.path === path) return it;
  for (const g of all.advanced || []) for (const it of g.settings) if (it.path === path) return it;
  for (const list of Object.values(all.plugins || {})) for (const it of list) if (it.path === path) return it;
  return null;
}

function val(path, fallback = "") {
  const it = setting(path);
  return it && it.value !== null && it.value !== undefined ? it.value : fallback;
}

function renderCore() {
  const c = current();
  const g = S.game;
  $("#sumGame").textContent = [S.config.channel + (c && c.version ? ` ${c.version}` : ""), g.root ? shortDir(g.root) : "no game folder"]
    .join(" · ");
  light($("#dotGame"), !c ? "warning" : c.exe ? "on" : "warning");

  const svc = S.service;
  const words = !svc.available ? ["no systemd user services"]
    : [svc.installed ? "installed" : "not installed", svc.installed ? (svc.enabled ? "at login" : "not at login") : "",
      svc.state === "active" ? "running" : svc.state === "failed" ? "stopped with an error" : svc.installed ? svc.state : ""];
  $("#sumService").textContent = words.filter(Boolean).join(" · ");
  light($("#dotService"), S.bridge.up ? "on" : svc.state === "failed" ? "warning" : svc.state === "activating" ? "caution" : "off");

  const pp = c && c.passphrase;
  const sc = c && c.schema;
  const tel = [val("telemetry.address", "127.0.0.1:2942"),
    pp ? (pp.source ? "passphrase from the game's profile" : "no passphrase yet") : "",
    sc ? (!sc.exists ? "no schema" : sc.stale ? "schema older than the game" : "schema up to date") : ""];
  $("#sumTelemetry").textContent = tel.filter(Boolean).join(" · ");
  const worst = (S.attention || []).filter((a) => a.goto === "coreTelemetry").map((a) => a.level);
  light($("#dotTelemetry"), worst.includes("warning") ? "warning" : worst.includes("caution") ? "caution"
    : S.bridge.connected ? "on" : "off");

  const keys = ["keyboard"];
  if (val("joystick.enabled", false)) keys.push(`virtual joystick ${val("joystick.name", "")}`.trim());
  if (val("game_actions.enabled", false)) keys.push("through the game (5.0)");
  $("#sumKeys").textContent = keys.join(" · ");
  $("#sumDash").textContent = `${val("dash.layout", "dashboard.yaml")} · ${val("dash.max_hz", "?")} updates a second`;
  const changed = ((S.settings || {}).advanced || []).flatMap((g2) => g2.settings).filter((it) => it.changed).length;
  $("#sumAdvanced").textContent = changed ? `${changed} changed from the defaults` : "all on the defaults";
}

// ------------------------------------------------------------------ settings forms (bridge/settings.py)
const formSig = new Map();          // form node -> what it was built from

function shown(it, v = it.value) {
  if (Array.isArray(v)) return v.join(", ");
  if (v === null || v === undefined) return "";
  return String(v);
}

function save(it, value) {
  return post("/api/setting", { path: it.path, value });
}

function settingRow(it) {
  const id = `set-${it.path.replace(/\./g, "-")}`;
  let ctl;
  if (it.kind === "multi") return multiRow(it, id);
  if (it.kind === "secret") return secretRow(it, id);
  if (it.kind === "bool") {
    ctl = el("button", { type: "button", class: "sw", id, "aria-pressed": String(Boolean(it.value)),
      text: it.value ? "ON" : "OFF", onclick: () => save(it, !it.value) });
  } else if (it.kind === "choice") {
    ctl = el("select", { id, onchange: (e) => save(it, e.target.value) },
      ...it.choices.map((c) => el("option", { value: c, text: c })));
    ctl.value = shown(it);
  } else {
    const num = ["int", "float", "number"].includes(it.kind);
    ctl = el("input", { id, class: num ? "in num" : "in", value: shown(it), inputmode: num ? "decimal" : null,
      spellcheck: "false", autocomplete: "off",
      placeholder: it.kind === "number" && it.value === null ? "off" : null });
    ctl.addEventListener("change", () => save(it, ctl.value));
    ctl.addEventListener("keydown", (e) => { if (e.key === "Escape") { ctl.value = shown(it); ctl.blur(); } });
  }
  const def = shown(it, it.default);
  const help = [it.help, it.changed ? `default ${def === "" ? "empty" : def}${it.unit ? ` ${it.unit}` : ""}` : ""]
    .filter(Boolean).join(". ");
  return el("div", { class: "setting", data: it.changed ? { changed: "" } : {} },
    el("label", { for: id, text: it.label }),
    el("div", { class: "ctl" }, ctl, it.unit ? el("span", { class: "unit", text: it.unit }) : null,
      it.changed ? key("Default", () => save(it, it.kind === "bool" || it.kind === "choice" ? it.default : def),
        { class: "key small-key", "aria-label": `${it.label}: back to the default` }) : null),
    el("small", { class: "help", title: it.file, text: help }));
}

/** A list you pick from (what goes out, which moments): a switch per item, with an example. */
function multiRow(it, id) {
  const on = new Set(Array.isArray(it.value) ? it.value : []);
  const rows = it.choices.map((c) => {
    const pressed = on.has(c.id);
    return el("div", { class: "pick" },
      el("span", { class: "what" }, el("b", { text: c.label }), el("small", { text: c.example })),
      el("button", { type: "button", class: "sw", "aria-pressed": String(pressed), text: pressed ? "ON" : "OFF",
        "aria-label": `${it.label}: ${c.label}, ${pressed ? "on" : "off"}`,
        onclick: () => save(it, it.choices.map((x) => x.id).filter((x) => (x === c.id ? !pressed : on.has(x)))) }));
  });
  return el("div", { class: "setting multi", id, data: it.changed ? { changed: "" } : {} },
    el("span", { class: "mlabel", text: it.label }),
    el("div", { class: "picks" }, ...rows),
    el("small", { class: "help", title: it.file, text: it.help }));
}

/** A secret (an address of a plugin): typed once, then only "set" or "not set"; never shown again. */
function secretRow(it, id) {
  const input = el("input", { id, class: "in", type: "password", autocomplete: "off", spellcheck: "false",
    placeholder: it.set ? "set (type a new one to replace it)" : "not set" });
  input.addEventListener("change", () => { if (input.value.trim()) save(it, input.value.trim()); });
  return el("div", { class: "setting", data: it.set ? { changed: "" } : {} },
    el("label", { for: id, text: it.label }),
    el("div", { class: "ctl" }, input,
      it.set ? key("Clear", () => save(it, ""), { class: "key small-key", "aria-label": `${it.label}: clear` }) : null),
    el("small", { class: "help", title: it.file, text: `${it.help}${it.set ? ". One is set." : ""}` }));
}

function fillForm(node, list) {
  if (!node || !list) return;
  const sig = JSON.stringify(list);
  if (formSig.get(node) === sig || node.contains(document.activeElement) && document.activeElement.matches("input, select")) return;
  formSig.set(node, sig);
  const pages = list.filter((it) => it.path.startsWith("pages."));
  const rest = list.filter((it) => !it.path.startsWith("pages."));
  node.replaceChildren(...rest.map(settingRow));
  if (pages.length) {
    node.append(el("h3", { class: "sub", text: "Pages in Companion" }),
      el("p", { class: "small", text: "The page number in Companion for each work mode." }),
      el("div", { class: "pages" }, ...pages.map((it) => {
        const id = `set-${it.path.replace(/\./g, "-")}`;
        const input = el("input", { id, class: "in num", value: shown(it), inputmode: "numeric", autocomplete: "off" });
        input.addEventListener("change", () => save(it, input.value));
        return el("label", { for: id, class: it.changed ? "page changed" : "page" }, el("span", { text: it.label }), input);
      })));
  }
}

function renderSettings() {
  const all = S.settings;
  if (!all) return;
  for (const node of document.querySelectorAll("[data-settings]")) {
    const [side, name] = node.dataset.settings.split(".");
    fillForm(node, (all[side] || {})[name]);
  }
  const box = $("#advancedGroups");
  if (box.children.length !== all.advanced.length) {
    box.replaceChildren(...all.advanced.map((g) => el("div", { class: "group" },
      el("h3", { class: "sub", text: g.title }), el("div", { class: "form", data: { group: g.id } }))));
  }
  for (const g of all.advanced) fillForm(box.querySelector(`[data-group="${g.id}"]`), g.settings);
}

// ------------------------------------------------------------------ plugin cards
let cardSig = "";

/** What a plugin is doing now, for its card: [light, words]. */
function pluginState(p) {
  if (!p.on) return ["off", "off"];
  if (p.needs.length) return ["caution", `needs ${p.needs.join(" and ")}`];
  const b = S.bridge;
  switch (p.id) {
    case "companion":
      return S.companion.up ? ["on", "connected"] : ["caution", "not reachable"];
    case "blackbox":
      return b.up ? ["on", "recording"] : ["off", "the bridge is stopped"];
    case "panelwin":
      return (S.panel || {}).running ? ["on", "shown"] : ["off", "hidden"];
    case "remote": {
      const r = S.remote || {};
      if (!b.up) return ["off", "the bridge is stopped"];
      if (!r.listening) return ["caution", "restart the bridge"];
      return ["on", `${(r.devices || []).length} paired`];
    }
    case "org": {
      const r = ((b.links || {}).org) || {};
      if (!b.up) return ["off", "the bridge is stopped"];
      return (r.empty || []).length ? ["caution", `fill in: ${r.empty.join(", ")}`] : ["on", "given to the panel and Companion"];
    }
    case "sticks":
      if (!(S.files || {}).sticks_exists) return ["off", "no stick layout of your own"];
      return b.up ? ["on", "following"] : ["off", "the bridge is stopped"];
    case "models": {
      const gd = (current() || {}).gamedata || {};
      return !gd.exists ? ["caution", "game files not read"] : gd.stale ? ["caution", "game files are old"]
        : ["on", `game files of ${gd.date}`];
    }
    default: {
      const own = (b.links || {})[p.id] || {};            // a plugin of your own says it itself (status(): light, words)
      if (b.up && own.words) return [own.light || "on", own.words];
      return b.up ? ["on", "on"] : ["off", "the bridge is stopped"];
    }
  }
}

const PLUGIN_KINDS = {
  source: ["Sources", "read the game's log, a web page or a device, and hand it on"],
  processor: ["Processors", "work out what the panel, Companion and the links show"],
  link: ["Links", "send things out of this PC, only what you switch on"],
  tool: ["Tools", "stand on their own"],
};

/** The card of a plugin of your own (private/plugins/): its note, settings and button come from the plugin. */
function ownBody(p) {
  if (!p.note && !p.settings && !p.try) return null;
  return el("div", { "data-plugin": p.id },
    p.note ? el("p", { class: "small", text: p.note }) : null,
    p.settings ? el("div", { class: "form", "data-settings": `plugins.${p.id}` }) : null,
    p.try ? el("div", { class: "keys" }, key(p.try, () => post("/api/plugins/try", { id: p.id }))) : null);
}

/** Read the game files on the card of every plugin that has its own part of it (reads_game), as on Ship models:
 * when they were read, and the key that reads them (one job for every plugin, python -m bridge.scdata). */
function gameBlock(p) {
  return el("div", { "data-gd": p.id },
    el("p", { class: "small", "data-gd-line": "" }),
    el("div", { class: "keys" }, key("Read the game files", () => post("/api/gamedata", { channel: S.config.channel }),
      { "data-gd-key": "", "data-job": "" })));
}

function pluginCard(p) {
  let body = document.querySelector(`#pluginBodies [data-plugin="${p.id}"]`)
    || document.querySelector(`#pluginCards [data-plugin="${p.id}"]`) || ownBody(p);
  if (p.reads_game && p.id !== "models") {
    if (!body) body = el("div", { "data-plugin": p.id });
    if (!body.querySelector("[data-gd]")) body.prepend(gameBlock(p));
  }
  const state = el("span", { class: "pstate" }, el("i", { class: "dot", "aria-hidden": "true" }), el("span"));
  const sw = el("button", { type: "button", class: "sw", "data-switch": p.id,
    onclick: () => { const q = (S.plugins || []).find((x) => x.id === p.id); if (q) post("/api/plugins", { id: q.id, on: !q.on }); } });
  // the data kinds it hands on and takes (bridge/plugins/catalogue.py), and a want nothing that is on answers
  const data = [(p.offers || []).length ? `offers ${p.offers.join(", ")}` : "",
                (p.wants || []).length ? `wants ${p.wants.join(", ")}` : ""].filter(Boolean).join(" · ");
  const head = [el("span", { class: "sumtext" }, el("b", { text: p.title }), el("small", { text: p.about }),
    data ? el("small", { class: "pdata", text: data }) : null,
    el("small", { class: "pmissing", "data-missing": p.id })), state];
  let main;
  if (body) {
    main = el("details", { class: "pfold" },
      el("summary", {}, el("span", { class: "chev", "aria-hidden": "true" }), ...head),
      el("div", { class: "body" }, body));
  } else {
    main = el("div", { class: "pfold flat" }, el("span", { class: "chev none", "aria-hidden": "true" }), ...head);
  }
  return el("div", { class: "plate pcard", id: `plugin-${p.id}` }, main, sw);
}

function renderPlugins() {
  const list = S.plugins || [];
  // the pages of plugins that are on, next to Keybinds (Plugin.pages)
  const pages = list.filter((p) => p.on).flatMap((p) => p.pages || []);
  const box = $("#pluginPages");
  if (box.dataset.ids !== pages.map((x) => x.id).join(",")) {
    box.dataset.ids = pages.map((x) => x.id).join(",");
    box.replaceChildren(...pages.map((x) => {
      const a = document.createElement("a");
      a.className = "key";
      a.href = `/${x.id}`;
      a.textContent = x.title;
      return a;
    }));
  }
  const sig = list.map((p) => `${p.kind}:${p.id}`).join(",");
  if (sig !== cardSig) {
    const open = new Set([...document.querySelectorAll("#pluginCards details[open]")].map((d) => d.closest(".pcard").id));
    cardSig = sig;
    // one group per kind, as the folders of bridge/plugins/ (sources, processors, links, tools)
    const groups = [];
    for (const p of list) {
      let g = groups.find((x) => x.kind === p.kind);
      if (!g) groups.push(g = { kind: p.kind, items: [] });
      g.items.push(p);
    }
    $("#pluginCards").replaceChildren(...groups.map((g) => {
      const [name, what] = PLUGIN_KINDS[g.kind] || [g.kind || "Other", ""];
      return el("div", { class: "pgroup", "data-kind": g.kind },
        el("h3", { class: "pkind" }, el("span", { text: name }), what ? el("small", { text: what }) : null),
        ...g.items.map(pluginCard));
    }));
    for (const id of open) { const d = document.querySelector(`#${id} details`); if (d) d.open = true; }
  }
  const on = list.filter((p) => p.on).length;
  $("#pluginsLine").textContent = `${list.length}, ${on} on. Each on or off on its own; the bridge restarts after a change.`;
  for (const p of list) {
    const card = $(`#plugin-${p.id}`);
    if (!card) continue;
    card.toggleAttribute("data-off", !p.on);
    const [s, words] = pluginState(p);
    const st = card.querySelector(".pstate");
    light(st, s);
    st.querySelector("span").textContent = words;
    const miss = card.querySelector(`[data-missing="${p.id}"]`);
    const lost = p.on ? (p.missing || []) : [];
    miss.hidden = !lost.length;
    const byFix = new Map();                  // the kinds that the same switch would answer, in one line
    for (const m of lost) {
      const fix = m.could.join(" or ");
      byFix.set(fix, (byFix.get(fix) || []).concat(m.kind));
    }
    miss.textContent = [...byFix].map(([fix, kinds]) => fix ? `Wants ${kinds.join(", ")}: switch on ${fix}.`
      : `Wants ${kinds.join(", ")}, which no plugin offers.`).join(" ");
    const sw = card.querySelector("[data-switch]");
    sw.textContent = p.on ? "ON" : "OFF";
    sw.setAttribute("aria-pressed", String(p.on));
    sw.setAttribute("aria-label", `${p.title}: ${p.on ? "on, switch off" : "off, switch on"}`);
    sw.disabled = busy();
  }
}

function renderCompanion() {
  const c = S.companion;
  $("#companionLine").textContent = c.up ? `Companion answers on ${c.address}.`
    : `Nothing answers on ${c.address}. Start Companion, or check the address and port below.`;
}

function renderLinks() {
  const b = S.bridge, links = b.links || {};
  const m = links.missions || {};
  $("#missionsLine").textContent = !b.up ? "The bridge is stopped." : !m.state ? ""
    : m.state !== "ready" ? `Game data: ${m.state}.`
      : `Open contracts this session: ${m.open || 0}. Blueprints you have: ${m.owned || 0}, ${m.session || 0} new this session.`;
  const r = links.org || {};
  $("#orgLine").textContent = !b.up ? "The bridge is stopped." : !r.filled ? ""
    : (r.empty || []).length ? `Filled in: ${r.filled.join(", ") || "nothing"}; empty: ${r.empty.join(", ")}.`
      : "SID, name and rank are filled in.";
}

function renderSticks() {
  const f = S.files || {};
  $("#sticksLine").textContent = f.sticks_exists
    ? `Your stick layout: ${f.sticks}. The plugin follows the mode buttons in it; bindings.py --apply writes it into the game.`
    : `No ${f.sticks} of your own, so there are no mode buttons to follow. bindings/examples/ has a layout to copy ` +
      "and adapt to your sticks.";
}

function renderModels() {
  const c = current();
  const gd = (c || {}).gamedata || {};
  $("#modelsLine").textContent = !c ? "No game folder for this channel."
    : !gd.exists ? "The ship models come from your game files, which were not read yet. Reading takes a few minutes; the game may run meanwhile."
      : gd.stale ? `The game files were read on ${gd.date}, before the last patch. Read them again for the new ships and poses.`
        : `Read from your game files on ${gd.date}.`;
  const k = $("#kGameData");
  k.textContent = gd.exists ? "Read the game files again" : "Read the game files";
  k.dataset.off = c ? "0" : "1";
  k.toggleAttribute("data-job", true);
  // the same on every card of a plugin that reads the game files (gameBlock)
  for (const line of document.querySelectorAll("[data-gd-line]")) {
    line.textContent = !c ? "No game folder for this channel."
      : !gd.exists ? "Its part comes from your game files, which were not read yet. Reading reads them for every plugin at once; the game may run meanwhile."
        : gd.stale ? `The game files were read on ${gd.date}, before the last patch. Read them again for what changed.`
          : `Read from your game files on ${gd.date}, for every plugin at once.`;
  }
  for (const b of document.querySelectorAll("[data-gd-key]")) {
    b.textContent = gd.exists ? "Read the game files again" : "Read the game files";
    b.dataset.off = c ? "0" : "1";
  }
}
$("#kGameData").addEventListener("click", () => post("/api/gamedata", { channel: S.config.channel }));

// ------------------------------------------------------------------ black box
function renderBlackbox() {
  const files = S.blackbox || [];
  $("#bboxFiles").replaceChildren(...files.map((f) => check("on", f.name.replace(/\.jsonl\.gz$/, ""), `${f.kb} kB`)));
  $("#bboxFiles").hidden = !files.length;
  $("#kBbox").disabled = !S.bridge.up;
}
$("#kBbox").addEventListener("click", () => post("/api/blackbox", {}));

// ------------------------------------------------------------------ tools
function renderSoftware() {
  const items = S.software;
  const missReq = items.filter((i) => !i.ok && i.need === "required").length;
  const missRec = items.filter((i) => !i.ok && i.need === "recommended").length;
  $("#softwareSummary").textContent = missReq
    ? `${missReq} required ${missReq === 1 ? "item is" : "items are"} missing. The commands below install ${missReq === 1 ? "it" : "them"}; run them in a terminal.`
    : missRec ? `Everything required is there. ${missRec} recommended ${missRec === 1 ? "item is" : "items are"} missing.`
      : "Software: everything the bridge needs is there.";
  light($("#softwareLine"), missReq ? "warning" : missRec ? "caution" : "on");
  if (missReq && !softwareSeen) { softwareSeen = true; showSoftware(true); }
  const groups = [["required", "Required"], ["recommended", "Recommended"], ["optional", "Optional"]];
  const box = $("#softwareGroups");
  box.replaceChildren(...groups.flatMap(([need, title]) => {
    const rows = items.filter((i) => i.need === need);
    if (!rows.length) return [];
    return [el("h3", { class: "group-title", text: title }), ...rows.map(softwareRow)];
  }));
}

let softwareSeen = false;
function showSoftware(open) {
  $("#softwareGroups").hidden = !open;
  $("#kSoftware").setAttribute("aria-expanded", String(open));
  $("#kSoftware").textContent = open ? "Hide the software" : "Show the software";
}
$("#kSoftware").addEventListener("click", () => showSoftware($("#softwareGroups").hidden));
$("#kOutput").addEventListener("click", () => { closedJob = null; renderJob(); goto("output"); });

// ------------------------------------------------------------------ cockpit panel window
function renderPanel() {
  const p = S.panel || {};
  lamp("lPanel", p.running ? "on" : null);
  $("#kPanelShow").disabled = !!p.running;
  $("#kPanelHide").disabled = !p.running;
  renderMonitors(p);
  const wg = $("#withGame");
  if (document.activeElement !== wg) wg.value = p.with_game || "off";
}
$("#withGame").addEventListener("change", (e) => post("/api/panel", { op: "with_game", value: e.target.value }));
for (const b of document.querySelectorAll("[data-panel]")) b.addEventListener("click", () => post("/api/panel", { op: b.dataset.panel }));

// monitors: what each one shows, and whether it is a touchscreen (bridge/displays.py)
const monChoice = new Map();          // output -> screen id ("" = no panel), until it is saved

function chosenScreens(p) {
  const saved = new Map((p.windows || []).map((w) => [w.output, w.screen || "all"]));
  const names = (p.monitors || []).map((m) => m.name);
  // a monitor from config.yaml that is not connected now keeps its choice
  for (const o of saved.keys()) if (!names.includes(o)) names.push(o);
  return names.map((n) => [n, monChoice.has(n) ? monChoice.get(n) : (saved.get(n) || "")]);
}

let monSig = "";

function renderMonitors(p) {
  const mons = p.monitors || [];
  const screens = p.screens || [];
  // rebuild only when something changed: a rebuild closes a list that is open
  const sig = JSON.stringify([chosenScreens(p), mons, screens, p.loose, p.placement, p.hint]);
  if (sig === monSig) return;
  monSig = sig;
  const byName = new Map(mons.map((m) => [m.name, m]));
  const rows = chosenScreens(p).map(([name, chosen]) => {
    const m = byName.get(name);
    const what = m ? (m.label || [m.make, m.model].filter(Boolean).join(" ")) : "";
    const sel = el("select", { "aria-label": `What ${name} shows` },
      el("option", { value: "", text: "No panel" }),
      ...screens.map((s) => el("option", { value: s.id, text: s.title })));
    sel.value = screens.some((s) => s.id === chosen) ? chosen : "";
    sel.addEventListener("change", () => { monChoice.set(name, sel.value); $("#kMonSave").disabled = false; });
    const touch = m ? (m.touch || []) : [];
    return el("tr", chosen ? { data: { chosen: "" } } : {},
      el("td", {}, name, el("small", { text: [what, m && m.primary ? "main monitor" : "", m ? "" : "not connected"].filter(Boolean).join(" · ") })),
      el("td", { text: m && m.placed !== false && m.w ? `${m.w}×${m.h}` : "—" }),
      !m ? el("td", { text: "—" })
        : touch.length
          ? el("td", { class: "yes" }, touch.some((t) => t.kind === "touch") ? "Yes" : "Pen",
            el("small", { text: touch.map((t) => t.name + (t.sure ? "" : " (probably)")).join(", ") }))
          : el("td", { text: "No" }),
      el("td", {}, sel));
  });
  $("#monTable tbody").replaceChildren(...rows);
  $("#monTable").hidden = !rows.length;
  $("#monEmpty").hidden = rows.length > 0;
  const note = $("#panelPlaceNote");
  note.hidden = p.placement !== false || !mons.length;
  note.textContent = "On this desktop the panel cannot be put on a chosen monitor: each window opens where the " +
    "desktop puts it. Placing works on KDE Plasma, Hyprland, Sway and Windows.";
  const loose = p.loose || [];
  const ul = $("#touchLoose");
  ul.hidden = !loose.length;
  ul.replaceChildren(...loose.map((t) => el("li", {},
    el("div", {}, el("b", { text: t.name }), el("br"),
      el("small", { text: `${t.kind === "pen" ? "Pen display" : "Touchscreen"}, not linked to a monitor. ${p.hint || ""}` })))));
}

$("#kMonSave").addEventListener("click", async () => {
  const p = (S && S.panel) || {};
  const windows = chosenScreens(p).map(([output, screen]) => ({ output, screen }));
  const res = await post("/api/panel", { op: "save", windows });
  if (res) { monChoice.clear(); $("#kMonSave").disabled = true; }
});
$("#kMonScan").addEventListener("click", () => post("/api/panel", { op: "rescan" }));

// ------------------------------------------------------------------ other screens
let pin = null;              // {code, until, devices} while a pairing code is shown
let pinTimer = null;

function renderRemote() {
  const r = S.remote;
  if (!r) { $("#remote").hidden = true; return; }
  $("#remote").hidden = false;
  lamp("lRemoteOn", r.enabled ? "on" : null);
  lamp("lRemoteListen", r.listening ? "on" : r.enabled && S.bridge.up ? "caution" : null);
  $("#kPair").disabled = !r.enabled || !r.listening;

  const msgs = [];
  if (r.enabled && S.bridge.up && !r.listening) msgs.push("The bridge does not offer the panel in the home network yet. Restart the bridge.");
  if (r.enabled && !S.bridge.up) msgs.push("The bridge is not running. Start it to use the panel on another device.");
  if (r.enabled && !r.addresses.length) msgs.push("This PC has no address in a home network, so other screens cannot reach it.");
  const notice = $("#remoteNotice");
  notice.hidden = !msgs.length;
  notice.textContent = msgs.join(" ");

  const dl = $("#remoteFacts");
  dl.replaceChildren();
  if (r.enabled) {
    for (const a of r.addresses) fact(dl, r.addresses.length > 1 ? `Address (${a.iface})` : "Address", a.url, true);
    fact(dl, "Devices", r.devices.length ? `${r.devices.length} paired` : "none paired yet");
  }
  $("#remoteHow").hidden = !(r.enabled && r.listening);
  renderAsks(r.enabled ? r.asks || [] : []);

  const fw = r.firewall || {};
  $("#remoteFw").hidden = !(r.enabled && fw.command);
  if (fw.command) {
    $("#remoteFwText").textContent = `The ${fw.name} firewall is on. If a device cannot connect, allow the panel ` +
      "port for your home network once with this command:";
    $("#remoteFwCmd").textContent = fw.command;
  }

  const ul = $("#remoteDevices");
  ul.replaceChildren(...r.devices.map((d) => {
    const toggle = key(d.buttons ? "View only" : "Allow buttons",
      () => post("/api/remote/buttons", { id: d.id, on: !d.buttons }));
    const btn = key("Remove", (e) => armed(e.currentTarget, "Sure?", () => post("/api/remote/remove", { id: d.id })),
      { class: "key danger" });
    const can = d.buttons ? "with buttons" : "view only";
    return check("on", d.name, `${KIND_TEXT[d.kind] || "screen"}, ${can}; paired ${when(d.added)}, last seen ${when(d.seen)}`,
      el("span", { class: "keys" }, toggle, btn));
  }));
  ul.hidden = !r.devices.length;

  if (pin) {
    if (r.devices.length > pin.devices) {
      const newest = r.devices[r.devices.length - 1];
      toast(`Paired: ${newest ? newest.name : "device"}.`);
      stopPin();
    } else if (!r.pairing.active && Date.now() > pin.shownAt + 4000) {
      stopPin();
    }
  }
  renderPin();
}

const KIND_TEXT = { tv: "TV", computer: "computer", tablet: "tablet", phone: "phone" };

// screens that asked to show the panel: allow them (view only or with buttons) or refuse
function renderAsks(asks) {
  const ul = $("#remoteAsks");
  ul.hidden = !asks.length;
  ul.replaceChildren(...asks.map((a) => {
    const lean = a.kind === "tablet" || a.kind === "phone";        // a TV or computer starts as view only
    const answer = (allow, buttons) => post("/api/remote/answer", { id: a.id, allow, buttons });
    return el("li", {},
      el("div", { class: "who" },
        el("b", { text: `${a.name} asks to show the panel` }),
        el("span", { text: `${KIND_TEXT[a.kind] || "screen"} at ${a.ip}. Allow it only if its screen shows this code.` })),
      el("span", { class: "code", "aria-label": `code ${a.code.split("").join(" ")}`, text: a.code }),
      el("div", { class: "keys" },
        key("Allow, view only", () => answer(true, false), { class: lean ? "key" : "key go" }),
        key("Allow with buttons", () => answer(true, true), { class: lean ? "key go" : "key" }),
        key("Refuse", () => answer(false, false), { class: "key danger" })));
  }));
}

function when(iso) {
  if (!iso) return "never";
  const d = new Date(iso);
  const today = new Date().toDateString() === d.toDateString();
  return today ? `today ${d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}`
    : d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

function renderPin() {
  const box = $("#pinBox");
  box.hidden = !pin;
  if (!pin) return;
  const left = Math.max(0, Math.round((pin.until - Date.now()) / 1000));
  if (!left) { stopPin(); toast("The pairing code expired.", true); return; }
  $("#pinCode").textContent = `${pin.code.slice(0, 3)} ${pin.code.slice(3)}`;
  $("#pinLeft").textContent = `Valid for ${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
  const r = S && S.remote, a = r && r.addresses[0];
  $("#pinUrl").textContent = a ? a.url : `port ${r ? r.port : 8768} of this PC`;
}

function stopPin() {
  pin = null;
  clearInterval(pinTimer);
  pinTimer = null;
  $("#pinBox").hidden = true;
}

$("#kPair").addEventListener("click", async () => {
  const res = await post("/api/remote/pair", {});
  if (!res) return;
  pin = { code: res.pin, until: Date.now() + res.seconds * 1000, shownAt: Date.now(), devices: S.remote.devices.length };
  clearInterval(pinTimer);
  pinTimer = setInterval(renderPin, 1000);
  renderPin();
});
$("#kPinCancel").addEventListener("click", () => { stopPin(); post("/api/remote/cancel", {}); });
$("#kFwCopy").addEventListener("click", () => copy($("#remoteFwCmd").textContent, $("#remoteFwCmd")));

function shortDir(d) {
  const parts = String(d).split("/");
  return parts.length > 3 ? `…/${parts.slice(-2).join("/")}` : d;
}

function capital(s) {
  s = String(s || "");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

async function copy(text, code) {
  try {
    await navigator.clipboard.writeText(text);
    toast("Copied. Paste it in a terminal.");
  } catch {
    const r = document.createRange();
    r.selectNodeContents(code);
    const sel = getSelection();
    sel.removeAllRanges();
    sel.addRange(r);
    toast("Selected. Press Ctrl+C to copy.");
  }
}

// ------------------------------------------------------------------ polling
let firstLoad = true;
async function refresh() {
  try {
    S = await api("/api/status");
    if (firstLoad) {
      firstLoad = false;
      // a fresh install (no config.yaml yet): the first setup comes first
      if (!S.config.exists && !S.config.first_done) { location.replace("/first"); return; }
    }
    if (offline) {
      offline = false;
      $("#outdated").textContent = "The setup was updated while this window was open. " +
        "Close this window and open SC Cockpit Relay setup again.";
      toast("Setup connected again.");
    }
    render();
  } catch {
    if (!offline) {
      offline = true;
      setAnn("annBridge", "off", "unknown");
      const b = $("#outdated");
      b.textContent = "The setup process stopped, so this window can no longer do anything. " +
        "Close it and open SC Cockpit Relay setup again.";
      b.hidden = false;
    }
  }
}

async function refreshLog() {
  try {
    const { lines } = await api("/api/log");
    const pre = $("#log");
    const atEnd = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 8;
    pre.textContent = lines.length ? lines.join("\n") : "No log yet.";
    if (atEnd) pre.scrollTop = pre.scrollHeight;
  } catch { /* shown by refresh() */ }
}

function loop(fn, ms) {
  const tick = async () => {
    await fn();
    setTimeout(tick, document.hidden ? Math.max(ms, 10000) : ms);
  };
  tick();
}

// ------------------------------------------------------------------ wiring
function serviceKey(e) {
  const btn = e.target.closest("[data-op]");
  if (!btn || btn.disabled) return;
  const op = btn.dataset.op;
  if (op === "remove") {
    armed(btn, "Click again to remove", () => post("/api/service/remove", {}));
    return;
  }
  post(`/api/service/${op}`, {});
}
$("#serviceKeys").addEventListener("click", serviceKey);
$("#tBridgeKeys").addEventListener("click", serviceKey);
document.addEventListener("click", (e) => {
  const g = e.target.closest("[data-goto]");
  if (g) goto(g.dataset.goto);
});
$("#channelRestart").addEventListener("click", () => post("/api/service/restart", {}));
$("#kSearch").addEventListener("click", () => post("/api/search", {}));
$("#kSearch").toggleAttribute("data-job", true);
$("#kCheck").addEventListener("click", () => post("/api/check", {}));
$("#kCheck").toggleAttribute("data-job", true);
$("#outClose").addEventListener("click", () => { if (job) closedJob = job.id; renderJob(); });

loop(refresh, 3000);
loop(refreshLog, 5000);
