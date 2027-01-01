// SC Cockpit Relay panel: reads the bridge's values (/dash/stream) and sends button presses to /key/<action>.
"use strict";
window.SC_STARTED = true;          // compat.js: this browser runs the panel

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const t = (key, p) => I18N.t(key, p);     // dash/i18n.js
// the shared kit (dash/panel.js): numbers in the panel's language, the building blocks of blocks
const { num, is1, store } = Panel;

const V = {};              // latest value per bridge variable
let streamUp = false;      // connected to the bridge
let view = null;
let auto = true;
let pending = false;
let build = null;          // version of the page files; different after a restart = reload
let editing = false;       // arranging the screen (dash/edit.js): empty columns stay, nothing is pressed
let lastLayout = null;     // the last GET layout
// blocks whose plugin is off (layout.blocks_off, bridge/plugins/: the scan block): on no screen, while
// arranging marked as away
const blocksOff = () => new Set((lastLayout && lastLayout.blocks_off) || []);


// ------------------------------------------------------------------ themes
// The look of the panel: <html data-theme="<id>" data-look="<look>">. A look (theme-<look>.css) is the
// shape of things (plates, keys, lamps); a theme sets its colours and typeface (theme-makers.css), the
// overhead panel is dash.css itself. The default comes from dashboard.yaml (theme: ...), every device
// can pick its own, and ?theme=<id> sets it too. "maker" follows the maker of the ship you sit in
// (sc_ship_maker from the bridge), else the overhead panel.
const THEMES = [
  // id, name, look, group
  ["overhead", "theme.overhead", "panel", "Styles"],
  ["glass", "theme.glass", "glass", "Styles"],
  ["maker", "theme.maker", "", "Styles"],
  ["aegis", "Aegis Dynamics", "tabbed", "Ship makers"],
  ["anvil", "Anvil Aerospace", "glass", "Ship makers"],
  ["aopoa", "Aopoa", "organic", "Ship makers"],
  ["argo", "Argo Astronautics", "panel", "Ship makers"],
  ["banu", "Banu", "organic", "Ship makers"],
  ["cnou", "Consolidated Outland", "soft", "Ship makers"],
  ["crusader", "Crusader Industries", "soft", "Ship makers"],
  ["drake", "Drake Interplanetary", "rugged", "Ship makers"],
  ["drake_classic", "theme.drake_classic", "rugged", "Ship makers"],
  ["esperia", "Esperia", "organic", "Ship makers"],
  ["gatac", "Gatac Manufacture", "organic", "Ship makers"],
  ["greycat", "Greycat Industrial", "panel", "Ship makers"],
  ["kruger", "Kruger Intergalactic", "tabbed", "Ship makers"],
  ["mirai", "Mirai", "soft", "Ship makers"],
  ["mirai_classic", "theme.mirai_classic", "soft", "Ship makers"],
  ["misc", "MISC", "soft", "Ship makers"],
  ["origin", "Origin Jumpworks", "soft", "Ship makers"],
  ["origin_2026", "Origin Jumpworks (2026)", "soft", "Ship makers"],
  ["rsi", "Roberts Space Industries", "panel", "Ship makers"],
  ["rsi_classic", "theme.rsi_classic", "panel", "Ship makers"],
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

// a browser without :is() (compat.js: data-old, smart TVs before about 2022) keeps the panel's own look
const OLD = document.documentElement.hasAttribute("data-old");

function applyTheme() {
  let theme = OLD ? "overhead" : themeChoice();
  if (theme === "maker") theme = shipMaker() || "overhead";
  const look = (THEMES.find(([id]) => id === theme) || [])[2] || "panel";
  const root = document.documentElement;
  if (root.dataset.theme !== theme) root.dataset.theme = theme;
  if (root.dataset.look !== look) root.dataset.look = look;
  const sel = $("#theme");
  if (sel.options.length !== THEMES.length || sel.dataset.lang !== I18N.lang) {
    const groups = new Map();
    for (const [id, name, , group] of THEMES) {
      if (!groups.has(group)) {
        const g = document.createElement("optgroup");
        g.label = t(group === "Styles" ? "theme.group.styles" : "theme.group.makers");
        groups.set(group, g);
      }
      groups.get(group).append(new Option(name.startsWith("theme.") ? t(name) : name, id));
    }
    sel.replaceChildren(...groups.values());
    sel.dataset.lang = I18N.lang;
  }
  if (sel.value !== themeChoice()) sel.value = themeChoice();
  sel.closest(".themepick").hidden = OLD;
}

// ------------------------------------------------------------------ language
// The panel's language: ?lang=<code> in the address, else this device's choice (the Language menu), else
// dashboard.yaml (language: ..., English unless it names another). "auto" is the language the game runs in
// (when the bridge knows it), else the browser's, else English. Texts that come from the game itself (ship
// and item names, places, mission texts) stay as the game sends them; the lamps keep their cockpit abbreviations.
let langDefault = store.get("langDefault", "en");
const langOk = (c) => c === "auto" || c in I18N.LANGS;

function langChoice() {
  const q = new URLSearchParams(location.search).get("lang");
  if (langOk(q)) return q;
  const mine = store.get("lang", "");
  return langOk(mine) ? mine : langOk(langDefault) ? langDefault : "en";
}

function langAuto() {
  const game = String(V.bridge_game_language || "");          // the game's language, when the bridge knows it
  return game in I18N.LANGS ? game : I18N.browser();
}

const langWanted = () => (langChoice() === "auto" ? langAuto() : langChoice());
let langBusy = false;

async function useLanguage() {
  const want = langWanted();
  if (langBusy || (want === I18N.lang && document.documentElement.dataset.langReady)) { langMenu(); return; }
  langBusy = true;
  try {
    await I18N.use(want);
    Panel.numberFormats();
    document.documentElement.dataset.langReady = "1";
    for (const w of $$(".blk")) {
      const view = w.closest(".view");
      if (view) $(".blk-title", w).textContent = blockTitle(view.id.slice("view-".length), w.dataset.wrap);
    }
    applyTheme();
    setScreens(screens);
    eachModule((m) => m.relabel && m.relabel(moduleCtx));
    if (window.PanelEdit) PanelEdit.relabel();
    langMenu();
    schedule();
  } finally {
    langBusy = false;
  }
  if (langWanted() !== I18N.lang) useLanguage();            // changed again while loading
}

function langMenu() {
  const sel = $("#lang");
  if (sel.dataset.lang !== I18N.lang || sel.dataset.auto !== langAuto()) {
    sel.replaceChildren(new Option(`${t("lang.auto")} (${I18N.LANGS[langAuto()]})`, "auto"),
      ...Object.entries(I18N.LANGS).map(([code, name]) => new Option(name, code)));
    sel.dataset.lang = I18N.lang;
    sel.dataset.auto = langAuto();
  }
  if (sel.value !== langChoice()) sel.value = langChoice();
}

// Glass MFD: a speed tape beside the digits, the speed of the last 30 seconds and G against the ship's limit
const trend = [];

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
function blockTitle(vid, name) {
  const own = `block.${name}_${vid}`;                 // readouts and facts differ per view
  return t(I18N.has(own) ? own : `block.${name}`);
}

// a screen from dashboard.yaml keeps its own title; the built-in ones are translated
function screenTitle(s) {
  return I18N.same(`screen.${s.id}`, s.title);
}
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
  $(".blk-title", w).textContent = blockTitle(vid, name);
  w.dataset.holds = name;          // for a module's styles: .blk[data-holds="lamps"] (no :has() in older browsers)
  applyFold(w, `${vid}:${name}`);
  return w;
}

function applyFold(w, key) {
  const shut = folded.has(key);
  w.classList.toggle("folded", shut);
  $(".blk-head", w).setAttribute("aria-expanded", String(!shut));
}

// a block that hides itself (no contract, no shields in a 4.x recording ...) takes its title bar along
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
    const away = !!(block && (block.hidden || block.hasAttribute("data-empty"))) || blocksOff().has(w.dataset.holds);
    w.hidden = away && !editing;          // while arranging every block keeps its place, marked as away
    w.toggleAttribute("data-away", away);
  }
  // a column whose blocks all stepped aside (a ground vehicle without data) gives its room to the others
  for (const section of $$(".view")) {
    const cols = [...section.children].filter((c) => c.classList.contains("col"));
    let changed = false;
    for (const col of cols) {
      const blks = [...col.children].filter((c) => c.classList.contains("blk"));
      const hide = !editing && blks.length > 0 && blks.every((w) => w.hidden);
      if (col.hidden !== hide) { col.hidden = hide; changed = true; }
    }
    if (changed) {
      const shown = cols.filter((c) => !c.hidden);
      section.style.setProperty("--cols", shown.map((c) => `minmax(0, ${c.dataset.w || 1}fr)`).join(" "));
      section.dataset.cols = String(shown.length);
    }
  }
}

// a block's options on this screen (dashboard.yaml: - {block: pips, orient: vertical}) as data-<option>
function setOptions(el, opts) {
  for (const k of el._opts || []) delete el.dataset[k];
  el._opts = Object.keys(opts || {});
  for (const k of el._opts) el.dataset[k] = opts[k];
}

function compose(screen) {
  const key = JSON.stringify(screen) + [...blocksOff()].join(",");
  if (key === screenKey) return;
  screenKey = key;
  for (const section of $$(".view")) {
    const vid = section.id.slice("view-".length);
    const blocks = new Map($$("[data-block]", section).map((el) => [el.dataset.block, el]));
    const own = screen[vid];
    const cols = [];
    const widths = [];
    const off = editing ? new Set() : blocksOff();
    (own || screen.columns).forEach((names, i) => {
      const here = names.filter((n) => blocks.has(n) && !(readonly && n === "switches") && !off.has(n));
      if (!here.length && !editing) return;
      const col = document.createElement("div");
      col.className = "col";
      col.addEventListener("scroll", markMore, { passive: true });
      for (const n of here) {
        const el = blocks.get(n);
        setOptions(el, (screen.options || {})[n]);
        col.append(wrapBlock(vid, n, el));
        blocks.delete(n);
      }
      cols.push(col);
      widths.push((own ? screen[`${vid}_widths`] || [] : screen.widths || [])[i] || 1);
      col.dataset.w = String(widths[widths.length - 1]);
    });
    if (!cols.length && !editing) {
      const col = document.createElement("div");
      col.className = "col";
      const p = document.createElement("p");
      p.className = "empty";
      p.textContent = t(vid === "foot" ? "screen.empty_foot" : "screen.empty_vehicle", { screen: screenTitle(screen) });
      col.append(p);
      cols.push(col);
      widths.push(1);
    }
    const spare = document.createElement("div");
    spare.className = "spare";
    spare.hidden = true;                 // blocks this screen does not use: still updated, not shown
    for (const b of blocks.values()) setOptions(b, null);
    spare.append(...[...blocks.values()].map((b) => b.closest(".blk") || b));
    section.replaceChildren(...cols, spare);
    section.dataset.cols = String(cols.length);
    section.style.setProperty("--cols", widths.map((w) => `minmax(0, ${w}fr)`).join(" "));
  }
  document.body.dataset.screen = screen.id;
  // ?win=<monitor>: one of several panel windows on this PC; Windows finds its window by this mark
  const win = new URLSearchParams(location.search).get("win");
  document.title = (screen.id === "all" ? "SC Cockpit Relay" : `${screenTitle(screen)} – SC Cockpit Relay`) +
    (win ? ` [${win}]` : "");
}

// a screen that only has buttons is of no use where buttons are not allowed
function usable(s) {
  if (!readonly) return true;
  const names = [].concat(...(s.columns || []), ...(s.foot || []), ...(s.vehicle || []));
  return names.some((n) => n !== "switches");
}

function setScreens(list) {
  screens = Array.isArray(list) && list.length ? list : [FALLBACK_SCREEN];
  if (screens.some(usable)) screens = screens.filter(usable);
  const pick = $("#screen");
  pick.replaceChildren(...screens.map((s) => new Option(screenTitle(s), s.id)));
  $("#screenpick").hidden = screens.length < 2;
  const want = wantedScreen();
  const s = screens.find((x) => x.id === want) || screens.find((x) => x.id === "all") || screens[0];
  pick.value = s.id;
  if (!editing) compose(s);
}


const CHECK_MS = 10000;          // a test check's message (plugin checks): you are not looking at the panel then
const TOAST_MAX = 3;             // messages at the same time, one under the other; a fourth takes the oldest's place
// A message at the bottom of the panel, each with its own time. Two that come together (TU03 and GS02 when you go
// to the menu from a turret, 24-12-2026) both show instead of the second covering the first; the same text again
// while it shows only starts its time again.
function toast(text, bad = false, ms = 2600) {
  const box = $("#toasts");
  let el = Array.from(box.children).find((n) => n.textContent === text) || null;
  if (!el) {
    el = document.createElement("p");
    el.className = "toast";
    el.textContent = text;
    box.appendChild(el);
    while (box.children.length > TOAST_MAX) box.firstElementChild.remove();
    void el.offsetWidth;         // laid out first, so it fades in
  }
  el.classList.toggle("bad", bad);
  el.classList.add("show");
  clearTimeout(el.toastTimer);
  el.toastTimer = setTimeout(() => {
    el.classList.remove("show");
    el.toastTimer = setTimeout(() => el.remove(), 250);       // after the fade
  }, ms);
}

// ------------------------------------------------------------------ render
function render() {
  pending = false;
  if (langWanted() !== I18N.lang) useLanguage();
  applyTheme();
  const live = streamUp && is1(V.sc_connected);
  document.body.classList.toggle("stale", !live);

  const link = $("#link");
  const tele = String(V.bridge_telemetry || "");      // what Game.log says while there is no telemetry
  link.dataset.state = !streamUp ? "down" : live ? "live" : tele === "off" ? "down" : "game";
  $("#linkText").textContent = t(!streamUp ? "link.down"
    : live ? (num(V.bridge_game_actions) > 0 ? "link.live_actions" : "link.live")
    : tele === "off" ? "link.off"
    : tele === "running" ? "link.running"
    : "link.waiting");
  $("#link").title = tele === "off" ? t("link.off_title", { build: String(V.bridge_build || "?") }) : "";

  const seated = is1(V.sc_seated);
  const onFoot = is1(V.sc_on_foot);
  const ground = is1(V.sc_ground);
  $("#craft").textContent = seated ? (V.sc_ship_label || V.sc_ship || t(ground ? "top.vehicle" : "top.ship"))
    : t(onFoot ? "top.on_foot" : "top.no_ship");
  const role = V.sc_role ? (I18N.has(`role.${V.sc_role}`) ? t(`role.${V.sc_role}`) : V.sc_role[0].toUpperCase() + V.sc_role.slice(1)) : "";
  // the ROC-DS's mining seat is a turret to the game, so its role is "gunner": mining says more
  const mining = ground && /mining/i.test(String(V.sc_seat_name || ""));
  $("#seat").textContent = seated ? (mining ? t("opmode.mining") : role) : "";
  const master = $("#master");
  master.hidden = !(seated && V.sc_master_mode && !ground);
  master.textContent = V.sc_master_mode || "";
  const op = $("#opmode");
  const opMode = V.sc_op_mode && V.sc_op_mode !== "none" ? String(V.sc_op_mode) : "";
  op.hidden = !(seated && opMode);
  op.textContent = !opMode ? "" : I18N.has(`opmode.${opMode}`) ? t(`opmode.${opMode}`) : opMode[0].toUpperCase() + opMode.slice(1);

  if (auto && !editing) {
    const want = onFoot ? "foot" : seated ? "vehicle" : null;
    if (want && want !== view) show(want, false);
  }

  applyOnly();
  applyNoData();
  eachModule((m) => m.update(V, moduleCtx));        // every block (dash/mod-*.js)
  eachModule((m) => m.after && m.after(V, moduleCtx));
  renderTop();
  syncWraps();
  markMore();
}

// One view for every vehicle: parts that only fit a ship or only a ground vehicle come and go.
function applyOnly() {
  const ground = is1(V.sc_ground);
  for (const el of $$("[data-only]")) el.hidden = el.dataset.only === "ground" ? !ground : ground;
}

// Star Citizen 4.x sent no data for wheeled ground vehicles, only the seat (sc_no_vehicle_data): the blocks that
// would only show dashes (a module with needsData) step aside, and the readouts say why. The buttons stay.
function applyNoData() {
  const none = is1(V.sc_seated) && is1(V.sc_ground) && is1(V.sc_no_vehicle_data);
  eachModule((m) => {
    if (!m.needsData) return;
    for (const el of $$(`#view-vehicle [data-block="${m.name}"]`)) el.toggleAttribute("data-empty", none);
  });
}

// ------------------------------------------------------------------ 5.0 and later only
function renderTop() {
  const seated = is1(V.sc_seated);

  // location: the system first, the place you are last (PTU 18-12-2026): the last name large, the rest small
  const parts = String(V.sc_location || "").split(" › ").filter(Boolean);
  $("#place").hidden = !parts.length;
  $("#placeName").textContent = parts.length ? parts[parts.length - 1] : "";
  $("#placeSub").textContent = [parts.slice(0, -1).join(" › "), V.sc_jurisdiction].filter(Boolean).join(", ");
  $("#armistice").hidden = !is1(V.sc_armistice);
  const cs = num(V.sc_crime_stat) || 0;
  $("#crime").hidden = cs <= 0;
  $("#crime").textContent = t("top.crimestat", { n: cs });
  $("#menuOpen").hidden = !is1(V.sc_menu_open);      // a game menu is open (5.0): keys go there, not to the ship

  renderPerf();
}
setInterval(() => { if (perfPending()) schedule(); }, 1000);

// ------------------------------------------------------------------ performance: one warning in the top bar
// FPS, server FPS, ping and VRAM (5.0) are only shown when one of them is poor for a few seconds, and
// stay until it has been fine for a few seconds, so a short dip does not make the bar flicker.
const PERF = [
  { key: "fps", read: () => num(V.sc_fps), poor: (v) => v > 0 && v < 25, bad: (v) => v < 15,
    text: (v) => t("perf.fps", { v }) },
  { key: "server", read: () => num(V.sc_server_fps), poor: (v) => v > 0 && v < 10, bad: (v) => v < 5,
    text: (v) => t("perf.server", { v }) },
  { key: "ping", read: () => num(V.sc_ping), poor: (v) => v > 200, bad: (v) => v > 350,
    text: (v) => t("perf.ping", { v }) },
  { key: "vram", read: () => { const u = num(V.sc_vram_used), b = num(V.sc_vram_budget); return u && b ? u / b : null; },
    poor: (v) => v > 0.9, bad: (v) => v > 0.97, text: (v) => t("perf.vram", { v: v * 100 }) },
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

// ------------------------------------------------------------------ buttons
// dashboard.yaml (GET layout): the buttons (the switches module), language, theme and screens
function applyLayout(layout) {
  lastLayout = layout;
  eachModule((m) => m.layout && m.layout(layout, moduleCtx));
  if (langOk(layout.language) && layout.language !== langDefault) {
    langDefault = layout.language;
    store.set("langDefault", langDefault);
    useLanguage();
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
  const problem = (layout.problems || [])[0];
  if (problem) toast(/^[\w.-]+\.yaml:/.test(problem) ? problem : `dashboard.yaml: ${problem}`, true);
  if (window.PanelEdit) PanelEdit.layoutChanged(layout);
  applyOnly();
  schedule();
}

// POST /key/<action>, as Companion does; el flashes and shows when it did not get through.
async function sendAction(action, label, el) {
  if (editing) return;                    // arranging: the buttons are pictures
  if (el) {
    el.classList.add("flash");
    setTimeout(() => el.classList.remove("flash"), 180);
  }
  try {
    const r = await fetch(`../key/${encodeURIComponent(action)}`, { method: "POST" });
    if (!r.ok) throw new Error((await r.text()) || `error ${r.status}`);
    if (el) el.classList.remove("failed");
  } catch (err) {
    if (el) {
      el.classList.add("failed");
      setTimeout(() => el.classList.remove("failed"), 2000);
    }
    toast(t("btn.not_sent", { label, error: err.message }), true);
  }
}

// ------------------------------------------------------------------ modules (dash/modules.js, dash/mod-*.js)
const moduleCtx = {
  t,
  get readonly() { return readonly; },
  press(action, label, el) {                     // a key of a module: not on a view-only device
    if (readonly) {
      toast(t("btn.view_only"), true);
      return;
    }
    sendAction(action, label, el);
  },
  send: sendAction,                               // for a module that checks view-only itself
  toast,
  schedule: () => schedule(),
  view: (el) => (el.closest(".view") || { id: "view-" }).id.slice("view-".length),   // foot or vehicle
};

function eachModule(fn) {
  for (const m of window.PanelModules ? PanelModules.list : []) {
    try {
      fn(m);
    } catch (err) {
      console.error(`module ${m.name}:`, err);       // one module must not stop the panel
    }
  }
}

function mountModules() {
  eachModule((m) => {
    for (const el of $$(`[data-block="${m.name}"]`)) if (m.mount) m.mount(el, moduleCtx);
  });
}

// ------------------------------------------------------------------ choosing the view
function show(id, byHand) {
  if (id === "flight" || id === "ground") id = "vehicle";      // names of older versions
  if (!$(`#view-${id}`)) id = "foot";
  view = id;
  for (const s of $$(".view")) s.classList.toggle("on", s.id === `view-${id}`);
  for (const b of $$("#views [data-view]")) b.setAttribute("aria-current", String(b.dataset.view === id));
  if (byHand && !editing) {
    auto = false;
    $("#auto").setAttribute("aria-pressed", "false");
    store.set("auto", false);
  }
  store.set("view", id);
  if (window.PanelEdit) PanelEdit.viewChanged(id);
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
  if (diff.bridge_check && diff.bridge_check.code) checkMessage(diff.bridge_check);
  if (diff.bridge_collision && diff.bridge_collision.text) {     // bridge/collision.py
    toast(diff.bridge_collision.m ? I18N.msg(diff.bridge_collision.m) : diff.bridge_collision.text,
      diff.bridge_collision.kind !== "bump");
    document.body.classList.add("hit");
    clearTimeout(hitTimer);
    hitTimer = setTimeout(() => document.body.classList.remove("hit"), 600);
  }
}

// A test check (plugin checks, docs/log-codes.md): its code, OK or FAIL and what happened, in your language.
// The parts of a ground vehicle's data come as a list of names, each translated here.
function checkMessage(c) {
  const m = c.m && typeof c.m === "object" ? c.m : null;
  const p = Object.assign({}, m && m.p ? m.p : {});
  const parts = (list) => list.map((x) => t(`chk.part.${x}`)).join(", ");
  if (Array.isArray(c.seen)) p.seen = parts(c.seen) || "—";
  if (Array.isArray(c.missing)) p.missing = parts(c.missing);
  const text = m ? t(m.k, p) : c.text;
  toast(`${c.code} ${c.ok ? "OK" : "FAIL"} · ${text || c.text || ""}`, !c.ok, CHECK_MS);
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
  const m = r.msg || {};                              // messages (bridge/recap.py); older recaps only have English
  $("#recapKind").textContent = t(dead ? "recap.died" : "recap.down");
  $("#recap").dataset.kind = r.kind;
  $("#recapTitle").textContent = m.cause ? I18N.msg(m.cause) : r.cause || t("recap.cause.unknown");
  $("#recapDetail").textContent = m.detail ? I18N.msg(m.detail) : r.detail || "";
  const when = new Date(r.at).toLocaleTimeString(I18N.locale, { hour: "2-digit", minute: "2-digit" });
  $("#recapWhere").textContent = [r.vehicle ? t("recap.in", { vehicle: String(r.vehicle).replace(/_/g, " ") }) : "",
    r.where ? t("recap.at", { where: r.where }) : "", when].filter(Boolean).join(", ");
  const stats = $("#recapStats");
  const rows = m.stats ? m.stats.map(([k, v]) => [I18N.msg(k), I18N.msg(v)]) : r.stats || [];
  stats.replaceChildren(...rows.map(([k, v]) => {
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
    time.textContent = e.dt < -0.5 ? t("recap.seconds", { s: Math.round(e.dt) }) : t("recap.now");
    const span = document.createElement("span");
    span.textContent = e.m ? I18N.msg(e.m) : e.text;
    li.className = e.level || "";
    li.append(time, span);
    return li;
  }));
  $("#recapLineBox").hidden = !line.children.length;
  $("#recapAfter").textContent = m.after ? I18N.msg(m.after) : r.after || (dead ? "" : t("recap.waiting"));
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
    applyLayout(await r.json());
  } catch (err) {
    toast(t("btn.not_loaded", { error: err.message }), true);
  }
}

// On another screen (bridge/remote.py): "whoami" says whether this device may press buttons (else
// view only: no buttons, no screens with only buttons); when the device was removed in the setup
// window it goes back to the pairing page. On this PC "whoami" says "local": buttons, nothing to check.
let readonly = false;
let pairCheck = 0;
let remoteDevice = false;

function whoami() {
  pairCheck = Date.now();
  return fetch("whoami").then((r) => {
    if (r.status === 401) location.replace("pair.html");
    return r.ok ? r.json() : null;
  }).then((d) => {
    if (!d) return;
    remoteDevice = d.kind !== "local";
    const ro = d.buttons === false;
    $("#viewonly").hidden = !ro;
    if (ro === readonly) return;
    readonly = ro;
    if (window.PanelEdit) PanelEdit.access();
    document.documentElement.toggleAttribute("data-readonly", ro);
    screenKey = "";
    setScreens(store.get("screens", null));
    schedule();
  }).catch(() => {});
}

function checkPaired() {
  if (Date.now() - pairCheck >= 10000) whoami();
}
setInterval(() => { if (remoteDevice) whoami(); }, 30000);     // buttons allowed or taken away meanwhile

// ------------------------------------------------------------------ a TV: the remote control, screens in turn
// Left/right (also channel up/down, page up/down, fast forward/rewind): the previous or next screen.
// 1–9: that screen. 0: on foot, vehicle, automatic in turn. Up/down: scroll. Red or C: screens in turn
// (every CYCLE_S seconds, or ?cycle=<s>). Works on any device; the buttons show on a TV (data-tv).
// Some TV browsers move a pointer with the arrow keys: an arrow that moved the pointer does nothing more.
const TV = document.documentElement.hasAttribute("data-tv");
const CYCLE_S = 20;
let cycleTimer = 0;
let hintTimer = 0;
let idleTimer = 0;

function currentScreen() {
  return screens.find((x) => x.id === $("#screen").value) || screens[0];
}

function hint(text, sub) {
  const h = $("#tvhint");
  h.replaceChildren(...(sub ? [Object.assign(document.createElement("small"), { textContent: sub })] : []), text);
  h.classList.add("show");
  clearTimeout(hintTimer);
  hintTimer = setTimeout(() => h.classList.remove("show"), 1600);
}

function goScreen(i) {
  if (screens.length < 2 || editing) return;
  const s = screens[((i % screens.length) + screens.length) % screens.length];
  $("#screen").value = s.id;
  store.set("screen", s.id);
  compose(s);
  schedule();
  hint(screenTitle(s), `${screens.indexOf(s) + 1}/${screens.length}`);
}

function stepScreen(d) {
  goScreen(screens.indexOf(currentScreen()) + d);
}

function cycleSeconds() {
  const q = Number(new URLSearchParams(location.search).get("cycle"));
  if (q >= 0 && new URLSearchParams(location.search).has("cycle")) store.set("cycle", Math.min(3600, q));
  return Number(store.get("cycle", 0)) || 0;
}

function setCycle(seconds) {
  store.set("cycle", seconds);
  clearInterval(cycleTimer);
  cycleTimer = seconds > 0 ? setInterval(() => stepScreen(1), Math.max(5, seconds) * 1000) : 0;
  $("#tvCycle").setAttribute("aria-pressed", String(seconds > 0));
  $("#tvCycle").title = seconds > 0 ? t("tv.cycle_on", { s: Math.max(5, seconds) }) : t("tv.cycle_off");
}

function toggleCycle() {
  const on = !(Number(store.get("cycle", 0)) > 0);
  setCycle(on ? CYCLE_S : 0);
  hint(on ? t("tv.cycle_on", { s: CYCLE_S }) : t("tv.cycle_off"));
}

function nextView() {
  const order = ["foot", "vehicle", "auto"];
  const now = auto ? "auto" : view;
  const next = order[(order.indexOf(now) + 1) % order.length];
  if (next === "auto") {
    auto = true;
    $("#auto").setAttribute("aria-pressed", "true");
    store.set("auto", true);
    schedule();
  } else {
    show(next, true);
  }
  hint(t(next === "auto" ? "view.auto" : `view.${next}`));
}

function scrollBy(dy) {
  const v = $(".view.on");
  if (!v) return;
  const cols = $$(".col", v).filter((c) => c.scrollHeight > c.clientHeight);
  for (const el of cols.length ? cols : [v]) el.scrollBy({ top: dy * el.clientHeight * 0.6, behavior: "smooth" });
}

const KEYS = {
  prev: ["ArrowLeft", "PageDown", "ChannelDown", "MediaRewind", "MediaTrackPrevious", 37, 34, 428, 412],
  next: ["ArrowRight", "PageUp", "ChannelUp", "MediaFastForward", "MediaTrackNext", 39, 33, 427, 417],
  up: ["ArrowUp", 38], down: ["ArrowDown", 40],
  view: ["0", 48], cycle: ["ColorF0Red", "c", "C", 403],
};
let arrowTimer = 0;
function arrow(fn) {                     // wait a moment: a pointer that moves cancels it
  clearTimeout(arrowTimer);
  arrowTimer = TV ? setTimeout(fn, 180) : (fn(), 0);
}
addEventListener("mousemove", () => clearTimeout(arrowTimer), { passive: true });
addEventListener("keydown", (e) => {
  if (editing) return;                    // arranging: the keys are dash/edit.js's
  const tag = (document.activeElement && document.activeElement.tagName) || "";
  if (/^(SELECT|INPUT|TEXTAREA)$/.test(tag) || e.altKey || e.ctrlKey || e.metaKey) return;
  const is = (what) => KEYS[what].includes(e.key) || KEYS[what].includes(e.keyCode);
  let done = true;
  if (is("prev")) arrow(() => stepScreen(-1));
  else if (is("next")) arrow(() => stepScreen(1));
  else if (is("up")) arrow(() => scrollBy(-1));
  else if (is("down")) arrow(() => scrollBy(1));
  else if (/^[1-9]$/.test(e.key)) goScreen(Number(e.key) - 1);
  else if (is("view")) nextView();
  else if (is("cycle")) toggleCycle();
  else done = false;
  const isArrow = ["prev", "next", "up", "down"].some(is);
  if (done && !(TV && isArrow)) e.preventDefault();        // on a TV the arrows may also move its pointer
});
$("#tvPrev").addEventListener("click", () => stepScreen(-1));
$("#tvNext").addEventListener("click", () => stepScreen(1));
$("#tvCycle").addEventListener("click", toggleCycle);

// on a TV the pointer (Samsung, LG) hides while it is not moved
if (TV) {
  addEventListener("mousemove", () => {
    document.documentElement.removeAttribute("data-idle");
    clearTimeout(idleTimer);
    idleTimer = setTimeout(() => document.documentElement.setAttribute("data-idle", ""), 3000);
  }, { passive: true });
  document.documentElement.setAttribute("data-idle", "");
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
    if ("bridge_layout" in d.values) loadLayout();         // screens arranged on this or another device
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

$("#lang").addEventListener("change", (e) => {
  store.set("lang", e.target.value);
  const u = new URL(location.href);
  if (u.searchParams.has("lang")) {
    u.searchParams.delete("lang");
    history.replaceState(null, "", u);
  }
  useLanguage();
});

// ------------------------------------------------------------------ for arranging (dash/edit.js)
// What the edit mode may use of the shell; it keeps its own draft and composes it like a screen.
const PLACES = {                        // the blocks a view has a place for, in the order of index.html
  foot: $$("#view-foot [data-block]").map((el) => el.dataset.block),
  vehicle: $$("#view-vehicle [data-block]").map((el) => el.dataset.block),
};
const PanelShell = {
  get editing() { return editing; },
  get readonly() { return readonly; },
  get layout() { return lastLayout; },
  get view() { return view; },
  setEditing(on) {
    editing = !!on;
    document.body.toggleAttribute("data-editing", editing);
    $("#screen").disabled = editing;
    screenKey = "";
    if (!editing) compose(currentScreen());
    schedule();
  },
  compose(screen) {                     // a draft: again, also when nothing changed
    screenKey = "";
    compose(screen);
    schedule();
  },
  current: () => currentScreen(),
  show: (id) => show(id, true),
  remember(id) {                        // the screen to show after the next layout (also over ?screen=)
    store.set("screen", id);
    const u = new URL(location.href);
    if (u.searchParams.has("screen")) {
      u.searchParams.delete("screen");
      history.replaceState(null, "", u);
    }
  },
  places: (vid) => (PLACES[vid] || []).slice(),                                  // every block of a view
  blocks: (vid) => (PLACES[vid] || []).filter((n) => !blocksOff().has(n)),     // the ones you can add
  reload: () => loadLayout(),
  toast: (text, bad) => toast(text, bad),
  blockTitle: (vid, name) => blockTitle(vid, name),
  screenTitle: (s) => screenTitle(s),
};
window.PanelShell = PanelShell;

// start: the texts first (English stays in the page until the language file is there), then the rest
I18N.use(langWanted()).finally(() => {
  Panel.numberFormats();
  document.documentElement.dataset.langReady = "1";
  langMenu();
  applyTheme();
  mountModules();
  setScreens(store.get("screens", null));
  auto = store.get("auto", true);
  $("#auto").setAttribute("aria-pressed", String(auto));
  show(store.get("view", "foot"), false);
  setCycle(cycleSeconds());
  whoami();
  connect();
  schedule();
});
