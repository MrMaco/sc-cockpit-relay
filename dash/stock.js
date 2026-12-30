// SC Cockpit Relay inventory: what you hold, kept by you per lot (material or item, how much, quality, where),
// for the crafting window (what you can make with it, what your shopping list still needs). A page of the
// plugin stock (bridge/plugins/processors/stock/), served by the setup (bridge/setup.py, /stock) only while
// that plugin is on; its API is the plugin's window.py, which keeps cache/stock.json. The game does not tell
// what you hold, so nothing here comes from it, except the box From your contracts (the plugin's contracts.py):
// what the contracts you completed gave and took, from Game.log and the game data, counted once you say so.
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const TOKEN = document.querySelector('meta[name="setup-token"]').content;
const t = (key, p) => I18N.t(key, p);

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
  toastTimer = setTimeout(() => n.classList.remove("show"), bad ? 7000 : 3000);
}

const fold = (s) => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const nf3 = () => new Intl.NumberFormat(I18N.locale, { maximumFractionDigits: 3 });
const amount = (r) => (r.kind === "material" ? `${nf3().format(r.amount)} SCU` : t("cr.pieces", { n: r.amount }));

const S = { data: null, editing: null, blank: {}, draft: {}, open: null };   // blank: empty lines per material;
// draft: typed per line (q, n, and the place chosen: w, place, sel); open: the line whose place lists are open

// ------------------------------------------------------------------ loading
async function load(first = false, opened = first) {
  const d = await api(opened ? "/api/stock/state?opened=1" : "/api/stock/state");   // opened: ST08 in setup.log
  if (first || opened) await loadPlaces(d.channel);
  if (first) {
    const q = new URLSearchParams(location.search).get("lang");
    await I18N.use(q in I18N.LANGS ? q : d.language in I18N.LANGS ? d.language : I18N.browser());
  }
  show(d);
}

function show(d) {
  S.data = d;
  const n = d.lots.length;
  $("#annLots").dataset.s = n ? "on" : "off";
  $("#annLotsText").textContent = String(n);
  $("#chan").textContent = d.channel;
  $("#homeOpen").textContent = d.home ? t("st.m.home_is", { where: d.home }) : t("st.m.home");
  if (!S.editing && !S.formTouched) setFormPlace(d.home || "", d.home_place || "");   // the form starts at your home
  $("#noNames").hidden = !!(d.materials.length || d.items.length);
  fillNames();
  render();
}

function kind() {
  return document.querySelector('input[name="kind"]:checked').value;
}

function fillNames() {
  const list = kind() === "material" ? S.data.materials : S.data.items;
  $("#whatList").replaceChildren(...list.map((m) => el("option", { value: m.name })));
  $("#amountLabel").textContent = kind() === "material" ? t("st.scu") : t("st.pieces");
  $("#amount").step = kind() === "material" ? "any" : "1";
}

// what you typed, as the material or item the recipes know (by its name), else as you typed it
function picked(text) {
  const list = kind() === "material" ? S.data.materials : S.data.items;
  const hit = list.find((m) => fold(m.name) === fold(text) || fold(m.id) === fold(text));
  return hit ? { what: hit.id, name: hit.name } : { what: text.trim(), name: text.trim() };
}

// ------------------------------------------------------------------ what you hold (left)
function render() {
  const d = S.data;
  const words = fold($("#search").value).split(/\s+/).filter(Boolean);
  renderMaterials(words);
  renderHistory(words);
  const lots = d.lots.filter((r) => r.kind === "item" && words.every((w) => fold(`${r.name} ${r.what} ${r.where}`).includes(w)));
  $("#empty").hidden = d.lots.some((r) => r.kind === "item");
  const groups = {};
  for (const r of lots) (groups[`${r.kind}|${r.what}`] = groups[`${r.kind}|${r.what}`] || []).push(r);
  const totals = d.totals.filter((x) => groups[`${x.kind}|${x.what}`]);
  $("#summary").textContent = d.lots.length ? t("st.summary", { n: d.totals.length, lots: d.lots.length }) : "";
  $("#groups").replaceChildren(...totals.map((x) => el("section", { class: "group" },
    el("h3", {}, el("span", { text: x.name }),
      el("small", { text: t("st.total", { amount: amount(x), q: x.best, n: x.lots }) }), usedIn(x)),
    el("ul", { class: "lots" }, ...groups[`${x.kind}|${x.what}`]
      .sort((a, z) => z.quality - a.quality).map(lotRow)))));
}

// ------------------------------------------------------------------ the materials list (left, on top)
// Every material the recipes use, and any other you hold: a line per quality and place, typed in place.
function materialList() {
  const d = S.data;
  const out = d.materials.filter((m) => m.used > 0).map((m) => ({ what: m.id, name: m.name }));
  for (const r of d.lots) {
    if (r.kind === "material" && !out.some((m) => linesOf(m, [r]).length)) out.push({ what: r.what, name: r.name });
  }
  return out.sort((a, z) => a.name.localeCompare(z.name, I18N.locale));
}

function linesOf(m, lots) {
  return lots.filter((r) => r.kind === "material" && (r.what === m.what || fold(r.what) === fold(m.name) || fold(r.name) === fold(m.name)));
}

function blanks(m, lines) {
  return S.blank[m.what] !== undefined ? S.blank[m.what] : (lines.length ? 0 : 1);
}

function renderMaterials(words) {
  const keep = focusNow();
  const all = S.data.lots;
  const blocks = [];
  for (const m of materialList()) {
    const lines = linesOf(m, all).sort((a, z) => (z.quality - a.quality) || a.where.localeCompare(z.where));
    if (words.length && !words.every((w) => fold(`${m.name} ${lines.map((r) => r.where).join(" ")}`).includes(w))) continue;
    const total = lines.reduce((n, r) => n + r.amount, 0);
    const avg = total ? Math.round(lines.reduce((n, r) => n + r.quality * r.amount, 0) / total) : 0;
    const head = lines.length ? t("st.m.head", { amount: `${nf3().format(total)} SCU`, avg, n: lines.length }) : t("st.m.none");
    const rows = lines.map((r) => lineRow(m, r, r.id));
    for (let k = 0; k < blanks(m, lines); k += 1) rows.push(lineRow(m, null, `new:${m.what}:${k}`));
    blocks.push(el("section", { class: "group mat" },
      el("h3", {}, el("span", { text: m.name }), el("small", { text: head }),
        usedIn({ kind: "material", what: m.what, name: m.name }) || el("span", { class: "used" }),
        el("button", { type: "button", class: "key small-key plus", "aria-label": t("st.m.add_line", { name: m.name }),
          onclick: () => addLine(m, lines) }, "+")),
      el("ul", { class: "lines" }, ...rows)));
  }
  $("#mats").replaceChildren(...blocks);
  focusAgain(keep);
}

function lineRow(m, r, key) {
  const typed = S.draft[key] || {};
  const val = (f, v) => (typed[f] !== undefined ? typed[f] : v);
  const li = el("li", { class: "line" + (r ? "" : " blank"), data: { key } });
  const box = (field, props) => el("input", { ...props, data: { field },
    oninput: () => { S.draft[key] = Object.assign({}, S.draft[key], { q: li.querySelector(".q").value, n: li.querySelector(".n").value }); },
    onchange: () => saveLine(m, r, li),
    onkeydown: (e) => { if (e.key === "Enter") { e.preventDefault(); e.currentTarget.blur(); } } });
  li.append(
    box("q", { type: "number", class: "q", min: "0", max: "1000", step: "1", inputmode: "numeric", placeholder: "q",
      value: val("q", r ? String(r.quality) : ""), "aria-label": t("st.m.q") }),
    box("n", { type: "number", class: "n", min: "0", step: "any", inputmode: "decimal", placeholder: "SCU",
      value: val("n", r ? String(r.amount) : ""), "aria-label": t("st.m.n") }),
    placeKey(m, r, key, li),
    el("button", { type: "button", class: "key small-key", "aria-label": t("st.m.remove"), onclick: () => removeLine(m, r, key) }, "\u00d7"));
  if (S.open === key) li.append(lineLists(m, r, key, li));
  return li;
}

// where a line is: as chosen now (draft), as saved, or your home for a new line
function lineHere(r, key) {
  const typed = S.draft[key] || {};
  if (typed.w !== undefined) return { where: typed.w, place: typed.place || "" };
  if (r) return { where: r.where || "", place: r.place || "" };
  return { where: S.data.home || "", place: S.data.home_place || "" };
}

// the line's place as a key: its path ("Nyx › Levski"), or Choose a place; it opens the three lists under it
function placeKey(m, r, key, li) {
  const here = lineHere(r, key);
  const path = pathOf(here.place) || here.where;
  const pick = S.data.places && (!here.place || !P.node[here.place]);
  return el("button", { type: "button", class: "key small-key wbtn" + (pick ? " pickme" : ""), data: { field: "w" },
    title: path || undefined, "aria-expanded": S.open === key ? "true" : "false",
    "aria-label": `${t("st.m.where")}: ${path || t("st.pick")}`,
    onclick: () => { S.open = S.open === key ? null : key; render(); focusIn(key, S.open ? "[data-step]" : "[data-field=\"w\"]"); } },
  path || t("st.pick"));
}

function lineLists(m, r, key, li) {
  const typed = S.draft[key] || {};
  const here = lineHere(r, key);
  const sel = typed.sel || selOf(here.place, P.tree ? "" : here.where);
  return el("div", { class: "chooserow" },
    chooser(sel, (x) => { S.draft[key] = Object.assign({}, S.draft[key], { sel: x }); }, (got) => {
      S.draft[key] = Object.assign({}, S.draft[key], { w: got.where, place: got.place, sel: undefined });
      S.open = null;
      if (r) saveLine(m, r, li);                     // a saved line: at once; a new one once it has an amount
      else { render(); focusIn(key, "[data-field=\"n\"]"); }
    }),
    el("button", { type: "button", class: "key small-key", "aria-label": t("st.p.close"),
      onclick: () => { S.open = null; render(); focusIn(key, "[data-field=\"w\"]"); } }, "\u00d7"));
}

function focusIn(key, what) {
  const n = document.querySelector(`#mats .line[data-key="${CSS.escape(key)}"] ${what}`);
  if (n) n.focus();
}

// a re-render keeps the box you were in (by its line and field; a new line takes the id it got)
function focusNow() {
  const a = document.activeElement;
  const li = a && a.closest ? a.closest("#mats .line") : null;
  return li ? { key: li.dataset.key, field: a.dataset.field } : null;
}

function focusAgain(keep, newKey) {
  if (!keep) return;
  const key = newKey && keep.key === newKey.from ? newKey.to : keep.key;
  const box = document.querySelector(`#mats .line[data-key="${CSS.escape(key)}"] [data-field="${keep.field}"]`);
  if (box) box.focus();
}

function addLine(m, lines) {
  S.blank[m.what] = blanks(m, lines) + 1;
  render();
  const all = document.querySelectorAll(`#mats .line[data-key^="${CSS.escape(`new:${m.what}:`)}"] input.q`);
  if (all.length) all[all.length - 1].focus();
}

async function saveLine(m, r, li) {
  const key = li.dataset.key;
  const q = li.querySelector(".q").value;
  const n = li.querySelector(".n").value;
  const here = lineHere(r, key);
  if (!r && n === "") return;                       // a new line is saved once it has an amount
  if (!(Number(n) > 0)) {
    toast(t("st.m.need_amount"), true);
    return;
  }
  try {
    const d = await api("/api/stock/line", { op: "put", id: r ? r.id : "", what: m.what, name: m.name,
      quality: q, amount: Number(n), where: here.where, place: here.place });
    delete S.draft[key];
    if (!r && S.blank[m.what] !== undefined) S.blank[m.what] = Math.max(0, S.blank[m.what] - 1);
    const keep = focusNow();                         // where the focus went meanwhile (Tab: the next box)
    show(d);
    focusAgain(keep, { from: key, to: d.lot.id });
    toast(d.done === "merged" ? t("st.m.merged", { name: m.name, q: d.lot.quality, amount: amount(d.lot) })
      : t("st.m.saved", { name: m.name, q: d.lot.quality, amount: amount(d.lot) }));
  } catch (err) {
    toast(err.message, true);
  }
}

async function removeLine(m, r, key) {
  delete S.draft[key];
  if (!r) {
    const lines = linesOf(m, S.data.lots);
    S.blank[m.what] = Math.max(0, blanks(m, lines) - 1);
    render();
    return;
  }
  try {
    show(await api("/api/stock/line", { op: "remove", id: r.id }));
    toast(t("st.m.removed"));
  } catch (err) {
    toast(err.message, true);
  }
}

// your home: remembered (Only remember) or everything moved there (Move everything); another home than the one
// you set asks first, as you pick it once per patch in the game
async function setHome(only, sure) {
  const got = S.homeTouched ? choiceOf(S.homeSel) : { where: S.data.home || "", place: S.data.home_place || "" };
  if (!got) {
    toast(t("st.p.incomplete"), true);
    return;
  }
  if (!got.where) {
    toast(t("st.m.home_empty"), true);
    return;
  }
  try {
    const d = await api("/api/stock/home", { where: got.where, place: got.place, only, sure });
    show(d);
    if (d.ask) {
      S.homeAsk = { only };
      $("#homeWarnText").textContent = t("st.m.home_warn", { old: d.home, where: d.where });
      $("#homeWarn").hidden = false;
      $("#homeYes").focus();
      return;
    }
    closeHome();
    toast(d.done === "set" ? t("st.m.home_saved", { where: d.where })
      : t("st.m.home_done", { where: d.where, n: d.moved, m: d.merged }));
  } catch (err) {
    toast(err.message, true);
  }
}

function openHome() {
  S.homeSel = selOf(S.data.home_place || "", P.tree ? "" : S.data.home || "");
  S.homeTouched = false;
  drawHome();
  $("#homeWarn").hidden = true;
  $("#homeForm").hidden = false;
  const first = $("#homeWhere").querySelector("[data-step]");
  if (first) first.focus();
}

function drawHome() {
  const box = $("#homeWhere");
  box.replaceChildren(chooser(S.homeSel, (x) => { S.homeSel = x; S.homeTouched = true; }, () => {}));
  nowNote($("#homeNow"), S.homeTouched ? null : { where: S.data.home || "", place: S.data.home_place || "" });
}

function closeHome() {
  S.homeAsk = null;
  $("#homeWarn").hidden = true;
  $("#homeForm").hidden = true;
}

async function keepHome() {
  try {
    const d = await api("/api/stock/home", { op: "cancel" });
    show(d);
    closeHome();
    toast(t("st.m.home_kept", { old: d.home }));
  } catch (err) {
    toast(err.message, true);
  }
}

// ------------------------------------------------------------------ History (right): every change, and from where
function howText(e) {
  if (e.how === "contract") return t("st.h.how.contract", { title: e.title });
  if (e.how === "past") return t("st.h.how.past", { n: e.n });
  if (e.how === "undo") {
    const past = t("st.h.how.past", { n: e.n });           // in the middle of a sentence: no capital
    return t("st.h.how.undo", { title: e.title || past.charAt(0).toLowerCase() + past.slice(1) });
  }
  if (e.how === "home") return t("st.h.how.home", { title: e.title });
  if (e.how === "craft" && e.title) return t("st.h.how.craft_title", { title: e.title });
  if (e.how === "uncraft") return t("st.h.how.uncraft", { title: e.title || t("st.u.a_recipe") });
  return t(e.how === "craft" ? "st.h.how.craft" : "st.h.how.hand");
}

function historyRow(x) {
  const n = x.kind === "material" ? `${nf3().format(Math.abs(x.delta))} SCU` : t("cr.pieces", { n: Math.abs(x.delta) });
  const q = x.kind === "material" || x.quality ? ` q${x.quality}` : "";
  return el("li", { class: x.delta < 0 ? "off" : "", text: `${x.delta < 0 ? "\u2212" : "+"}${n} ${x.name}${q}${x.where ? `, ${x.where}` : ""}` });
}

function renderHistory(words) {
  const f = $("#hFilter").value;
  const shown = (S.data.history || []).filter((e) => (f === "all" || (f === "hand" ? e.how === "hand"
    : ["contract", "past", "undo"].indexOf(e.how) >= 0))
    && (!words.length || words.every((w) => fold(`${e.title} ${e.rows.map((x) => `${x.name} ${x.where}`).join(" ")}`).includes(w))));
  $("#hList").replaceChildren(...(shown.length ? shown.map((e) => el("li", {},
    el("div", { class: "head" }, el("b", { text: howText(e) }), el("small", { text: when(e.t, true) })),
    el("ul", {}, ...e.rows.map(historyRow)), undoBox(e))) : [el("li", { class: "off", text: t("st.h.none") })]));
}

// a Made one: Undo (only when you did not make it after all: a warning first)
function undoBox(e) {
  if (e.how !== "craft") return null;
  if (e.undone) return el("p", { class: "small", text: t("st.u.undone") });
  if (!e.can_undo) return null;
  if (S.undoAsk !== e.id) {
    return el("div", { class: "undokeys" }, el("button", { type: "button", class: "key small-key",
      onclick: () => { S.undoAsk = e.id; render(); } }, t("st.u.undo")));
  }
  return el("div", { class: "homewarn", role: "alert" },
    el("p", { text: t("st.u.warn") }),
    el("button", { type: "button", class: "key", onclick: () => uncraft(e) }, t("st.u.yes")),
    el("button", { type: "button", class: "key", onclick: () => { S.undoAsk = null; render(); } }, t("st.u.cancel")));
}

async function uncraft(e) {
  try {
    const d = await api("/api/stock/uncraft", { id: e.id, channel: S.data.channel });
    S.undoAsk = null;
    show(d);
    toast(t("st.u.done", { title: e.title || t("st.u.a_recipe") }));
  } catch (err) {
    toast(err.message, true);
  }
}

// in how many recipes the game uses it: a link to the crafting window, on that material
function usedIn(x) {
  const list = x.kind === "material" ? S.data.materials : S.data.items;
  const hit = list.find((m) => m.id === x.what) || (x.kind === "item" && list.find((m) => fold(m.name) === fold(x.name)));
  if (!hit || !hit.used) return null;
  const key = `${x.kind === "material" ? "m" : "i"}:${hit.id}`;
  return el("a", { class: "used", href: `/crafting?material=${encodeURIComponent(key)}` }, t("st.used_in", { n: hit.used }));
}

// a lot whose place is not one of the game's places (places.json from Read the game files): choose one
function pickTag(r) {
  return S.data.places && r && r.pick ? el("span", { class: "placetag", text: t("st.pick") }) : null;
}

function lotRow(r) {
  return el("li", { class: "lot" + (S.editing === r.id ? " editing" : "") },
    el("span", { class: "n", text: amount(r) }),
    el("span", { class: "q" }, el("b", { data: { q: r.quality >= 900 ? "high" : "" }, text: `q${r.quality}` })),
    el("span", { class: "where", title: r.at || r.where || undefined }, r.at || r.where || "", pickTag(r)),
    el("span", { class: "keys" },
      el("button", { type: "button", class: "key small-key", onclick: () => edit(r) }, t("st.edit")),
      el("button", { type: "button", class: "key small-key", "aria-label": t("st.remove", { name: r.name }),
        onclick: () => change({ op: "remove", id: r.id }, doneText) }, "×")));
}

// ------------------------------------------------------------------ choosing a place: three lists
// System, then station, planet or moon (with the cities of the star itself, Levski, and In space for its other
// places), then the place; a station or city is the place itself. Other place… at the end of the third list
// takes your own text (no id: it keeps Choose a place). From the game files (GET /api/stock/places).
const P = { tree: null, node: {}, at: {} };     // node: id -> {name, path}; at: id -> where it is chosen {sys, body, place}

async function loadPlaces(channel) {
  const d = await api(`/api/stock/places?channel=${encodeURIComponent(channel || "")}`);
  P.tree = d.places;
  P.node = {};
  P.at = {};
  if (!P.tree) return;
  const put = (id, name, path, at) => { P.node[id] = { name, path: path.join(" \u203a ") }; P.at[id] = at; };
  for (const s of P.tree.systems) {
    for (const x of s.places || []) {
      if (x.kind === "city") put(x.id, x.name, [s.name, x.name], { sys: s.id, body: `c:${x.id}`, place: "" });
      else put(x.id, x.name, [s.name, x.name], { sys: s.id, body: "space", place: x.id });
    }
    for (const b of s.bodies || []) {
      if (b.kind === "station") put(b.id, b.name, [s.name, b.name], { sys: s.id, body: b.id, place: "" });
      for (const x of b.places || []) put(x.id, x.name, [s.name, b.name, x.name], { sys: s.id, body: b.id, place: x.id });
    }
  }
}

function pathOf(id) {
  return id && P.node[id] ? P.node[id].path : "";
}

// what the three lists show for a place (its id), or your own text in Other place…
function selOf(id, other) {
  if (id && P.at[id]) return Object.assign({ other: "" }, P.at[id]);
  return { sys: "", body: "", place: other ? "other" : "", other: other || "" };
}

function systemOf(sel) {
  return P.tree ? P.tree.systems.find((s) => s.id === sel.sys) || null : null;
}

function bodyOf(sel) {
  const s = systemOf(sel);
  return s ? (s.bodies || []).find((b) => b.id === sel.body) || null : null;
}

// the third list: the places of that planet or moon (or station), or In space: the star's other places
function placesOf(sel) {
  const s = systemOf(sel);
  if (!s) return [];
  if (sel.body === "space") return (s.places || []).filter((x) => x.kind !== "city");
  const b = bodyOf(sel);
  return b ? b.places || [] : [];
}

// {where, place} for what is chosen; null while the last list still waits; no place: {where: "", place: ""}
function choiceOf(sel) {
  if (!P.tree) return sel.other.trim() ? { where: sel.other.trim(), place: "" } : { where: "", place: "" };
  if (sel.place === "other") return sel.other.trim() ? { where: sel.other.trim(), place: "" } : null;
  if (!sel.sys) return { where: "", place: "" };
  if (!sel.body) return null;
  if (sel.place) return P.node[sel.place] ? { where: P.node[sel.place].name, place: sel.place } : null;
  if (sel.body.indexOf("c:") === 0) {
    const id = sel.body.slice(2);
    return P.node[id] ? { where: P.node[id].name, place: id } : null;
  }
  const b = bodyOf(sel);
  return b && b.kind === "station" ? { where: b.name, place: b.id } : null;
}

// the three lists for sel; changed(sel) on every choice, done({where, place}) once it is a place
function chooser(sel, changed, done) {
  const box = el("span", { class: "chooser" });
  const pick = (label, step, options, value, onPick, off) => el("label", {}, el("span", { text: label }),
    el("select", { data: { step }, disabled: off || undefined, onchange: (e) => onPick(e.currentTarget.value) },
      ...options.map((o) => (o.group
        ? el("optgroup", { label: o.group }, ...o.items.map((x) => el("option", { value: x.value, selected: x.value === value || undefined }, x.text)))
        : el("option", { value: o.value, selected: o.value === value || undefined }, o.text)))));
  const opt = (value, text) => ({ value, text });
  const draw = (focus) => {
    const kids = [];
    if (!P.tree) {
      kids.push(pick(t("st.p.system"), "1", [opt("", t("st.p.no_places"))], "", () => {}, true));
    } else {
      kids.push(pick(t("st.p.system"), "1", [opt("", t("st.p.choose"))].concat(P.tree.systems.map((s) => opt(s.id, s.name))),
        sel.sys, (v) => { sel = { sys: v, body: "", place: "", other: "" }; step(2); }));
      const s = systemOf(sel);
      if (s) {
        const bodies = s.bodies || [];
        const group = (name, kind, text) => {
          const items = bodies.filter((b) => b.kind === kind).map((b) => opt(b.id, text ? text(b) : b.name));
          return items.length ? [{ group: name, items }] : [];
        };
        const cities = (s.places || []).filter((x) => x.kind === "city").map((x) => opt(`c:${x.id}`, x.name));
        const space = (s.places || []).some((x) => x.kind !== "city") ? [opt("space", t("st.p.space"))] : [];
        kids.push(pick(t("st.p.body"), "2", [opt("", t("st.p.choose"))]
          .concat(group(t("st.p.planets"), "planet"), group(t("st.p.moons"), "moon", (b) => (b.of ? `${b.name} (${b.of})` : b.name)),
            group(t("st.p.stations"), "station"), cities.length ? [{ group: t("st.p.cities"), items: cities }] : [], space),
        sel.body, (v) => { sel = { sys: sel.sys, body: v, place: "", other: "" }; step(3); }));
      }
      if (s && sel.body) {
        const b = bodyOf(sel);
        const here = placesOf(sel).map((x) => opt(x.id, x.name));
        if (sel.body.indexOf("c:") === 0 || (b && b.kind === "station" && !here.length)) {
          kids.push(pick(t("st.p.place"), "3", [opt("", "\u2014")], "", () => {}, true));   // the place itself
        } else {
          const first = b && b.kind === "station" ? opt("", t("st.p.self")) : opt("", t("st.p.choose"));
          kids.push(pick(t("st.p.place"), "3", [first].concat(here, [opt("other", t("st.p.other"))]), sel.place,
            (v) => { sel = { sys: sel.sys, body: sel.body, place: v, other: "" }; step(v === "other" ? 4 : 0); }));
        }
      }
    }
    if (!P.tree || sel.place === "other") {
      kids.push(el("label", { class: "other" }, el("span", { text: t("st.p.other") }),
        el("input", { type: "text", maxlength: "60", value: sel.other, placeholder: t("st.p.other_ph"), data: { step: "4" },
          oninput: (e) => { sel = Object.assign({}, sel, { other: e.currentTarget.value }); changed(sel); },
          onchange: () => { const got = choiceOf(sel); if (got && got.where) done(got); },
          onkeydown: (e) => { if (e.key === "Enter") { e.preventDefault(); e.currentTarget.blur(); } } })));
    }
    box.replaceChildren(...kids);
    const f = focus ? box.querySelector(`[data-step="${focus}"]`) : null;
    if (f && !f.disabled) f.focus();
  };
  const step = (next) => {
    changed(sel);
    draw(next);
    const got = choiceOf(sel);
    if (got && got.where && next !== 4) done(got);
  };
  draw(0);
  return box;
}

// under the lists: the place as it is now, when it is not one of the game's (typed before, or Other place…)
function nowNote(n, here) {
  const show = !!(P.tree && here && here.where && !(here.place && P.node[here.place]));
  n.hidden = !show;
  n.textContent = show ? t("st.p.now", { where: here.where }) : "";
}

function setFormPlace(where, place) {
  S.formInit = { where, place };
  S.formSel = selOf(place, P.tree ? "" : where);           // without the game's places: your own text
  S.formTouched = false;
  const box = $("#where");
  box.replaceChildren(chooser(S.formSel, (x) => { S.formSel = x; S.formTouched = true; nowNote($("#whereNow"), null); }, () => {}));
  nowNote($("#whereNow"), S.formInit);
}

// ------------------------------------------------------------------ the form (right)
function edit(r) {
  S.editing = r.id;
  document.querySelector(`input[name="kind"][value="${r.kind}"]`).checked = true;
  fillNames();
  $("#what").value = r.name;
  $("#amount").value = r.amount;
  $("#quality").value = r.quality;
  setFormPlace(r.where || "", r.place || "");
  $("#save").textContent = t("st.save");
  $("#addHead").textContent = t("st.edit_title");
  $("#cancel").hidden = false;
  render();
  $("#amount").focus();
}

function reset() {
  S.editing = null;
  $("#lotForm").reset();
  setFormPlace((S.data && S.data.home) || "", (S.data && S.data.home_place) || "");
  fillNames();
  $("#save").textContent = t("st.add");
  $("#addHead").textContent = t("st.add_title");
  $("#cancel").hidden = true;
  render();
}

async function change(body, done) {
  try {
    const d = await api("/api/stock/lot", body);
    show(d);
    if (done) toast(typeof done === "function" ? done(d) : done);
    return true;
  } catch (err) {
    toast(err.message, true);
    return false;
  }
}

// what the form did, as ST06 says it: added (or onto the lot of the same quality and place), saved, removed
function lotText(r) {
  return `${r.name} q${r.quality}, ${amount(r)}${r.where ? `, ${r.where}` : ""}`;
}

function doneText(d) {
  const x = d.done || {};
  if (x.how === "merged") return t("st.f.merged", { name: x.lot.name, q: String(x.lot.quality), amount: amount(x.lot) });
  if (x.how === "added") return t("st.f.added", { what: lotText(x.lot) });
  if (x.how === "saved") return t("st.f.saved", { what: lotText(x.lot) });
  if (x.how === "removed" && x.lot) return t("st.f.removed", { what: lotText(x.lot) });
  return t("st.removed");
}

// ------------------------------------------------------------------ From your contracts (right, below the form)
const C = { busy: false };

function when(iso, withTime) {
  const d = new Date(iso);
  if (!iso || isNaN(d.getTime())) return iso || "";
  return withTime ? d.toLocaleString(I18N.locale, { dateStyle: "medium", timeStyle: "short" })
    : d.toLocaleDateString(I18N.locale, { dateStyle: "medium" });
}

function thing(r, sign) {
  const n = r.unit === "scu" ? `${nf3().format(r.amount)} SCU` : nf3().format(r.amount);
  return `${sign}${n} ${r.name}`;
}

function thingList(gives, took) {
  return el("ul", { class: "things" },
    ...(gives || []).map((r) => el("li", { text: thing(r, "+") })),
    ...(took || []).map((r) => el("li", { class: "took", text: thing(r, "\u2212") })));
}

function notes(e) {
  const out = [];
  if (e.first_titles && e.first_titles.length) out.push(el("p", { class: "note", text: t("st.c.first_titles", { titles: e.first_titles.join(", ") }) }));
  if (e.short && e.short.length) out.push(el("p", { class: "note", text: t("st.c.short", { items: e.short.map((r) => thing(r, "")).join(", ") }) }));
  for (const s of e.skipped || []) {
    out.push(el("p", { class: "note", text: s.how === "unsure"
      ? t("st.c.unsure", { title: s.title, options: (s.options || []).map((o) => o.map((r) => thing(r, "")).join(", ")).join(` ${t("st.c.or")} `) })
      : t("st.c.random", { title: s.title }) }));
  }
  return out;
}

function entryRow(e) {
  const past = e.kind === "past";
  return el("li", { class: e.undone ? "undone" : "" },
    el("div", { class: "head" },
      el("b", { text: past ? t("st.c.past_entry", { n: e.n }) : e.title }),
      el("small", { text: past ? when(e.at, true) : when(e.t, true) }),
      e.first ? el("small", { text: t("st.c.first") }) : null,
      e.undone ? el("small", { text: t("st.c.undone") }) : null,
      e.undo ? el("button", { type: "button", class: "key small-key", onclick: () => undoEntry(e.id) }, t("st.c.undo")) : null),
    (e.gives && e.gives.length) || (e.took && e.took.length) ? thingList(e.gives, e.took) : null,
    ...notes(e));
}

function showContracts(d) {
  $("#ctSum").textContent = d.log === false ? t("st.c.no_log", { channel: d.channel }) : !d.data ? t("st.c.no_data")
    : !d.started ? t("st.c.sum_not_yet") : t("st.c.sum_since", { n: d.total || 0, since: when(d.started, false) });
  const status = $("#ctStatus");
  const kids = [];
  if (d.log === false) status.textContent = t("st.c.no_log", { channel: d.channel });
  else if (!d.data) status.textContent = t("st.c.no_data");
  else if (!d.started) {
    const p = d.past;
    status.textContent = t("st.c.past", { n: p.completed, since: when(p.since, false) });
    if (p.contracts) kids.push(el("p", { class: "small", text: t("st.c.would", { n: p.contracts }) }), thingList(p.gives, p.asks));
    else kids.push(el("p", { class: "small", text: t("st.c.nothing_past") }));
    kids.push(...notes(p));
    if (p.waiting) kids.push(el("p", { class: "note", text: t("st.c.waiting", { n: p.waiting }) }));
    kids.push(el("button", { type: "button", class: "key go", id: "countPast", onclick: (ev) => countPast(ev.currentTarget) }, t("st.c.count_past")),
      el("p", { class: "note", text: t("st.c.past_note") }));
  } else status.textContent = t("st.c.since", { since: when(d.started, true) });
  if (d.started) {
    if (d.waiting) kids.push(el("p", { class: "note", text: t("st.c.waiting", { n: d.waiting }) }));
    kids.push(d.entries.length ? el("ul", { class: "entries" }, ...d.entries.map(entryRow))
      : el("p", { class: "note", text: t("st.c.none_yet") }));
  }
  $("#ctBody").replaceChildren(...kids);
}

function afterContracts(d) {
  if (d.state) show(d.state);
  showContracts(d);
}

async function loadContracts(opened) {
  if (C.busy) return;
  C.busy = true;
  try {
    const d = await api(`/api/stock/contracts${opened ? "?opened=1" : ""}`);
    afterContracts(d);
    const n = (d.counted || []).length;
    if (n === 1) toast(t("st.c.counted", { title: d.counted[0].title }));
    else if (n > 1) toast(t("st.c.counted_n", { n }));
  } catch (err) {
    toast(err.message, true);
  } finally {
    C.busy = false;
  }
}

async function countPast(button) {
  button.disabled = true;
  try {
    afterContracts(await api("/api/stock/contracts", { op: "past" }));
    toast(t("st.c.counted_past"));
  } catch (err) {
    button.disabled = false;
    toast(err.message, true);
  }
}

async function undoEntry(id) {
  try {
    afterContracts(await api("/api/stock/contracts", { op: "undo", id }));
    toast(t("st.c.undo_done"));
  } catch (err) {
    toast(err.message, true);
  }
}

// Read the game files, as in the setup window (one job: python -m bridge.scdata; GD01 and ST07 in setup.log): then
// the places for the three lists and the names are new, and ST08 counts your lots again
async function readGame() {
  const key = $("#readGame");
  key.disabled = true;
  key.textContent = t("st.read_busy");
  try {
    let j = (await api("/api/gamedata", { channel: S.data ? S.data.channel : "" })).job;
    while (j && j.running) {
      await new Promise((ok) => setTimeout(ok, 700));
      j = (await api("/api/job")).job;
    }
    if (j && j.rc === 0) toast(t("st.read_done"));
    else toast(t("st.read_fail", { rc: j ? String(j.rc) : "?" }), true);
    await load(false, true);
  } catch (err) {
    toast(err.message, true);
  } finally {
    key.disabled = false;
    key.textContent = t("st.read");
  }
}

function wire() {
  $("#readGame").addEventListener("click", readGame);
  $("#search").addEventListener("input", render);
  $("#hFilter").addEventListener("change", render);
  $("#homeOpen").addEventListener("click", openHome);
  $("#homeCancel").addEventListener("click", closeHome);
  $("#homeOnly").addEventListener("click", () => setHome(true, false));
  $("#homeForm").addEventListener("submit", (e) => { e.preventDefault(); setHome(false, false); });
  $("#homeYes").addEventListener("click", () => setHome(S.homeAsk ? S.homeAsk.only : true, true));
  $("#homeNo").addEventListener("click", keepHome);
  for (const r of document.querySelectorAll('input[name="kind"]')) r.addEventListener("change", fillNames);
  $("#cancel").addEventListener("click", reset);
  $("#lotForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const what = picked($("#what").value);
    if (!what.what) return;
    const here = S.formTouched ? choiceOf(S.formSel) : S.formInit;
    if (!here) {
      toast(t("st.p.incomplete"), true);
      return;
    }
    const body = { kind: kind(), ...what, amount: Number($("#amount").value), quality: $("#quality").value,
      where: here.where, place: here.place };
    const editing = S.editing;
    const ok = await change(editing ? { op: "change", id: editing, ...body } : { op: "add", ...body }, doneText);
    if (ok) {
      reset();
      $("#what").focus();
    }
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && S.data) load().then(() => loadContracts(false)).catch(() => {});
  });
}

wire();
load(true).then(() => loadContracts(true)).catch((err) => toast(err.message, true));
