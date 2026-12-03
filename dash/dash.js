// SC Cockpit Relay panel: reads the bridge's values (/dash/stream) and sends button presses to /key/<action>.
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const nf0 = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat("en-GB", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const nf3 = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 3 });

const V = {};              // latest value per bridge variable
let streamUp = false;      // connected to the bridge
let view = null;
let auto = true;
let views = {};            // id -> {groups}
let pending = false;
let build = null;          // version of the page files; different after a restart = reload

const store = {
  get(k, d) { try { const v = localStorage.getItem("scpanel." + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("scpanel." + k, JSON.stringify(v)); } catch { /* no storage */ } },
};

// ------------------------------------------------------------------ themes
// The look of the panel: <html data-theme="<id>" data-look="<look>">. A look (theme-<look>.css) is the
// shape of things (plates, keys, lamps); a theme sets its colours and typeface (theme-makers.css), the
// overhead panel is dash.css itself. The default comes from dashboard.yaml (theme: ...), every device
// can pick its own, and ?theme=<id> sets it too. "maker" follows the maker of the ship you sit in
// (sc_ship_maker from the bridge), else the overhead panel.
const THEMES = [
  // id, name, look, group
  ["overhead", "Overhead panel", "panel", "Styles"],
  ["glass", "Glass MFD", "glass", "Styles"],
  ["maker", "Ship maker (automatic)", "", "Styles"],
  ["aegis", "Aegis Dynamics", "tabbed", "Ship makers"],
  ["anvil", "Anvil Aerospace", "glass", "Ship makers"],
  ["aopoa", "Aopoa", "organic", "Ship makers"],
  ["argo", "Argo Astronautics", "panel", "Ship makers"],
  ["banu", "Banu", "organic", "Ship makers"],
  ["cnou", "Consolidated Outland", "soft", "Ship makers"],
  ["crusader", "Crusader Industries", "soft", "Ship makers"],
  ["drake", "Drake Interplanetary", "rugged", "Ship makers"],
  ["esperia", "Esperia", "organic", "Ship makers"],
  ["gatac", "Gatac Manufacture", "organic", "Ship makers"],
  ["greycat", "Greycat Industrial", "panel", "Ship makers"],
  ["kruger", "Kruger Intergalactic", "tabbed", "Ship makers"],
  ["mirai", "Mirai", "soft", "Ship makers"],
  ["misc", "MISC", "soft", "Ship makers"],
  ["origin", "Origin Jumpworks", "soft", "Ship makers"],
  ["rsi", "Roberts Space Industries", "panel", "Ship makers"],
  ["tumbril", "Tumbril Land Systems", "rugged", "Ship makers"],
  ["vanduul", "Vanduul", "tabbed", "Ship makers"],
];
// the maker from the class name when the bridge does not know it (no global.ini)
const MAKER_CODES = { AEGS: "aegis", ANVL: "anvil", XIAN: "aopoa", XNAA: "aopoa", ARGO: "argo", BANU: "banu",
  CNOU: "cnou", CRUS: "crusader", DRAK: "drake", ESPR: "esperia", GAMA: "gatac", GRIN: "greycat", KRIG: "kruger",
  MRAI: "mirai", MISC: "misc", ORIG: "origin", RSI: "rsi", TMBL: "tumbril", VNCL: "vanduul" };
let themeDefault = store.get("themeDefault", "overhead");

function themeOk(id) { return THEMES.some(([t]) => t === id); }

function themeChoice() {
  const q = new URLSearchParams(location.search).get("theme");
  if (themeOk(q)) return q;
  const mine = store.get("theme", "");
  return themeOk(mine) ? mine : themeOk(themeDefault) ? themeDefault : "overhead";
}

function shipMaker() {
  const m = String(V.sc_ship_maker || "");
  if (themeOk(m)) return m;
  return MAKER_CODES[String(V.sc_ship || "").split("_")[0].toUpperCase()] || "";
}

function applyTheme() {
  let t = themeChoice();
  if (t === "maker") t = shipMaker() || "overhead";
  const look = (THEMES.find(([id]) => id === t) || [])[2] || "panel";
  const root = document.documentElement;
  if (root.dataset.theme !== t) root.dataset.theme = t;
  if (root.dataset.look !== look) root.dataset.look = look;
  const sel = $("#theme");
  if (sel.options.length !== THEMES.length) {
    const groups = new Map();
    for (const [id, name, , group] of THEMES) {
      if (!groups.has(group)) { const g = document.createElement("optgroup"); g.label = group; groups.set(group, g); }
      groups.get(group).append(new Option(name, id));
    }
    sel.replaceChildren(...groups.values());
  }
  if (sel.value !== themeChoice()) sel.value = themeChoice();
}

// Glass MFD: a speed tape beside the digits, the speed of the last 30 seconds and G against the ship's limit
const trend = [];
let trendAt = 0;
let trendShip = "";

function renderGlass(speed) {
  if (document.documentElement.dataset.look !== "glass") return;
  const now = Date.now();
  if (String(V.sc_ship || "") !== trendShip) { trendShip = String(V.sc_ship || ""); trend.length = 0; }
  if (speed !== null && now - trendAt >= 500) {
    trendAt = now;
    trend.push(Math.abs(speed));
    if (trend.length > 60) trend.shift();
  }
  const top = Math.max(50, ...trend) * 1.08;
  const x0 = 600 - (trend.length - 1) * 10;
  $("[data-trend] polyline").setAttribute("points",
    trend.map((v, i) => `${x0 + i * 10},${(100 - v / top * 96).toFixed(1)}`).join(" "));

  const tape = $("[data-vtape]");
  const h = tape.clientHeight;
  if (h && speed !== null) {
    const s = Math.abs(speed), span = 240, per = h / span;            // m/s over the height of the tape
    tape.style.setProperty("--tick", `${10 * per}px`);
    tape.style.setProperty("--off", `${(h / 2 + (s % 10) * per) % (10 * per)}px`);
    const first = Math.ceil((s - span / 2) / 50) * 50;
    $$("b", tape).forEach((el, i) => {
      const v = first + i * 50;
      const show = v >= 0 && v <= s + span / 2;
      el.hidden = !show;
      if (show) { el.textContent = v; el.style.top = `${50 - (v - s) / span * 100}%`; }
    });
  }

  const g = num(V.sc_g), gmax = num(V.sc_g_max);
  const box = $("[data-glimit]");
  box.toggleAttribute("data-empty", !(gmax > 0));
  $("[data-gcap]").toggleAttribute("data-empty", !(gmax > 0));
  if (gmax > 0) {
    const scale = Math.ceil(gmax * 1.05);
    $("i", box).style.width = `${Math.min(100, Math.max(0, g || 0) / scale * 100)}%`;
    $("em", box).style.left = `${gmax / scale * 100}%`;
    $("[data-gcap]").textContent = `limit ${nf1.format(gmax)} G`;
  }
}

// ------------------------------------------------------------------ screens (dashboard.yaml "screens")
// A screen puts the blocks of each view (data-block in index.html) into columns. Every device keeps
// its own choice; ?screen=<id> in the address sets it too.
const FALLBACK_SCREEN = {
  id: "all", title: "All in one", widths: [1.05, 0.9, 1.5],
  columns: [["readouts", "fuel", "shields", "systems"], ["lamps", "facts", "arms", "contract"], ["switches"]],
  foot: [["contract", "readouts", "body", "facts"], ["gear"], ["switches"]],
  foot_widths: [1.1, 1, 1.5],
};
let screens = [FALLBACK_SCREEN];
let screenKey = "";

function wantedScreen() {
  const fromUrl = new URLSearchParams(location.search).get("screen");
  if (fromUrl) store.set("screen", fromUrl);
  return fromUrl || store.get("screen", "all");
}

// Every block gets a small title bar; a tap folds it up to just that bar and back. Each device
// remembers which blocks it has folded, per view (On foot / Vehicle).
const BLOCK_TITLES = {
  foot: { readouts: "Vitals", body: "Food and drink", gear: "Gear", facts: "Radiation and drugs" },
  vehicle: { readouts: "Instruments", facts: "Quantum and caution" },
  any: { shields: "Shields and hull", fuel: "Fuel", arms: "Countermeasures and weapons", model: "Ship model",
         systems: "Components",
         lamps: "Warning lamps", contract: "Mission", switches: "Buttons" },
};
let folded = new Set(store.get("folded", []));

function wrapBlock(vid, name, block) {
  let w = block.parentElement && block.parentElement.classList.contains("blk") ? block.parentElement : null;
  if (!w) {
    w = document.createElement("section");
    w.className = "blk";
    w.dataset.wrap = name;
    const head = document.createElement("button");
    head.type = "button";
    head.className = "blk-head";
    head.innerHTML = '<span class="blk-title"></span><span class="blk-caret" aria-hidden="true"></span>';
    head.addEventListener("click", () => {
      const key = `${vid}:${name}`;
      if (folded.has(key)) folded.delete(key);
      else folded.add(key);
      store.set("folded", [...folded]);
      applyFold(w, key);
    });
    block.before(w);
    w.append(head, block);
  }
  $(".blk-title", w).textContent = (BLOCK_TITLES[vid] || {})[name] || BLOCK_TITLES.any[name] || name;
  applyFold(w, `${vid}:${name}`);
  return w;
}

function applyFold(w, key) {
  const shut = folded.has(key);
  w.classList.toggle("folded", shut);
  $(".blk-head", w).setAttribute("aria-expanded", String(!shut));
}

// a block that hides itself (no contract, no shields on LIVE ...) takes its title bar along
// a column of a screen-high view that has more below than fits gets a shadow along its bottom edge
function markMore() {
  for (const col of $$(".view.on .col")) {
    col.classList.toggle("more", col.scrollHeight - col.scrollTop - col.clientHeight > 4);
  }
}

addEventListener("resize", markMore);

function syncWraps() {
  for (const w of $$(".blk")) {
    const block = w.lastElementChild;
    w.hidden = !!(block && block.hidden);
  }
}

function compose(screen) {
  const key = JSON.stringify(screen);
  if (key === screenKey) return;
  screenKey = key;
  for (const section of $$(".view")) {
    const vid = section.id.slice("view-".length);
    const blocks = new Map($$("[data-block]", section).map((el) => [el.dataset.block, el]));
    const own = screen[vid];
    const cols = [];
    const widths = [];
    (own || screen.columns).forEach((names, i) => {
      const here = names.filter((n) => blocks.has(n));
      if (!here.length) return;
      const col = document.createElement("div");
      col.className = "col";
      col.addEventListener("scroll", markMore, { passive: true });
      for (const n of here) {
        col.append(wrapBlock(vid, n, blocks.get(n)));
        blocks.delete(n);
      }
      cols.push(col);
      widths.push((own ? screen[`${vid}_widths`] || [] : screen.widths || [])[i] || 1);
    });
    if (!cols.length) {
      const col = document.createElement("div");
      col.className = "col";
      const p = document.createElement("p");
      p.className = "empty";
      p.textContent = `${screen.title} has nothing to show ${vid === "foot" ? "on foot" : "in a vehicle"}. ` +
        "Pick another screen at the top.";
      col.append(p);
      cols.push(col);
      widths.push(1);
    }
    const spare = document.createElement("div");
    spare.className = "spare";
    spare.hidden = true;                 // blocks this screen does not use: still updated, not shown
    spare.append(...[...blocks.values()].map((b) => b.closest(".blk") || b));
    section.replaceChildren(...cols, spare);
    section.dataset.cols = String(cols.length);
    section.style.setProperty("--cols", widths.map((w) => `minmax(0, ${w}fr)`).join(" "));
  }
  document.body.dataset.screen = screen.id;
  document.title = screen.id === "all" ? "SC Cockpit Relay" : `${screen.title} – SC Cockpit Relay`;
}

function setScreens(list) {
  screens = Array.isArray(list) && list.length ? list : [FALLBACK_SCREEN];
  const pick = $("#screen");
  pick.replaceChildren(...screens.map((s) => new Option(s.title, s.id)));
  $("#screenpick").hidden = screens.length < 2;
  const want = wantedScreen();
  const s = screens.find((x) => x.id === want) || screens.find((x) => x.id === "all") || screens[0];
  pick.value = s.id;
  compose(s);
}

function num(v) {
  if (v === "" || v === null || v === undefined) return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}
const fmt = (n, f = nf0) => (n === null ? "—" : f.format(n));
const is1 = (v) => String(v) === "1";
const level = (n, warnBelow, dangerBelow) =>
  n === null ? "" : n < dangerBelow ? "warning" : n < warnBelow ? "caution" : "";

// ------------------------------------------------------------------ small building blocks
// Every helper updates all matching elements: the flight and ground views share keys (speed, hull, h2 ...).
function setRo(key, text, state = "", label = null) {
  for (const el of $$(`.ro[data-k="${key}"]`)) {
    $("[data-v]", el).textContent = text;
    if (label !== null) $(".lbl", el).textContent = label;
    el.classList.toggle("caution", state === "caution");
    el.classList.toggle("warning", state === "warning");
  }
}

// a part without data (a gauge in space, quantum fuel on LIVE) steps aside; data-only still decides the rest
function setEmpty(sel, empty) {
  for (const el of $$(sel)) el.toggleAttribute("data-empty", empty);
}

function countTiles() {
  for (const box of $$(".readouts")) {
    box.dataset.n = [...box.children].filter((el) => !el.hidden && !el.hasAttribute("data-empty")).length;
  }
}

function setUnit(key, unit) {
  for (const el of $$(`.ro[data-k="${key}"] small`)) el.textContent = unit;
}

function setTape(key, pct, state = "") {
  for (const el of $$(`.tape[data-k="${key}"]`)) {
    $(".bar i", el).style.width = pct === null ? "0" : Math.max(0, Math.min(100, pct)) + "%";
    $("[data-v]", el).textContent = pct === null ? "—" : nf0.format(pct) + "%";
    el.classList.toggle("caution", state === "caution");
    el.classList.toggle("warning", state === "warning");
  }
}

function setCount(key, n, state = "") {
  for (const el of $$(`.cm[data-k="${key}"]`)) {
    $("[data-v]", el).textContent = fmt(n);
    el.classList.toggle("caution", state === "caution");
    el.classList.toggle("warning", state === "warning");
  }
}

function setHidden(sel, hidden) {
  for (const el of $$(sel)) el.hidden = hidden;
}

function setLamp(name, state, blink = false) {
  for (const el of $$(`[data-lamp="${name}"]`)) {
    el.dataset.s = state || "off";
    if (blink && state) el.dataset.blink = "";
    else delete el.dataset.blink;
  }
}
const annun = (v) => ({ 1: "caution", 2: "warning" })[num(v)] || "";

function setFact(name, text, state = "") {
  for (const el of $$(`[data-f="${name}"]`)) {
    el.textContent = text;
    el.classList.toggle("caution", state === "caution");
    el.classList.toggle("warning", state === "warning");
  }
}

let toastTimer = 0;
function toast(text, bad = false) {
  const el = $("#toast");
  el.textContent = text;
  el.classList.toggle("bad", bad);
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 2600);
}

// ------------------------------------------------------------------ render
function render() {
  pending = false;
  applyTheme();
  const live = streamUp && is1(V.sc_connected);
  document.body.classList.toggle("stale", !live);

  const link = $("#link");
  const tele = String(V.bridge_telemetry || "");      // what Game.log says while there is no telemetry
  link.dataset.state = !streamUp ? "down" : live ? "live" : tele === "off" ? "down" : "game";
  $("#linkText").textContent = !streamUp ? "No connection to the bridge"
    : live ? (num(V.bridge_game_actions) > 0 ? "Telemetry live, actions through the game" : "Telemetry live")
    : tele === "off" ? "This game build sends no telemetry"
    : tele === "running" ? "Telemetry on, waiting for your character to spawn"
    : "Waiting for Star Citizen";
  $("#link").title = tele === "off"
    ? `Game.log of build ${V.bridge_build || "?"}: 'No services configured'. That is on the game's side; ` +
      "the bridge connects by itself once a build turns the telemetry service on again."
    : "";

  const seated = is1(V.sc_seated);
  const onFoot = is1(V.sc_on_foot);
  const ground = is1(V.sc_ground);
  $("#craft").textContent = seated ? (V.sc_ship_label || V.sc_ship || (ground ? "Vehicle" : "Ship"))
    : onFoot ? "On foot" : "No ship";
  const role = V.sc_role ? V.sc_role[0].toUpperCase() + V.sc_role.slice(1) : "";
  $("#seat").textContent = seated ? role : "";
  const master = $("#master");
  master.hidden = !(seated && V.sc_master_mode && !ground);
  master.textContent = V.sc_master_mode || "";
  const op = $("#opmode");
  const opMode = V.sc_op_mode && V.sc_op_mode !== "none" ? String(V.sc_op_mode) : "";
  op.hidden = !(seated && opMode);
  op.textContent = opMode ? opMode[0].toUpperCase() + opMode.slice(1) : "";

  if (auto) {
    const want = onFoot ? "foot" : seated ? "vehicle" : null;
    if (want && want !== view) show(want, false);
  }

  applyOnly();
  renderFoot();
  renderGear();
  renderVehicle();
  renderSystems();
  renderWeapons();
  renderGlass(num(V.sc_speed));
  countTiles();
  syncWraps();
  markMore();
  if (window.ShipModel) ShipModel.update(V);
  renderFive();
  renderSwitches();
}

// One view for every vehicle: parts that only fit a ship or only a ground vehicle come and go.
function applyOnly() {
  const ground = is1(V.sc_ground);
  for (const el of $$("[data-only]")) el.hidden = el.dataset.only === "ground" ? !ground : ground;
}

// ------------------------------------------------------------------ 5.0 and later only
const nfKm = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 1 });
let contractShown = false;

function clock(sec) {
  sec = Math.max(0, Math.round(sec));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return (h ? `${h}:${String(m).padStart(2, "0")}` : `${m}`) + `:${String(s).padStart(2, "0")}`;
}

function distance(m) {
  if (m === null) return "";
  if (m >= 1e9) return `${nfKm.format(m / 1e9)} Gm`;
  if (m >= 1e6) return `${nfKm.format(m / 1e6)} Mm`;
  if (m >= 1e3) return `${nfKm.format(m / 1e3)} km`;
  return `${nf0.format(m)} m`;
}

function renderFive() {
  const seated = is1(V.sc_seated);

  // location (order of the list not seen yet: the last name large, the rest small)
  const parts = String(V.sc_location || "").split(" › ").filter(Boolean);
  $("#place").hidden = !parts.length;
  $("#placeName").textContent = parts.length ? parts[parts.length - 1] : "";
  $("#placeSub").textContent = [parts.slice(0, -1).join(" › "), V.sc_jurisdiction].filter(Boolean).join(", ");
  $("#armistice").hidden = !is1(V.sc_armistice);
  const cs = num(V.sc_crime_stat) || 0;
  $("#crime").hidden = cs <= 0;
  $("#crime").textContent = `CrimeStat ${cs}`;

  // shield and hull
  const hasShield = is1(V.sc_has_shields), hasHull = is1(V.sc_has_hull);
  setHidden("[data-hullshield]", !(seated && (hasShield || hasHull)));
  setHidden('.tape[data-k="shield"]', !hasShield);
  setHidden('.tape[data-k="hull"]', !hasHull);
  const shield = num(V.sc_shield_pct);
  setTape("shield", shield, level(shield, 40, 15));
  const hull = num(V.sc_hull_pct);
  setTape("hull", hull, level(hull, 75, 25));
  let anyFace = false;
  for (const el of $$("[data-face]")) {
    const v = num(V["sc_shield_" + el.dataset.face]);
    anyFace = anyFace || v !== null;
    $("b", el).textContent = v === null ? "—" : `${nf0.format(v)}%`;
    el.className = level(v, 40, 15);
  }
  $("[data-faces]").hidden = !(hasShield && anyFace);

  // quantum: destination, distance, arrival
  const dest = seated ? String(V.sc_qt_dest || "") : "";
  $("[data-qtdest]").hidden = !dest;
  setFact("qtdest", dest || "—");
  const eta = num(V.sc_qt_eta), dist = num(V.sc_qt_dist);
  const showEta = seated && ((eta !== null && eta > 0) || (dist !== null && dist > 0));
  $("[data-qteta]").hidden = !showEta;
  setFact("qteta", [eta > 0 ? clock(eta) : "", dist > 0 ? distance(dist) : ""].filter(Boolean).join(", ") || "—");

  // mission tracker (5.0): shown as soon as the game sends 5.0 values, with a note when nothing is tracked
  const title = String(V.sc_contract_title || "");
  const has50 = !!title || String(V.sc_location || "") !== "" || num(V.sc_fps) > 0;
  contractShown = !!title;
  for (const box of $$("[data-contract]")) renderContract(box, title, has50);

  renderPerf();
}
setInterval(() => { if (contractShown || perfPending()) schedule(); }, 1000);

// ------------------------------------------------------------------ performance: one warning in the top bar
// FPS, server FPS, ping and VRAM (5.0) are only shown when one of them is poor for a few seconds, and
// stay until it has been fine for a few seconds, so a short dip does not make the bar flicker.
const PERF = [
  { key: "fps", read: () => num(V.sc_fps), poor: (v) => v > 0 && v < 25, bad: (v) => v < 15,
    text: (v) => `FPS ${nf0.format(v)}` },
  { key: "server", read: () => num(V.sc_server_fps), poor: (v) => v > 0 && v < 10, bad: (v) => v < 5,
    text: (v) => `server FPS ${nf0.format(v)}` },
  { key: "ping", read: () => num(V.sc_ping), poor: (v) => v > 200, bad: (v) => v > 350,
    text: (v) => `ping ${nf0.format(v)} ms` },
  { key: "vram", read: () => { const u = num(V.sc_vram_used), b = num(V.sc_vram_budget); return u && b ? u / b : null; },
    poor: (v) => v > 0.9, bad: (v) => v > 0.97, text: (v) => `VRAM ${nf0.format(v * 100)}% full` },
];
const PERF_SHOW_MS = 3000, PERF_HIDE_MS = 6000;
const perfState = {};

function perfPending() {
  return Object.values(perfState).some((s) => s.poorSince || s.shown);
}

function renderPerf() {
  const now = Date.now();
  const parts = [];
  let level = "";
  for (const r of PERF) {
    const s = perfState[r.key] || (perfState[r.key] = { poorSince: 0, fineSince: 0, shown: false, last: null });
    const v = r.read();
    if (v !== null && r.poor(v)) {
      s.fineSince = 0;
      s.poorSince = s.poorSince || now;
      s.last = s.shown && s.last !== null && r.bad(s.last) && !r.bad(v) ? s.last : v;   // keep the worst while shown
      if (now - s.poorSince >= PERF_SHOW_MS) s.shown = true;
    } else {
      s.poorSince = 0;
      s.fineSince = s.fineSince || now;
      if (now - s.fineSince >= PERF_HIDE_MS) s.shown = false;
    }
    if (s.shown && s.last !== null) {
      parts.push(r.text(s.last));
      level = r.bad(s.last) ? "warning" : level || "caution";
    }
  }
  const box = $("#perfwarn");
  box.hidden = !parts.length;
  box.className = "perfwarn " + level;
  $("#perfText").textContent = parts.join(", ");
}

// Objective texts can carry the game's emphasis tags (<EM4>place</EM4>): shown bold, never as HTML.
function richText(el, text) {
  el.replaceChildren();
  const clean = String(text || "").replace(/<(?!\/?EM\d?>)[^<>]{1,40}>/gi, "");
  let strong = false;
  for (const part of clean.split(/(<\/?EM\d?>)/i)) {
    if (/^<EM\d?>$/i.test(part)) { strong = true; continue; }
    if (/^<\/EM\d?>$/i.test(part)) { strong = false; continue; }
    if (!part) continue;
    if (strong) {
      const s = document.createElement("strong");
      s.textContent = part;
      el.append(s);
    } else {
      el.append(document.createTextNode(part));
    }
  }
}

function renderContract(box, title, has50) {
  box.hidden = !has50;
  if (!has50) return;
  box.classList.toggle("empty", !title);
  $('[data-c="none"]', box).hidden = !!title;
  for (const part of $$(".chead, .objective, .steps", box)) part.hidden = !title;
  if (!title) return;
  $('[data-c="title"]', box).textContent = title;
  $('[data-c="giver"]', box).textContent = V.sc_contract_giver ? `for ${V.sc_contract_giver}` : "";

  const goal = String(V.sc_contract_goal || "");
  const goalEl = $('[data-c="goal"]', box);
  if (goalEl.dataset.raw !== goal) {
    const changed = goalEl.dataset.raw !== undefined && goalEl.dataset.raw !== "";
    goalEl.dataset.raw = goal;
    richText(goalEl, goal || "No objective given");
    if (changed) {                      // a new objective: lit up for a moment
      const obj = $('[data-c="objective"]', box);
      obj.classList.remove("new");
      void obj.offsetWidth;
      obj.classList.add("new");
      clearTimeout(obj._new);
      obj._new = setTimeout(() => obj.classList.remove("new"), 3000);
    }
  }

  const done = Math.max(0, num(V.sc_contract_done) || 0), total = num(V.sc_contract_total) || 0;
  $('[data-c="step"]', box).textContent = total ? `Objective ${Math.min(done + 1, total)} of ${total}` : "Objective";
  const steps = $('[data-c="steps"]', box);
  const want = total > 0 && total <= 24 ? total : 0;
  if (steps.children.length !== want) steps.replaceChildren(...Array.from({ length: want }, () => document.createElement("li")));
  [...steps.children].forEach((li, i) => { li.className = i < done ? "done" : i === done ? "now" : ""; });
  steps.hidden = !want;

  const ends = num(V.sc_contract_ends);
  const left = ends ? (ends - Date.now()) / 1000 : null;
  const el = $('[data-c="left"]', box);
  el.parentElement.hidden = left === null;
  el.textContent = left === null ? "" : left > 0 ? clock(left) : "expired";
  el.className = left === null ? "" : left < 60 ? "warning" : left < 300 ? "caution" : "";
}

function renderFoot() {
  const health = num(V.sc_health);
  setRo("health", fmt(health), level(health, 50, 25));
  const o2 = num(V.sc_o2);
  setRo("o2", fmt(o2), level(o2, 35, 15));
  const temp = num(V.sc_suit_temp);
  setRo("temp", fmt(temp, nf1), temp === null ? "" : temp < 34 || temp > 39.5 ? "warning" : temp < 35 || temp > 38 ? "caution" : "");
  const heart = num(V.sc_heart_rate);
  setRo("heart", fmt(heart), heart === null ? "" : heart > 170 ? "warning" : heart > 140 ? "caution" : "");
  const hunger = num(V.sc_hunger);
  setTape("hunger", hunger, level(hunger, 30, 15));
  const thirst = num(V.sc_thirst);
  setTape("thirst", thirst, level(thirst, 30, 15));

  // air: a line under the oxygen
  const air = is1(V.sc_breathable), airKnown = V.sc_breathable !== undefined;
  for (const el of $$("[data-air]")) {
    el.hidden = !airKnown;
    $("span", el).textContent = air ? "Breathable air" : "No breathable air";
    setDot($(".dot", el), air ? "on" : "warning");
  }
  // radiation and drugs: a light on their own row
  const rad = num(V.sc_rad_level) || 0;
  setDot($$('[data-fdot="rad"]'), rad === 2 ? "warning" : rad === 1 ? "caution" : "quiet", rad === 2);
  const drugs = num(V.sc_drugs_level) || 0;
  setDot($$('[data-fdot="drugs"]'), drugs === 2 ? "warning" : drugs === 1 ? "caution" : "quiet");
  const radRate = num(V.sc_radiation);
  setFact("rad", radRate === null ? "—" : `${nf3.format(radRate)} REM/s`, rad === 2 ? "warning" : rad === 1 ? "caution" : "");
  const drugPct = num(V.sc_drugs);
  setFact("drugs", drugPct === null ? "—" : `${nf0.format(drugPct)}%`, drugs === 2 ? "warning" : drugs === 1 ? "caution" : "");
}

// Gear from Game.log (bridge/loadout.py): each slot with a light. Green = something in it, an open
// ring = empty. The helmet row also says where the helmet is, and blinks red when it is not on
// while there is no air.
const HELMET = { on: ["on your head", "on"], hand: ["in your hand", "caution"], off: ["off", ""], none: ["no helmet", ""] };
const SLOTS = ["core", "arms", "legs", "undersuit", "backpack", "hands", "sidearm", "back", "tools"];

function setDot(els, state, blink = false) {
  for (const el of els instanceof Element ? [els] : els) {
    el.dataset.s = state || "";
    if (blink) el.dataset.blink = "";
    else delete el.dataset.blink;
  }
}

function setSlot(key, text, state) {
  for (const el of $$(`[data-g="${key}"]`)) {
    el.textContent = text || "empty";
    el.classList.toggle("none", !text);
  }
  setDot($$(`[data-gdot="${key}"]`), state);
}

function renderGear() {
  const known = is1(V.gear_known);
  const noAir = V.sc_breathable !== undefined && !is1(V.sc_breathable);
  for (const el of $$("[data-gear-none]")) el.hidden = known;
  for (const el of $$("[data-gearrow]")) el.hidden = !known;

  // on or not: sc_helmet (the bridge combines the log, the oxygen outside and the HELMET key);
  // where it is when it is not on: the log
  const logState = known && HELMET[V.gear_helmet_state] ? V.gear_helmet_state : null;
  const state = V.sc_helmet === undefined ? logState || "none"
    : is1(V.sc_helmet) ? "on" : logState === "hand" || logState === "none" ? logState : "off";
  const danger = state !== "on" && noAir;
  const name = known ? String(V.gear_helmet || "") : "";
  for (const el of $$('[data-g="helmet"]')) el.textContent = name || (state === "none" ? "—" : "Helmet");
  for (const el of $$('[data-g="helmet_state"]')) {
    el.textContent = HELMET[state][0] + (danger ? ", no air!" : "");
    el.className = danger ? "warning" : HELMET[state][1];
  }
  setDot($$('[data-gdot="helmet"]'), danger ? "warning" : HELMET[state][1], danger);
  if (!known) return;

  for (const k of SLOTS) {
    const v = String(V["gear_" + k] ?? "");
    setSlot(k, v, v ? "on" : "");
  }
  const count = (n, one, many) => (n === 1 ? `1 ${one}` : `${n} ${many}`);
  const med = num(V.gear_medpens) || 0, oxy = num(V.gear_oxypens) || 0;
  setSlot("pens", [med && count(med, "med pen", "med pens"), oxy && count(oxy, "oxy pen", "oxy pens")].filter(Boolean).join(", "),
    med ? "on" : oxy ? "caution" : "");
  const gren = num(V.gear_grenades) || 0, mags = num(V.gear_mags) || 0;
  setSlot("ammo", [gren && count(gren, "grenade", "grenades"), mags && count(mags, "magazine", "magazines")].filter(Boolean).join(", "),
    gren || mags ? "on" : "");
}

function renderVehicle() {
  setRo("kmh", fmt(num(V.sc_speed_kmh)));
  for (const el of $$('.tape[data-k="h2"] .lbl')) el.textContent = is1(V.sc_ground) ? "Fuel" : "Hydrogen";
  const speed = num(V.sc_speed);
  setRo("speed", fmt(speed === null ? null : Math.abs(speed)), is1(V.sc_at_limit) ? "caution" : "");
  const vs = num(V.sc_vspeed);
  setRo("vspeed", vs === null ? "—" : (vs > 0 ? "+" : "") + (Math.abs(vs) < 10 ? nf1 : nf0).format(vs));

  const radar = num(V.sc_radar_alt);
  const alt = radar && radar > 0 ? radar : num(V.sc_altitude);
  const label = radar && radar > 0 ? "Radar altitude" : "Altitude";
  // in space there is no altitude, and vertical speed means nothing: both step aside
  setEmpty('.ro[data-k="alt"], .ro[data-k="vspeed"]', alt === null);
  if (alt !== null && Math.abs(alt) >= 10000) {
    setRo("alt", nf1.format(alt / 1000), "", label);
    setUnit("alt", "km");
  } else {
    setRo("alt", fmt(alt), "", label);
    setUnit("alt", "m");
  }

  if (V.sc_g === "!!") setRo("g", "!!", "warning");
  else {
    const g = num(V.sc_g);
    setRo("g", fmt(g, nf1), g === null ? "" : Math.abs(g) >= 8 ? "warning" : Math.abs(g) >= 5 ? "caution" : "");
  }

  const h2 = num(V.sc_h2_pct);
  setTape("h2", h2, level(h2, 25, 10));
  const qt = num(V.sc_qt_fuel_pct);
  setTape("qt", qt, level(qt, 25, 10));
  setEmpty('.tape[data-k="qt"]', qt === null);                 // LIVE does not send it
  const boost = num(V.sc_boost_pct);
  setTape("boost", boost, is1(V.sc_boost_critical) ? "warning" : "");

  const decoy = num(V.sc_cm_decoy);
  setCount("decoy", decoy, decoy === 0 ? "warning" : is1(V.sc_cm_decoy_low) ? "caution" : "");
  const noise = num(V.sc_cm_noise);
  setCount("noise", noise, noise === 0 ? "warning" : is1(V.sc_cm_noise_low) ? "caution" : "");
  const total = num(V.sc_weapons_total);
  for (const el of $$("[data-guns]")) el.textContent = total ? `${fmt(num(V.sc_weapons_ready))} / ${total}` : "—";
  const states = [];
  for (let i = 1; i <= 8; i++) {
    const s = num(V["sc_wpn" + i]);
    if (s !== null && s >= 0) states.push(s);
  }
  for (const pips of $$("[data-pips]")) {
    if (pips.childElementCount !== states.length) pips.innerHTML = "<i></i>".repeat(states.length);
    states.forEach((s, i) => { pips.children[i].dataset.s = s; });
  }

  const flashing = is1(V.sc_caution_flashing);
  for (const [lamp, name] of [["pwr", "sc_sys_power"], ["thr", "sc_sys_engines"], ["shld", "sc_sys_shields"],
    ["wpn", "sc_sys_weapons"], ["qdrv", "sc_qdrv_lamp"], ["cool", "sc_lamp_cool"], ["radr", "sc_lamp_radar"],
    ["prox", "sc_lamp_prox"], ["hit", "sc_hit_lamp"]]) {
    const s = annun(V[name]);
    setLamp(lamp, s, flashing && s === "warning");
  }
  setLamp("misl", is1(V.sc_missile_warn) ? "warning" : "", true);
  setLamp("gear", is1(V.sc_gear_warn) ? "caution" : "", true);
  const seated = is1(V.sc_seated);
  setLamp("decoupled", seated && V.sc_coupled !== undefined && !is1(V.sc_coupled) ? "caution" : "");

  const phase = num(V.sc_qt_phase) || 0;
  const qtText = ["Not ready", "Spooling", "Ready", "Fault", "In transit"][phase] || "—";
  setFact("qt", seated ? qtText : "—", phase === 3 ? "caution" : "");
  const cl = num(V.sc_caution_level) || 0;
  setFact("caution", !seated ? "—" : cl ? String(V.sc_caution_text || "?") : "None", cl === 2 ? "warning" : cl === 1 ? "caution" : "");
  setFact("limiter", !seated ? "—" : is1(V.sc_speed_limiter) ? (is1(V.sc_at_limit) ? "On, at the limit" : "On") : "Off");
}

// ------------------------------------------------------------------ components and weapons
// The game reports each system as powered or not, with a warning lamp for most of them; it does not say
// which power plant or cooler is fitted. A system that a ship never powers (no gravity generator, a
// ground vehicle without guns) only shows once it has been on since boarding.
const SYSTEMS = [
  // key, power variable, lamp variable, always shown
  ["power", "sc_pwr_main", "sc_sys_power", true],
  ["thrusters", "sc_pwr_engines", "sc_sys_engines", true],
  ["coolers", "sc_pwr_coolers", "sc_lamp_cool", true],
  ["shields", "sc_pwr_shields", "sc_sys_shields", false],
  ["weapons", "sc_pwr_weapons", "sc_sys_weapons", false],
  ["quantum", "", "sc_qdrv_lamp", true],
  ["radar", "sc_pwr_sensors", "sc_lamp_radar", false],
  ["life", "sc_pwr_life", "", false],
  ["gravity", "sc_pwr_gravity", "", false],
];
let sysShip = "";
let sysSeen = new Set();

function systemState(key, power, lamp) {
  // [text, light]: light is on / caution / warning / quiet (off) / "" (no data)
  if (key === "quantum") {
    const phase = num(V.sc_qt_phase) || 0;
    if (lamp === 2) return ["Fault", "warning"];
    return [["Off", "Spooling", "Ready", "Fault", "In transit"][phase] || "Off",
      phase === 3 ? "caution" : phase ? "on" : "quiet"];
  }
  if (power === null) return ["—", ""];
  if (!power) return ["Off", "quiet"];
  if (lamp === 2) return ["Fault", "warning"];
  if (key === "weapons" && is1(V.sc_weapons_low)) return ["Reloading", "caution"];
  if (lamp === 1) return ["Caution", "caution"];
  if (key === "shields" && is1(V.sc_has_shields) && num(V.sc_shield_pct) !== null) return [`On, ${fmt(num(V.sc_shield_pct))}%`, "on"];
  return ["On", "on"];
}

function renderSystems() {
  const seated = is1(V.sc_seated);
  const ship = seated ? String(V.sc_ship_name || V.sc_ship || "") : "";
  if (ship !== sysShip) { sysShip = ship; sysSeen = new Set(); }
  for (const [key, pv, lv, always] of SYSTEMS) {
    const power = pv && V[pv] !== undefined && V[pv] !== "" ? num(V[pv]) : null;
    const lamp = lv ? num(V[lv]) || 0 : 0;
    if (seated && (power || lamp || (key === "quantum" && num(V.sc_qt_phase) > 0))) sysSeen.add(key);
    const [text, light] = seated ? systemState(key, power, lamp) : ["—", ""];
    for (const row of $$(`[data-sys="${key}"]`)) {
      row.toggleAttribute("data-empty", !(always || sysSeen.has(key)));
      const dd = $("dd", row);
      dd.textContent = text;
      dd.classList.toggle("caution", light === "caution");
      dd.classList.toggle("warning", light === "warning");
      dd.classList.toggle("quiet", light === "quiet");
      setDot($(".dot", row), light, light === "warning");
    }
  }
}

// Weapons with their names, grouped when the same gun sits next to the same gun (the order is the game's).
function weaponRows() {
  const total = num(V.sc_weapons_total) || 0;
  const rows = [];
  for (let i = 1; i <= 8; i++) {
    const name = String(V[`sc_wpn${i}_name`] || "");
    const s = num(V["sc_wpn" + i]);
    if (!name || s === null || s < 0) continue;
    const size = num(V[`sc_wpn${i}_size`]);
    const group = V[`sc_wpn${i}_group`] === undefined || V[`sc_wpn${i}_group`] === "" ? true : is1(V[`sc_wpn${i}_group`]);
    const count = i === 8 && total > 8 ? total - 7 : 1;               // the last slot stands for the rest
    const last = rows[rows.length - 1];
    if (last && last.name === name && last.size === size && last.group === group && count === 1) {
      last.states.push(s);
      last.count += 1;
    } else rows.push({ name, size, group, count, states: [s] });
  }
  return rows;
}

function weaponState(row) {
  if (!row.group) return ["Not in group", "quiet"];
  const n = row.states.length;
  const ready = row.states.filter((s) => s === 2).length;
  if (ready === n) return ["Ready", "on"];
  if (ready) return [`${ready} of ${n} ready`, "caution"];
  if (row.states.some((s) => s === 1)) return ["Not ready", "caution"];
  return ["No power", "quiet"];
}

function renderWeapons() {
  const rows = is1(V.sc_seated) ? weaponRows() : [];
  const key = JSON.stringify(rows.map((r) => [r.name, r.size, r.count, r.group]));
  for (const list of $$("[data-wlist]")) {
    list.hidden = !rows.length;
    if (list.dataset.key !== key) {
      list.dataset.key = key;
      list.replaceChildren(...rows.map((r) => {
        const row = document.createElement("div");
        const dt = document.createElement("dt");
        const dot = document.createElement("i");
        dot.className = "dot";
        const name = document.createElement("span");
        name.className = "wname";
        name.textContent = r.name;
        name.title = r.name;
        dt.append(dot, name);
        if (r.size !== null) {
          const size = document.createElement("small");
          size.className = "wsize";
          size.textContent = `S${r.size}`;
          dt.append(size);
        }
        if (r.count > 1) {
          const count = document.createElement("small");
          count.className = "wcount";
          count.textContent = `×${r.count}`;
          dt.append(count);
        }
        row.append(dt, document.createElement("dd"));
        return row;
      }));
    }
    rows.forEach((r, i) => {
      const row = list.children[i];
      const [text, light] = weaponState(r);
      row.classList.toggle("out", !r.group);
      const dd = $("dd", row);
      dd.textContent = text;
      dd.classList.toggle("caution", light === "caution");
      dd.classList.toggle("quiet", light === "quiet");
      setDot($(".dot", row), light);
    });
  }
  const preset = is1(V.sc_seated) ? String(V.sc_weapon_preset || "") : "";
  for (const el of $$("[data-wpreset]")) {
    el.hidden = !preset || !rows.length;
    el.textContent = preset ? `Weapon group: ${preset}` : "";
  }
}

// ------------------------------------------------------------------ buttons
function buildSwitches(layout) {
  views = {};
  for (const v of layout.views || []) views[v.id] = v;
  for (const host of $$("[data-switches]")) {
    const v = views[host.dataset.switches];
    host.replaceChildren();
    if (!v) continue;
    for (const group of v.groups) {
      const fs = document.createElement("fieldset");
      fs.className = "group" + (group.style === "keys" ? " keys" : "");
      if (group.only) fs.dataset.only = group.only;
      const lg = document.createElement("legend");
      lg.textContent = group.title;
      fs.append(lg);
      for (const b of group.buttons) fs.append(makeSwitch(b));
      host.append(fs);
    }
  }
  if (themeOk(layout.theme) && layout.theme !== themeDefault) {
    themeDefault = layout.theme;
    store.set("themeDefault", themeDefault);
    applyTheme();
  }
  if (Array.isArray(layout.screens) && layout.screens.length) {
    store.set("screens", layout.screens);
    setScreens(layout.screens);
  }
  if (layout.problems && layout.problems.length) toast(`dashboard.yaml: ${layout.problems[0]}`, true);
  applyOnly();
  renderSwitches();
}

function makeSwitch(b) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "sw" + (b.confirm ? " danger" : "") + (b.wide ? " wide" : "");
  if (b.only === "ship" || b.only === "ground") btn.dataset.only = b.only;
  btn.innerHTML = '<span class="eng"></span><span class="cap"><span class="win hi"></span><span class="win lo"></span></span>';
  $(".eng", btn).textContent = b.label;
  $(".win.hi", btn).textContent = b.confirm ? "ARM" : "";
  $(".win.lo", btn).textContent = b.state ? "ON" : "";
  btn.title = b.off ? `${b.label}: not bound in the game`
    : (b.confirm ? `${b.label}: tap twice` : b.label) + (b.game ? " (through the game)" : "");
  if (b.off) btn.disabled = true;
  btn._b = b;
  btn.addEventListener("click", () => press(btn));
  return btn;
}

function renderSwitches() {
  for (const btn of $$(".sw")) {
    const b = btn._b;
    if (!b || !b.state) continue;
    const v = V[b.state];
    btn.dataset.on = v !== undefined && b.lit.some((x) => String(x) === String(v)) ? "1" : "0";
  }
}

async function press(btn) {
  const b = btn._b;
  if (b.confirm && !("armed" in btn.dataset)) {
    btn.dataset.armed = "";
    toast(`${b.label}: tap again to confirm`);
    btn._disarm = setTimeout(() => delete btn.dataset.armed, 3000);
    return;
  }
  clearTimeout(btn._disarm);
  delete btn.dataset.armed;
  btn.classList.add("flash");
  setTimeout(() => btn.classList.remove("flash"), 180);
  try {
    const r = await fetch(`../key/${encodeURIComponent(b.action)}`, { method: "POST" });
    if (!r.ok) throw new Error((await r.text()) || `error ${r.status}`);
    btn.classList.remove("failed");
  } catch (err) {
    btn.classList.add("failed");
    setTimeout(() => btn.classList.remove("failed"), 2000);
    toast(`${b.label} not sent: ${err.message}`, true);
  }
}

// ------------------------------------------------------------------ choosing the view
function show(id, byHand) {
  if (id === "flight" || id === "ground") id = "vehicle";      // names of older versions
  if (!$(`#view-${id}`)) id = "foot";
  view = id;
  for (const s of $$(".view")) s.classList.toggle("on", s.id === `view-${id}`);
  for (const b of $$("#views [data-view]")) b.setAttribute("aria-current", String(b.dataset.view === id));
  if (byHand) {
    auto = false;
    $("#auto").setAttribute("aria-pressed", "false");
    store.set("auto", false);
  }
  store.set("view", id);
}

for (const b of $$("#views [data-view]")) b.addEventListener("click", () => show(b.dataset.view, true));
$("#auto").addEventListener("click", () => {
  auto = !auto;
  $("#auto").setAttribute("aria-pressed", String(auto));
  store.set("auto", auto);
  schedule();
});

// ------------------------------------------------------------------ hits and the death recap
let hitTimer = 0;

function events(diff) {
  if (is1(diff.sc_hit)) {
    document.body.classList.add("hit");
    clearTimeout(hitTimer);
    hitTimer = setTimeout(() => document.body.classList.remove("hit"), 600);
  }
  if (diff.bridge_recap) showRecap(diff.bridge_recap, true);
  if (diff.bridge_collision && diff.bridge_collision.text) {     // bridge/collision.py
    toast(diff.bridge_collision.text, diff.bridge_collision.kind !== "bump");
    document.body.classList.add("hit");
    clearTimeout(hitTimer);
    hitTimer = setTimeout(() => document.body.classList.remove("hit"), 600);
  }
}

// When you go down or die the bridge sends a recap (bridge/recap.py): a card over the panel with the
// most likely cause, the last moments and what came after (revived, respawned). Each device remembers
// which recap it has closed; the RECAP chip in the top bar opens the last one again for 30 minutes.
const RECAP_KEEP_MS = 30 * 60 * 1000;

function recapId(r) {
  return `${r.at}:${r.kind}:${r.after || ""}`;
}

function showRecap(r, fresh) {
  if (!r || !r.at) return;
  const chip = $("#recapOpen");
  const recent = Date.now() - r.at < RECAP_KEEP_MS;
  chip.hidden = !recent;
  if (!recent) return;
  if (!fresh && store.get("recapSeen", "") === recapId(r)) return;
  chip.hidden = true;                                // the card is open: no need for the chip
  const dead = r.kind === "dead";
  $("#recapKind").textContent = dead ? "You died" : "You went down";
  $("#recap").dataset.kind = r.kind;
  $("#recapTitle").textContent = r.cause || "Unknown cause";
  $("#recapDetail").textContent = r.detail || "";
  const when = new Date(r.at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  $("#recapWhere").textContent = [r.vehicle ? `in ${String(r.vehicle).replace(/_/g, " ")}` : "", r.where ? `at ${r.where}` : "", when]
    .filter(Boolean).join(", ");
  const stats = $("#recapStats");
  stats.replaceChildren(...(r.stats || []).map(([k, v]) => {
    const div = document.createElement("div");
    const dt = document.createElement("dt");
    const dd = document.createElement("dd");
    dt.textContent = k;
    dd.textContent = v;
    div.append(dt, dd);
    return div;
  }));
  stats.hidden = !stats.children.length;
  const line = $("#recapLine");
  line.replaceChildren(...(r.timeline || []).map((e) => {
    const li = document.createElement("li");
    const time = document.createElement("time");
    time.textContent = e.dt < -0.5 ? `${Math.round(e.dt)} s` : "now";
    const span = document.createElement("span");
    span.textContent = e.text;
    li.className = e.level || "";
    li.append(time, span);
    return li;
  }));
  $("#recapLineBox").hidden = !line.children.length;
  $("#recapAfter").textContent = r.after || (dead ? "" : "Waiting: revived or respawned?");
  $("#recapAfter").hidden = !$("#recapAfter").textContent;
  $("#recap").hidden = false;
  $("#recap")._r = r;
}

function closeRecap() {
  const r = $("#recap")._r;
  if (r) store.set("recapSeen", recapId(r));
  $("#recap").hidden = true;
  $("#recapOpen").hidden = !(r && Date.now() - r.at < RECAP_KEEP_MS);
}
$("#recapClose").addEventListener("click", closeRecap);
$("#recap").addEventListener("click", (e) => { if (e.target === e.currentTarget) closeRecap(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#recap").hidden) closeRecap(); });
$("#recapOpen").addEventListener("click", () => {
  if (V.bridge_recap) { store.set("recapSeen", ""); showRecap(V.bridge_recap, true); }
});

// ------------------------------------------------------------------ connection
function schedule() {
  if (!pending) {
    pending = true;
    requestAnimationFrame(render);
  }
}

async function loadLayout() {
  try {
    const r = await fetch("layout");
    if (!r.ok) throw new Error(`error ${r.status}`);
    buildSwitches(await r.json());
  } catch (err) {
    toast(`Buttons not loaded: ${err.message}`, true);
  }
}

// On a tablet or phone (bridge/remote.py): when the device was removed in the setup window, go back
// to the pairing page. On this PC "whoami" does not exist (404) and nothing happens.
let pairCheck = 0;
function checkPaired() {
  if (Date.now() - pairCheck < 10000) return;
  pairCheck = Date.now();
  fetch("whoami").then((r) => { if (r.status === 401) location.replace("pair.html"); }).catch(() => {});
}

function connect() {
  const es = new EventSource("stream");
  es.addEventListener("full", (e) => {
    const d = JSON.parse(e.data);
    if (build && d.build && d.build !== build) { location.reload(); return; }
    build = d.build || build;
    for (const k of Object.keys(V)) delete V[k];
    Object.assign(V, d.values);
    streamUp = true;
    loadLayout();          // bridge (re)started: fetch the buttons again
    showRecap(V.bridge_recap, false);
    schedule();
  });
  es.addEventListener("diff", (e) => {
    const d = JSON.parse(e.data);
    events(d.values);
    Object.assign(V, d.values);
    if ("bridge_game_actions" in d.values) loadLayout();   // buttons that can now go through the game
    schedule();
  });
  es.onerror = () => {     // EventSource reconnects by itself
    streamUp = false;
    schedule();
    checkPaired();
  };
}

$("#screen").addEventListener("change", (e) => {
  const s = screens.find((x) => x.id === e.target.value);
  if (!s) return;
  store.set("screen", s.id);
  const u = new URL(location.href);
  if (u.searchParams.has("screen")) {
    u.searchParams.delete("screen");
    history.replaceState(null, "", u);
  }
  compose(s);
  schedule();
});

$("#theme").addEventListener("change", (e) => {
  store.set("theme", e.target.value);
  const u = new URL(location.href);
  if (u.searchParams.has("theme")) {
    u.searchParams.delete("theme");
    history.replaceState(null, "", u);
  }
  applyTheme();
  schedule();
});

applyTheme();
setScreens(store.get("screens", null));
if (window.ShipModel) ShipModel.attach($("[data-model]"), $("[data-model-name]"), $("[data-model-hint]"));
auto = store.get("auto", true);
$("#auto").setAttribute("aria-pressed", String(auto));
show(store.get("view", "foot"), false);
connect();
schedule();
