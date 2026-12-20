// SC Cockpit Relay panel, module "missions" (plugin missions): search the blueprints or the missions of the
// game data, against the blueprints you have (GET missions: bridge/plugins/processors/missions/search.py). Without
// words it shows the blueprints you miss that you have the best chance of, or the missions with the most
// blueprints that are not yours yet.
//
// What a screen sets on the block (dashboard.yaml: - {block: missions, show: missions, rows: 8}, or the
// panel's edit mode): show (blueprints / missions), list (missing / all / owned), kind (any / armor / fps /
// ship_weapon / component / mining / other), system (any / here / stanton / pyro / nyx), can (any / now: only
// missions your reputation lets you take), rows (5 / 3 / 8 / 12 / 20), detail (short / full), filters (shown /
// hidden) and keyboard (auto / on / off). The switches in the block change show, list, kind, system and can on
// this device only; "screen" takes the screen's again. Every mission says what standing it needs: ✓ you have
// it, or how much reputation you still need (the reputation you set in the missions window).
//
// Three blocks share one search: "missions" has both halves, "missions_input" only the search box, the keys
// and the switches (mod-missions_input.js), "missions_result" only what it found (mod-missions_result.js).
// What you search goes to the other screens too, through the bridge (share=1 → sc_missions_search for
// every panel): type on the phone, read the answer on another screen.
//
// More than one page (rows per page): Previous and Next under the switches and under what it found, in each of
// the three blocks. The page goes to the other screens as well, from whichever block you turn it in.
//
// With the plugin crafting on, a blueprint's row also shows the materials its recipe takes, and tapping it
// shows it in full in the block "blueprint", here and on the other screens (mod-blueprint.js:
// window.Blueprints).
"use strict";

(() => {
  const P = Panel;
  const DEFAULTS = { show: "blueprints", list: "missing", kind: "any", system: "any", can: "any", rows: "5", detail: "short",
                     filters: "shown", keyboard: "auto" };
  const KINDS = ["any", "armor", "fps", "ship_weapon", "component", "mining", "other"];
  const SYSTEMS = ["any", "here", "stanton", "pyro", "nyx"];
  const OWN = ["show", "list", "kind", "system", "can"];    // what the block's switches set on this device
  const OSK = ["1234567890", "QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM"];
  const TOP = `
    <div class="ms-top">
      <input type="search" class="ms-q" data-ms-q autocomplete="off" spellcheck="false" maxlength="60"
             placeholder="Blueprint or mission" data-i18n-attr="placeholder:missions.search;aria-label:missions.search">
      <button type="button" class="ms-kbd" data-ms-kbd aria-pressed="false" data-i18n-attr="aria-label:missions.keyboard;title:missions.keyboard"><svg viewBox="0 0 20 14" aria-hidden="true"><rect x="1" y="1" width="18" height="12" rx="2"/><path d="M4.5 4.5h1M8 4.5h1M11.5 4.5h1M15 4.5h1M4.5 7.5h1M8 7.5h1M11.5 7.5h1M15 7.5h1M6 10.5h8"/></svg></button>
    </div>
    <div class="ms-osk" data-ms-osk hidden></div>
    <div class="ms-filters" data-ms-filters>
      <div class="ms-chips" data-ms-group="show"></div>
      <div class="ms-chips" data-ms-group="list"></div>
      <div class="ms-chips" data-ms-group="can"></div>
      <label class="ms-sel"><span data-i18n="missions.kind">Kind</span><select data-ms-sel="kind"></select></label>
      <label class="ms-sel"><span data-i18n="missions.system">System</span><select data-ms-sel="system"></select></label>
      <button type="button" class="ms-reset" data-ms-reset data-i18n="missions.screen" hidden>screen</button>
    </div>`;
  const PAGER = `
    <div class="ms-pager" data-ms-pager hidden>
      <button type="button" class="ms-pg" data-ms-turn="-1"><span aria-hidden="true">‹</span> <span data-i18n="missions.prev">Previous</span></button>
      <span class="ms-pgn" data-ms-pgn aria-live="polite"></span>
      <button type="button" class="ms-pg" data-ms-turn="1"><span data-i18n="missions.next">Next</span> <span aria-hidden="true">›</span></button>
    </div>`;
  const RESULTS = `
    <ol class="ms-results" data-ms-results></ol>
    <p class="ms-note" data-ms-note></p>`;
  const MARKUP = {
    missions: TOP + RESULTS + PAGER,
    missions_input: TOP + PAGER,
    missions_result: `<p class="ms-echo" data-ms-echo aria-hidden="true"></p>${RESULTS}${PAGER}`,
  };
  const roots = [];
  const state = { q: "", answer: null, asked: "", timer: 0, owned: null, open: {}, mats: {}, pick: null, page: 0,
    shared: null,            // the switches of the screen that searched, while showing its search
    sent: "",                // the search this screen last sent to the others (as the bridge writes it)
    seen: null,              // sc_missions_search last taken from the bridge
    typedAt: 0 };            // when this screen last typed or switched: an older search may still come
  let cx = null;

  // ------------------------------------------------------------------ options: this device, else the screen
  function opt(el, k) {
    if (state.shared && OWN.indexOf(k) >= 0) return state.shared[k] || DEFAULTS[k];
    const mine = OWN.indexOf(k) >= 0 ? P.store.get("missions." + k, "") : "";
    return mine || el.dataset[k] || DEFAULTS[k];
  }
  function mine() {                    // this screen types or switches: its own search again
    state.shared = null;
    state.typedAt = Date.now();
  }
  function own(k, v) {
    mine();
    state.page = 0;
    P.store.set("missions." + k, v);
    ask();
  }
  // Previous / Next: from any of the three blocks, also one that only shows another screen's search (its
  // switches stay), and it goes to the other screens too
  function turn(d) {
    const a = state.answer;
    if (!a || !a.pages) return;
    const p = Math.max(0, Math.min(a.pages - 1, (a.page || 0) + d));
    if (p === (a.page || 0)) return;
    state.page = p;
    state.typedAt = Date.now();
    ask(true, true);
  }
  function shown() {                   // the block on the screen now (one per view: the visible one)
    return roots.filter((el) => el.offsetParent !== null)[0] || roots[0];
  }

  // ------------------------------------------------------------------ asking the bridge
  function query(el, share, any) {
    const q = new URLSearchParams();
    if (state.q.trim()) q.set("q", state.q.trim());
    for (const k of ["show", "list", "kind", "system", "can", "rows"]) {
      const v = opt(el, k);
      if (v !== DEFAULTS[k] || k === "rows") q.set(k, v);
    }
    if (opt(el, "detail") === "full") q.set("rows", String(Math.max(Number(opt(el, "rows")) || 5, 3)));
    if (state.page > 0) q.set("page", String(state.page));
    // the other screens follow: what you type, or a page you turn (also from a block without the search box)
    if (share && !cx.readonly && (any || P.$("[data-ms-q]", el))) q.set("share", "1");
    return q.toString();
  }

  async function ask(share = true, turned = false) {
    const el = shown();
    if (!el) return;
    const q = query(el, turned || (share && !state.shared), turned);
    state.asked = q;
    try {
      const r = await fetch(`missions?${q}`);
      const answer = r.ok ? await r.json() : { ready: false, off: r.status === 404 };
      if (state.asked !== q) return;              // a newer question is on its way
      state.answer = answer;
      if (typeof answer.page === "number") state.page = answer.page;      // past the last page: the last
      if (typeof answer.shared === "string") state.sent = answer.shared;
    } catch (_err) {
      state.answer = null;
    }
    render();
  }

  function later() {
    clearTimeout(state.timer);
    state.timer = setTimeout(ask, 250);
  }

  // ------------------------------------------------------------------ the parts of the block
  function chips(box, k, values, el) {
    const now = opt(el, k);
    if (box.dataset.sig !== values.join(",") + "|" + I18N.lang) {
      box.dataset.sig = values.join(",") + "|" + I18N.lang;
      box.replaceChildren();
      for (const v of values) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "ms-chip";
        b.dataset.v = v;
        b.textContent = cx.t(`missions.${k}.${v}`);
        b.addEventListener("click", () => own(k, v));
        box.append(b);
      }
    }
    for (const b of box.children) b.setAttribute("aria-pressed", String(b.dataset.v === now));
  }

  function select(sel, k, values, el) {
    if (sel.dataset.sig !== I18N.lang) {
      sel.dataset.sig = I18N.lang;
      sel.replaceChildren(...values.map((v) => new Option(cx.t(`missions.${k}.${v}`), v)));
    }
    sel.value = opt(el, k);
  }

  function keyboard(el) {
    const box = P.$("[data-ms-osk]", el);
    if (box.children.length) return box;
    for (const row of OSK) {
      const line = document.createElement("div");
      line.className = "ms-oskrow";
      for (const ch of row) line.append(key(ch, () => type(state.q + ch.toLowerCase())));
      box.append(line);
    }
    const last = document.createElement("div");
    last.className = "ms-oskrow";
    last.append(key(cx.t("missions.space"), () => type(state.q + " "), "wide"),
      key("⌫", () => type(state.q.slice(0, -1)), "", cx.t("missions.back")),
      key(cx.t("missions.clear"), () => type(""), "word"));
    box.append(last);
    return box;
  }

  function key(label, fn, cls = "", aria = "") {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "ms-key" + (cls ? " " + cls : "");
    b.textContent = label;
    if (aria) b.setAttribute("aria-label", aria);
    b.addEventListener("click", fn);
    return b;
  }

  function type(text) {
    mine();
    state.page = 0;
    state.q = text.slice(0, 60);
    for (const el of roots) {
      const input = P.$("[data-ms-q]", el);
      if (input && input.value !== state.q) input.value = state.q;
    }
    for (const el of roots) {                           // what was searched, above what it found
      const echo = P.$("[data-ms-echo]", el);
      if (echo) echo.textContent = echoText(el);
    }
    later();
  }

  function mount(el, ctx, kind = "missions") {
    el.innerHTML = MARKUP[kind] || "";
    el.classList.add("ms-" + kind.replace("missions_", "").replace("missions", "both"));
    I18N.apply(el);
    roots.push(el);
    cx = ctx;
    if (roots.length === 1) setTimeout(() => ask(false), 0);
    const input = P.$("[data-ms-q]", el);
    if (!input) {                      // only what it found: nothing to type in
      render();
      return;
    }
    input.value = state.q;
    input.addEventListener("input", () => type(input.value));
    // typed keys stay in the search (elsewhere the digits pick a screen)
    input.addEventListener("keydown", (e) => e.stopPropagation());
    P.$("[data-ms-kbd]", el).addEventListener("click", (e) => {
      const box = keyboard(el);
      box.hidden = !box.hidden;
      e.currentTarget.setAttribute("aria-pressed", String(!box.hidden));
    });
    for (const sel of P.$$("[data-ms-sel]", el)) sel.addEventListener("change", () => own(sel.dataset.msSel, sel.value));
    P.$("[data-ms-reset]", el).addEventListener("click", () => {
      mine();
      state.page = 0;
      for (const k of OWN) P.store.set("missions." + k, "");
      ask();
    });
  }

  // Previous / Next, in whichever block
  document.addEventListener("click", (e) => {
    const b = e.target.closest && e.target.closest(".msearch [data-ms-turn]");
    if (b) turn(Number(b.dataset.msTurn));
  });

  // a result row opens and closes (more missions, the names): in either block that shows results. A
  // blueprint's row also goes to the block "blueprint" (plugin crafting), here and on the other screens.
  document.addEventListener("click", (e) => {
    const li = e.target.closest && e.target.closest("[data-ms-results] li[data-id]");
    if (!li) return;
    state.open[li.dataset.id] = !state.open[li.dataset.id];
    if (li.dataset.bp && window.Blueprints) {
      window.Blueprints.pick(li.dataset.bp);
      state.pick = li.dataset.bp;
    }
    render();
  });

  // the materials under the blueprints' rows (plugin crafting): asked once per blueprint
  function wantMaterials(results) {
    if (!window.Blueprints) return;
    const ids = results.map((r) => r.id).filter((id) => !(id in state.mats));
    if (!ids.length) return;
    for (const id of ids) state.mats[id] = null;          // asked: not again
    window.Blueprints.materials(ids).then((got) => {
      if (!got) return;
      Object.assign(state.mats, got);
      render();
    });
  }

  // ------------------------------------------------------------------ drawing
  function pct(p) {
    const v = (Number(p) || 0) * 100;
    return v >= 10 || v === 0 ? P.pct(Math.round(v)) : `${P.nf.f1.format(v)} %`;
  }

  function standing(m) {                 // what the reputation you set says: ✓, how much more, or not known
    const name = m.need || m.rep;
    if (m.state === "need") return cx.t("missions.rep.need", { name, n: P.nf.f0.format(m.more || 0) });
    if (m.state === "past") return cx.t("missions.rep.past");
    if (m.state === "unknown") return cx.t("missions.rep.unknown", { name });
    return name ? cx.t("missions.rep.can", { name }) : "";
  }

  function line(m) {
    return [m.title, m.giver, m.where, standing(m)].filter(Boolean).join(" · ");
  }

  function hitBlueprint(r, full) {
    const li = document.createElement("li");
    li.className = "ms-hit" + (r.owned ? " owned" : "") + (r.id === state.pick ? " picked" : "");
    li.dataset.id = r.id;
    li.dataset.bp = r.id;
    const lamp = document.createElement("i");
    lamp.className = "ms-lamp";
    lamp.dataset.s = r.owned ? "on" : "off";
    const name = document.createElement("b");
    name.textContent = r.name;
    const p = document.createElement("span");
    p.className = "ms-p";
    p.textContent = pct(r.best);
    const meta = document.createElement("small");
    meta.textContent = [cx.t(`ms.k.${r.kind}`) === `ms.k.${r.kind}` ? r.kind : cx.t(`ms.k.${r.kind}`),
      r.size !== null && r.size !== undefined ? `S${r.size}` : "", cx.t("missions.n_missions", { n: r.count })].filter(Boolean).join(" · ");
    li.append(lamp, name, p, meta);
    const mats = state.mats[r.id] && window.Blueprints ? window.Blueprints.short(state.mats[r.id]) : "";
    if (mats) {
      const s = document.createElement("small");
      s.className = "ms-mat" + (full || state.open[r.id] ? " all" : "");
      s.textContent = mats;
      li.append(s);
    }
    const list = full || state.open[r.id] ? r.missions : r.missions.slice(0, 1);
    for (const m of list) {
      const s = document.createElement("small");
      s.className = "ms-where";
      s.textContent = `${pct(m.chance)} · ${line(m)}`;
      li.append(s);
    }
    return li;
  }

  function hitMission(r, full) {
    const li = document.createElement("li");
    li.className = "ms-hit" + (r.new ? "" : " owned") + (r.state && r.state !== "can" ? " locked" : "");
    li.dataset.id = r.giver + "|" + r.title;
    const lamp = document.createElement("i");
    lamp.className = "ms-lamp";
    lamp.dataset.s = r.new ? "off" : "on";
    const name = document.createElement("b");
    name.textContent = r.title;
    const p = document.createElement("span");
    p.className = "ms-p";
    p.textContent = cx.t("missions.new_of", { n: r.new, all: r.all });
    const meta = document.createElement("small");
    meta.textContent = [r.giver, r.tab, r.where].filter(Boolean).join(" · ");
    li.append(lamp, name, p, meta);
    const st = standing(r);
    if (st) {
      const s = document.createElement("small");
      s.className = "ms-rep";
      s.dataset.s = r.state || "can";
      s.textContent = st;
      li.append(s);
    }
    if (r.new) {
      const c = document.createElement("small");
      c.className = "ms-where";
      c.textContent = cx.t("missions.chance", { p: pct(r.chance) }) +
        (full || state.open[li.dataset.id] ? ` · ${r.names}` : "");
      li.append(c);
    }
    return li;
  }

  function echoText(el) {
    const what = cx.t(`missions.show.${opt(el, "show")}`);
    return state.q.trim() ? `${what}: “${state.q.trim()}”` : what;
  }

  function render() {
    if (!cx) return;
    const a = state.answer;
    for (const el of roots) {
      const echo = P.$("[data-ms-echo]", el);
      if (echo) echo.textContent = echoText(el);       // only what it found: what was searched, above it
      const input = P.$("[data-ms-q]", el);
      if (input && input.value !== state.q && document.activeElement !== input) input.value = state.q;
      const filterBox = P.$("[data-ms-filters]", el);
      const filters = !!filterBox && opt(el, "filters") !== "hidden";
      if (filterBox) filterBox.hidden = !filters;
      if (filters) {
        chips(P.$('[data-ms-group="show"]', el), "show", ["blueprints", "missions"], el);
        chips(P.$('[data-ms-group="list"]', el), "list", ["missing", "all", "owned"], el);
        chips(P.$('[data-ms-group="can"]', el), "can", ["any", "now"], el);
        select(P.$('[data-ms-sel="kind"]', el), "kind", KINDS, el);
        select(P.$('[data-ms-sel="system"]', el), "system", SYSTEMS, el);
        P.$('[data-ms-sel="kind"]', el).parentElement.hidden = opt(el, "show") !== "blueprints";
        P.$("[data-ms-reset]", el).hidden = !OWN.some((k) => P.store.get("missions." + k, ""));
      }
      const kbd = opt(el, "keyboard");
      const kbdBtn = P.$("[data-ms-kbd]", el);
      if (kbdBtn) {
        kbdBtn.hidden = kbd === "off";
        if (kbd === "on" && !el.dataset.oskShown) {
          el.dataset.oskShown = "1";
          keyboard(el).hidden = false;
          kbdBtn.setAttribute("aria-pressed", "true");
        }
      }
      const pager = P.$("[data-ms-pager]", el);
      const pages = (a && a.pages) || 1, page = (a && a.page) || 0;
      if (pager) {
        pager.hidden = pages < 2;
        P.$("[data-ms-pgn]", el).textContent = cx.t("missions.page", { n: page + 1, all: pages });
        P.$('[data-ms-turn="-1"]', el).disabled = page <= 0;
        P.$('[data-ms-turn="1"]', el).disabled = page >= pages - 1;
      }
      const full = opt(el, "detail") === "full";
      const box = P.$("[data-ms-results]", el);
      if (!box) continue;
      box.replaceChildren();
      const results = (a && a.results) || [];
      for (const r of results) box.append(a.show === "missions" ? hitMission(r, full) : hitBlueprint(r, full));
      if (a && a.show !== "missions") wantMaterials(results);
      let note = "";
      if (!a) note = cx.t("missions.no_bridge");
      else if (a.off) note = cx.t("missions.off");
      else if (a.ready === false) note = cx.t("missions.not_ready");
      else if (!results.length) note = cx.t(state.q.trim() ? "missions.nothing" : "missions.all_yours");
      else if (a.total > results.length) {
        const from = (a.page || 0) * (a.rows || results.length) + 1;
        note = cx.t("missions.range", { from, to: from + results.length - 1, all: a.total });
      }
      if (a && a.system && a.system !== "any" && opt(el, "system") === "here") note = [note, cx.t(`missions.system.${a.system}`)].filter(Boolean).join(" · ");
      P.$("[data-ms-note]", el).textContent = note;
    }
  }

  // A search from another screen (or this one's, coming back): show it, with the switches set there. Asked
  // again without share, so two screens do not answer each other.
  function follow(V) {
    if (V.sc_missions_search === undefined) return false;
    const text = String(V.sc_missions_search || "");
    if (text === state.seen) return false;
    const first = state.seen === null;
    state.seen = text;
    if (text === state.sent || Date.now() - state.typedAt < 1500 || (first && !text)) return false;
    const got = new URLSearchParams(text);
    state.q = (got.get("q") || "").slice(0, 60);
    state.page = Math.max(0, Number(got.get("page")) || 0);
    state.shared = {};
    for (const k of OWN) state.shared[k] = got.get(k) || "";
    clearTimeout(state.timer);
    ask(false);
    return true;
  }

  function update(V) {
    if (!roots.length) return;
    if (V.sc_bp_pick !== undefined && V.sc_bp_pick !== state.pick && V.sc_bp_pick) {   // tapped on another screen
      state.pick = String(V.sc_bp_pick);
      render();
    }
    if (follow(V)) return;
    // a new blueprint, another place (system: here) or another screen with other options: ask again
    const el = shown();
    const opts = el ? ["show", "list", "kind", "system", "can", "rows", "detail"].map((k) => opt(el, k)).join(",") : "";
    const sig = `${V.sc_bp_owned || ""}|${V.sc_location || ""}|${opts}`;
    if (state.owned !== null && sig !== state.owned) {
      clearTimeout(state.timer);
      state.timer = setTimeout(() => ask(false), 250);
    }
    state.owned = sig;
  }

  // the two blocks of their own share this search (mod-missions_input.js, mod-missions_result.js)
  window.MissionBlocks = { mount, relabel: render };
  PanelModules.register({ name: "missions", mount: (el, ctx) => mount(el, ctx, "missions"), update, relabel: render,
    layout: () => ask(false) });
})();
