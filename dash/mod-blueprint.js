// SC Cockpit Relay panel, module "blueprint" (plugin crafting): the blueprint you tapped in the missions search,
// in full. What the item is and how long it takes, per slot the material, how much and the quality to look for
// (your settings in the crafting window, else the 0-point), the materials added up, what the quality does to
// each stat with all its slots at the same quality (at 0, 500 and 1,000), and the missions that give it.
//
// GET recipe?bp=… (bridge/plugins/processors/crafting/panel.py) and, when the plugin missions is on,
// GET missions?bp=… (whether it is yours and where it comes from). The screen that taps sends it on
// (share=1 → sc_bp_pick for every panel): tap on the phone, read it on the TV.
//
// It also gives the missions search the materials under its rows (window.Blueprints.materials).
"use strict";

(() => {
  const P = Panel;
  const MARKUP = `
    <p class="bp-empty" data-bp-empty data-i18n="bp.empty">Tap a blueprint in the missions search to see it here.</p>
    <div class="bp-body" data-bp-body hidden>
      <div class="bp-head">
        <i class="bp-lamp" data-bp-lamp></i>
        <b class="bp-name" data-bp-name></b>
        <span class="bp-own" data-bp-own></span>
      </div>
      <p class="bp-meta" data-bp-meta></p>
      <p class="lbl" data-i18n="bp.materials">Materials</p>
      <table class="bp-table bp-slots"><tbody data-bp-slots></tbody></table>
      <p class="bp-sum" data-bp-sum></p>
      <p class="lbl bp-statlbl"><span data-i18n="bp.stats">What quality changes</span> <small data-i18n="bp.at">at quality 0 · 500 · 1,000</small></p>
      <table class="bp-table bp-stats"><tbody data-bp-stats></tbody></table>
      <p class="bp-none" data-bp-none data-i18n="bp.none" hidden>The quality of the materials changes nothing here.</p>
      <p class="lbl" data-bp-srclbl data-i18n="bp.sources">From missions</p>
      <ol class="bp-src" data-bp-src></ol>
    </div>
    <p class="bp-note" data-bp-note></p>`;
  const roots = [];
  const state = { pick: "", seen: null, recipe: null, source: null, asked: "", owned: null };
  let cx = null;
  const t = (k, p) => (cx ? cx.t(k, p) : P.t(k, p));      // also for the search's rows, with no block here

  // ------------------------------------------------------------------ asking the bridge
  async function get(url) {
    try {
      const r = await fetch(url);
      return r.ok ? await r.json() : { off: r.status === 404 };
    } catch (_err) {
      return null;
    }
  }

  async function load(bp, share) {
    state.pick = bp;
    state.asked = bp;
    const enc = encodeURIComponent(bp);
    const [recipe, source] = await Promise.all([
      get(`recipe?bp=${enc}${share && !(cx && cx.readonly) ? "&share=1" : ""}`),
      get(`missions?bp=${enc}`),
    ]);
    if (state.asked !== bp) return;              // another one was tapped meanwhile
    state.recipe = recipe;
    state.source = source && source.found ? source : null;
    render();
  }

  // the missions search: a row was tapped (also with no block here: the other screens show it). On a narrow
  // screen (one column, a phone) the block sits below the results: it comes into view.
  function pick(bp) {
    if (!bp) return;
    if (bp !== state.pick) load(bp, true).then(bring);
    else bring();
  }
  function bring() {
    const el = roots.filter((r) => r.offsetParent !== null)[0];
    if (!el || window.innerWidth >= 700) return;
    const box = el.getBoundingClientRect();
    if (box.top > window.innerHeight * 0.6 || box.bottom < 0) el.scrollIntoView(true);
  }

  // the materials under the rows of the missions search: { bp: [{what, amount, unit}] }
  const cache = {};
  async function materials(bps) {
    const want = bps.filter((b) => !(b in cache));
    if (want.length) {
      const got = await get(`recipe?bps=${want.map(encodeURIComponent).join(",")}`);
      if (!got || !got.recipes) return null;     // the plugin crafting is off, or no game data
      for (const b of want) cache[b] = got.recipes[b] ? got.recipes[b].materials : [];
    }
    const out = {};
    for (const b of bps) out[b] = cache[b] || [];
    return out;
  }

  // ------------------------------------------------------------------ drawing
  function amount(m) {
    return m.unit === "scu" ? `${P.nf.f3.format(m.amount)} SCU` : t("cr.pieces", { n: m.amount });
  }
  function short(list) {                          // "Aluminum 0.04 · Iron 0.02 SCU" for the search rows
    if (!list || !list.length) return "";
    const scu = list.filter((m) => m.unit === "scu");
    const parts = scu.map((m) => `${m.what} ${P.nf.f3.format(m.amount)}`);
    let text = parts.join(" · ") + (scu.length ? " SCU" : "");
    for (const m of list.filter((x) => x.unit !== "scu")) text += (text ? " · " : "") + `${m.what} ${amount(m)}`;
    return text;
  }

  function duration(s) {
    if (!s) return "";
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
    return h ? cx.t("cr.hm", { h, m }) : m ? cx.t("cr.ms", { m, s: sec }) : cx.t("cr.s", { s: sec });
  }

  // a stat at a quality: a factor as a change in percent, steps as a whole number
  function change(row, v) {
    if (row.steps) return v > 0 ? `+${v}` : v < 0 ? `−${-v}` : "±0";
    const p = (v - 1) * 100;
    if (Math.abs(p) < 0.05) return "±0";
    const n = Math.abs(p) >= 10 ? P.nf.f0.format(Math.abs(p)) : P.nf.f1.format(Math.abs(p));
    return `${p > 0 ? "+" : "−"}${n} %`;
  }
  function verdict(row, v) {                     // better, worse or the same as normal
    const d = row.steps ? v : v - 1;
    if (Math.abs(d) < 0.0005) return "";
    return (d > 0) === (row.steps || row.better >= 0) ? "good" : "bad";
  }

  function cell(tag, text, cls) {
    const c = document.createElement(tag);
    c.textContent = text;
    if (cls) c.className = cls;
    return c;
  }

  function slotRow(s) {
    const tr = document.createElement("tr");
    if (s.important) tr.className = "imp";
    const name = cell("td", s.name, "bp-slot");
    const what = cell("td", s.what);
    const n = cell("td", amount(s), "num");
    const q = cell("td", s.quality > 0 ? cx.t("cr.q.at_least", { q: String(s.quality) }) : cx.t("cr.q.any"), "num bp-q");
    q.title = cx.t(`cr.why.${s.why}`);
    tr.append(name, what, n, q);
    return tr;
  }

  function statRow(r) {
    const tr = document.createElement("tr");
    if (r.odd) tr.className = "odd";
    const name = cell("td", r.name, "bp-stat");
    name.title = r.slots.join(", ") + (r.zero !== null && r.zero !== undefined ? ` · ${cx.t("cr.zero", { q: String(r.zero) })}` : "");
    tr.append(name);
    for (const v of r.at) {
      const c = cell("td", change(r, v), "num");
      c.dataset.s = verdict(r, v);
      tr.append(c);
    }
    return tr;
  }

  function sourceRow(m) {
    const li = document.createElement("li");
    const p = Number(m.chance) * 100;
    li.append(cell("b", p >= 10 || p === 0 ? P.pct(Math.round(p)) : `${P.nf.f1.format(p)} %`, "num"),
      cell("span", [m.title, m.giver, m.where].filter(Boolean).join(" · ")));
    return li;
  }

  function render() {
    if (!cx) return;
    const r = state.recipe, s = state.source;
    for (const el of roots) {
      const have = !!(r && r.found);
      P.$("[data-bp-empty]", el).hidden = !!state.pick;
      P.$("[data-bp-body]", el).hidden = !have;
      let note = "";
      if (state.pick && !r) note = cx.t("bp.no_bridge");
      else if (state.pick && r && r.ready === false) note = cx.t("bp.no_data");
      else if (state.pick && r && r.found === false) note = cx.t("bp.unknown");
      P.$("[data-bp-note]", el).textContent = note;
      if (!have) continue;
      P.$("[data-bp-name]", el).textContent = r.name;
      const lamp = P.$("[data-bp-lamp]", el);
      lamp.hidden = !s;
      lamp.dataset.s = s && s.owned ? "on" : "off";
      P.$("[data-bp-own]", el).textContent = s ? cx.t(s.owned ? "bp.owned" : "bp.missing") : "";
      const kind = cx.t(`cr.kind.${r.kind}`);
      P.$("[data-bp-meta]", el).textContent = [kind === `cr.kind.${r.kind}` ? r.kind : kind,
        r.size !== null && r.size !== undefined ? `S${r.size}` : "",
        r.grade ? cx.t("bp.grade", { n: r.grade }) : "", duration(r.time), r.on_list ? cx.t("bp.on_list") : ""].filter(Boolean).join(" · ");
      P.$("[data-bp-slots]", el).replaceChildren(...r.slots.map(slotRow));
      const sum = [cx.t("bp.total", { what: short(r.materials) })];
      if (r.pick < r.slots.length) sum.push(cx.t("bp.pick", { n: r.pick, of: r.slots.length }));
      P.$("[data-bp-sum]", el).textContent = sum.join(" · ");
      P.$("[data-bp-stats]", el).replaceChildren(...r.stats.map(statRow));
      P.$(".bp-statlbl", el).hidden = !r.stats.length;
      P.$("[data-bp-none]", el).hidden = !!r.stats.length;
      const missions = s ? s.missions || [] : [];
      P.$("[data-bp-srclbl]", el).hidden = !missions.length;
      P.$("[data-bp-src]", el).replaceChildren(...missions.slice(0, 6).map(sourceRow));
    }
  }

  // ------------------------------------------------------------------ the module
  function mount(el, ctx) {
    cx = ctx;
    el.innerHTML = MARKUP;
    I18N.apply(el);
    roots.push(el);
    render();
  }

  function update(V) {
    // a blueprint tapped on another screen (or this one's, coming back)
    if (V.sc_bp_pick !== undefined && V.sc_bp_pick !== state.seen) {
      const first = state.seen === null;
      state.seen = V.sc_bp_pick;
      if (V.sc_bp_pick && V.sc_bp_pick !== state.pick) load(String(V.sc_bp_pick), false);
      else if (first && !V.sc_bp_pick) render();
    }
    // a new blueprint of yours: is it this one?
    const owned = V.sc_bp_owned === undefined ? null : V.sc_bp_owned;
    if (state.pick && state.owned !== null && owned !== state.owned) load(state.pick, false);
    state.owned = owned;
  }

  window.Blueprints = { pick, materials, short, current: () => state.pick };
  PanelModules.register({ name: "blueprint", mount, update, relabel: render });
})();
