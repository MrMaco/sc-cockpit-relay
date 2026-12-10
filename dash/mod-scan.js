// SC Cockpit Relay panel, module "scan": type the number your scanner shows after a ping; the bridge
// says what it is (GET scan, from the game's own data: python -m bridge.scdata). OK also sends it to
// Companion (sc_scan_text for a Razer key). A keyboard types into it once you click it.
"use strict";

(() => {
  const P = Panel;
  const MARKUP = { foot: `
    <div class="sid-top">
      <output class="sid-value" data-scan-value tabindex="0" aria-live="polite">—</output>
      <label class="sid-place"><span data-i18n="scan.place">Place</span><select data-scan-loc></select></label>
    </div>
    <div class="sid-body">
      <div class="sid-pad" role="group" aria-label="Number keys" data-i18n-attr="aria-label:scan.keys">
        <button type="button" data-k="7">7</button><button type="button" data-k="8">8</button><button type="button" data-k="9">9</button>
        <button type="button" data-k="4">4</button><button type="button" data-k="5">5</button><button type="button" data-k="6">6</button>
        <button type="button" data-k="1">1</button><button type="button" data-k="2">2</button><button type="button" data-k="3">3</button>
        <button type="button" data-k="back" aria-label="Delete" data-i18n-attr="aria-label:scan.back">⌫</button><button type="button" data-k="0">0</button><button type="button" data-k="ok" class="ok">OK</button>
      </div>
      <ol class="sid-results" data-scan-results></ol>
    </div>
    <p class="sid-note" data-scan-note data-i18n="scan.hint">Type the number your scanner shows after a ping.</p>
  `, vehicle: `
    <div class="sid-top">
      <output class="sid-value" data-scan-value tabindex="0" aria-live="polite">—</output>
      <label class="sid-place"><span data-i18n="scan.place">Place</span><select data-scan-loc></select></label>
    </div>
    <div class="sid-body">
      <div class="sid-pad" role="group" aria-label="Number keys" data-i18n-attr="aria-label:scan.keys">
        <button type="button" data-k="7">7</button><button type="button" data-k="8">8</button><button type="button" data-k="9">9</button>
        <button type="button" data-k="4">4</button><button type="button" data-k="5">5</button><button type="button" data-k="6">6</button>
        <button type="button" data-k="1">1</button><button type="button" data-k="2">2</button><button type="button" data-k="3">3</button>
        <button type="button" data-k="back" aria-label="Delete" data-i18n-attr="aria-label:scan.back">⌫</button><button type="button" data-k="0">0</button><button type="button" data-k="ok" class="ok">OK</button>
      </div>
      <ol class="sid-results" data-scan-results></ol>
    </div>
    <p class="sid-note" data-scan-note data-i18n="scan.hint">Type the number your scanner shows after a ping.</p>
  ` };
  const SCAN_MAX = 7;
  const scan = { digits: "", done: false, timer: 0, answer: null, places: null, asked: "" };
  const roots = [];
  let cx = null;

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    roots.push(el);
    P.$(".sid-pad", el).addEventListener("click", (e) => {
      const b = e.target.closest("button[data-k]");
      if (b) key(b.dataset.k);
    });
    const sel = P.$("[data-scan-loc]", el);
    sel.addEventListener("change", () => {
      P.store.set("scanLoc", sel.value);
      for (const r of roots) {
        const other = P.$("[data-scan-loc]", r);
        if (other !== sel) other.value = sel.value;
      }
      ask(false);
    });
    // a keyboard types into the scan block once you click it (elsewhere the digits pick a screen)
    el.addEventListener("keydown", (e) => {
      if (e.target.tagName === "SELECT" || e.altKey || e.ctrlKey || e.metaKey) return;
      const k = /^\d$/.test(e.key) ? e.key : e.key === "Backspace" ? "back" : e.key === "Enter" ? "ok" : "";
      if (!k) return;
      e.preventDefault();
      e.stopPropagation();
      key(k);
    });
    if (!cx) {
      cx = ctx;
      ask(false);          // the places to choose from, and whether the signatures are there
    }
  }

  function query(set) {
    const q = new URLSearchParams();
    if (scan.digits) q.set("value", scan.digits);
    const loc = P.store.get("scanLoc", "");
    if (loc) q.set("loc", loc);
    if (!scan.places) q.set("locations", "1");
    if (set && !cx.readonly) q.set("set", "1");
    return q.toString();
  }

  async function ask(set = false) {
    const q = query(set);
    scan.asked = q;
    try {
      const r = await fetch(`scan?${q}`);
      const answer = await r.json();
      if (scan.asked !== q && !set) return;        // a newer question is on its way
      scan.answer = answer;
      if (Array.isArray(answer.locations)) {
        scan.places = answer.locations;
        fillPlaces();
      }
    } catch (_err) {
      scan.answer = null;
    }
    renderResults();
  }

  function key(k) {
    if (k === "ok") {
      scan.done = true;
      if (scan.digits) ask(true);
      return;
    }
    if (scan.done && k !== "back") scan.digits = "";     // after OK a new number starts
    scan.done = false;
    if (k === "back") scan.digits = scan.digits.slice(0, -1);
    else if (/^\d$/.test(k) && scan.digits.length < SCAN_MAX && !(k === "0" && !scan.digits)) scan.digits += k;
    renderValue();
    clearTimeout(scan.timer);
    scan.timer = setTimeout(() => ask(false), 220);   // the answer follows while you type
  }

  function renderValue() {
    const text = scan.digits ? P.nf.f0.format(Number(scan.digits)) : "—";
    for (const el of roots) {
      const out = P.$("[data-scan-value]", el);
      out.textContent = text;
      out.classList.toggle("done", scan.done);
    }
  }

  function fillPlaces() {
    const a = scan.answer || {};
    const t = cx.t;
    for (const el of roots) {
      const sel = P.$("[data-scan-loc]", el);
      const keep = P.store.get("scanLoc", "");
      sel.replaceChildren();
      if (a.location_from_game) {
        sel.append(new Option(t("scan.from_game", { place: a.location_name || a.location }), a.location));
        sel.disabled = true;
        continue;
      }
      sel.disabled = false;
      sel.append(new Option(t("scan.anywhere"), ""));
      const bySystem = new Map();
      for (const p of scan.places || []) {
        const k = p.system || "";
        if (!bySystem.has(k)) bySystem.set(k, []);
        bySystem.get(k).push(p);
      }
      for (const [system, list] of bySystem) {
        const og = document.createElement("optgroup");
        og.label = system || t("scan.other");
        for (const p of list) og.append(new Option(p.name, p.key));
        sel.append(og);
      }
      sel.value = keep;
      if (sel.value !== keep) sel.value = "";
    }
  }

  function name(r) {
    if (r.kind === "ship") return r.names.join(" / ");
    return cx.t(`scan.kind.${r.kind}`);
  }

  function renderResults() {
    if (!cx) return;
    const a = scan.answer;
    const t = cx.t;
    for (const el of roots) {
      const box = P.$("[data-scan-results]", el);
      box.replaceChildren();
      for (const [i, r] of ((a && a.results) || []).entries()) {
        const li = document.createElement("li");
        li.className = "sid-hit" + (i === 0 ? " best" : "") + (a.location && !r.here ? " away" : "");
        const nameEl = document.createElement("b");
        nameEl.className = "sid-name";
        nameEl.textContent = name(r);
        const count = document.createElement("span");
        count.className = "sid-count";
        count.textContent = `× ${r.count}`;
        const info = document.createElement("small");
        const bits = [];
        const pct = (n) => `${n.toLocaleString(I18N.lang)}%`;
        if (r.kind === "ship") {
          bits.push(t("scan.kind.ship"));
          if (r.rarity) bits.push(r.rarity);
          if (a.location && r.here) bits.push(t("scan.here", { p: r.chance.toLocaleString(I18N.lang) }));
        } else if (r.shares && r.shares.length) {
          bits.push(r.names.map((n, j) => `${n} ${pct(r.shares[j])}`).join(", "));   // which gem, how often here
        } else bits.push(r.names.join(", "));
        if (a.location && !r.here) bits.push(t("scan.not_here", { place: a.location_name }));
        if (!r.cluster_fits) bits.push(t("scan.odd_cluster"));
        info.textContent = bits.join(" · ");
        li.append(nameEl, count, info);
        box.append(li);
      }
    }
    let note;
    if (a && a.ready === false) note = t("scan.notready");
    else if (a && a.value && !(a.results || []).length) note = t("scan.none", { value: P.nf.f0.format(a.value) });
    else if (a && a.value) note = a.build ? t("scan.source", { build: a.build }) : "";
    else note = t("scan.hint");
    for (const el of roots) P.$("[data-scan-note]", el).textContent = note;
  }

  function relabel() {
    fillPlaces();
    renderResults();
  }

  PanelModules.register({ name: "scan", mount, update() {}, relabel });
})();
