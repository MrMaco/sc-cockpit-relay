// SC Cockpit Relay panel, module "pips": the power distribution. The power plant's segments as one
// strip, coloured by the system that takes them, and per system its pips: weapons, engines and shields
// with keys (the game's Power Triangle: tap, or MIN/MAX), the others as they are. The bridge keeps the
// pips (bridge/shippower.py): where the game starts them, plus what was sent from here, Companion or the
// Razer. The telemetry does not report them, so they are an estimate; RESET (F8 in the game) makes it
// right again. A system without power (the telemetry does say that) is drawn off.
"use strict";

(() => {
  // [system, variable code, the power variable that says whether it has power, text key, keys of its own]
  const ROWS = [
    ["weapons", "wpn", "sc_pwr_weapons", "sys.weapons", true],
    ["engines", "eng", "sc_pwr_engines", "sys.thrusters", true],
    ["shields", "shd", "sc_pwr_shields", "sys.shields", true],
    ["coolers", "cool", "sc_pwr_coolers", "sys.coolers", false],
    ["radar", "radar", "sc_pwr_sensors", "sys.radar", false],
    ["life", "life", "sc_pwr_life", "sys.life", false],
    ["quantum", "qt", "", "sys.quantum", false],
    ["tools", "tools", "", "pips.tools", false],
  ];
  const ACTS = [["min", "MIN"], ["down", "−"], ["up", "+"], ["max", "MAX"]];
  const blocks = [];

  const num = (v) => (v === "" || v === undefined || v === null || !Number.isFinite(Number(v)) ? null : Number(v));
  const is1 = (v) => String(v) === "1";

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  function mount(root, ctx) {
    root.classList.add("pd");
    const head = el("div", "pd-head");
    const strip = el("div", "pd-strip");
    strip.setAttribute("role", "img");
    const count = el("span", "pd-count", "—");
    head.append(strip, count);
    const rows = el("div", "pd-rows");
    const parts = { root, strip, count, rows: {}, cells: [] };
    for (const [sys, code, , key, keys] of ROWS) {
      const row = el("div", "pd-row");
      row.dataset.pip = sys;
      const name = el("span", "pd-name");
      name.dataset.key = key;
      const cells = el("span", "pd-cells");
      const value = el("span", "pd-value", "");
      row.append(name, cells, value);
      if (keys) {
        const pad = el("span", "pd-keys");
        for (const [act, label] of ACTS) {
          const b = el("button", `pd-key ${act}`, label);
          b.type = "button";
          b.addEventListener("click", () => ctx.press(`pwr_${code}_${act}`, `${ctx.t(key)} ${label}`, b));
          pad.append(b);
        }
        row.append(pad);
      }
      rows.append(row);
      parts.rows[sys] = { row, name, cells, value, max: -1, least: -1 };
    }
    const foot = el("div", "pd-foot");
    const reset = el("button", "pd-key reset");
    reset.type = "button";
    reset.addEventListener("click", () => ctx.press("pwr_reset", reset.textContent, reset));
    const est = el("small", "pd-est");
    const none = el("p", "pd-none");
    none.hidden = true;
    foot.append(reset, est);
    root.replaceChildren(head, rows, foot, none);
    Object.assign(parts, { reset, est, none });
    blocks.push(parts);
    relabel(ctx);
  }

  function relabel(ctx) {
    for (const b of blocks) {
      for (const sys in b.rows) b.rows[sys].name.textContent = ctx.t(b.rows[sys].name.dataset.key);
      b.reset.textContent = ctx.t("pips.reset");
      b.est.textContent = ctx.t("pips.estimate");
      b.est.title = ctx.t("pips.estimate_title");
      b.none.textContent = ctx.t("pips.none");
      b.strip.setAttribute("aria-label", ctx.t("pips.strip"));
    }
  }

  // n cells, rebuilt only when the ship (its maximum or least) changes
  function cellsFor(r, max, least) {
    if (r.max === max && r.least === least) return;
    r.max = max;
    r.least = least;
    const list = [];
    for (let i = 0; i < max; i++) {
      const c = el("i", i < least ? "least" : "");
      list.push(c);
    }
    r.cells.replaceChildren(...list);
  }

  function update(V, ctx) {
    const seated = is1(V.sc_seated) && !is1(V.sc_ground);
    const known = seated && is1(V.sc_pip_known);
    const main = V.sc_pwr_main === undefined || V.sc_pwr_main === "" ? true : is1(V.sc_pwr_main);
    const master = String(V.sc_master_mode || "");
    const op = String(V.sc_op_mode || "");
    const total = known ? num(V.sc_pwr_total) || 0 : 0;
    for (const b of blocks) {
      b.root.dataset.known = known ? "1" : "0";
      b.none.hidden = !seated || known;
      const taken = [];                               // the strip: per segment the system that takes it
      for (const [sys, code, power] of ROWS) {
        const r = b.rows[sys];
        const max = known ? num(V[`sc_pip_${code}_max`]) || 0 : 0;
        const least = known ? num(V[`sc_pip_${code}_min`]) || 0 : 0;
        const level = known ? Math.max(0, Math.min(max, num(V[`sc_pip_${code}`]) || 0)) : 0;
        const on = !main ? false
          : sys === "quantum" ? master === "NAV"
          : sys === "tools" ? op === "mining" || op === "salvage"
          : power ? V[power] === undefined || V[power] === "" || is1(V[power]) : true;
        r.row.hidden = known && max === 0;
        r.row.dataset.on = on ? "1" : "0";
        cellsFor(r, max, least);
        [...r.cells.children].forEach((c, i) => c.classList.toggle("lit", i < level));
        r.value.textContent = known ? `${level}/${max}` : "";
        if (on) for (let i = 0; i < level; i++) taken.push(sys);
      }
      if (b.strip.childElementCount !== Math.max(total, taken.length)) {
        b.strip.replaceChildren(...Array.from({ length: Math.max(total, taken.length) }, () => el("i")));
      }
      [...b.strip.children].forEach((c, i) => {
        c.dataset.pip = taken[i] || "";
        c.classList.toggle("over", i >= total);
      });
      b.count.textContent = known ? `${taken.length} / ${total}` : "—";
      b.count.classList.toggle("over", known && taken.length > total);
      b.count.title = known ? ctx.t("pips.used", { used: taken.length, total }) : "";
    }
  }

  if (window.PanelModules) PanelModules.register({ name: "pips", mount, update, relabel });
})();
