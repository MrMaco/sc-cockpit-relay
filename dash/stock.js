// SC Cockpit Relay inventory: what you hold, kept by you per lot (material or item, how much, quality, where),
// for the crafting window (what you can make with it, what your shopping list still needs). A page of the
// plugin stock (bridge/plugins/processors/stock/), served by the setup (bridge/setup.py, /stock) only while
// that plugin is on; its API is the plugin's window.py, which keeps cache/stock.json. The game does not tell
// what you hold, so nothing here comes from it.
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

const S = { data: null, editing: null };

// ------------------------------------------------------------------ loading
async function load(first = false) {
  const d = await api("/api/stock/state");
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
  const lots = d.lots.filter((r) => words.every((w) => fold(`${r.name} ${r.what} ${r.where}`).includes(w)));
  $("#empty").hidden = d.lots.length > 0;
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

// in how many recipes the game uses it: a link to the crafting window, on that material
function usedIn(x) {
  const list = x.kind === "material" ? S.data.materials : S.data.items;
  const hit = list.find((m) => m.id === x.what) || (x.kind === "item" && list.find((m) => fold(m.name) === fold(x.name)));
  if (!hit || !hit.used) return null;
  const key = `${x.kind === "material" ? "m" : "i"}:${hit.id}`;
  return el("a", { class: "used", href: `/crafting?material=${encodeURIComponent(key)}` }, t("st.used_in", { n: hit.used }));
}

function lotRow(r) {
  return el("li", { class: "lot" + (S.editing === r.id ? " editing" : "") },
    el("span", { class: "n", text: amount(r) }),
    el("span", { class: "q" }, el("b", { data: { q: r.quality >= 900 ? "high" : "" }, text: `q${r.quality}` })),
    el("span", { class: "where", text: r.where || "" }),
    el("span", { class: "keys" },
      el("button", { type: "button", class: "key small-key", onclick: () => edit(r) }, t("st.edit")),
      el("button", { type: "button", class: "key small-key", "aria-label": t("st.remove", { name: r.name }),
        onclick: () => change({ op: "remove", id: r.id }, t("st.removed")) }, "×")));
}

// ------------------------------------------------------------------ the form (right)
function edit(r) {
  S.editing = r.id;
  document.querySelector(`input[name="kind"][value="${r.kind}"]`).checked = true;
  fillNames();
  $("#what").value = r.name;
  $("#amount").value = r.amount;
  $("#quality").value = r.quality;
  $("#where").value = r.where || "";
  $("#save").textContent = t("st.save");
  $("#addHead").textContent = t("st.edit_title");
  $("#cancel").hidden = false;
  render();
  $("#amount").focus();
}

function reset() {
  S.editing = null;
  $("#lotForm").reset();
  fillNames();
  $("#save").textContent = t("st.add");
  $("#addHead").textContent = t("st.add_title");
  $("#cancel").hidden = true;
  render();
}

async function change(body, done) {
  try {
    show(await api("/api/stock/lot", body));
    if (done) toast(done);
    return true;
  } catch (err) {
    toast(err.message, true);
    return false;
  }
}

function wire() {
  $("#search").addEventListener("input", render);
  for (const r of document.querySelectorAll('input[name="kind"]')) r.addEventListener("change", fillNames);
  $("#cancel").addEventListener("click", reset);
  $("#lotForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const what = picked($("#what").value);
    if (!what.what) return;
    const body = { kind: kind(), ...what, amount: Number($("#amount").value), quality: $("#quality").value,
      where: $("#where").value };
    const editing = S.editing;
    const ok = await change(editing ? { op: "change", id: editing, ...body } : { op: "add", ...body },
      editing ? t("st.saved") : t("st.added"));
    if (ok) {
      reset();
      $("#what").focus();
    }
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden && S.data) load().catch(() => {}); });
}

wire();
load(true).catch((err) => toast(err.message, true));
