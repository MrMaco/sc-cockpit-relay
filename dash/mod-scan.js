// SC Cockpit Relay panel, module "scan" (plugin scan): type the number your scanner shows after a ping;
// the bridge says what it is (GET scan, from the game's own data: python -m bridge.scdata). OK also sends it
// to Companion (sc_scan_text for a Razer key). A keyboard types into it once you click it.
// Three blocks share one lookup: "scan" has both, "scan_input" only the number, place and keys
// (mod-scan_input.js), "scan_result" only what it is (mod-scan_result.js). Type in one, every one follows:
// on this screen and on the others too, through the bridge (share=1 → sc_scan_typing, sc_scan_place,
// sc_scan_done for every panel), so you can type on the phone and read the answer on another screen.
"use strict";

(() => {
  const P = Panel;
  const TOP = `
    <div class="sid-top">
      <output class="sid-value" data-scan-value tabindex="0" aria-live="polite">—</output>
      <label class="sid-place"><span data-i18n="scan.place">Place</span><select data-scan-loc></select></label>
    </div>`;
  const PAD = `
      <div class="sid-pad" role="group" aria-label="Number keys" data-i18n-attr="aria-label:scan.keys">
        <button type="button" data-k="7">7</button><button type="button" data-k="8">8</button><button type="button" data-k="9">9</button>
        <button type="button" data-k="4">4</button><button type="button" data-k="5">5</button><button type="button" data-k="6">6</button>
        <button type="button" data-k="1">1</button><button type="button" data-k="2">2</button><button type="button" data-k="3">3</button>
        <button type="button" data-k="back" aria-label="Delete" data-i18n-attr="aria-label:scan.back">⌫</button><button type="button" data-k="0">0</button><button type="button" data-k="ok" class="ok">OK</button>
      </div>`;
  const RESULTS = `
      <ol class="sid-results" data-scan-results></ol>`;
  const NOTE = `
    <p class="sid-note" data-scan-note data-i18n="scan.hint">Type the number your scanner shows after a ping.</p>`;
  const MARKUP = {                    // the same in both views (foot, vehicle)
    scan: `${TOP}<div class="sid-body">${PAD}${RESULTS}</div>${NOTE}`,
    scan_input: `${TOP}<div class="sid-body">${PAD}</div>`,
    scan_result: `<p class="sid-value sid-echo" data-scan-value aria-hidden="true">—</p><div class="sid-body">${RESULTS}</div>${NOTE}`,
  };
  const SCAN_MAX = 7;
  const scan = { digits: "", done: false, timer: 0, answer: null, places: null, asked: "",
    place: null,             // the place another screen chose, while showing its number (else your own)
    seen: null,              // the shared number last taken from the bridge
    typedAt: 0 };            // when a key was pressed here: the bridge may still send an older number
  const roots = [];
  let cx = null;

  function mount(el, ctx, kind = "scan") {
    el.innerHTML = MARKUP[kind] || "";
    el.classList.add("sid-" + kind.replace("scan_", ""));
    I18N.apply(el);
    roots.push(el);
    if (!cx) {
      cx = ctx;
      ask(false);          // the places to choose from, and whether the signatures are there
    }
    if (!P.$(".sid-pad", el)) {        // only what it is: nothing to type in
      renderValue();
      renderResults();
      return;
    }
    P.$(".sid-pad", el).addEventListener("click", (e) => {
      const b = e.target.closest("button[data-k]");
      if (b) key(b.dataset.k);
    });
    const sel = P.$("[data-scan-loc]", el);
    sel.addEventListener("change", () => {
      P.store.set("scanLoc", sel.value);
      scan.place = null;
      for (const r of roots) {
        const other = P.$("[data-scan-loc]", r);
        if (other && other !== sel) other.value = sel.value;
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
    fillPlaces();
    renderValue();
  }

  function query(set, share) {
    const q = new URLSearchParams();
    if (scan.digits) q.set("value", scan.digits);
    const loc = scan.place !== null ? scan.place : P.store.get("scanLoc", "");
    if (loc) q.set("loc", loc);
    if (!scan.places) q.set("locations", "1");
    if (set && !cx.readonly) q.set("set", "1");
    if (share && !cx.readonly) q.set("share", "1");     // the other screens follow what you type
    return q.toString();
  }

  async function ask(set = false, share = true) {
    const q = query(set, share);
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
    scan.place = null;                                   // your own number: your own place
    scan.typedAt = Date.now();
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
      if (!sel) continue;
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
      if (!box) continue;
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
    for (const el of roots) {
      const n = P.$("[data-scan-note]", el);
      if (n) n.textContent = note;
    }
  }

  function relabel() {
    fillPlaces();
    renderResults();
  }

  // A number typed on another screen (or here, coming back): show it and its answer, with the place
  // chosen there. Asked again without share, so two screens do not answer each other.
  function update(V) {
    if (!cx || !roots.length || V.sc_scan_typing === undefined) return;
    const typed = String(V.sc_scan_typing || ""), place = String(V.sc_scan_place || "");
    const done = String(V.sc_scan_done) === "1";
    const key = `${typed}|${place}|${done}`;
    if (key === scan.seen) return;
    const first = scan.seen === null;
    scan.seen = key;
    if (typed === scan.digits && done === scan.done) return;       // what this screen typed itself
    if (Date.now() - scan.typedAt < 1500) return;                   // typing here: that one is older
    if (first && !typed) return;
    scan.digits = typed;
    scan.done = done;
    scan.place = place;
    renderValue();
    clearTimeout(scan.timer);
    ask(false, false);
  }

  // the two blocks of their own share this lookup (mod-scan_input.js, mod-scan_result.js)
  window.ScanBlocks = { mount, relabel, update };
  PanelModules.register({ name: "scan", mount: (el, ctx) => mount(el, ctx, "scan"), update, relabel });
})();
