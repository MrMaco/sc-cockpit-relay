// SC Cockpit Relay Wikelo: Wikelo's collection contracts from the game files (what each asks and gives, the rank
// it needs), a lookup by contract or item, your tracker and a shopping list against what you hold. A page of the
// plugin wikelo (bridge/plugins/processors/wikelo/), served by the setup (bridge/setup.py, /wikelo) only while
// that plugin is on; its API is the plugin's window.py, which keeps cache/wikelo-tracked.json. What you hold
// comes from the inventory page (plugin stock), when that is on: the game does not tell it.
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
  toastTimer = setTimeout(() => n.classList.remove("show"), bad ? 7000 : 3500);
}

const fold = (s) => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/["“”„']/g, "").toLowerCase();
const nf = () => new Intl.NumberFormat(I18N.locale, { maximumFractionDigits: 2 });
const amount = (n, unit) => (unit === "scu" ? `${nf().format(n)} SCU` : `${nf().format(n)}×`);
function when(iso) {
  const d = new Date(iso);
  if (isNaN(d.getTime())) return "";
  return d.toLocaleString(I18N.locale, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}

const S = { data: null };

// ------------------------------------------------------------------ loading
async function load(first = false) {
  const d = await api(`/api/wikelo/state${first ? "?opened=1" : ""}`);
  if (first) {
    const q = new URLSearchParams(location.search).get("lang");
    await I18N.use(q in I18N.LANGS ? q : d.language in I18N.LANGS ? d.language : I18N.browser());
    const want = new URLSearchParams(location.search).get("q");
    if (want) $("#search").value = want;
  }
  show(d);
  if (first) {
    if (d.exists) toast(t("wk.opened", { n: d.contracts.length, tracked: d.tracked.length }));
    else toast(t("wk.no_data_short"), true);
  }
}

function show(d) {
  S.data = d;
  $("#chan").textContent = d.channel || "";
  $("#noData").hidden = !!d.exists;
  if (!d.exists) {
    $("#cards").replaceChildren();
    $("#summary").textContent = "";
    $("#annTrackedText").textContent = "–";
    $("#annShortText").textContent = "–";
    return;
  }
  $("#toStock").hidden = !d.stock;
  const short = d.list.filter((r) => r.short > 0).length;
  $("#annTracked").dataset.s = d.tracked.length ? "on" : "off";
  $("#annTrackedText").textContent = String(d.tracked.length);
  $("#annShort").dataset.s = !d.tracked.length ? "off" : short ? "caution" : "on";
  $("#annShortText").textContent = String(short);
  $("#summary").textContent = t("wk.summary", { n: d.contracts.length, build: d.build || "?", made: d.made || "?" });
  render();
  renderSide();
}

// ------------------------------------------------------------------ the contracts (left)
function kind() {
  return document.querySelector('input[name="kind"]:checked').value;
}

function words(c) {
  const parts = [c.title];
  for (const a of c.asks) parts.push(a.name);
  for (const g of c.gives) {
    if (g.one_of) for (const x of g.one_of) parts.push(x.name);
    else if (g.blueprints) parts.push(...g.blueprints);
    else parts.push(g.name);
  }
  return fold(parts.join(" "));
}

function render() {
  const d = S.data;
  if (!d || !d.exists) return;
  const want = fold($("#search").value).split(/\s+/).filter(Boolean);
  const k = kind();
  const only = $("#onlyTracked").checked;
  const tracked = new Set(d.tracked);
  const hits = d.contracts.filter((c) => (!k || c.kind === k) && (!only || tracked.has(c.id))
    && want.every((w) => words(c).includes(w)));
  $("#noHits").hidden = hits.length > 0;
  lookup();
  $("#cards").replaceChildren(...hits.map((c) => card(c, tracked.has(c.id))));
}

// an item typed or tapped: who asks it, who gives it
function lookup() {
  const d = S.data;
  const q = fold($("#search").value.trim());
  const hit = q ? Object.entries(d.items).find(([cls, it]) => fold(it.name) === q || fold(cls) === q) : null;
  const box = $("#lookup");
  box.hidden = !hit;
  if (!hit) return;
  const [cls, it] = hit;
  const asks = d.contracts.filter((c) => c.asks.some((a) => a.cls === cls)).length;
  const from = (it.from || []).map((id) => d.contracts.find((c) => c.id === id)).filter(Boolean);
  const have = d.have[cls] || 0;
  box.replaceChildren(el("b", { text: it.name }), " ",
    t("wk.lookup", { n: asks, gives: from.length }),
    d.stock ? ` ${t("wk.lookup_have", { have: nf().format(have) + (it.unit === "scu" ? " SCU" : "") })}` : "",
    from.length ? el("span", { class: "from" }, ` ${t("wk.get_from")} `,
      ...from.map((c, i) => [i ? ", " : "", itemLink(c.title)])) : "");
}

function itemLink(name) {
  return el("button", { type: "button", class: "link", onclick: () => pick(name) }, name);
}

function pick(name) {
  $("#search").value = name;
  render();
  $("#search").focus();
}

function rank(c) {
  if (c.min && c.max && c.min !== c.max) return t("wk.rank", { min: c.min, max: c.max });
  if (c.min) return t("wk.rank_only", { min: c.min });
  return "";
}

function logChip(id) {
  const st = (S.data.logs || {})[id];
  if (!st) return null;
  const text = st.state === "accepted" ? t("wk.log.accepted", { when: when(st.t) })
    : st.state === "completed" ? t("wk.log.completed", { n: st.done, when: when(st.t) })
      : t("wk.log.ended", { state: t(`wk.state.${st.state}`), when: when(st.t) });
  return el("span", { class: "logchip", data: { s: st.state } }, text);
}

// the ways to get an item from his own contracts (a Wikelo Favor: Turn Things to Favor …), as the shopping list's
// "ways" (window.py): [{id, title, per, cost: [{name, unit, each}]}]
function waysOf(cls) {
  const d = S.data;
  const out = [];
  for (const id of (d.items[cls] || {}).from || []) {
    const c = d.contracts.find((x) => x.id === id);
    if (!c) continue;
    const per = c.gives.filter((g) => g.cls === cls).reduce((n, g) => n + (g.amount || 0), 0);
    if (per > 0) out.push({ id, title: c.title, per, cost: c.asks.map((a) => ({ name: a.name, unit: a.unit || "", each: a.min })) });
  }
  return out;
}

const costText = (w, total) => w.cost.map((x) => `${amount(total ? x.total : x.each, x.unit)} ${x.name}`).join(" + ");

// "Get it from: Turn Things to Favor (50× Carinite each) · …"
function waysLine(ways) {
  return el("small", { class: "ways" }, `${t("wk.get_from")} `, ...ways.map((w, i) => [i ? " · " : "", itemLink(w.title),
    ` (${costText(w, false)} ${w.per === 1 ? t("wk.each") : t("wk.for_n", { n: w.per })})`]));
}

// "For the 34 you still need: Turn Things to Favor 34×: 1,700× Carinite · …"
function waysTotal(r) {
  return el("small", { class: "ways" }, `${t("wk.still_from", { n: nf().format(r.short) + (r.unit === "scu" ? " SCU" : "") })} `,
    ...r.ways.map((w, i) => [i ? " · " : "", itemLink(w.title), ` ${nf().format(w.runs)}×: ${costText(w, true)}`]));
}

function asksList(c) {
  return el("ul", { class: "wkasks" }, ...c.asks.map((a) => {
    const have = S.data.have[a.cls] || 0;
    const ways = waysOf(a.cls).filter((w) => w.id !== c.id);
    return el("li", { data: { ok: S.data.stock && have >= a.min ? "1" : "" } },
      el("span", { class: "n", text: amount(a.min, a.unit) }), " ", itemLink(a.name),
      S.data.stock ? el("small", { text: t("wk.have", { have: nf().format(have) }) }) : null,
      ways.length ? waysLine(ways) : null);
  }));
}

function givesList(c) {
  const out = [];
  for (const g of c.gives) {
    if (g.one_of) out.push(el("li", {}, `${t("wk.one_of")} `,
      ...g.one_of.map((x, i) => [i ? " / " : "", `${amount(x.amount)} `, itemLink(x.name)])));
    else if (g.blueprints) out.push(el("li", { class: "bp" }, t("wk.blueprint", { names: g.blueprints.join(", ") })
      + (g.chance < 1 ? ` (${Math.round(g.chance * 100)}%)` : "")));
    else out.push(el("li", {}, `${amount(g.amount)} `, itemLink(g.name)));
  }
  if (c.rep) out.push(el("li", { class: "rep", text: t("wk.rep", { n: c.rep }) }));
  if (c.auec) out.push(el("li", { text: t("wk.auec", { n: nf().format(c.auec) }) }));
  return out.length ? el("ul", { class: "wkgives" }, ...out) : el("p", { class: "small", text: t("wk.gives_nothing") });
}

function card(c, on) {
  return el("article", { class: "wkcard" + (on ? " on" : "") },
    el("header", {},
      el("h3", { text: c.title }),
      el("span", { class: "kindchip", text: t(`wk.kind.${c.kind}`) }),
      rank(c) ? el("span", { class: "rank", text: rank(c) }) : null,
      logChip(c.id),
      el("button", { type: "button", class: "key small-key" + (on ? " go" : ""), "aria-pressed": on ? "true" : "false",
        onclick: () => track(on ? "remove" : "add", c) }, on ? t("wk.tracking") : t("wk.track"))),
    el("div", { class: "cols" },
      el("div", {}, el("h4", { text: t("wk.asks") }), asksList(c)),
      el("div", {}, el("h4", { text: t("wk.gives") }), givesList(c))));
}

// ------------------------------------------------------------------ tracker and shopping list (right)
function renderSide() {
  const d = S.data;
  const by = {};
  for (const c of d.contracts) by[c.id] = c;
  $("#trackEmpty").hidden = d.tracked.length > 0;
  $("#clear").hidden = d.tracked.length === 0;
  $("#trackedList").replaceChildren(...d.tracked.map((id) => by[id]).filter(Boolean).map((c) =>
    el("li", {}, el("button", { type: "button", class: "link", onclick: () => pick(c.title) }, c.title), logChip(c.id),
      el("button", { type: "button", class: "key small-key", "aria-label": t("wk.untrack", { name: c.title }),
        onclick: () => track("remove", c) }, "×"))));
  if (d.gone) $("#trackedList").append(el("li", { class: "small", text: t("wk.gone", { n: d.gone }) }));
  $("#shop").hidden = d.list.length === 0;
  $("#shopNote").textContent = !d.tracked.length ? t("wk.shop_empty")
    : d.stock ? t("wk.stock_from", { n: d.lots }) : t("wk.stock_off");
  $("#shopRows").replaceChildren(...d.list.map((r) => el("tr", { data: { short: r.short > 0 ? "1" : "" } },
    el("td", {}, itemLink(r.name),
      el("small", { text: t("wk.for", { names: r.for.join(", ") }) }),
      r.ways.length ? (r.short > 0 ? waysTotal(r) : waysLine(r.ways)) : null),
    el("td", { class: "n", text: amount(r.need, r.unit) }),
    el("td", { class: "n", text: d.stock ? nf().format(r.have) : "–" }),
    el("td", { class: "n", text: r.short > 0 ? nf().format(r.short) : "✓" }))));
  const s = d.scan || { logs: 0 };
  $("#logNote").textContent = t("wk.logs", { logs: s.logs, n: Object.keys(d.logs || {}).length });
}

async function track(op, c) {
  try {
    show(await api("/api/wikelo/track", { op, id: c ? c.id : "", channel: S.data.channel }));
    toast(op === "add" ? t("wk.added", { name: c.title }) : op === "remove" ? t("wk.removed", { name: c.title })
      : t("wk.cleared"));
  } catch (err) {
    toast(err.message, true);
  }
}

function wire() {
  $("#search").addEventListener("input", render);
  for (const r of document.querySelectorAll('input[name="kind"]')) r.addEventListener("change", render);
  $("#onlyTracked").addEventListener("change", render);
  $("#clear").addEventListener("click", () => {        // twice: the first press arms it
    const b = $("#clear");
    if (b.dataset.armed === undefined) {
      b.dataset.armed = "";
      b.textContent = t("wk.clear_again");
      setTimeout(() => { delete b.dataset.armed; b.textContent = t("wk.clear"); }, 3000);
      return;
    }
    delete b.dataset.armed;
    b.textContent = t("wk.clear");
    track("clear", null);
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden && S.data) load().catch(() => {}); });
  // Read the game files (gamedata.js), for the page's channel
  GameFiles.wire($("#readGameTop"), () => (S.data ? S.data.channel : ""), async () => {
    await load();
    toast(t("gd.read_done"));
  }, (msg) => toast(msg, true));
}

wire();
load(true).catch((err) => toast(err.message, true));
