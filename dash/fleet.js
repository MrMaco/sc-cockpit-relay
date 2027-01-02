// SC Cockpit Relay fleet: your ships sorted into pledged, loaner and bought or earned in the game, so you
// can see what a wipe keeps. A page of the plugin fleet (bridge/plugins/processors/fleet/), served by the
// setup (bridge/setup.py, /fleet) only while that plugin is on; its API is the plugin's window.py. Pledges
// come from a hangar export read by a source plugin that is on (hangarxplor); ships you flew come from the
// bridge (cache/fleet-seen.json); the page keeps cache/fleet.json. The loaners of your pledges come from RSI's
// loaner list, which a source plugin that is on (loaners) gets when you press Get the loaner list, or from a
// saved copy of that page (cache/fleet-loaners.json).
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const TOKEN = document.querySelector('meta[name="setup-token"]').content;
const t = (key, p) => I18N.t(key, p);
const ANSWERS = ["pledged", "loaner", "bought", "earned", "rented", "others", "ignore"];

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
function toast(msg, bad = false, ms = bad ? 7000 : 4000) {
  const n = $("#toast");
  n.textContent = msg;
  n.classList.toggle("bad", bad);
  n.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => n.classList.remove("show"), ms);
}

const fold = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const day = (iso) => {
  const d = new Date(iso);
  return isNaN(d) ? "" : d.toLocaleDateString(I18N.locale, { day: "numeric", month: "short", year: "numeric" });
};
const kindName = (k) => t(`fl.kind.${k}`);

const S = { data: null, modelOn: false };

// ------------------------------------------------------------------ loading
async function load(first = false) {
  const d = await api("/api/fleet");
  if (first) {
    const q = new URLSearchParams(location.search).get("lang");
    await I18N.use(q in I18N.LANGS ? q : d.language in I18N.LANGS ? d.language : I18N.browser());
    fillKinds(d.kinds);
  }
  show(d);
}

function show(d) {
  S.data = d;
  renderStrip();
  renderFleet();
  renderAsk();
  renderImport();
  renderLoaners();
}

function fillKinds(kinds) {
  $("#addKind").replaceChildren(...kinds.map((k) => el("option", { value: k, text: kindName(k) })));
}

function renderStrip() {
  const d = S.data;
  const n = d.ships.length;
  $("#annShips").dataset.s = n ? "on" : "off";
  $("#annShipsText").textContent = t("fl.ships_n", { n });
  const L = d.listed || {};
  $("#listed").textContent = L.total
    ? (L.total > d.counted ? t("fl.listed_more", { total: L.total, counted: d.counted, more: L.total - d.counted, date: day(L.time) })
      : t("fl.listed", { total: L.total, date: day(L.time) }))
    : "";
}

// ------------------------------------------------------------------ the fleet (left)
async function changeShip(body) {
  try {
    show(await api("/api/fleet/ship", body));
  } catch (err) {
    toast(err.message, true);
  }
}

function sourceText(s) {
  if (s.source === "you") return t("fl.src.you");
  if (s.source === "game") return t("fl.src.game");
  const src = (S.data.sources.concat(S.data.sources_off)).find((x) => x.id === s.source);
  return t("fl.src.import", { name: src ? src.title : s.source });
}

// Loaners do not stack: a ship two pledges give is one loaner. It shows under the first of them (by name, as
// the list shows them); under the others it is marked as that same one.
function firstGivers() {
  const first = {};
  const pledges = S.data.ships.filter((s) => s.loaners && s.loaners.length)
    .sort((a, z) => a.name.localeCompare(z.name, I18N.locale));
  for (const s of pledges) for (const name of s.loaners) if (!(name in first)) first[name] = s;
  return first;
}

// the loaners a pledge gives (RSI's list), under it: one row each, a note when you own that ship as well or
// when another pledge gives the same one
function lentRows(s, first) {
  if (!s.loaners || !s.loaners.length) return null;
  const owned = new Set(((S.data.loaners && S.data.loaners.ships) || []).filter((r) => r.owned).map((r) => r.name));
  return el("ul", { class: "lentlist", "aria-label": t("fl.loan.of", { name: s.custom || s.name }) },
    ...s.loaners.map((name) => {
      const by = first[name];
      const again = by && by !== s;
      return el("li", { class: "lent" + (again ? " again" : "") },
        el("b", { text: name }),
        el("em", { class: "stamp", text: kindName("loaner") }),
        owned.has(name) ? el("small", { text: t("fl.loan.owned") })
          : again ? el("small", { text: t("fl.loan.same", { name: by.custom || by.name }) }) : null);
    }));
}

function shipRow(s, first = {}) {
  const editable = s.source === "you" || s.source === "game";
  const sub = [s.pledge, sourceText(s)].filter(Boolean).join(" · ");
  return el("li", { class: "ship" + (s.loaners && s.loaners.length ? " lends" : "") },
    el("i", { class: "flown", data: { s: s.flown ? "on" : "off" }, title: s.flown ? t("fl.flown") : t("fl.not_flown") }),
    el("span", { class: "name" },
      el("b", {}, s.custom ? `${s.custom}` : s.name,
        s.in_game === false ? el("em", { class: "concept", title: t("fl.concept_title") }, t("fl.concept")) : null),
      el("small", { text: s.custom ? `${s.name} · ${sub}` : sub })),
    s.game && s.in_game !== false ? el("button", { type: "button", class: "key model",
      title: t("fl.model.of", { name: s.custom || s.name }), onclick: () => openShip(s.game, s.custom || s.name) },
    t("fl.model.button")) : null,
    editable ? el("span", { class: "edit" },
      el("select", { "aria-label": t("fl.kind_of", { name: s.name }),
        onchange: (e) => changeShip({ op: "kind", id: s.id, kind: e.target.value }) },
      ...S.data.kinds.map((k) => el("option", { value: k, text: kindName(k), selected: k === s.kind }))),
      el("button", { type: "button", class: "key remove", title: t("fl.remove", { name: s.name }),
        "aria-label": t("fl.remove", { name: s.name }), onclick: () => changeShip({ op: "remove", id: s.id }) }, "×"))
      : null,
    lentRows(s, first));
}

// ------------------------------------------------------------------ a ship's model and what is known of it
// The drawing is the panel's (dash/model.js); its model comes from this plugin (window.py: /api/fleet/model),
// from the same files as on the panel, only while the plugin "Ship models" is on.
async function openShip(cls, title) {
  const dlg = $("#shipDlg");
  $("#shipDlgName").textContent = title;
  $("#shipInfo").replaceChildren(el("p", { class: "small", text: "…" }));
  if (!dlg.open) dlg.showModal();
  let d;
  try {
    d = await api(`/api/fleet/ship?ship=${encodeURIComponent(cls)}`);
  } catch (err) {
    $("#shipInfo").replaceChildren(el("p", { class: "small bad", text: err.message }));
    return;
  }
  const canvas = $("#shipCanvas");
  canvas.hidden = !d.model || !window.ShipModel;
  $("#shipHint").textContent = d.model ? "" : t("fl.model.no_model");
  if (!canvas.hidden) {
    if (!S.modelOn) {
      ShipModel.setBase("/api/fleet/");
      ShipModel.attach(canvas, null, $("#shipHint"));
      S.modelOn = true;
    }
    ShipModel.update({ sc_seated: "1", sc_ship: d.class, sc_vehicle_type: /ground/i.test(d.kind) ? "ground" : "ship" });
  }
  $("#shipInfo").replaceChildren(...shipInfo(d));
}

const sized = (r) => [r.size !== null && r.size !== undefined && r.size !== "" ? `S${r.size}` : "",
  r.grade !== null && r.grade !== undefined ? t("fl.model.grade", { g: r.grade }) : ""].filter(Boolean).join(" · ");
const typeName = (k) => (t(`fl.type.${k}`) === `fl.type.${k}` ? k : t(`fl.type.${k}`));

function itemList(rows, withType) {
  return el("ul", { class: "loadlist" }, ...rows.map((r) => el("li", {},
    el("span", { class: "count", text: `${r.count}×` }),
    el("span", { class: "what" }, el("b", { text: r.name }),
      el("small", { text: [withType && r.type ? typeName(r.type) : "", sized(r), r.mount || ""].filter(Boolean).join(" · ") })))));
}

function shipInfo(d) {
  const out = [];
  if (!d.known) out.push(el("p", { class: "small", text: t("fl.model.unknown") }));
  const box = Array.isArray(d.box) && d.box.length === 3 && d.box.every(Number.isFinite) ? d.box : null;
  const fact = (label, text) => [el("dt", { text: label }), el("dd", { text })];
  out.push(el("h3", { text: t("fl.model.game") }),
    el("dl", { class: "facts" },
      ...(d.kind ? fact(t("fl.model.kind"), d.kind) : []),
      ...(box ? fact(t("fl.model.size"), t("fl.model.box", { x: box[0], y: box[1], z: box[2] })) : []),
      ...fact(t("fl.model.last"), d.last ? day(d.last) : t("fl.model.never"))));
  out.push(el("h3", { text: t("fl.model.weapons") }));
  if (d.weapons && d.weapons.length) {
    out.push(el("p", { class: "small", text: t("fl.model.weapons_at", { date: day(d.armed) }) }), itemList(d.weapons, false));
  } else out.push(el("p", { class: "small", text: t("fl.model.weapons_none") }));
  out.push(el("h3", { text: t("fl.model.loadout") }), el("p", { class: "small", text: t("fl.model.loadout_hint") }));
  if (!d.loadouts) out.push(el("p", { class: "small", text: t("fl.model.loadouts_none") }));
  else if (!d.loadout) out.push(el("p", { class: "small", text: t("fl.model.loadout_none") }));
  else {
    for (const [group, withType] of [["weapons", false], ["missiles", false], ["components", true], ["utility", true]]) {
      const rows = d.loadout[group] || [];
      if (rows.length) out.push(el("h4", { text: t(`fl.model.group.${group}`) }), itemList(rows, withType));
    }
  }
  out.push(...partsBlock(d));
  return out;
}

// ------------------------------------------------------------------ the parts in your own ship (power-fit.json)
// The game does not say what is in your ship's slots: you choose it here (window.py: fit_of, save_fit), from the
// components that fit (cache/sc/parts.json). The bridge uses it for the power pips from the next time you board.
const partPower = (o) => (o.made ? t("fl.parts.makes", { n: Math.round(o.made) })
  : t("fl.parts.uses", { n: Math.max(1, Math.round(o.used || 0)), m: Math.min(Math.max(1, Math.round(o.used || 0)),
    Math.ceil((o.least || 0) * Math.max(1, Math.round(o.used || 0)) - 1e-6)) }));
const partText = (o) => [o.name, o.size !== null && o.size !== undefined ? `S${o.size}` : "",
  o.grade !== null && o.grade !== undefined ? t("fl.model.grade", { g: o.grade }) : "", partPower(o)].filter(Boolean).join(" · ");
const fitSummary = (f) => [t("fl.parts.total_is", { n: f.total }),
  ...["shields", "coolers", "radar", "life", "quantum"].filter((k) => Array.isArray(f[k]))
    .map((k) => `${t(`fl.parts.sys.${k}`)} ${f[k][0]}/${f[k][1]}`)].join(" · ");

function partsBlock(d) {
  const out = [el("h3", { text: t("fl.parts.title") })];
  const p = d.parts;
  if (!p) {
    out.push(el("p", { class: "small", text: t(d.parts_file ? "fl.parts.none_ship" : "fl.parts.none_file") }));
    return out;
  }
  out.push(el("p", { class: "small", text: t("fl.parts.hint") }));
  if (p.fit) out.push(el("p", { class: "small on", text: t("fl.parts.saved_at", { date: day(p.fit.saved), what: fitSummary(p.fit) }) }));
  else out.push(el("p", { class: "small", text: t("fl.parts.factory_is", { what: fitSummary(p.factory) }) }));
  const form = el("form", { class: "partform" });
  for (const slot of p.slots) {
    const select = el("select", { name: slot.port, "aria-label": `${typeName(slot.type)} ${slot.port}` });
    const factory = slot.options.find((o) => o.class === slot.factory);
    const ordered = factory ? [factory, ...slot.options.filter((o) => o !== factory)] : slot.options;
    for (const o of ordered) {
      select.append(el("option", { value: o.class, selected: o.class === slot.chosen,
        text: (o === factory ? `${t("fl.parts.factory")}: ` : "") + partText(o) }));
    }
    select.append(el("option", { value: "", selected: slot.chosen === "", text: t("fl.parts.empty") }));
    form.append(el("label", {},
      el("span", {}, el("b", { text: typeName(slot.type) }),
        el("small", { text: [slot.port.replace(/^hardpoint_/i, ""), slot.sizes === "factory" ? t("fl.parts.sizes_factory") : ""].filter(Boolean).join(" · ") })),
      select));
  }
  const total = el("input", { type: "number", min: "1", max: "999", step: "1", inputmode: "numeric", name: "total",
    value: p.fit && p.fit.mfd_total ? String(p.fit.mfd_total) : "", placeholder: t("fl.parts.total_from") });
  form.append(el("label", { class: "wide" },
    el("span", {}, el("b", { text: t("fl.parts.total") }), el("small", { text: t("fl.parts.total_hint") })), total));
  const save = el("button", { type: "submit", class: "key go", text: t("fl.parts.save") });
  form.append(save);
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const chosen = {};
    for (const s of form.querySelectorAll("select")) chosen[s.name] = s.value;
    save.disabled = true;
    try {
      const r = await api("/api/fleet/fit", { ship: p.class, parts: chosen, total: total.value.trim() || null });
      toast(t("fl.parts.saved", { what: fitSummary(r.saved) }));
      $("#shipInfo").replaceChildren(...shipInfo({ ...d, parts: r.parts }));
    } catch (err) {
      toast(t("fl.parts.not_saved", { why: err.message }), true);
      save.disabled = false;
    }
  });
  out.push(form);
  return out;
}

function renderFleet() {
  const d = S.data;
  const words = fold($("#search").value).split(/\s+/).filter(Boolean);
  const wipe = $("#wipe").checked;
  const stays = new Set(d.stays);
  const rows = d.ships.filter((s) => (!wipe || stays.has(s.kind))     // a pledge is also found by its loaners
    && words.every((w) => fold(`${s.name} ${s.custom} ${s.pledge} ${s.code} ${(s.loaners || []).join(" ")}`).includes(w)));
  const total = d.ships.filter((s) => s.kind !== "others").length;
  const kept = d.ships.filter((s) => stays.has(s.kind)).length;
  const lent = ((d.loaners && d.loaners.ships) || []).filter((r) => !r.owned).length;
  $("#summary").textContent = !total ? ""
    : t("fl.wipe_keeps", { kept, total }) + (d.concepts ? ` ${t("fl.concepts", { n: d.concepts })}` : "")
      + (lent ? ` ${t("fl.loan.n", { n: lent })}` : "");
  const box = $("#groups");
  if (!d.ships.length) {
    box.replaceChildren(el("p", { class: "empty-note", text: t("fl.empty") }));
    return;
  }
  const first = firstGivers();
  box.replaceChildren(...d.kinds.map((k) => {
    const mine = rows.filter((s) => s.kind === k).sort((a, z) => a.name.localeCompare(z.name, I18N.locale));
    if (!mine.length) return null;
    return el("section", { class: "group", data: { kind: k, stays: String(stays.has(k)) } },
      el("h3", {}, el("span", { text: kindName(k) }), el("small", { text: String(mine.length) }),
        el("em", { text: stays.has(k) ? t("fl.stays") : k === "others" ? "" : t("fl.goes") })),
      el("ul", { class: "ships" }, ...mine.map((s) => shipRow(s, first))));
  }).filter(Boolean));
}

// ------------------------------------------------------------------ seen in the game (right)
async function answer(key, kind) {
  try {
    show(await api("/api/fleet/answer", { key, kind }));
  } catch (err) {
    toast(err.message, true);
  }
}

function renderAsk() {
  const ask = S.data.ask;
  $("#askBox").hidden = !ask.length;
  $("#seenList").replaceChildren(...ask.map((a) => el("li", {},
    el("span", { class: "name" }, el("b", { text: a.name }), el("small", { text: t("fl.ask.seen", { date: day(a.last || a.first) }) }),
      a.hint === "loaner" ? el("small", { class: "lent", text: t("fl.loan.hint") }) : null),
    el("span", { class: "answers", role: "group", "aria-label": t("fl.ask.how", { name: a.name }) },
      ...ANSWERS.map((k) => el("button", { type: "button", class: "key small-key" + (a.hint === k ? " go" : ""),
        onclick: () => answer(a.key, k) }, t(`fl.answer.${k}`)))))));
}

// ------------------------------------------------------------------ the loaner list (right)
function renderLoaners() {
  const L = S.data.loaners || {};
  const can = !!L.can;
  $("#loanAbout").textContent = can ? t("fl.loan.about", { from: L.sources.map((s) => s.from).join(", ") })
    : t("fl.loan.off", { names: (L.off || []).map((s) => s.title).join(", ") || "—" });
  $("#loanGet").hidden = !can;
  $("#loanKey").hidden = !can;
  $("#loanState").textContent = !L.rows ? (can ? t("fl.loan.none") : "")
    : t("fl.loan.state", { n: L.rows, updated: L.updated || "?", build: L.build || "?", date: day(L.fetched) });
}

async function getLoaners(body, path) {
  const b = $("#loanGet");
  b.disabled = true;
  try {
    const d = await api(path, body);
    show(d);
    // with the plugin checks on (a test set-up) the message also says how many of your pledges got loaners
    if (d.check) toast(t("fl.loan.done_check", { n: d.loaned, pledges: d.check.pledges, of: d.check.of }), false, 10000);
    else toast(t("fl.loan.done", { n: d.loaned }));
  } catch (err) {
    toast(err.message, true);
  } finally {
    b.disabled = false;
  }
}

// ------------------------------------------------------------------ import
function renderImport() {
  const d = S.data;
  const on = d.sources.length > 0;
  $("#importAbout").textContent = on ? t("fl.import.about") : t("fl.import.none", {
    names: d.sources_off.map((s) => s.title).join(", ") || "—" });
  $("#sources").replaceChildren(...d.sources.map((s) => el("li", {}, el("b", { text: s.title }), " ", el("small", { text: s.file }))));
  $("#importKey").hidden = !on;
  const when = Object.entries(d.imported || {}).map(([src, iso]) => {
    const s = d.sources.concat(d.sources_off).find((x) => x.id === src);
    return t("fl.import.last", { name: s ? s.title : src, date: day(iso) });
  });
  $("#imported").textContent = when.join(" · ");
  if (!d.names) $("#imported").textContent += (when.length ? " · " : "") + t("fl.no_names");
}

async function importFile(f) {
  if (f.size > 4 * 1024 * 1024) { toast(t("fl.import.too_big"), true); return; }
  try {
    const d = await api("/api/fleet/import", { name: f.name, text: await f.text() });
    show(d);
    const src = d.sources.find((s) => s.id === d.source);
    const done = t("fl.import.done", { n: d.added, name: src ? src.title : d.source });
    toast(d.unknown > 0 ? `${done}. ${t("fl.import.unknown", { n: d.unknown })}` : done, d.unknown > 0);
  } catch (err) {
    toast(err.message, true);
  }
}

// ------------------------------------------------------------------ export
// your fleet as a HangarXPLOR file for myfleet.gg: the bridge writes exports/fleet-myfleet.json (FL04)
async function exportFleet() {
  const b = $("#exportGo");
  b.disabled = true;
  try {
    const d = await api("/api/fleet/export", {
      loaner: $("#expLoaner").checked, bought: $("#expBought").checked, earned: $("#expEarned").checked });
    const said = t("fl.export.done", { n: d.ships, file: d.file });
    $("#exported").textContent = said;
    toast(said);
  } catch (err) {
    toast(err.message, true);
  } finally {
    b.disabled = false;
  }
}

// ------------------------------------------------------------------ start
function wire() {
  $("#search").addEventListener("input", renderFleet);
  $("#wipe").addEventListener("change", renderFleet);
  $("#loanGet").addEventListener("click", () => getLoaners({}, "/api/fleet/loaners"));
  $("#loanFile").addEventListener("change", async (e) => {
    const f = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!f) return;
    if (f.size > 4 * 1024 * 1024) { toast(t("fl.import.too_big"), true); return; }
    await getLoaners({ kind: "fleet.loaner", name: f.name, text: await f.text() }, "/api/fleet/import");
  });
  $("#exportGo").addEventListener("click", exportFleet);
  $("#importFile").addEventListener("change", (e) => {
    const f = e.target.files && e.target.files[0];
    e.target.value = "";
    if (f) importFile(f);
  });
  $("#addForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = $("#addName").value.trim();
    if (!name) return;
    await changeShip({ op: "add", name, kind: $("#addKind").value });
    $("#addName").value = "";
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden && S.data) load().catch(() => {}); });
  // Read the game files (gamedata.js): the setup's channel
  GameFiles.wire($("#readGameTop"), () => "", async () => { await load(); toast(t("gd.read_done")); },
    (msg) => toast(msg, true));
  $("#shipDlgClose").addEventListener("click", () => $("#shipDlg").close());
}

wire();
load(true).catch((err) => toast(err.message, true));
