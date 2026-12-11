// SC Cockpit Relay: the first setup, in four steps (game, your setup, parts, done). Each step saves when
// you go on, through the same API as the setup window (bridge/setup.py); nothing is kept in the page.
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const TOKEN = $('meta[name="setup-token"]').content;

let S = null;
let step = 1;
let job = null;
let jobDone = null;            // what to do when the running job ends
const devChoice = new Map();   // device name -> counts
const plugChoice = new Map();  // plugin id -> on
const startChoice = { login: true, withGame: true };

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
    method: "POST", headers: { "Content-Type": "application/json", "X-Setup-Token": TOKEN }, body: JSON.stringify(body),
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

async function post(path, body, then) {
  try {
    const res = await api(path, body);
    if (res.job) { job = res.job; jobDone = then || null; showJob(); pollJob(); }
    else if (then) then(res);
    if (res.message) toast(res.message);
    await refresh();
    return res;
  } catch (err) {
    toast(err.message, true);
    return null;
  }
}

function sw(on, label, onclick, words = ["ON", "OFF"]) {
  return el("button", { type: "button", class: "sw", "aria-pressed": String(on), "aria-label": label,
    text: on ? words[0] : words[1], onclick });
}

// ------------------------------------------------------------------ jobs (search, install)
async function pollJob() {
  try {
    const { job: j } = await api("/api/job");
    job = j;
    showJob();
    if (j && j.running) { setTimeout(pollJob, 700); return; }
    if (j && Array.isArray(j.result)) renderFound(j.result);
    if (j) toast(j.rc === 0 ? `${j.title}: done` : `${j.title}: failed (exit code ${j.rc})`, j.rc !== 0);
    const then = jobDone;
    jobDone = null;
    await refresh();
    if (then && j && j.rc === 0) then(j);
  } catch {
    setTimeout(pollJob, 2000);
  }
}

function showJob() {
  const box = $("#output");
  box.hidden = !job;
  if (!job) return;
  $("#outputTitle").textContent = job.title;
  const l = $("#outLamp");
  if (job.running) { l.dataset.s = "caution"; l.textContent = "RUNNING"; }
  else if (job.rc === 0) { l.dataset.s = "on"; l.textContent = "DONE"; }
  else { l.dataset.s = "warning"; l.textContent = "FAILED"; }
  $("#outText").textContent = (job.output || []).join("\n") || "…";
  for (const b of document.querySelectorAll("[data-job], #wNext")) b.disabled = Boolean(job.running);
}
$("#outClose").addEventListener("click", () => { $("#output").hidden = true; });

// ------------------------------------------------------------------ step 1: the game
function current() {
  return S.game.channels.find((c) => c.name === S.config.channel) || null;
}

function renderGame() {
  const g = S.game;
  $("#wPrefix").textContent = g.prefix;
  $("#wNoGame").hidden = g.channels.length > 0;
  $("#wChannels").hidden = !g.channels.length;
  $("#wChannels tbody").replaceChildren(...g.channels.map((c) => {
    const chosen = c.name === S.config.channel;
    return el("tr", chosen ? { data: { chosen: "" } } : {},
      el("td", { text: c.name }),
      el("td", { text: c.version || "unknown" }),
      el("td", { class: c.exe ? "yes" : "no", text: c.exe ? "present" : "missing" }),
      el("td", {}, sw(chosen, `${c.name}: ${chosen ? "chosen" : "choose"}`,
        () => { if (!chosen) post("/api/channel", { channel: c.name }); }, ["CHOSEN", "CHOOSE"])));
  }));
  const c = current();
  $("#wForTitle").textContent = `For ${S.config.channel}`;
  const rows = [];
  const item = (s, title, detail, button) => el("li", { data: { s } }, el("i", { class: "dot", "aria-hidden": "true" }),
    el("div", { class: "what" }, el("b", { text: title }), el("span", { text: detail })), button || el("span"));
  if (!c) {
    rows.push(item("warning", "No game folder", `No ${S.config.channel} folder found. Search this PC, or install this channel with the RSI Launcher.`));
  } else {
    rows.push(c.exe ? item("on", "Game files found", "Data.p4k: for the ship models and the default key bindings.")
      : item("warning", "Game files missing", "Install this channel with the RSI Launcher."));
    rows.push(c.actionmaps ? item("on", "Your key bindings found", "actionmaps.xml: the bridge makes a backup before it changes anything.")
      : item("off", "No key bindings yet", "Change one binding in the game once; the bridge reads them from then on."));
    const gl = c.gamelog || {};
    rows.push(gl.state && gl.state !== "none" ? item("on", "Game.log found", "For your gear, and to see why no telemetry comes.")
      : item("off", "No Game.log yet", "It comes the first time you start this channel."));
    rows.push(c.usercfg.ok ? item("on", "Telemetry in user.cfg", "Switched on.")
      : item("caution", "Telemetry in user.cfg", "Not switched on yet. A copy of user.cfg is kept first.",
        el("button", { type: "button", class: "key go", text: "Switch on", onclick: () => post("/api/usercfg", { channel: c.name }) })));
    const pp = c.passphrase;
    if (pp) rows.push(pp.source ? item("on", "Telemetry passphrase", `Found in ${pp.source}.`)
      : item("caution", "Telemetry passphrase", "Switch Game Telemetry on in the game's options once: the game then makes one, and the bridge reads it."));
  }
  $("#wChecks").replaceChildren(...rows);
  $("#st1").textContent = c ? `${S.config.channel}${c.version ? ` ${c.version}` : ""}` : "channel and folder";
}

function renderFound(list) {
  const ul = $("#found");
  ul.hidden = false;
  if (!list.length) {
    ul.replaceChildren(el("li", {}, el("span", { text: "No Star Citizen installation found. If it is on a drive that is not mounted, mount it and search again." })));
    return;
  }
  ul.replaceChildren(...list.map((f) => el("li", {},
    el("div", {}, el("code", { text: f.prefix_short }), el("br"),
      el("small", { text: f.channels.length ? `channels: ${f.channels.join(", ")}` : "no channels with game files" })),
    f.prefix_short === S.game.prefix ? el("small", { text: "in use" })
      : el("button", { type: "button", class: "key", text: "Use this", onclick: () => post("/api/prefix", { prefix: f.prefix }) }))));
}
$("#wSearch").addEventListener("click", () => post("/api/search", {}));

// ------------------------------------------------------------------ step 2: your setup
function devRows() {
  return S.devices.rows.filter((r) => !r.bridge && (r.connected || r.counts));
}

function renderDevices() {
  const ds = S.devices;
  const rows = devRows();
  for (const r of rows) {
    if (!devChoice.has(r.name)) {
      devChoice.set(r.name, r.counts !== null ? r.counts : ["joystick", "throttle", "pedals"].includes(r.kind));
    }
  }
  $("#wUnknownDevices").hidden = ds.known;
  $("#wNoDevices").hidden = !ds.known || rows.length > 0;
  $("#wDevices").hidden = !rows.length;
  $("#wDevices tbody").replaceChildren(...rows.map((r) => {
    const on = devChoice.get(r.name);
    return el("tr", {},
      el("td", {}, r.name, r.connected ? null : el("small", { text: "not connected now" })),
      el("td", { class: "kind", text: r.kind }),
      el("td", {}, sw(on, `${r.name}: ${on ? "counts" : "does not count"}`,
        () => { devChoice.set(r.name, !on); renderDevices(); }, ["COUNTS", "DOES NOT COUNT"])));
  }));
  const n = [...devChoice.values()].filter(Boolean).length;
  $("#st2").textContent = devChoice.size ? `${n} ${n === 1 ? "device counts" : "devices count"}` : "what counts";
}
$("#wLook").addEventListener("click", () => refresh().then(() => toast("Looked again.")));

// ------------------------------------------------------------------ step 3: parts
function renderParts() {
  for (const p of S.plugins) if (!plugChoice.has(p.id)) plugChoice.set(p.id, p.on);
  const card = (p) => {
    const on = plugChoice.get(p.id);
    return el("div", { class: "wrow" },
      el("div", { class: "what" }, el("b", { text: p.title }), el("span", { text: p.about })),
      sw(on, `${p.title}: ${on ? "on" : "off"}`, () => { plugChoice.set(p.id, !on); renderParts(); }));
  };
  $("#wLocal").replaceChildren(...S.plugins.filter((p) => !p.outbound).map(card));
  $("#wOutside").replaceChildren(...S.plugins.filter((p) => p.outbound).map(card));
  const n = [...plugChoice.values()].filter(Boolean).length;
  $("#st3").textContent = `${n} parts on`;
}

// ------------------------------------------------------------------ step 4: done
function renderDone() {
  const c = current();
  const counted = [...devChoice.entries()].filter(([, v]) => v).map(([k]) => k);
  const outside = S.plugins.filter((p) => p.outbound && plugChoice.get(p.id));
  const dl = $("#wSummary");
  dl.replaceChildren();
  const fact = (k, v) => dl.append(el("dt", { text: k }), el("dd", { text: v }));
  fact("Game", c ? `${S.config.channel}${c.version ? ` ${c.version}` : ""}` : `${S.config.channel} (not found yet)`);
  fact("Your setup", counted.length ? counted.join(", ") : "no devices that count");
  fact("Parts", `${[...plugChoice.values()].filter(Boolean).length} on; links to the outside ${outside.length ? outside.map((p) => p.title).join(", ") : "off"}`);
  fact("Kept in", `${S.config.file}, only on this PC`);
  const svc = S.service;
  const can = svc.available && !(svc.manual_pids || []).length;
  const rows = [];
  if (can) {
    rows.push(el("div", { class: "wrow" }, el("div", { class: "what" }, el("b", { text: "Start the bridge at login" }),
      el("span", { text: "It runs in the background; the icon by the clock shows how it goes. This also starts Companion at login when it is on." })),
      sw(startChoice.login, "Start the bridge at login", () => { startChoice.login = !startChoice.login; renderDone(); })));
  }
  if (plugChoice.get("panelwin")) {
    rows.push(el("div", { class: "wrow" }, el("div", { class: "what" }, el("b", { text: "Show the panels when Star Citizen starts" }),
      el("span", { text: "Hiding them again when it stops can be chosen later." })),
      sw(startChoice.withGame, "Show the panels when Star Citizen starts", () => { startChoice.withGame = !startChoice.withGame; renderDone(); })));
  }
  $("#wStart").replaceChildren(...rows);
  const note = $("#wNoService");
  note.hidden = can;
  note.textContent = !svc.available ? (svc.problem || "The bridge cannot run as a service here. Start it by hand: python -m bridge.main")
    : `A bridge you started yourself is running (PID ${(svc.manual_pids || []).join(", ")}). Stop it with Ctrl+C first, or leave it running.`;
  $("#wNext").textContent = can && startChoice.login ? "Start the bridge" : "Finish";
}

async function finish() {
  if (plugChoice.get("panelwin") && startChoice.withGame) {
    await post("/api/panel", { op: "with_game", value: "show" });
  }
  const done = await post("/api/first", {});
  if (!done) return;
  const svc = S.service;
  const can = svc.available && !(svc.manual_pids || []).length;
  const home = () => { location.href = "/"; };
  if (can && startChoice.login) {
    const op = svc.installed && svc.this_project ? "restart" : "install";
    await post(`/api/service/${op}`, {}, home);
  } else {
    home();
  }
}

// ------------------------------------------------------------------ moving between the steps
function show(n) {
  step = n;
  for (const s of document.querySelectorAll(".wstep")) s.hidden = Number(s.dataset.step) !== n;
  for (const li of document.querySelectorAll("#steps li")) {
    const k = Number(li.dataset.step);
    li.toggleAttribute("aria-current", k === n);
    if (k === n) li.setAttribute("aria-current", "step");
    li.dataset.done = k < n ? "1" : "0";
  }
  $("#wBack").hidden = n === 1;
  $("#wNext").textContent = { 1: "Next: your setup", 2: "Next: parts", 3: "Next: done" }[n] || "Start the bridge";
  render();
  const h = document.querySelector(`.wstep[data-step="${n}"] h2`);
  if (h) { h.setAttribute("tabindex", "-1"); h.focus(); }
}

async function next() {
  if (step === 2 && S.devices.known) {
    const count = [...devChoice.entries()].filter(([, v]) => v).map(([k]) => k);
    const ignore = [...devChoice.entries()].filter(([, v]) => !v).map(([k]) => k);
    if (!(await post("/api/devices", { op: "choose", count, ignore }))) return;
  }
  if (step === 3) {
    if (!(await post("/api/plugins", { set: Object.fromEntries(plugChoice) }))) return;
  }
  if (step === 4) { finish(); return; }
  show(step + 1);
}
$("#wNext").addEventListener("click", next);
$("#wBack").addEventListener("click", () => show(Math.max(1, step - 1)));

function render() {
  if (!S) return;
  renderGame();
  renderDevices();
  renderParts();
  if (step === 4) renderDone();
}

async function refresh() {
  try {
    S = await api("/api/status");
    render();
  } catch {
    toast("The setup process stopped. Open SC Cockpit Relay setup again.", true);
  }
}

refresh().then(() => show(1));
setInterval(() => { if (!document.hidden && !(job && job.running)) refresh(); }, 4000);
