// SC Cockpit Relay setup: shows /api/status of the setup server and runs its actions.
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
  renderChannel();
  renderService();
  renderInstall();
  renderSoftware();
  renderRemote();
  renderPlugins();
  renderBlackbox();
  renderPanel();
  if (job === null && S.job) { job = S.job; renderJob(); if (job.running) pollJob(); }
  for (const b of document.querySelectorAll("[data-job]")) b.disabled = busy() || b.dataset.off === "1";
}

function renderStrip() {
  const b = S.bridge, svc = S.service, g = S.game;
  if (b.up) setAnn("annBridge", "on", `running on ${b.channel || "?"}`);
  else if (svc.state === "activating") setAnn("annBridge", "caution", "starting");
  else if (svc.state === "failed") setAnn("annBridge", "warning", "stopped with an error");
  else setAnn("annBridge", "off", svc.installed ? "stopped" : "not installed");
  if (g.game) setAnn("annGame", "on", `running${g.channel ? ` (${g.channel})` : ""}${b.connected ? ", linked" : ""}`);
  else if (g.launcher) setAnn("annGame", "caution", "launcher open");
  else setAnn("annGame", "off", "not running");
  if (S.companion.plugin === false) setAnn("annCompanion", "off", "plugin off");
  else setAnn("annCompanion", S.companion.up ? "on" : "off", S.companion.up ? "running" : "not running");
}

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

function renderSoftware() {
  const items = S.software;
  const missReq = items.filter((i) => !i.ok && i.need === "required").length;
  const missRec = items.filter((i) => !i.ok && i.need === "recommended").length;
  $("#softwareSummary").textContent = missReq
    ? `${missReq} required ${missReq === 1 ? "item is" : "items are"} missing. The commands below install ${missReq === 1 ? "it" : "them"}; run them in a terminal.`
    : missRec ? `Everything required is there. ${missRec} recommended ${missRec === 1 ? "item is" : "items are"} missing.`
      : "Everything the bridge needs is there.";
  const groups = [["required", "Required"], ["recommended", "Recommended"], ["optional", "Optional"]];
  const box = $("#softwareGroups");
  box.replaceChildren(...groups.flatMap(([need, title]) => {
    const rows = items.filter((i) => i.need === need);
    if (!rows.length) return [];
    return [el("h3", { class: "group-title", text: title }), ...rows.map(softwareRow)];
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

// ------------------------------------------------------------------ black box
function renderBlackbox() {
  const files = S.blackbox || [];
  $("#bboxFiles").replaceChildren(...files.map((f) => check("on", f.name.replace(/\.jsonl\.gz$/, ""), `${f.kb} kB`)));
  $("#bboxFiles").hidden = !files.length;
  $("#kBbox").disabled = !S.bridge.up;
}
$("#kBbox").addEventListener("click", () => post("/api/blackbox", {}));

// ------------------------------------------------------------------ plugins (bridge/plugins/)
function renderPlugins() {
  const list = S.plugins || [];
  $("#plugins").hidden = !list.length;
  $("#pluginList").replaceChildren(...list.map((p) => check(
    p.on && p.needs.length ? "caution" : p.on ? "on" : "off", p.title,
    p.on && p.needs.length ? `${p.about} It needs ${p.needs.join(" and ")}, which is off.` : p.about,
    key(p.on ? "Switch off" : "Switch on", () => post("/api/plugins", { id: p.id, on: !p.on }),
      { disabled: busy(), "aria-label": `${p.on ? "Switch off" : "Switch on"}: ${p.title}` }))));
}

// ------------------------------------------------------------------ other screens
let pin = null;              // {code, until, devices} while a pairing code is shown
let pinTimer = null;

function renderRemote() {
  const r = S.remote;
  if (!r) { $("#remote").hidden = true; return; }
  $("#remote").hidden = false;
  lamp("lRemoteOn", r.enabled ? "on" : null);
  lamp("lRemoteListen", r.listening ? "on" : r.enabled && S.bridge.up ? "caution" : null);
  $("#kRemote").textContent = r.enabled ? "Switch off" : "Switch on";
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
  const a = S && S.remote.addresses[0];
  $("#pinUrl").textContent = a ? a.url : `port ${S ? S.remote.port : 8768} of this PC`;
}

function stopPin() {
  pin = null;
  clearInterval(pinTimer);
  pinTimer = null;
  $("#pinBox").hidden = true;
}

$("#kRemote").addEventListener("click", () => {
  if (!S) return;
  post("/api/remote/enable", { on: !S.remote.enabled });
});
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
async function refresh() {
  try {
    S = await api("/api/status");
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
$("#serviceKeys").addEventListener("click", (e) => {
  const btn = e.target.closest("[data-op]");
  if (!btn || btn.disabled) return;
  const op = btn.dataset.op;
  if (op === "remove") {
    armed(btn, "Click again to remove", () => post("/api/service/remove", {}));
    return;
  }
  post(`/api/service/${op}`, {});
});
$("#channelRestart").addEventListener("click", () => post("/api/service/restart", {}));
$("#kSearch").addEventListener("click", () => post("/api/search", {}));
$("#kSearch").toggleAttribute("data-job", true);
$("#kCheck").addEventListener("click", () => post("/api/check", {}));
$("#kCheck").toggleAttribute("data-job", true);
$("#outClose").addEventListener("click", () => { if (job) closedJob = job.id; renderJob(); });

loop(refresh, 3000);
loop(refreshLog, 5000);
