// SC Cockpit Relay crafting: every recipe from Star Citizen's own files and a shopping list with the quality
// to look for in every slot. A page of the plugin crafting (bridge/plugins/processors/crafting/), served by
// the setup (bridge/setup.py, /crafting) only while that plugin is on; its API is the plugin's window.py.
// The recipes come from your own game files (python -m bridge.scdata → cache/sc/crafting.json, data.py); the
// list, your quality and your ticks are kept in cache/crafting-list.json (shop.py), which also works it out.
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const TOKEN = document.querySelector('meta[name="setup-token"]').content;
const t = (key, p) => I18N.t(key, p);
const PAGE = 150;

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

const fold = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/["“”„']/g, "").toLowerCase();
const num = (v, max = 3) => Number(v).toLocaleString(I18N.locale, { maximumFractionDigits: max });
const scu = (v) => `${num(v)} SCU`;
const factor = (f) => `×${Number(f).toLocaleString(I18N.locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const kindName = (k) => t(`cr.kind.${k}`);
function duration(s) {
  if (!s) return "—";
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return h ? t("cr.hm", { h, m }) : m ? t("cr.ms", { m, s: sec }) : t("cr.s", { s: sec });
}
const day = (iso) => {
  const d = new Date(iso);
  return isNaN(d) ? "" : d.toLocaleDateString(I18N.locale, { day: "numeric", month: "short", year: "numeric" });
};
const qualityText = (q) => (q > 0 ? t("cr.q.at_least", { q: String(q) }) : t("cr.q.any"));

// ------------------------------------------------------------------ state
const S = {
  channel: new URLSearchParams(location.search).get("channel") || "",
  view: "list",
  shown: PAGE,
  data: null,               // the answer of /api/crafting
  list: null,               // the worked-out shopping list (shop.py)
  settings: null,
  recipe: null,             // the recipe shown in the Recipe tab
  open: new Set(),          // items on the list with their slots shown
  shared: [],               // lists others gave you (share.py)
  shareFile: null,          // the last list made to share, for Save as a file
  make: null,               // What I can make: your blueprints against what you hold (make.py)
  makeShown: PAGE,
  mat: new URLSearchParams(location.search).get("material") || "",   // a material to start on (the inventory page)
};

// ------------------------------------------------------------------ loading
async function load() {
  const d = await api(`/api/crafting?channel=${encodeURIComponent(S.channel)}`);
  const first = !S.data;
  if (first) {
    const q = new URLSearchParams(location.search).get("lang");
    await I18N.use(q in I18N.LANGS ? q : d.language in I18N.LANGS ? d.language : I18N.browser());
  }
  S.channel = d.channel;
  S.shared = d.shared || [];
  renderChannels(d.channels || []);
  if (!d.exists) {
    S.data = null;
    $("#main").hidden = true;
    showNotice(t("cr.no_data", { channel: d.channel }), true);
    renderListLamp();
    return;
  }
  $("#notice").hidden = true;
  $("#main").hidden = false;
  S.data = d;
  for (const r of d.recipes) r.text = fold(`${r.name} ${kindName(r.kind)} ${r.category} ${r.bp}`);
  S.list = d.list;
  S.settings = d.settings;
  $("#made").textContent = t("ms.made", { date: d.made || "?", build: d.build || d.channel });
  fillKinds();
  fillMaterials();
  $("#mineKey").hidden = !d.owned;
  renderRecipes();
  renderList();
  renderMatters();
  renderOthers();
  if (S.recipe) await showRecipe(S.recipe.bp, false);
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

function renderChannels(chans) {
  const box = $("#chans");
  box.replaceChildren(...chans.map((ch) => el("button", {
    type: "button", class: "chan", "aria-pressed": String(ch === S.channel),
    onclick: () => {
      if (ch !== S.channel) { S.channel = ch; S.recipe = null; load().catch((e) => toast(e.message, true)); }
    },
  }, el("b", { text: ch }))));
  box.hidden = chans.length < 2;
}

function renderListLamp() {
  const lamp = $("#annList");
  const n = S.list ? S.list.items.length : 0;
  lamp.dataset.s = n ? "on" : "off";
  $("#annListText").textContent = S.list ? t("cr.items_n", { n }) : "—";
  $("#listBadge").textContent = n ? String(n) : "";
}

// ------------------------------------------------------------------ views
function setView(v) {
  S.view = v;
  for (const [id, name] of [["tabList", "list"], ["tabRecipe", "recipe"], ["tabMake", "make"], ["tabMatters", "matters"], ["tabOthers", "others"]]) {
    $(`#${id}`).setAttribute("aria-selected", String(name === v));
  }
  $("#viewList").hidden = v !== "list";
  $("#viewRecipe").hidden = v !== "recipe";
  $("#viewMake").hidden = v !== "make";
  if (v === "make") loadMake().catch((err) => toast(err.message, true));
  $("#viewMatters").hidden = v !== "matters";
  $("#viewOthers").hidden = v !== "others";
}

// ------------------------------------------------------------------ recipes (left)
function fillKinds() {
  const kinds = [...new Set(S.data.recipes.map((r) => r.kind))].sort((a, z) => kindName(a).localeCompare(kindName(z), I18N.locale));
  const sel = $("#kind");
  const keep = sel.value;
  sel.replaceChildren(el("option", { value: "", text: t("ms.all_kinds") }),
    ...kinds.map((k) => el("option", { value: k, text: kindName(k) })));
  sel.value = kinds.includes(keep) ? keep : "";
}

function onList(bp) {
  return S.list ? S.list.items.find((it) => it.bp === bp) : null;
}

// a material or item a recipe takes: "m:Copper", "i:salvage_part_01" (window.py uses())
const useKey = (u) => `${u[0]}:${u[1]}`;
const useName = (u) => (u[0] === "m" ? ((S.data.materials[u[1]] || {}).name || u[1]) : (S.data.items[u[1]] || u[1]));

function fillMaterials() {
  const count = {};
  const named = {};
  for (const r of S.data.recipes) {
    for (const u of r.uses) {
      count[useKey(u)] = (count[useKey(u)] || 0) + 1;
      named[useKey(u)] = useName(u);
    }
  }
  const sel = $("#mat");
  const keep = sel.value || S.mat;
  S.mat = "";
  const keys = Object.keys(count).sort((a, z) => named[a].localeCompare(named[z], I18N.locale));
  const group = (prefix, label) => {
    const g = el("optgroup", { label });
    g.append(...keys.filter((k) => k.startsWith(prefix)).map((k) => el("option", { value: k, text: `${named[k]} (${count[k]})` })));
    return g;
  };
  sel.replaceChildren(el("option", { value: "", text: t("cr.material_all") }),
    group("m:", t("cr.materials_group")), group("i:", t("cr.items_group")));
  // the inventory page links with the key, or with a bare material or item id
  const hit = count[keep] ? keep : keys.find((k) => k.slice(2) === keep) || "";
  sel.value = hit;
}

function renderRecipes() {
  const words = fold($("#search").value).split(/\s+/).filter(Boolean);
  const kind = $("#kind").value;
  const mat = $("#mat").value;
  const mine = S.data.owned && $("#mineOnly").checked;
  const rows = S.data.recipes.filter((r) => (!kind || r.kind === kind) && (!mine || r.mine)
    && (!mat || r.uses.some((u) => useKey(u) === mat)) && words.every((w) => r.text.includes(w)));
  rows.sort((a, z) => a.name.localeCompare(z.name, I18N.locale));
  $("#count").textContent = t("cr.count", { n: rows.length, all: S.data.recipes.length });
  const box = $("#rows");
  if (!rows.length) {
    box.replaceChildren(el("li", { class: "empty-note", text: t("cr.none_found") }));
    $("#more").hidden = true;
    return;
  }
  box.replaceChildren(...rows.slice(0, S.shown).map((r) => {
    const have = onList(r.bp);
    const sub = [kindName(r.kind), r.size != null ? t("cr.size", { n: r.size }) : "", r.none ? t("cr.no_quality") : ""]
      .filter(Boolean).join(" · ");
    const u = mat ? r.uses.find((x) => useKey(x) === mat) : null;
    const takes = u ? `${useName(u)} ${u[0] === "m" ? scu(u[2]) : t("cr.pieces", { n: u[2] })}${u[3] > 0 ? ` ${qualityText(u[3])}` : ""}` : "";
    return el("li", { "aria-current": S.recipe && S.recipe.bp === r.bp ? "true" : null },
      el("button", { type: "button", class: "row", onclick: () => showRecipe(r.bp) },
        el("span", { class: "name" }, el("b", { text: r.name },
          S.data.owned && r.mine ? el("span", { class: "mine", text: t("cr.mine") }) : null),
        el("small", { text: sub }), takes ? el("small", { class: "takes", text: takes }) : null)),
      el("button", {
        type: "button", class: "add", "aria-label": t("cr.add_one", { name: r.name }), title: t("cr.add_one", { name: r.name }),
        onclick: () => addItem(r.bp),
      }, have ? el("span", { class: "n", text: `${have.count}` }) : "+"));
  }));
  $("#more").hidden = rows.length <= S.shown;
}

// ------------------------------------------------------------------ the shopping list (right)
async function addItem(bp, count = 1) {
  try {
    const d = await api("/api/crafting/list", { channel: S.channel, op: "add", bp, count });
    S.list = d.list;
    const it = onList(bp);
    toast(t("cr.added", { name: it ? it.name : bp, n: it ? it.count : count }));
    renderList();
    renderRecipes();
    if (S.recipe && S.recipe.bp === bp) await showRecipe(bp, false);
  } catch (err) {
    toast(err.message, true);
  }
}

async function changeList(body, done) {
  try {
    const d = await api("/api/crafting/list", { channel: S.channel, ...body });
    S.list = d.list;
    if (done) toast(typeof done === "function" ? done(d) : done);
    renderList();
    renderRecipes();
    if (S.recipe && (!body.bp || S.recipe.bp === body.bp)) await showRecipe(S.recipe.bp, false);
  } catch (err) {
    toast(err.message, true);
  }
}

function why(slot) {
  if (slot.why === "important") return t("cr.why.important");
  if (slot.why === "best") return t("cr.why.best");
  if (slot.why === "zero") return t("cr.why.zero");
  if (slot.why === "check") return t("cr.why.check");
  if (slot.why === "min") return t("cr.why.min");
  return t("cr.why.none");
}

function qualityCell(q, whyText, tag = "td") {
  return el(tag, { class: "q" }, el("b", { text: qualityText(q) }), whyText ? el("small", { text: whyText }) : null);
}

function renderTotals() {
  const hold = !!S.list.stock;               // the plugin stock keeps what you hold: per quality, how much of it
  const head = el("thead", {}, el("tr", {},
    el("th", { text: t("cr.col.what") }), el("th", { class: "num", text: t("cr.col.total") }),
    el("th", { text: t("cr.col.by_quality") })));
  const rows = S.list.totals.map((r) => {
    const amount = (v) => (r.kind === "material" ? scu(v) : t("cr.pieces", { n: v }));
    return el("tr", {},
      el("td", {}, el("b", { text: r.name }), r.kind === "item" ? el("small", { text: t("cr.an_item") }) : null),
      el("td", { class: "num", text: amount(r.amount) }),
      el("td", {}, el("ul", { class: "byq" }, ...r.by.map((b) => el("li", {
        title: b.for.join(", "),
      }, el("span", { class: "qchip", data: { q: b.quality >= 900 ? "high" : b.quality > 0 ? "mid" : "any" }, text: qualityText(b.quality) }),
      el("span", { class: "num", text: amount(b.amount) }),
      hold ? el("span", { class: "hold", data: { ok: String(b.have >= b.amount - 1e-6) },
        title: t("cr.hold.all", { amount: amount(r.have_all) }),
        text: b.have >= b.amount - 1e-6 ? t("cr.hold.enough") : t("cr.hold.short", { amount: amount(Math.round((b.amount - b.have) * 10000) / 10000) }) }) : null)))));
  });
  $("#totals").replaceChildren(head, el("tbody", {}, ...rows));
}

function setCount(it, n) {
  return changeList({ op: "count", bp: it.bp, count: n },
    n > 0 ? t("cr.done.count", { name: it.name, n: String(n) }) : t("cr.done.removed", { name: it.name }));
}

function renderItem(it) {
  const open = S.open.has(it.bp);
  const stats = (S.data && S.data.stats) || {};
  const head = el("div", { class: "ihead" },
    el("button", {
      type: "button", class: "link", "aria-expanded": String(open),
      onclick: () => { if (open) S.open.delete(it.bp); else S.open.add(it.bp); renderList(); },
    }, it.name),
    el("small", { text: [kindName(it.kind), it.pick < it.of ? t("cr.pick", { n: it.pick, of: it.of }) : "",
      duration(it.time)].filter(Boolean).join(" · ") }),
    el("div", { class: "stepper", role: "group", "aria-label": t("cr.how_many", { name: it.name }) },
      el("button", { type: "button", class: "key", "aria-label": t("cr.less"),
        onclick: () => setCount(it, it.count - 1) }, "−"),
      el("input", { type: "number", min: "0", max: "999", value: String(it.count), "aria-label": t("cr.count_of", { name: it.name }),
        onchange: (e) => setCount(it, Math.max(0, Math.min(999, parseInt(e.target.value, 10) || 0))) }),
      el("button", { type: "button", class: "key", "aria-label": t("cr.more"),
        onclick: () => setCount(it, it.count + 1) }, "+")),
    el("button", { type: "button", class: "key remove", "aria-label": t("cr.remove", { name: it.name }), title: t("cr.remove", { name: it.name }),
      onclick: () => setCount(it, 0) }, "×"));
  if (!open) return el("li", {}, head);

  const live = [...new Set(it.slots.flatMap((s) => s.stats))];
  const ticks = live.length ? el("fieldset", { class: "ticks" },
    el("legend", { text: t("cr.item_ticks") }),
    ...live.map((sid) => el("label", { class: "check" },
      el("input", { type: "checkbox", checked: it.important.includes(sid),
        onchange: (e) => changeList({ op: "tick", bp: it.bp, stat: sid, value: e.target.checked },
          t(e.target.checked ? "cr.done.tick_on" : "cr.done.tick_off", { name: it.name, stat: (stats[sid] || {}).name || sid })) }),
      el("span", { text: (stats[sid] || {}).name || sid }))),
    qualityInput(it.own_quality, it.inherited_quality, t("cr.item_quality"),
      (q) => changeList({ op: "quality", bp: it.bp, quality: q },
        q === null ? t("cr.done.quality_kind", { name: it.name }) : t("cr.done.quality", { name: it.name, q: String(q) }))))
    : el("p", { class: "small", text: t("cr.no_quality_item") });
  const table = el("table", { class: "ctable slots" },
    el("thead", {}, el("tr", {}, el("th", { text: t("cr.col.slot") }), el("th", { text: t("cr.col.what") }),
      el("th", { class: "num", text: t("cr.col.amount") }), el("th", { text: t("cr.col.quality") }))),
    el("tbody", {}, ...it.slots.map((s) => el("tr", { class: s.important ? "imp" : null },
      el("td", {}, el("b", { text: s.name }), s.stats.length ? el("small", { text: s.stats.map((x) => (stats[x] || {}).name || x).join(", ") }) : null),
      el("td", { text: s.what || "?" }),
      el("td", { class: "num", text: s.material ? scu(s.amount) : t("cr.pieces", { n: s.amount }) }),
      qualityCell(s.quality, why(s))))));
  return el("li", { class: "open" }, head, ticks, el("div", { class: "tablewrap" }, table));
}

function renderList() {
  renderListLamp();
  const L = S.list;
  const empty = !L || !L.items.length;
  $("#listEmpty").hidden = !empty;
  $("#listBody").hidden = empty;
  if (empty) return;
  $("#listSum").textContent = t("cr.list.sum", { n: L.items.reduce((a, it) => a + it.count, 0), time: duration(L.time) });
  renderTotals();
  $("#items").replaceChildren(...L.items.map(renderItem));
  if (L.missing && L.missing.length) toast(t("cr.missing", { n: L.missing.length }), true);
}

// ------------------------------------------------------------------ one recipe
function effectText(s) {
  if (s.effect === "none") return t("cr.effect.none");
  if (s.effect === "steps") return t("cr.effect.steps");
  return t("cr.effect.line");
}

function curveText(st) {
  const c = st.curve;
  if (c.some((r) => r[4])) {             // steps: a whole number added from one quality to the next
    return c.map((r) => `${r[2] > 0 ? "+" : r[2] < 0 ? "−" : "±"}${Math.abs(r[2])} (${r[0]}–${r[1]})`).join(" · ");
  }
  const at = (q) => {
    let f = 1;
    for (const [lo, hi, a, b] of c) if (lo <= q && q <= hi) f = a + (hi > lo ? (q - lo) / (hi - lo) : 0) * (b - a);
    return f;
  };
  return [0, 500, 1000].map((q) => factor(at(q))).join(" · ");
}

async function showRecipe(bp, switchTab = true) {
  try {
    const r = await api(`/api/crafting/recipe?channel=${encodeURIComponent(S.channel)}&bp=${encodeURIComponent(bp)}`);
    S.recipe = r;
    renderRecipe();
    renderRecipes();
    if (switchTab) setView("recipe");
  } catch (err) {
    toast(err.message, true);
  }
}

function renderRecipe() {
  const r = S.recipe;
  const stats = S.data.stats || {};
  const mats = S.data.materials || {};
  const facts = [
    [t("cr.f.kind"), kindName(r.kind) + (r.size != null ? ` · ${t("cr.size", { n: r.size })}` : "")],
    [t("cr.f.time"), duration(r.time)],
    [t("cr.f.slots"), r.pick < r.slots.length ? t("cr.pick", { n: r.pick, of: r.slots.length }) : String(r.slots.length)],
  ];
  const have = onList(r.bp);
  const rows = r.slots.map((s) => {
    const cost = s.material ? `${(mats[s.material] || {}).name || s.material} · ${scu(s.scu)}`
      : `${s.item_name || s.item} · ${t("cr.pieces", { n: s.count })}`;
    const st = s.stats.length ? el("ul", { class: "stats" }, ...s.stats.map((x) => el("li", { class: x.live ? (x.odd ? "odd" : "") : "dead" },
      el("b", { text: (stats[x.stat] || {}).name || x.stat }),
      el("span", { class: "num", text: curveText(x) }),
      !x.live ? el("small", { text: t("cr.dead") }) : x.odd ? el("small", { text: t("cr.odd") }) : null))) : el("small", { text: "—" });
    return el("tr", { class: s.important ? "imp" : null },
      el("td", {}, el("b", { text: s.name }), s.min ? el("small", { text: t("cr.min", { q: String(s.min) }) }) : null),
      el("td", { text: cost }),
      el("td", {}, el("b", { text: effectText(s) }),
        s.effect !== "none" ? el("small", { text: s.zero == null ? t("cr.zero_none") : t("cr.zero", { q: String(s.zero) }) }) : null),
      el("td", {}, st),
      qualityCell(s.quality, why(s)));
  });
  $("#viewRecipe").replaceChildren(
    el("div", { class: "dhead" },
      el("h2", { text: r.name }),
      el("div", { class: "addbox" },
        have ? el("small", { text: t("cr.on_list", { n: have.count }) }) : null,
        el("button", { type: "button", class: "key go", onclick: () => addItem(r.bp) }, t("cr.add")))),
    el("dl", { class: "facts" }, ...facts.flatMap(([k, v]) => [el("dt", { text: k }), el("dd", { text: v })])),
    el("div", { class: "tablewrap" }, el("table", { class: "ctable recipe" },
      el("thead", {}, el("tr", {}, el("th", { text: t("cr.col.slot") }), el("th", { text: t("cr.col.cost") }),
        el("th", { text: t("cr.col.effect") }), el("th", { text: t("cr.col.stats") }), el("th", { text: t("cr.col.quality") }))),
      el("tbody", {}, ...rows))),
    el("p", { class: "small", text: t("cr.recipe.note") }));
}

// ------------------------------------------------------------------ what matters
async function changeSettings(body, done) {
  try {
    const d = await api("/api/crafting/settings", { channel: S.channel, ...body });
    S.settings = d.settings;
    S.list = d.list;
    if (done) toast(done);
    renderMatters();
    renderList();
    if (S.recipe) await showRecipe(S.recipe.bp, false);
    return true;
  } catch (err) {
    toast(err.message, true);
    return false;
  }
}

// A quality of its own (0-1,000), or empty for the one above it (shown as the placeholder)
function qualityInput(own, inherited, label, send) {
  return el("label", { class: "ownq" }, el("span", { text: label }),
    el("input", {
      type: "number", min: "0", max: "1000", step: "1", value: own == null ? "" : String(own),
      placeholder: inherited == null ? "" : String(inherited),
      onchange: (e) => {
        const v = e.target.value.trim();
        const q = v === "" ? null : parseInt(v, 10);
        if (q !== null && !(Number.isInteger(q) && q >= 0 && q <= 1000)) { toast(t("cr.q.range"), true); return; }
        send(q);
      },
    }),
    el("small", { text: t("cr.q.empty", { q: inherited == null ? "—" : String(inherited) }) }));
}

function renderMatters() {
  const s = S.settings;
  if (document.activeElement !== $("#quality")) $("#quality").value = String(s.quality);
  const kinds = Object.keys(s.kinds).sort((a, z) => kindName(a).localeCompare(kindName(z), I18N.locale));
  $("#kinds").replaceChildren(...kinds.map((k) => el("fieldset", { class: "kind" },
    el("legend", { text: kindName(k) }),
    ...[...s.kinds[k].stats].sort((a, z) => a.name.localeCompare(z.name, I18N.locale)).map((st) => el("label", { class: "check" },
      el("input", { type: "checkbox", checked: st.on,
        onchange: (e) => changeSettings({ kind: k, stat: st.stat, value: e.target.checked === st.start ? null : e.target.checked },
          t(e.target.checked ? "cr.done.tick_on" : "cr.done.tick_off", { name: kindName(k), stat: st.name })) }),
      el("span", { text: st.name }),
      st.on !== st.start ? el("small", { text: t(st.start ? "cr.matters.was_on" : "cr.matters.was_off") }) : null)),
    qualityInput(s.kinds[k].quality, s.quality, t("cr.matters.kind_quality"),
      (q) => changeSettings({ kind: k, quality: q },
        q === null ? t("cr.done.quality_general", { name: kindName(k) }) : t("cr.done.quality", { name: kindName(k), q: String(q) }))))));
}

// ------------------------------------------------------------------ sharing your list (share.py)
function toggleShare(open) {
  const box = $("#sharePanel");
  box.hidden = !open;
  $("#share").setAttribute("aria-expanded", String(open));
  if (open) {
    if (!$("#shareName").value) $("#shareName").value = t("cr.share.name_default");
    $("#shareName").focus();
  }
}

async function makeShare() {
  try {
    const d = await api("/api/crafting/share", { channel: S.channel, name: $("#shareName").value.trim() });
    S.shareFile = d.file;
    $("#shareCode").value = d.code;
    $("#shareOut").hidden = false;
    const long = d.code.length > 1900;               // a Discord message takes 2,000 characters
    $("#shareLong").hidden = !long;
    $("#shareLong").textContent = long ? t("cr.share.long", { n: d.code.length }) : "";
    $("#shareCode").select();
  } catch (err) {
    toast(err.message, true);
  }
}

async function copyShare() {
  const code = $("#shareCode").value;
  try {
    await navigator.clipboard.writeText(code);
  } catch {
    $("#shareCode").select();
    document.execCommand("copy");
  }
  toast(t("cr.share.copied"));
}

function saveShare() {
  if (!S.shareFile) return;
  const slug = fold(S.shareFile.name).replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "list";
  const url = URL.createObjectURL(new Blob([JSON.stringify(S.shareFile, null, 1)], { type: "application/json" }));
  const a = el("a", { href: url, download: `crafting-list-${slug}.json` });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// ------------------------------------------------------------------ lists from others
async function changeShared(body) {
  const d = await api("/api/crafting/shared", body);
  S.shared = d.shared;
  renderOthers();
  return d;
}

async function addShared(text) {
  try {
    const d = await changeShared({ op: "add", text });
    $("#pasteCode").value = "";
    toast(t("cr.others.added", { name: d.added.name }));
  } catch (err) {
    toast(err.message, true);
  }
}

function renderOthers() {
  const lists = S.shared || [];
  $("#othersBadge").textContent = lists.length ? String(lists.length) : "";
  $("#othersEmpty").hidden = lists.length > 0;
  $("#others").replaceChildren(...lists.map((li) => {
    const found = new Set(li.found);
    const lines = li.need.flatMap((n) => n.by.map((b) => ({ n, b, key: `${n.kind}:${n.name}:${b.quality}` })));
    const done = lines.filter((x) => found.has(x.key)).length;
    const amount = (n, v) => (n.kind === "material" ? scu(v) : t("cr.pieces", { n: v }));
    return el("article", { class: "other" },
      el("div", { class: "ohead" },
        el("div", {}, el("h3", { text: li.name }),
          el("p", { class: "small", text: [li.build, t("cr.others.added_on", { date: day(li.added) })].filter(Boolean).join(" · ") })),
        el("span", { class: "small", text: t("cr.others.found_n", { n: done, all: lines.length }) }),
        el("button", { type: "button", class: "key remove", title: t("cr.others.remove"), "aria-label": t("cr.others.remove"),
          onclick: () => {
            if (window.confirm(t("cr.others.remove_ask", { name: li.name }))) {
              changeShared({ op: "remove", id: li.id }).then(() => toast(t("cr.done.other_removed", { name: li.name })), (e) => toast(e.message, true));
            }
          } }, "×")),
      li.items.length ? el("p", { class: "small", text: `${t("cr.others.for")}: ${li.items.map((i) => `${i.name} ×${i.count}`).join(", ")}` }) : null,
      el("div", { class: "tablewrap" }, el("table", { class: "ctable" },
        el("thead", {}, el("tr", {}, el("th", { text: t("cr.others.found") }), el("th", { text: t("cr.col.what") }),
          el("th", { text: t("cr.col.quality") }), el("th", { class: "num", text: t("cr.col.amount") }))),
        el("tbody", {}, ...lines.map((x) => el("tr", { class: found.has(x.key) ? "done" : null },
          el("td", {}, el("input", { type: "checkbox", checked: found.has(x.key), "aria-label": t("cr.others.found_one", { name: x.n.name }),
            onchange: (e) => {
              const on = e.target.checked;
              changeShared({ op: "found", id: li.id, key: x.key, value: on })
                .then(() => toast(t(on ? "cr.done.found" : "cr.done.not_found", { name: x.n.name })), (err) => toast(err.message, true));
            } })),
          el("td", {}, el("b", { text: x.n.name }), x.n.kind === "item" ? el("small", { text: t("cr.an_item") }) : null),
          el("td", {}, el("span", { class: "qchip", data: { q: x.b.quality >= 900 ? "high" : x.b.quality > 0 ? "mid" : "any" }, text: qualityText(x.b.quality) })),
          el("td", { class: "num", text: amount(x.n, x.b.amount) })))))));
  }));
}

// ------------------------------------------------------------------ What I can make (make.py)
async function loadMake() {
  const all = $("#makeAll").checked ? "&all=1" : "";
  S.make = await api(`/api/crafting/make?channel=${encodeURIComponent(S.channel)}${all}`);
  renderMake();
}

function makeLine(m) {
  const what = m.unit === "scu" ? `${m.what} ${scu(m.amount)}` : `${m.what} ${t("cr.pieces", { n: m.amount })}`;
  const q = m.min > 0 ? ` ${qualityText(m.min)}` : "";
  const below = m.below > 0 ? ` (${t("cr.make.below", { amount: m.unit === "scu" ? scu(m.below) : t("cr.pieces", { n: m.below }) })})` : "";
  return what + q + below;
}

function renderMake() {
  const d = S.make;
  if (!d) return;
  const can = d.rows.filter((r) => r.times > 0);
  $("#makeBadge").textContent = can.length ? String(can.length) : "";
  $("#makeAbout").textContent = [
    d.every ? t("cr.make.every", { n: d.rows.length }) : t("cr.make.yours", { n: d.rows.length }),
    d.stock ? t("cr.make.lots", { n: d.lots }) : t("cr.make.no_stock"),
    !d.every || d.owned ? "" : $("#makeAll").checked ? "" : t("cr.make.no_owned"),
  ].filter(Boolean).join(" ");
  $("#toStock").hidden = !d.stock;
  const words = fold($("#makeSearch").value).split(/\s+/).filter(Boolean);
  const rows = d.rows.filter((r) => words.every((w) => fold(`${r.name} ${kindName(r.kind)} ${r.missing.map((m) => m.what).join(" ")}`).includes(w)));
  const empty = !d.rows.length ? (d.every ? t("cr.make.no_recipes") : t("cr.make.no_blueprints"))
    : !d.lots && d.stock ? t("cr.make.empty") : "";
  $("#makeEmpty").textContent = empty;
  $("#makeEmpty").hidden = !empty;
  const shown = rows.slice(0, S.makeShown);
  $("#makes").replaceChildren(...shown.map(makeRow));
  $("#makeMore").hidden = rows.length <= shown.length;
  renderLast();
}

function makeRow(r) {
  const meta = [kindName(r.kind), r.size !== null && r.size !== undefined ? `S${r.size}` : "", duration(r.time)].filter(Boolean).join(" · ");
  const detail = r.times > 0
    ? t("cr.make.quality", { list: r.quality.map((x) => `${x.slot} ${x.quality}`).join(" · ") })
    : t("cr.make.missing", { what: r.missing.map(makeLine).join(" · ") });
  return el("li", { class: "make", data: { can: String(r.times > 0) } },
    el("span", { class: "times", text: r.times > 0 ? `×${r.times}` : "—", title: r.times > 0 ? t("cr.make.times", { n: r.times }) : "" }),
    el("span", { class: "name" }, el("b", { text: r.name }), el("small", { text: meta }), el("small", { class: "detail", text: detail })),
    el("span", { class: "keys" },
      el("button", { type: "button", class: "key small-key", onclick: () => showRecipe(r.bp) }, t("cr.make.recipe")),
      r.times > 0 && S.make.stock ? el("button", { type: "button", class: "key small-key go", onclick: () => openMade(r) }, t("cr.make.made")) : null));
}

// ------------------------------------------------------------------ Made one: which lots, and what it made
async function openMade(r) {
  S.made = { r, pick: r.slots.map(() => "auto"), home: "", whereTouched: false };
  $("#madeHead").textContent = t("cr.mk.title", { name: r.name });
  $("#madeItemText").textContent = t("cr.mk.item", { name: r.name });
  $("#madeItem").checked = true;
  $("#madeQ").value = "";
  try {                                               // your home, for the place when the lots lie apart
    const st = await api(`/api/stock/state?channel=${encodeURIComponent(S.make.channel)}`);
    S.made.home = st.home || "";
  } catch (err) {
    S.made.home = "";
  }
  renderMade();
  $("#madeBox").hidden = false;
  $("#madeBox").scrollIntoView({ block: "nearest" });
  const first = $("#madeSlots select");
  if (first) first.focus();
}

function closeMade() {
  $("#madeBox").hidden = true;
  S.made = null;
}

// what one craft takes per lot with these picks, the places it takes from, and the lots asked for more than they have
function madeUses() {
  const m = S.made;
  const take = {};
  const have = {};
  const where = {};
  m.r.slots.forEach((s, i) => {
    const lots = m.pick[i] === "auto" ? s.took : [{ ...s.options.find((o) => o.id === m.pick[i]), amount: s.need }];
    lots.forEach((x) => {
      take[x.id] = Math.round(((take[x.id] || 0) + x.amount) * 10000) / 10000;
      have[x.id] = x.have;
      where[x.id] = x.where || "";
    });
  });
  const over = Object.keys(take).filter((id) => take[id] > have[id] + 1e-6);
  return { uses: Object.keys(take).map((id) => ({ id, amount: take[id] })), places: [...new Set(Object.keys(take).map((id) => where[id]))], over };
}

function lotText(x, s) {
  return [`q${x.quality}`, x.where || t("cr.mk.no_place"), s.unit === "scu" ? scu(x.have) : t("cr.pieces", { n: x.have })].join(" · ");
}

function renderMade() {
  const m = S.made;
  $("#madeSlots").replaceChildren(...m.r.slots.map((s, i) => {
    const auto = Math.min(...s.took.map((x) => x.quality));
    const chosen = m.pick[i] === "auto" ? null : s.options.find((o) => o.id === m.pick[i]);
    const need = s.unit === "scu" ? scu(s.need) : t("cr.pieces", { n: s.need });
    const sel = el("select", {
      "aria-label": t("cr.mk.pick", { slot: s.slot }),
      onchange: (e) => { m.pick[i] = e.target.value; renderMade(); },
    }, el("option", { value: "auto", text: t("cr.mk.auto", { q: String(auto) }) }),
    ...s.options.map((o) => el("option", { value: o.id, text: lotText(o, s) })));
    sel.value = m.pick[i];
    return el("label", { class: "mslot" },
      el("span", { text: `${s.slot}: ${s.name} ${need}${s.min > 0 ? ` (${qualityText(s.min)})` : ""}` }), sel,
      el("small", { text: t("cr.mk.gets", { q: String(chosen ? chosen.quality : auto) }) }));
  }));
  const u = madeUses();
  $("#madeOver").hidden = !u.over.length;
  $("#madeOver").textContent = u.over.length ? t("cr.mk.over") : "";
  $("#madeGo").disabled = u.over.length > 0;
  if (!m.whereTouched) $("#madeWhere").value = u.places.length === 1 && u.places[0] ? u.places[0] : m.home;
}

async function madeGo() {
  const m = S.made;
  if (!m) return;
  const u = madeUses();
  if (u.over.length) return;
  const qv = $("#madeQ").value.trim();
  const q = qv === "" ? 0 : parseInt(qv, 10);
  if (qv !== "" && !(Number.isInteger(q) && q >= 0 && q <= 1000)) { toast(t("cr.q.range"), true); return; }
  const body = { used: u.uses, channel: S.make.channel, name: m.r.name, chosen: m.pick.some((p) => p !== "auto") };
  const item = $("#madeItem").checked;
  if (item) body.made = { kind: "item", what: m.r.item || m.r.name, name: m.r.name, amount: 1, quality: q, where: $("#madeWhere").value.trim() };
  try {
    const d = await api("/api/stock/use", body);
    closeMade();
    S.lastMade = { id: d.entry, name: m.r.name, channel: S.make.channel, ask: false };
    toast([t("cr.make.made_done", { n: d.changed }), item ? t("cr.mk.done_item", { name: m.r.name }) : ""].filter(Boolean).join(" "));
    await loadMake();
    await load();
  } catch (err) {
    toast(err.message, true);
  }
}

// the last one made in this window: Undo, with a warning first (only when you did not make it after all)
function renderLast() {
  const L = S.lastMade;
  const box = $("#madeLast");
  box.hidden = !L;
  if (!L) return;
  box.replaceChildren(el("p", { text: t("cr.mk.last", { name: L.name }) }),
    ...(L.ask ? [el("p", { class: "warn", text: t("st.u.warn") }),
      el("button", { type: "button", class: "key", onclick: uncraftLast }, t("st.u.yes")),
      el("button", { type: "button", class: "key", onclick: () => { L.ask = false; renderLast(); } }, t("st.u.cancel"))]
      : [el("button", { type: "button", class: "key small-key", onclick: () => { L.ask = true; renderLast(); } }, t("st.u.undo"))]));
}

async function uncraftLast() {
  const L = S.lastMade;
  try {
    await api("/api/stock/uncraft", { id: L.id, channel: L.channel });
    S.lastMade = null;
    toast(t("st.u.done", { title: L.name }));
    await loadMake();
    await load();
  } catch (err) {
    S.lastMade = null;
    renderLast();
    toast(err.message, true);
  }
}

// ------------------------------------------------------------------ start
function wire() {
  $("#tabMake").addEventListener("click", () => setView("make"));
  $("#madeGo").addEventListener("click", madeGo);
  $("#madeCancel").addEventListener("click", closeMade);
  $("#madeWhere").addEventListener("input", () => { if (S.made) S.made.whereTouched = true; });
  $("#madeBox").addEventListener("keydown", (e) => { if (e.key === "Escape") closeMade(); });
  $("#makeAll").addEventListener("change", () => { S.makeShown = PAGE; loadMake().catch((err) => toast(err.message, true)); });
  $("#makeSearch").addEventListener("input", () => { S.makeShown = PAGE; renderMake(); });
  $("#makeMore").addEventListener("click", () => { S.makeShown += PAGE; renderMake(); });
  $("#tabList").addEventListener("click", () => setView("list"));
  $("#tabRecipe").addEventListener("click", () => setView("recipe"));
  $("#tabMatters").addEventListener("click", () => setView("matters"));
  $("#search").addEventListener("input", () => { S.shown = PAGE; renderRecipes(); });
  $("#kind").addEventListener("change", () => { S.shown = PAGE; renderRecipes(); });
  $("#mat").addEventListener("change", () => { S.shown = PAGE; renderRecipes(); });
  $("#mineOnly").addEventListener("change", () => { S.shown = PAGE; renderRecipes(); });
  $("#more").addEventListener("click", () => { S.shown += PAGE; renderRecipes(); });
  $("#readGame").addEventListener("click", readGame);
  GameFiles.wire($("#readGameTop"), () => S.channel, async () => { await load(); toast(t("gd.read_done")); },
    (msg) => toast(msg, true));
  $("#clear").addEventListener("click", () => {
    if (window.confirm(t("cr.list.clear_ask"))) changeList({ op: "clear" }, (d) => t(d.backup ? "cr.done.cleared_copy" : "cr.done.cleared"));
  });
  $("#tabOthers").addEventListener("click", () => setView("others"));
  $("#share").addEventListener("click", () => toggleShare($("#sharePanel").hidden));
  $("#shareForm").addEventListener("submit", (e) => { e.preventDefault(); makeShare(); });
  $("#shareCopy").addEventListener("click", copyShare);
  $("#shareFile").addEventListener("click", saveShare);
  $("#pasteForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const text = $("#pasteCode").value.trim();
    if (text) addShared(text);
  });
  $("#pasteFile").addEventListener("change", async (e) => {
    const f = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!f) return;
    if (f.size > 60000) { toast(t("cr.others.too_big"), true); return; }
    addShared(await f.text());
  });
  $("#qform").addEventListener("submit", async (e) => {
    e.preventDefault();
    const q = parseInt($("#quality").value, 10);
    if (Number.isInteger(q) && q >= 0 && q <= 1000 && await changeSettings({ quality: q })) toast(t("cr.matters.saved", { q: String(q) }));
  });
}

wire();
load().catch((err) => showNotice(err.message, false));
