// SC Cockpit Relay Buy ships: where you can buy a ship in the game for aUEC and for how much, as players keep it
// up on UEX (uexcorp.space). A page of the plugin shipprices (bridge/plugins/sources/shipprices/), served by the
// setup (bridge/setup.py, /shipprices) only while that plugin is on; its API is the plugin's window.py, which
// asks UEX only when you press Get the prices and keeps the answer in cache/shipprices.json.
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const TOKEN = document.querySelector('meta[name="setup-token"]').content;
const t = (key, p) => I18N.t(key, p);
const OLD_DAYS = 30;                  // a price older than this shows in amber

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

const fold = (s) => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const S = { data: null };

function aUEC(n) {
  return `${new Intl.NumberFormat(I18N.locale, { maximumFractionDigits: 0 }).format(n)} aUEC`;
}

function days(date) {
  const d = Date.parse(`${date}T00:00:00Z`);
  return isNaN(d) ? null : Math.max(0, Math.floor((Date.now() - d) / 86400000));
}

function ageText(date) {
  const n = days(date);
  if (n === null) return "";
  return n === 0 ? t("sp.today") : t("sp.age", { n });
}

function when(iso) {
  const d = new Date(iso);
  return isNaN(d.getTime()) ? "" : d.toLocaleString(I18N.locale, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}

async function load(first = false) {
  const d = await api(`/api/shipprices/state${first ? "?opened=1" : ""}`);
  if (first) {
    const q = new URLSearchParams(location.search).get("lang");
    await I18N.use(q in I18N.LANGS ? q : d.language in I18N.LANGS ? d.language : I18N.browser());
    const want = new URLSearchParams(location.search).get("q");
    if (want) $("#search").value = want;
  }
  show(d);
}

function counts(d) {
  const shops = new Set();
  d.ships.forEach((s) => s.shops.forEach((x) => shops.add(x.shop)));
  return { ships: d.ships.length, shops: shops.size };
}

function show(d) {
  S.data = d;
  $("#fetched").textContent = d.fetched ? t("sp.fetched", Object.assign(counts(d), { when: when(d.fetched) })) : "";
  render();
}

function render() {
  const d = S.data;
  const q = fold($("#search").value.trim());
  const list = d.ships.filter((s) => !q || fold(`${s.name} ${s.maker}`).includes(q));
  $("#note").hidden = d.ships.length > 0 && list.length > 0;
  $("#note").textContent = !d.ships.length ? t("sp.never") : t("sp.none");
  $("#ships").replaceChildren(...list.map((s) => el("li", { class: "ship" },
    el("h3", {}, s.name, s.maker ? el("small", { text: s.maker }) : null,
      el("span", { class: "from", text: t("sp.from", { price: aUEC(s.shops[0].price) }) })),
    el("ul", { class: "shops" }, ...s.shops.map((x) => el("li", {},
      el("span", { class: "shop", text: x.shop }),
      el("span", { class: "place", text: x.place }),
      el("span", { class: "price", text: aUEC(x.price) }),
      el("span", { class: "age", data: { old: String((days(x.date) || 0) > OLD_DAYS) }, title: x.date, text: ageText(x.date) })))))));
}

async function getPrices() {
  const key = $("#fetch");
  key.disabled = true;
  key.textContent = t("sp.fetching");
  try {
    const d = await api("/api/shipprices/fetch", {});
    show(d);
    toast(t("sp.done", counts(d)));
  } catch (err) {
    toast(err.message, true);
  } finally {
    key.disabled = false;
    key.textContent = t("sp.fetch");
  }
}

$("#search").addEventListener("input", render);
$("#fetch").addEventListener("click", getPrices);
load(true).catch((err) => toast(err.message, true));
