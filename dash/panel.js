// SC Cockpit Relay panel: the shared kit of the shell (dash.js) and the modules (dash/mod-*.js).
// Finding elements, numbers in the panel's language, and the small building blocks blocks are made of:
// a big number (.ro), a tape (.tape), a count (.cm), a lamp, a fact (a dd), a light (.dot). Every
// building block works inside a root: a module passes its own block, so two blocks never mix.
"use strict";

const Panel = (() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const t = (key, p) => I18N.t(key, p);              // dash/i18n.js

  // numbers in the notation of the panel's language (1,234.5 / 1.234,5 / 1 234,5); again after a change
  const nf = {};
  function numberFormats() {
    const loc = I18N.locale;
    nf.f0 = new Intl.NumberFormat(loc, { maximumFractionDigits: 0 });
    nf.f1 = new Intl.NumberFormat(loc, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
    nf.f3 = new Intl.NumberFormat(loc, { maximumFractionDigits: 3 });
    nf.km = new Intl.NumberFormat(loc, { maximumFractionDigits: 1 });
    nf.pct = new Intl.NumberFormat(loc, { style: "percent", maximumFractionDigits: 0 });
  }
  numberFormats();

  const pct = (n) => nf.pct.format(n / 100);          // 100% / 100 % as the language writes it
  function num(v) {
    if (v === "" || v === null || v === undefined) return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }
  const fmt = (n, f = nf.f0) => (n === null ? "—" : f.format(n));
  // a value as a percentage of its top (5.0 sends the top of health, hunger and thirst; 4.x does not: as it is)
  function ofMax(v, top) {
    const n = num(v), m = num(top);
    return n === null || !m || m <= 0 || m === 100 ? n : Math.max(0, Math.min(100, n / m * 100));
  }
  // health against 100: an injury lowers its top (5.0), and that shows as less health, not as 100 %
  const health100 = (V) => ofMax(V.sc_health, Math.max(100, num(V.sc_health_max) || 100));
  const is1 = (v) => String(v) === "1";
  const level = (n, warnBelow, dangerBelow) =>
    n === null ? "" : n < dangerBelow ? "warning" : n < warnBelow ? "caution" : "";
  const annun = (v) => ({ 1: "caution", 2: "warning" })[num(v)] || "";

  const store = {
    get(k, d) { try { const v = localStorage.getItem("scpanel." + k); return v === null ? d : JSON.parse(v); } catch (_err) { return d; } },
    set(k, v) { try { localStorage.setItem("scpanel." + k, JSON.stringify(v)); } catch (_err) { /* no storage */ } },
  };

  function clock(sec) {
    sec = Math.max(0, Math.round(sec));
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    return (h ? `${h}:${String(m).padStart(2, "0")}` : `${m}`) + `:${String(s).padStart(2, "0")}`;
  }

  function distance(m) {
    if (m === null) return "";
    if (m >= 1e9) return `${nf.km.format(m / 1e9)} Gm`;
    if (m >= 1e6) return `${nf.km.format(m / 1e6)} Mm`;
    if (m >= 1e3) return `${nf.km.format(m / 1e3)} km`;
    return `${nf.f0.format(m)} m`;
  }

  // Texts from the game can carry its emphasis tags (<EM4>place</EM4>): shown bold, never as HTML.
  function richText(el, text) {
    el.replaceChildren();
    const clean = String(text || "").replace(/<(?!\/?EM\d?>)[^<>]{1,40}>/gi, "");
    let strong = false;
    for (const part of clean.split(/(<\/?EM\d?>)/i)) {
      if (/^<EM\d?>$/i.test(part)) { strong = true; continue; }
      if (/^<\/EM\d?>$/i.test(part)) { strong = false; continue; }
      if (!part) continue;
      if (strong) {
        const s = document.createElement("strong");
        s.textContent = part;
        el.append(s);
      } else {
        el.append(document.createTextNode(part));
      }
    }
  }

  // ---------------------------------------------------------------- building blocks, inside a root
  const state = (el, s) => {
    el.classList.toggle("caution", s === "caution");
    el.classList.toggle("warning", s === "warning");
  };

  function setRo(root, key, text, s = "", label = null) {
    for (const el of $$(`.ro[data-k="${key}"]`, root)) {
      $("[data-v]", el).textContent = text;
      if (label !== null) $(".lbl", el).textContent = label;
      state(el, s);
    }
  }

  function setUnit(root, key, unit) {
    for (const el of $$(`.ro[data-k="${key}"] small`, root)) el.textContent = unit;
  }

  function setTape(root, key, value, s = "") {
    for (const el of $$(`.tape[data-k="${key}"]`, root)) {
      $(".bar i", el).style.width = value === null ? "0" : Math.max(0, Math.min(100, value)) + "%";
      $("[data-v]", el).textContent = value === null ? "—" : pct(value);
      state(el, s);
    }
  }

  function setCount(root, key, n, s = "") {
    for (const el of $$(`.cm[data-k="${key}"]`, root)) {
      $("[data-v]", el).textContent = fmt(n);
      state(el, s);
    }
  }

  function setLamp(root, name, s, blink = false) {
    for (const el of $$(`[data-lamp="${name}"]`, root)) {
      el.dataset.s = s || "off";
      if (blink && s) el.dataset.blink = "";
      else delete el.dataset.blink;
    }
  }

  function setFact(root, name, text, s = "") {
    for (const el of $$(`[data-f="${name}"]`, root)) {
      el.textContent = text;
      state(el, s);
    }
  }

  function setDot(els, s, blink = false) {
    for (const el of els instanceof Element ? [els] : els) {
      el.dataset.s = s || "";
      if (blink) el.dataset.blink = "";
      else delete el.dataset.blink;
    }
  }

  // a part without data (a gauge in space, quantum fuel in a 4.x recording) steps aside; data-only still decides the rest
  function setEmpty(root, sel, empty) {
    for (const el of $$(sel, root)) el.toggleAttribute("data-empty", empty);
  }

  function setHidden(root, sel, hidden) {
    for (const el of $$(sel, root)) el.hidden = hidden;
  }

  // ---------------------------------------------------------------- the systems (power row and components)
  // The game reports each system as powered or not, with a warning lamp for most of them; it does not say
  // which power plant or cooler is fitted. A system that a ship never powers (no gravity generator, a
  // ground vehicle without guns) only shows once it has been on since boarding.
  const SYSTEMS = [
    // key, power variable, lamp variable, always shown
    ["power", "sc_pwr_main", "sc_sys_power", true],
    ["thrusters", "sc_pwr_engines", "sc_sys_engines", true],
    ["coolers", "sc_pwr_coolers", "sc_lamp_cool", true],
    ["shields", "sc_pwr_shields", "sc_sys_shields", false],
    ["weapons", "sc_pwr_weapons", "sc_sys_weapons", false],
    ["quantum", "", "sc_qdrv_lamp", true],
    ["radar", "sc_pwr_sensors", "sc_lamp_radar", false],
    ["life", "sc_pwr_life", "", false],
    ["gravity", "sc_pwr_gravity", "", false],
  ];
  const seen = { ship: "", keys: new Set() };

  function systemState(V, key, power, lamp) {
    // [text, light]: light is on / caution / warning / quiet (off) / "" (no data)
    if (key === "quantum") {
      const phase = num(V.sc_qt_phase) || 0;
      if (lamp === 2) return [t("sys.fault"), "warning"];
      return [phase >= 1 && phase <= 4 ? t(`sys.qt.${phase}`) : t("sys.off"),
        phase === 3 ? "caution" : phase ? "on" : "quiet"];
    }
    if (power === null) return ["—", ""];
    if (!power) return [t("sys.off"), "quiet"];
    if (lamp === 2) return [t("sys.fault"), "warning"];
    if (key === "weapons" && is1(V.sc_weapons_low)) return [t("sys.reloading"), "caution"];
    if (lamp === 1) return [t("sys.caution"), "caution"];
    if (key === "shields" && is1(V.sc_has_shields) && num(V.sc_shield_pct) !== null) return [t("sys.on_pct", { pct: num(V.sc_shield_pct) }), "on"];
    return [t("sys.on"), "on"];
  }

  // every system as {key, text, light, show}; what has been on since boarding is remembered here
  function systems(V) {
    const seated = is1(V.sc_seated);
    const ship = seated ? String(V.sc_ship_name || V.sc_ship || "") : "";
    if (ship !== seen.ship) { seen.ship = ship; seen.keys = new Set(); }
    return SYSTEMS.map(([key, pv, lv, always]) => {
      const power = pv && V[pv] !== undefined && V[pv] !== "" ? num(V[pv]) : null;
      const lamp = lv ? num(V[lv]) || 0 : 0;
      if (seated && (power || lamp || (key === "quantum" && num(V.sc_qt_phase) > 0))) seen.keys.add(key);
      const [text, light] = seated ? systemState(V, key, power, lamp) : ["—", ""];
      return { key, text, light, show: always || seen.keys.has(key) };
    });
  }

  return {
    $, $$, t, nf, numberFormats, pct, num, ofMax, health100, fmt, is1, level, annun, store, clock, distance, richText,
    setRo, setUnit, setTape, setCount, setLamp, setFact, setDot, setEmpty, setHidden, systems,
  };
})();
window.Panel = Panel;      // a top-level const is not a property of window by itself
