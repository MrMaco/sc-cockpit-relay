// SC Cockpit Relay missions: what Star Citizen's missions pay, above all blueprints, and the blueprints you
// have. A page of the plugin missions (bridge/plugins/processors/missions/), served by the setup (bridge/setup.py,
// /missions) only while that plugin is on; its API is the plugin's window.py. The missions come from your
// own game files (python -m bridge.scdata → cache/sc/missions.json, data.py); the blueprints you have from
// Game.log and logbackups/ and what you tick here (cache/blueprints.json, owned.py). The tab "This session"
// shows the contracts of the game session's Game.log (window.py: session): open, completed, failed …, with
// what each pays and your chance of a new blueprint.
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const TOKEN = document.querySelector('meta[name="setup-token"]').content;
const t = (key, p) => I18N.t(key, p);
const PAGE = 150;
const OWNED_EVERY_MS = 20000;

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
  const n = $("#toast");
  n.textContent = msg;
  n.classList.toggle("bad", bad);
  n.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => n.classList.remove("show"), bad ? 7000 : 4000);
}

const fold = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "")
  .replace(/["“”„']/g, "").toLowerCase();
const pct = (p) => {
  const v = p * 100;
  return `${v >= 10 || v === 0 ? Math.round(v) : v >= 1 ? v.toFixed(1) : v.toFixed(2)} %`;
};
const day = (iso) => {
  const d = new Date(iso);
  return isNaN(d) ? "" : d.toLocaleDateString(I18N.locale, { day: "numeric", month: "short", year: "numeric" });
};

// ------------------------------------------------------------------ state
const S = {
  channel: new URLSearchParams(location.search).get("channel") || "",
  view: "bp",                 // now: this session's contracts, bp: blueprints, ms: missions, it: items, rep: reputation
  item: null,                 // the Missions tab shows only the missions that give this item (from the tab Items)
  items: null,                // the answer of /api/missions/items: what your contracts gave, what you hold
  session: null,              // the answer of /api/missions/session
  byContract: new Map(),      // contract id -> the row (group) it is in
  sel: null,                  // {kind: "bp" | "ms", id}
  shown: PAGE,
  systems: new Set(),
  data: null,                 // the answer of /api/missions
  owned: {},
  groups: [],                 // missions with the same title, giver and pay, as one row
  byBp: new Map(),            // blueprint -> [{group, chance}]
  offByBp: new Map(),         // the same for the missions the game has switched off (shown only when asked)
};

// ------------------------------------------------------------------ the data, made ready once
// Missions with the same title, giver and pay as one row (group); per blueprint the rows that give it, with the
// chance per row. idPrefix keeps the ids of the switched-off rows apart from the others.
function groupMissions(contracts, pools, blueprints, idPrefix) {
  const groups = new Map();
  for (const c of contracts) {
    const pools = c.blueprints.map((b) => `${b.pool}:${b.chance}`).sort().join(",");
    const items = c.items.map((i) => `${i.amount}×${i.name}`).join(",");
    const key = [c.faction, c.title, c.tab, c.type, pools, items, c.auec || ""].join("|");
    let g = groups.get(key);
    if (!g) {
      g = { id: idPrefix + String(groups.size), title: c.title, faction: c.faction, tab: c.tab || t("ms.other"), type: c.type,
            pools: c.blueprints, items: c.items, auec: c.auec, rep: c.rep, contracts: [], where: [], systems: new Set(),
            difficulties: [], event: false, min: null, max: null };
      groups.set(key, g);
    }
    g.contracts.push(c);
    for (const w of c.where) if (!g.where.includes(w)) g.where.push(w);
    for (const s of c.systems) g.systems.add(s);
    if (c.difficulty && !g.difficulties.includes(c.difficulty)) g.difficulties.push(c.difficulty);
    g.event = g.event || c.event;
    if (c.min && (!g.min || (c.min.rep ?? 0) < (g.min.rep ?? 0))) g.min = c.min;
    if (c.max && (!g.max || (c.max.rep ?? 0) > (g.max.rep ?? 0))) g.max = c.max;
  }
  const list = [...groups.values()];
  const byBp = new Map();
  for (const g of list) {
    const miss = new Map();                       // blueprint -> chance of not getting it from this mission
    g.bps = [];
    for (const p of g.pools) {
      const entries = pools[p.pool] || [];
      const total = entries.reduce((a, [, w]) => a + w, 0) || 1;
      for (const [bp, w] of entries) {
        miss.set(bp, (miss.get(bp) ?? 1) * (1 - p.chance * w / total));
        if (!g.bps.includes(bp)) g.bps.push(bp);
      }
    }
    for (const [bp, m] of miss) {
      if (!byBp.has(bp)) byBp.set(bp, []);
      byBp.get(bp).push({ group: g, chance: 1 - m });
    }
    g.text = fold([g.title, g.faction, g.tab, g.type, g.where.join(" "), g.items.map((i) => i.name).join(" "),
      g.bps.map((b) => (blueprints[b] || {}).name).join(" ")].join(" "));
  }
  return { list, byBp };
}

function prepare(d) {
  const live = groupMissions(d.contracts, d.pools, d.blueprints, "");
  S.groups = live.list;
  S.byBp = live.byBp;
  S.byContract = new Map();
  for (const g of S.groups) for (const c of g.contracts) S.byContract.set(c.id, g);
  // not for release in this build (missions.json off_contracts): never counted, only shown when asked
  const off = groupMissions(d.off_contracts || [], Object.assign({}, d.pools, d.off_pools || {}), d.blueprints, "off");
  for (const g of off.list) g.off = true;
  S.offByBp = off.byBp;
  for (const [rec, b] of Object.entries(d.blueprints)) b.text = fold(`${b.name} ${b.kind} ${b.type} ${rec}`);
}

const has = (bp) => !!S.owned[bp];
const kindName = (k) => (t(`ms.k.${k}`) === `ms.k.${k}` ? k : t(`ms.k.${k}`));
const missingIn = (g) => g.bps.filter((b) => !has(b)).length;
const inSystems = (g) => !S.systems.size || [...g.systems].some((s) => S.systems.has(s)) || !g.systems.size;

// ------------------------------------------------------------------ loading
async function load() {
  const d = await api(`/api/missions?channel=${encodeURIComponent(S.channel)}`);
  const first = !S.data;
  if (first) {
    const q = new URLSearchParams(location.search).get("lang");
    await I18N.use(q in I18N.LANGS ? q : d.language in I18N.LANGS ? d.language : I18N.browser());
  }
  S.channel = d.channel;
  renderChannels(d.channels || []);
  if (!d.exists) {
    S.data = null;
    $("#main").hidden = true;
    showNotice(t("ms.no_data", { channel: d.channel }), true);
    renderOwnedLamp();
    return;
  }
  $("#notice").hidden = true;
  $("#main").hidden = false;
  S.data = d;
  S.owned = d.owned || {};
  prepare(d);
  $("#made").textContent = t("ms.made", { date: d.made || "?", build: d.build || d.channel });
  fillFilters();
  renderOwnedLamp();
  renderList();
  if (S.sel) renderDetail();
  loadSession();
  if (d.scan && d.scan.new && !first) toast(t("ms.found_new", { n: d.scan.new }));
  if (d.unknown && d.unknown.length) console.info("Blueprints in your logs that this game version does not have:", d.unknown);
}

// ------------------------------------------------------------------ this session (Game.log)
async function loadSession(quiet = true) {
  if (!S.data || document.hidden) return;
  try {
    const d = await api(`/api/missions/session?channel=${encodeURIComponent(S.channel)}`);
    const before = JSON.stringify(S.session);
    S.session = d;
    if (S.view === "now" && JSON.stringify(d) !== before) {
      renderList();
      if (S.sel && S.sel.kind === "now") renderDetail();
    }
  } catch (err) {
    if (!quiet) toast(err.message, true);
  }
}

// What a contract of the log can give: its rows (a title can fit several contracts), the blueprints of them
// all, the ones not yours yet, and the best chance (0-1) that completing it gives you one of those.
function gives(c) {
  const groups = [...new Set((c.ids || []).map((id) => S.byContract.get(id)).filter(Boolean))];
  const bps = [...new Set(groups.flatMap((g) => g.bps))];
  let best = 0;
  for (const id of c.ids || []) {
    const con = (S.byContract.get(id) || { contracts: [] }).contracts.find((x) => x.id === id);
    if (!con) continue;
    let none = 1;
    for (const p of con.blueprints) {
      const entries = S.data.pools[p.pool] || [];
      const total = entries.reduce((a, [, w]) => a + w, 0) || 1;
      const missing = entries.filter(([b]) => !has(b)).reduce((a, [, w]) => a + w, 0);
      none *= 1 - p.chance * missing / total;
    }
    best = Math.max(best, 1 - none);
  }
  return { groups, bps, miss: bps.filter((b) => !has(b)).length, chance: best };
}

const clock = (iso) => {
  const d = new Date(iso);
  return isNaN(d) ? "" : d.toLocaleTimeString(I18N.locale, { hour: "2-digit", minute: "2-digit" });
};
const STATE_ORDER = { open: 0, completed: 1, failed: 2, withdrawn: 2, abandoned: 2, ended: 2 };

function nowRows() {
  const q = fold($("#search").value.trim());
  const rows = [];
  ((S.session || {}).contracts || []).forEach((c, i) => {
    const gv = gives(c);
    const g = gv.groups[0];
    if (q && !q.split(/\s+/).every((w) => fold(`${c.title} ${g ? g.text : ""}`).includes(w))) return;
    rows.push({ c, i, gv, g });
  });
  rows.sort((a, z) => (STATE_ORDER[a.c.state] - STATE_ORDER[z.c.state]) || (a.i - z.i));
  return rows;
}

function nowRow({ c, i, gv, g }) {
  const sel = S.sel && S.sel.kind === "now" && S.sel.id === String(i);
  const when = c.ended ? t(`ms.now.state.${c.state}`) + " " + clock(c.ended)
    : c.accepted ? t("ms.now.since", { time: clock(c.accepted) }) : t(`ms.now.state.${c.state}`);
  const sub = [g ? g.faction : t("ms.now.unknown_short"), when].filter(Boolean).join(" · ");
  const pay = g ? (g.auec ? t("ms.pay.auec", { n: g.auec }) : (g.rep || []).length ? t("ms.pay.rep", { n: g.rep[0].amount, faction: g.rep[0].faction || g.faction }) : "") : "";
  return el("li", { role: "option", "aria-selected": String(!!sel) },
    el("button", { type: "button", class: `row now-${c.state}`, onclick: () => select("now", String(i)) },
      el("i", { class: "bplamp", "data-s": c.state === "open" ? "on" : c.state === "completed" ? "start" : "off", "aria-hidden": "true" }),
      el("span", { class: "name" }, el("b", { text: c.title }), el("small", { text: sub })),
      el("span", { class: "side" },
        gv.bps.length ? el("b", { text: t("ms.new_of", { n: gv.miss, all: gv.bps.length }) }) : el("b", { text: "—" }),
        el("small", { text: gv.miss ? t("ms.now.chance", { p: pct(gv.chance) }) : pay }))));
}

function nowDetail(c) {
  const gv = gives(c);
  const state = c.ended ? `${t(`ms.now.state.${c.state}`)} ${clock(c.ended)}` : t(`ms.now.state.${c.state}`);
  const head = [
    el("p", { class: `nowstate now-${c.state}` }, el("b", { text: state }),
      c.accepted ? el("small", { text: " · " + t("ms.now.accepted", { time: clock(c.accepted) }) }) : null),
  ];
  if (c.got && c.got.length) head.push(el("p", { class: "small got", text: t("ms.now.got", { names: c.got.join(", ") }) }));
  if (gv.miss) head.push(el("p", { class: "small", text: t("ms.now.chance_long", { p: pct(gv.chance), n: gv.miss, all: gv.bps.length }) }));
  if (!gv.groups.length) {
    return [el("div", { class: "dhead" }, el("div", {}, el("h2", { text: c.title }))), ...head,
      el("p", { class: "small", text: t("ms.now.unknown") })];
  }
  const out = msDetail(gv.groups[0]);
  out.splice(1, 0, ...head);
  if (gv.groups.length > 1) out.splice(1 + head.length, 0, el("p", { class: "small", text: t("ms.now.fits", { n: gv.groups.length }) }));
  return out;
}

async function refreshOwned() {
  if (!S.data || document.hidden) return;
  try {
    const d = await api(`/api/missions/owned?channel=${encodeURIComponent(S.channel)}`);
    const before = new Set(Object.keys(S.owned));
    S.owned = d.owned || {};
    const fresh = Object.keys(S.owned).filter((b) => !before.has(b));
    if (fresh.length) {
      const names = fresh.map((b) => (S.data.blueprints[b] || {}).name || b);
      toast(t("ms.new_bp", { names: names.join(", ") }));
      renderOwnedLamp();
      renderList();
      renderDetail();
    }
  } catch { /* the setup stopped: nothing more to do */ }
}

function showNotice(text, canRead) {
  $("#noticeText").textContent = text;
  $("#readGame").hidden = !canRead;
  $("#notice").hidden = false;
}

// Read the game files (gamedata.js): the notice's key when there is no game data, and the key at the top
async function readGame() {
  const btn = $("#readGame");
  btn.disabled = true;
  try {
    showNotice(t("ms.reading"), false);
    await GameFiles.read(S.channel);
    await load();
    toast(t("gd.read_done"));
  } catch (err) {
    showNotice(err.message, true);
  } finally {
    btn.disabled = false;
  }
}

// ------------------------------------------------------------------ strip and filters
function renderChannels(chans) {
  const box = $("#chans");
  box.replaceChildren(...chans.map((ch) => el("button", {
    type: "button", class: "chan", "aria-pressed": String(ch === S.channel),
    onclick: () => { if (ch !== S.channel) { S.channel = ch; S.sel = null; load().catch((e) => toast(e.message, true)); } },
  }, el("b", { text: ch }))));
  box.hidden = chans.length < 2;
}

function renderOwnedLamp() {
  const lamp = $("#annOwned");
  if (!S.data) { lamp.dataset.s = "off"; $("#annOwnedText").textContent = "—"; return; }
  const all = Object.keys(S.data.blueprints).length;
  const mine = Object.keys(S.owned).filter((b) => b in S.data.blueprints).length;
  lamp.dataset.s = mine ? "on" : "off";
  $("#annOwnedText").textContent = t("ms.owned_of", { n: mine, all });
}

function fillFilters() {
  const kinds = [...new Set(Object.values(S.data.blueprints).map((b) => b.kind))].sort();
  const kindSel = $("#kind");
  const keepKind = kindSel.value;
  kindSel.replaceChildren(el("option", { value: "", text: t("ms.all_kinds") }),
    ...kinds.map((k) => el("option", { value: k, text: kindName(k) })));
  kindSel.value = kinds.includes(keepKind) ? keepKind : "";
  const tabs = [...new Set(S.groups.map((g) => g.tab))].sort();
  const tabSel = $("#mtab");
  const keepTab = tabSel.value;
  tabSel.replaceChildren(el("option", { value: "", text: t("ms.all_types") }),
    ...tabs.map((x) => el("option", { value: x, text: x })));
  tabSel.value = tabs.includes(keepTab) ? keepTab : "";
  const systems = [...new Set(S.groups.flatMap((g) => [...g.systems]))].sort();
  for (const s of [...S.systems]) if (!systems.includes(s)) S.systems.delete(s);
  $("#systems").replaceChildren(...systems.map((s) => el("button", {
    type: "button", class: "chip", "aria-pressed": String(S.systems.has(s)), text: s,
    onclick: (e) => {
      if (S.systems.has(s)) S.systems.delete(s); else S.systems.add(s);
      e.currentTarget.setAttribute("aria-pressed", String(S.systems.has(s)));
      S.shown = PAGE;
      renderList();
    },
  })));
}

function setView(v, item) {
  S.view = v;
  S.shown = PAGE;
  S.item = v === "ms" && item ? item : null;
  $("#tabNow").setAttribute("aria-selected", String(v === "now"));
  $("#tabBp").setAttribute("aria-selected", String(v === "bp"));
  $("#tabMs").setAttribute("aria-selected", String(v === "ms"));
  $("#tabIt").setAttribute("aria-selected", String(v === "it"));
  $("#tabRep").setAttribute("aria-selected", String(v === "rep"));
  $("#kind").hidden = v !== "bp";
  $("#fromMissionsWrap").hidden = v !== "bp";
  $("#withOffWrap").hidden = v !== "bp";
  $("#mtab").hidden = v !== "ms";
  $("#withBpWrap").hidden = v !== "ms" || !!S.item;
  $("#can").hidden = v !== "ms";
  $("#have").hidden = v === "rep" || v === "now" || v === "it" || !!S.item;
  $("#systems").hidden = v === "rep" || v === "now" || v === "it";
  $("#itemFilter").hidden = !S.item;
  if (S.item) $("#itemFilterText").textContent = t("ms.it.only", { item: S.item });
  if (v === "now") loadSession(false);
  if (v === "it") loadItems();
  renderList();
}

// ------------------------------------------------------------------ items as a reward (missions/items.py)
// The items the missions give, from the missions on the page (no ships, no groups: Wikelo's bundles are on the
// Wikelo page); what your contracts gave and what you hold come from /api/missions/items (MS01 in setup.log).
const isShip = (i) => String(i.kind || "").toUpperCase().indexOf("NOITEM") === 0;
const plainItems = (g) => g.items.filter((i) => i.kind !== "one of" && !isShip(i));

async function loadItems() {
  try {
    S.items = await api(`/api/missions/items?channel=${encodeURIComponent(S.channel)}`);
  } catch (err) {
    S.items = null;
    toast(err.message, true);
  }
  if (S.view === "it") renderList();
}

function itRows() {
  const q = fold($("#search").value.trim());
  const by = new Map();
  for (const g of S.groups) {
    for (const i of plainItems(g)) {
      let r = by.get(i.name);
      if (!r) {
        r = { name: i.name, kind: i.kind, n: 0, lo: i.amount, hi: i.amount };
        by.set(i.name, r);
      }
      r.n += 1;
      r.lo = Math.min(r.lo, i.amount);
      r.hi = Math.max(r.hi, i.amount);
    }
  }
  const got = (S.items && S.items.got) || {};
  const rows = [...by.values()].filter((r) => !q || q.split(/\s+/).every((w) => fold(`${r.name} ${r.kind}`).includes(w)));
  for (const r of rows) r.got = got[r.name] || null;
  rows.sort((a, z) => (z.n - a.n) || a.name.localeCompare(z.name, I18N.locale));
  return rows;
}

function itRow(r) {
  const held = S.items && S.items.held ? S.items.held[r.name] : undefined;
  const nf = new Intl.NumberFormat(I18N.locale, { maximumFractionDigits: 3 });
  return el("li", { role: "option", "aria-selected": "false" },
    el("button", { type: "button", class: "row", onclick: () => setView("ms", r.name) },
      el("i", { class: "bplamp", "data-s": r.got ? "on" : "off", "aria-hidden": "true" }),
      el("span", { class: "name" }, el("b", { text: r.name }), el("small", { text: kindName(r.kind) })),
      el("span", { class: "side" },
        el("b", { text: t("ms.n_missions", { n: r.n }) }),
        el("small", { text: r.lo === r.hi ? t("ms.it.per", { n: r.lo }) : t("ms.it.per_range", { lo: r.lo, hi: r.hi }) }),
        r.got ? el("small", { text: t("ms.it.got", { n: r.got.times, amount: nf.format(r.got.amount) }) }) : null,
        held !== undefined ? el("small", { text: t("ms.it.held", { n: nf.format(held) }) }) : null)));
}

// ------------------------------------------------------------------ reputation (bridge/plugins/processors/missions/rep.py)
const REP_ORDER = { can: 0, need: 1, unknown: 2, past: 3 };
function repOf(c) {
  const st = ((S.data.reputation || {}).status || {})[c.id];
  return st ? { state: st[0], need: st[1], more: st[2] } : { state: "can", need: "" };
}
function repState(g) {                 // a mission with variants: can if any can, else the nearest need
  const all = g.contracts.map(repOf);
  const can = all.find((x) => x.state === "can");
  if (can) return can;
  const needs = all.filter((x) => x.state === "need").sort((a, z) => (a.more || 0) - (z.more || 0));
  return needs[0] || all.find((x) => x.state === "unknown") || all[0] || { state: "can", need: "" };
}
function repText(st, size = "short") {   // short (a list), mid (with how much more), long (with what to do)
  if (st.state === "need") return size === "short" ? t("ms.rep.need", { name: st.need }) : t("ms.rep.need_long", { name: st.need, n: st.more || 0 });
  if (st.state === "past") return t("ms.rep.past");
  if (st.state === "unknown") return size === "long" ? t("ms.rep.unknown_long", { name: st.need }) : t("ms.rep.unknown", { name: st.need });
  return st.need ? t("ms.rep.can_from", { name: st.need }) : t("ms.rep.can");
}
function needKey(g) {
  return (g.contracts.find((c) => c.need) || {}).need || "";
}

// ------------------------------------------------------------------ the list
function bpRows() {
  const q = fold($("#search").value.trim());
  const have = $("#have").value;
  const kind = $("#kind").value;
  const fromMissions = $("#fromMissions").checked;
  const withOff = $("#withOff").checked;
  const rows = [];
  for (const [rec, b] of Object.entries(S.data.blueprints)) {
    if (kind && b.kind !== kind) continue;
    if (have === "missing" && has(rec)) continue;
    if (have === "owned" && !has(rec)) continue;
    const from = (S.byBp.get(rec) || []).filter((x) => inSystems(x.group));
    const off = withOff ? (S.offByBp.get(rec) || []).filter((x) => inSystems(x.group)) : [];
    if ((fromMissions || S.systems.size) && !from.length && !off.length) continue;
    if (q && !q.split(/\s+/).every((w) => b.text.includes(w))) continue;
    const best = from.reduce((a, x) => Math.max(a, x.chance), 0);
    rows.push({ rec, b, n: from.length, best, off: off.length });
  }
  rows.sort((a, z) => a.b.name.localeCompare(z.b.name, I18N.locale));
  return rows;
}

function msRows() {
  const q = fold($("#search").value.trim());
  const have = $("#have").value;
  const tab = $("#mtab").value;
  const withBp = $("#withBp").checked;
  const rows = [];
  for (const g of S.groups) {
    if (S.item && !plainItems(g).some((i) => i.name === S.item)) continue;
    if (!S.item && withBp && !g.bps.length) continue;
    if (tab && g.tab !== tab) continue;
    if (!inSystems(g)) continue;
    const miss = missingIn(g);
    if (!S.item && have === "missing" && g.bps.length && !miss) continue;
    if (!S.item && have === "missing" && !g.bps.length && withBp) continue;
    if (!S.item && have === "owned" && (!g.bps.length || miss === g.bps.length)) continue;
    if (q && !q.split(/\s+/).every((w) => g.text.includes(w))) continue;
    const can = $("#can").value;
    const st = repState(g);
    if (can === "can" && st.state !== "can") continue;
    if (can === "not" && st.state === "can") continue;
    rows.push({ g, miss, st });
  }
  rows.sort((a, z) => (z.miss - a.miss) || a.g.title.localeCompare(z.g.title, I18N.locale));
  return rows;
}

function lamp(rec) {
  const o = S.owned[rec];
  const s = !o ? "off" : o.how === "start" ? "start" : "on";
  return el("i", { class: "bplamp", "data-s": s, "aria-hidden": "true" });
}

function renderList() {
  if (!S.data) return;
  const box = $("#rows");
  const rows = S.view === "bp" ? bpRows() : S.view === "ms" ? msRows() : S.view === "it" ? itRows()
    : S.view === "now" ? nowRows() : repRows();
  const items = rows.slice(0, S.shown).map((r) => S.view === "bp" ? bpRow(r) : S.view === "ms" ? msRow(r)
    : S.view === "it" ? itRow(r) : S.view === "now" ? nowRow(r) : repRow(r));
  box.replaceChildren(...items);
  if (!rows.length) {
    const none = S.view !== "now" ? t("ms.nothing") : !S.session ? "…" : !S.session.log ? t("ms.now.no_log")
      : $("#search").value.trim() ? t("ms.nothing") : t("ms.now.none");
    box.append(el("li", { class: "empty-note", text: none }));
  }
  $("#count").textContent = S.view === "rep" ? t("ms.rep.count", { n: rows.length })
    : S.view === "now" ? (S.session && S.session.started ? t("ms.now.count", { n: rows.length, time: clock(S.session.started) }) : "")
    : S.view === "it" ? t("ms.count_it", { n: rows.length })
    : t(S.view === "bp" ? "ms.count_bp" : "ms.count_ms", { n: rows.length });
  $("#more").hidden = rows.length <= S.shown;
}

function bpRow({ rec, b, n, best, off }) {
  const sel = S.sel && S.sel.kind === "bp" && S.sel.id === rec;
  const meta = [kindName(b.kind), b.size !== null && b.size !== undefined ? `S${b.size}` : ""].filter(Boolean).join(" · ");
  return el("li", { role: "option", "aria-selected": String(!!sel) },
    el("button", { type: "button", class: "row", onclick: () => select("bp", rec) },
      lamp(rec),
      el("span", { class: "name" }, el("b", { text: b.name }), el("small", { text: meta })),
      el("span", { class: "side" },
        el("b", { text: n ? t("ms.n_missions", { n }) : off ? t("ms.off_n", { n: off }) : t("ms.no_mission") }),
        n ? el("small", { text: t("ms.best", { p: pct(best) }) }) : null,
        n && off ? el("small", { class: "offnote", text: t("ms.off_n", { n: off }) }) : null)));
}

function msRow({ g, miss, st }) {
  const sel = S.sel && S.sel.kind === "ms" && S.sel.id === g.id;
  const sub = [g.faction, g.tab, g.where.slice(0, 2).join(", ")].filter(Boolean).join(" · ");
  return el("li", { role: "option", "aria-selected": String(!!sel) },
    el("button", { type: "button", class: "row", onclick: () => select("ms", g.id) },
      el("i", { class: "bplamp", "data-s": !g.bps.length ? "none" : miss ? "off" : "on", "aria-hidden": "true" }),
      el("span", { class: "name" }, el("b", { text: g.title }), el("small", { text: sub })),
      el("span", { class: "side" },
        S.item ? el("b", { text: plainItems(g).filter((i) => i.name === S.item).map((i) => `${i.amount}× ${i.name}`).join(", ") })
          : g.bps.length ? el("b", { text: t("ms.new_of", { n: miss, all: g.bps.length }) }) : el("b", { text: "—" }),
        g.event ? el("small", { class: "event", text: t("ms.event") })
          : el("small", { class: `rep rep-${st.state}`, text: repText(st) }))));
}

// the factions you have a standing with: one row per faction and scope the missions need
function repRows() {
  const q = fold($("#search").value.trim());
  const reps = S.data.reps || {};
  const used = new Map();
  for (const g of S.groups) {
    const k = needKey(g);
    if (!k || !reps[k]) continue;
    const u = used.get(k) || { missions: 0, bps: new Set() };
    u.missions += 1;
    for (const b of g.bps) u.bps.add(b);
    used.set(k, u);
  }
  const rows = [];
  for (const [key, u] of used) {
    const r = reps[key];
    if (q && !fold(`${r.faction} ${r.scope}`).includes(q)) continue;
    rows.push({ key, r, u, now: ((S.data.reputation || {}).now || {})[key] });
  }
  rows.sort((a, z) => (z.u.bps.size - a.u.bps.size) || a.r.faction.localeCompare(z.r.faction, I18N.locale));
  return rows;
}

function fromLogs(key) {
  return ((S.data.reputation || {}).logs || {})[key];
}

function scopeName(r) {
  return r.scope && !/^(Standing|Status)$/i.test(r.scope) ? `${r.faction} · ${r.scope}` : r.faction;
}

function repRow({ key, r, u, now }) {
  const sel = S.sel && S.sel.kind === "rep" && S.sel.id === key;
  return el("li", { role: "option", "aria-selected": String(!!sel) },
    el("button", { type: "button", class: "row", onclick: () => select("rep", key) },
      el("i", { class: "bplamp", "data-s": now ? "on" : "off", "aria-hidden": "true" }),
      el("span", { class: "name" }, el("b", { text: scopeName(r) }),
        el("small", { text: t("ms.rep.uses", { n: u.missions, b: u.bps.size }) })),
      el("span", { class: "side" },
        el("b", { text: now ? (now.gain ? `≈ ${now.standing}` : now.standing) : t("ms.rep.not_set") }),
        !now && fromLogs(key) ? el("small", { text: t("ms.rep.logs_short", { name: fromLogs(key).standing }) }) : null,
        now && now.next ? el("small", { text: t("ms.rep.to_next", { n: now.to_next, name: now.next }) }) : null)));
}

function select(kind, id) {
  S.sel = { kind, id };
  for (const li of $("#rows").children) li.setAttribute("aria-selected", "false");
  renderList();
  renderDetail();
  if (window.matchMedia("(max-width: 860px)").matches) $("#detail").scrollIntoView({ behavior: "smooth" });
}

// ------------------------------------------------------------------ the detail
function renderDetail() {
  const box = $("#detail");
  if (!S.sel || !S.data) return;
  if (S.sel.kind === "bp") {
    const b = S.data.blueprints[S.sel.id];
    if (b) box.replaceChildren(...bpDetail(S.sel.id, b));
  } else if (S.sel.kind === "now") {
    const c = ((S.session || {}).contracts || [])[Number(S.sel.id)];
    if (c) box.replaceChildren(...nowDetail(c));
  } else if (S.sel.kind === "rep") {
    const r = (S.data.reps || {})[S.sel.id];
    if (r) box.replaceChildren(...repDetail(S.sel.id, r));
  } else {
    const g = S.groups.find((x) => x.id === S.sel.id);
    if (g) box.replaceChildren(...msDetail(g));
  }
}

function repDetail(key, r) {
  const now = ((S.data.reputation || {}).now || {})[key];
  const ladder = r.ladder || [];
  const sel = el("select", { id: "repStanding", "aria-label": t("ms.rep.standing") },
    el("option", { value: "", text: t("ms.rep.not_set") }),
    ...ladder.map(([name, start]) => el("option", { value: name, text: `${name} (${t("ms.rep.from_n", { n: start })})` })));
  sel.value = now ? (ladder.filter(([, start]) => now.rep >= start).map(([name]) => name).pop() || "") : "";
  const num = el("input", { type: "number", id: "repNumber", min: "0", step: "1", value: now ? String(now.rep) : "",
                            "aria-label": t("ms.rep.number") });
  sel.addEventListener("change", () => {
    const hit = ladder.find(([name]) => name === sel.value);
    num.value = hit ? String(hit[1]) : "";
  });
  const out = [
    el("div", { class: "dhead" }, el("div", {}, el("h2", { text: r.faction }),
      el("p", { class: "small", text: r.scope || "" }))),
    el("p", { class: "small", text: t("ms.rep.how") }),
    el("div", { class: "repform" },
      el("label", {}, el("span", { text: t("ms.rep.standing") }), sel),
      el("label", {}, el("span", { text: t("ms.rep.number") }), num),
      el("button", { type: "button", class: "key go", text: t("ms.rep.save"), onclick: () => {
        const v = num.value.trim();
        setRep(key, v === "" ? null : Math.max(0, Math.round(Number(v))));
      } }),
      now ? el("button", { type: "button", class: "key", text: t("ms.rep.forget"), onclick: () => setRep(key, null) }) : null),
  ];
  const logged = !now && fromLogs(key);
  if (logged) {                      // nothing set: what your logs say, as a start
    out.push(el("p", { class: "own" }, t("ms.rep.logs", { rep: logged.rep, name: logged.standing, n: logged.contracts,
                                                          date: day(S.data.reputation.since) })));
    out.push(el("p", {}, el("button", { type: "button", class: "key", text: t("ms.rep.use_logs", { rep: logged.rep }), onclick: () => {
      num.value = String(logged.rep);
      sel.value = ladder.filter(([, start]) => logged.rep >= start).map(([name]) => name).pop() || "";
    } })));
  }
  if (now) {
    out.push(el("p", { class: "own" }, now.gain
      ? t("ms.rep.estimate", { date: day(now.t), set: now.set, gain: now.gain, n: now.contracts, rep: now.rep, name: now.standing })
      : t("ms.rep.exact", { date: day(now.t), rep: now.rep, name: now.standing })));
    if (now.next) {
      const prev = ladder.filter(([, start]) => start <= now.rep).pop();
      const from = prev ? prev[1] : 0, to = now.rep + now.to_next;
      const fill = el("i", {});
      fill.style.width = `${Math.max(2, Math.min(100, ((now.rep - from) / Math.max(1, to - from)) * 100))}%`;   // CSSOM: allowed by the CSP
      out.push(el("div", { class: "repbar", role: "img", "aria-label": t("ms.rep.to_next", { n: now.to_next, name: now.next }) }, fill));
      out.push(el("p", { class: "small", text: t("ms.rep.to_next", { n: now.to_next, name: now.next }) }));
    }
  }
  // the missions with blueprints of this faction, by the standing they need
  const groups = S.groups.filter((g) => needKey(g) === key && g.bps.length)
    .sort((a, z) => ((a.min || {}).rep || 0) - ((z.min || {}).rep || 0) || missingIn(z) - missingIn(a));
  out.push(el("h3", { text: t("ms.rep.missions", { n: groups.length }) }));
  out.push(el("ul", { class: "replist" }, ...groups.map((g) => {
    const st = repState(g);
    return el("li", {},
      el("i", { class: `repdot rep-${st.state}`, "aria-hidden": "true" }),
      el("button", { type: "button", class: "link", text: g.title, onclick: () => select("ms", g.id) }),
      el("small", { class: `rep rep-${st.state}`, text: repText(st, "mid") }),
      el("span", { class: "num", text: t("ms.new_of", { n: missingIn(g), all: g.bps.length }) }));
  })));
  return out;
}

function repLink(g) {                  // to the faction in the Reputation tab, to set or check your standing
  const key = needKey(g), r = (S.data.reps || {})[key];
  if (!r) return null;
  return el("p", { class: "small" }, el("button", { type: "button", class: "link", text: t("ms.rep.goto", { faction: scopeName(r) }),
    onclick: () => { setView("rep"); select("rep", key); } }));
}

async function setRep(key, rep) {
  try {
    const r = await api("/api/missions/rep", { channel: S.channel, key, rep });
    S.data.reputation = r.reputation;
    renderList();
    renderDetail();
    toast(rep === null ? t("ms.rep.forgotten") : t("ms.rep.saved"));
  } catch (err) {
    toast(err.message, true);
  }
}

function ownedLine(rec) {
  const o = S.owned[rec];
  if (!o) return t("ms.not_yet");
  if (o.how === "start") return t("ms.how.start");
  if (o.how === "tick") return t("ms.how.tick");
  return o.from ? t("ms.how.log_from", { date: day(o.t), from: o.from }) : t("ms.how.log", { date: day(o.t) });
}

function tickKeys(rec) {
  const o = S.owned[rec];
  const keys = [];
  if (!o) keys.push(el("button", { type: "button", class: "key go", text: t("ms.i_have"), onclick: () => tick(rec, true) }));
  else keys.push(el("button", { type: "button", class: "key", text: t("ms.i_have_not"), onclick: () => tick(rec, false) }));
  if (S.data.ticks && rec in S.data.ticks) {
    keys.push(el("button", { type: "button", class: "key", text: t("ms.log_decides"), onclick: () => tick(rec, null) }));
  }
  return el("div", { class: "keys" }, ...keys);
}

async function tick(rec, have) {
  try {
    const r = await api("/api/missions/tick", { channel: S.channel, blueprint: rec, have });
    if (r.owned) S.owned[rec] = r.owned; else delete S.owned[rec];
    S.data.ticks = S.data.ticks || {};
    if (have === null) delete S.data.ticks[rec]; else S.data.ticks[rec] = have;
    renderOwnedLamp();
    renderList();
    renderDetail();
  } catch (err) {
    toast(err.message, true);
  }
}

function standing(g, size = "short") {
  if (!g.min && !g.max) return "";
  const st = repState(g);
  if (st.state !== "can" || ((S.data.reputation || {}).now || {})[needKey(g)]) return repText(st, size);
  if (g.min && (g.min.rep ?? 0) > 0) return t("ms.rep_from", { name: g.min.name });
  return t("ms.rep_any");
}

function bpDetail(rec, b) {
  const from = (S.byBp.get(rec) || []).filter((x) => inSystems(x.group))
    .sort((a, z) => (z.chance - a.chance) || ((a.group.min || {}).rep ?? 0) - ((z.group.min || {}).rep ?? 0));
  const meta = [kindName(b.kind),
    b.size !== null && b.size !== undefined ? t("ms.size", { s: b.size }) : "",
    b.grade !== null && b.grade !== undefined ? t("ms.grade", { g: b.grade }) : ""].filter(Boolean).join(" · ");
  const out = [
    el("div", { class: "dhead" },
      lamp(rec),
      el("div", {}, el("h2", { text: b.name }), el("p", { class: "small", text: meta }))),
    el("p", { class: "own" }, ownedLine(rec)),
    tickKeys(rec),
    el("h3", { text: from.length ? t("ms.given_by", { n: from.length }) : t("ms.given_by_none") }),
  ];
  if (!from.length) out.push(el("p", { class: "small", text: S.systems.size ? t("ms.none_here") : t("ms.none_at_all") }));
  else out.push(el("div", { class: "tablewrap" }, el("table", { class: "mtable" },
    el("thead", {}, el("tr", {},
      el("th", { text: t("ms.col.mission") }), el("th", { text: t("ms.col.where") }),
      el("th", { text: t("ms.col.rep") }), el("th", { class: "num", text: t("ms.col.chance") }))),
    el("tbody", {}, ...from.map(({ group: g, chance }) => el("tr", {},
      el("td", {}, el("button", { type: "button", class: "link", text: g.title, onclick: () => select("ms", g.id) }),
        el("small", { text: [g.faction, g.tab, g.difficulties.join("/")].filter(Boolean).join(" · ") }),
        g.event ? el("small", { class: "event", text: t("ms.event_long") }) : null),
      el("td", { text: g.where.join(", ") || "—" }),
      el("td", { class: `rep rep-${repState(g).state}`, text: standing(g, "mid") || "—" }),
      el("td", { class: "num", text: pct(chance) })))))));
  // switched off in this build, only when asked: grey, no link (the Missions tab does not list them), never counted
  const off = $("#withOff").checked ? (S.offByBp.get(rec) || []).filter((x) => inSystems(x.group)) : [];
  if (off.length) {
    out.push(el("h3", { text: t("ms.off_title", { n: off.length }) }), el("p", { class: "small", text: t("ms.off_hint") }));
    out.push(el("div", { class: "tablewrap" }, el("table", { class: "mtable off" },
      el("thead", {}, el("tr", {},
        el("th", { text: t("ms.col.mission") }), el("th", { text: t("ms.col.where") }),
        el("th", { text: t("ms.col.rep") }), el("th", { class: "num", text: t("ms.col.chance") }))),
      el("tbody", {}, ...off.map(({ group: g, chance }) => el("tr", {},
        el("td", {}, el("span", { text: g.title }),
          el("small", { text: [g.faction, g.tab, g.difficulties.join("/")].filter(Boolean).join(" · ") })),
        el("td", { text: g.where.join(", ") || "—" }),
        el("td", { text: standing(g, "mid") || "—" }),
        el("td", { class: "num", text: pct(chance) })))))));
  }
  return out;
}

function msDetail(g) {
  const facts = [
    [t("ms.f.giver"), g.faction || "—"],
    [t("ms.f.type"), [g.tab, g.type].filter(Boolean).join(" · ")],
    [t("ms.f.where"), g.where.join(", ") || t("ms.anywhere")],
    [t("ms.f.rep"), standing(g, "long") || "—"],
    g.difficulties.length ? [t("ms.f.difficulty"), g.difficulties.join(", ")] : null,
  ].filter(Boolean);
  const pay = [];
  if (g.auec) pay.push(el("li", { text: t("ms.pay.auec", { n: g.auec }) }));
  else pay.push(el("li", { class: "small", text: t("ms.pay.auec_game") }));
  for (const r of g.rep || []) pay.push(el("li", { text: t("ms.pay.rep", { n: r.amount, faction: r.faction || g.faction }) }));
  for (const i of g.items) pay.push(el("li", { text: i.kind === "one of" ? t("ms.pay.one_of", { items: i.name }) : `${i.amount}× ${i.name}` }));
  const out = [
    el("div", { class: "dhead" }, el("div", {}, el("h2", { text: g.title }),
      g.event ? el("p", { class: "small event", text: t("ms.event_long") }) : null)),
    el("dl", { class: "facts" }, ...facts.flatMap(([k, v]) => [el("dt", { text: k }), el("dd", { text: v })])),
    repLink(g),
    el("h3", { text: t("ms.pays") }),
    el("ul", { class: "pay" }, ...pay),
  ];
  if (g.contracts.length > 1) out.push(el("p", { class: "small", text: t("ms.variants", { n: g.contracts.length }) }));
  for (const p of g.pools) {
    const entries = S.data.pools[p.pool] || [];
    const total = entries.reduce((a, [, w]) => a + w, 0) || 1;
    const miss = entries.filter(([b]) => !has(b)).length;
    out.push(el("h3", { text: entries.length > 1 ? t("ms.pool", { p: pct(p.chance), n: entries.length }) : t("ms.pool_one", { p: pct(p.chance) }) }));
    out.push(el("p", { class: "small", text: t("ms.pool_left", { n: miss, all: entries.length }) }));
    out.push(el("ul", { class: "bplist" }, ...entries
      .slice().sort((a, z) => (has(a[0]) - has(z[0])) || ((S.data.blueprints[a[0]] || {}).name || "").localeCompare((S.data.blueprints[z[0]] || {}).name || ""))
      .map(([bp, w]) => {
        const b = S.data.blueprints[bp] || { name: bp, kind: "" };
        return el("li", {},
          lamp(bp),
          el("button", { type: "button", class: "link", text: b.name, onclick: () => select("bp", bp) }),
          el("small", { text: kindName(b.kind) }),
          el("span", { class: "num", text: pct(p.chance * w / total) }));
      })));
  }
  return out;
}

// ------------------------------------------------------------------ start
function wire() {
  $("#tabNow").addEventListener("click", () => setView("now"));
  $("#tabBp").addEventListener("click", () => setView("bp"));
  $("#tabMs").addEventListener("click", () => setView("ms"));
  $("#tabIt").addEventListener("click", () => setView("it"));
  $("#itemFilterOff").addEventListener("click", () => setView("ms"));
  $("#tabRep").addEventListener("click", () => setView("rep"));
  let typing = null;
  $("#search").addEventListener("input", () => { clearTimeout(typing); typing = setTimeout(() => { S.shown = PAGE; renderList(); }, 120); });
  for (const id of ["#have", "#kind", "#mtab", "#fromMissions", "#withBp", "#can"]) {
    $(id).addEventListener("change", () => { S.shown = PAGE; renderList(); });
  }
  $("#withOff").addEventListener("change", () => { S.shown = PAGE; renderList(); renderDetail(); });
  $("#more").addEventListener("click", () => { S.shown += PAGE; renderList(); });
  $("#readGame").addEventListener("click", readGame);
  GameFiles.wire($("#readGameTop"), () => S.channel, async () => { await load(); toast(t("gd.read_done")); },
    (msg) => toast(msg, true));
}

wire();
load().catch((err) => showNotice(err.message, false));
setInterval(refreshOwned, OWNED_EVERY_MS);
setInterval(() => { if (S.view === "now") loadSession(); }, 8000);
