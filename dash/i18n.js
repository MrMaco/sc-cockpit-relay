// Texts in more languages (lang-<code>.json, the same files bridge/i18n.py reads). English is the source:
// a key another language does not have shows in English. Placeholders: {name} (a number without decimals),
// {name:1} (one decimal), {name:3s} (three significant digits); a key with .one / .other is chosen by
// count when the values have an "n". Elements with data-i18n="key" get their text (only their last text,
// so a light in front stays), data-i18n-attr="title:key;aria-label:key" fills attributes.
"use strict";

const I18N = (() => {
  const LANGS = { en: "English", nl: "Nederlands", de: "Deutsch", fr: "Français" };
  const LOCALE = { en: "en-GB", nl: "nl-NL", de: "de-DE", fr: "fr-FR" };
  const files = {};
  let lang = "en";
  let en = {};
  let cur = {};
  let rules = new Intl.PluralRules("en-GB");
  const formats = {};

  async function load(code) {
    if (!files[code]) {
      try {
        const r = await fetch(`lang-${code}.json`, { cache: "no-cache" });
        files[code] = r.ok ? await r.json() : {};
      } catch (_err) {
        files[code] = {};
      }
    }
    return files[code];
  }

  function nf(digits = "", sig = "") {
    const id = `${lang}:${digits}:${sig}`;
    if (!formats[id]) {
      const o = sig ? { maximumSignificantDigits: Number(digits) }
        : { minimumFractionDigits: Number(digits || 0), maximumFractionDigits: Number(digits || 0) };
      formats[id] = new Intl.NumberFormat(LOCALE[lang] || lang, o);
    }
    return formats[id];
  }

  function value(v, digits, sig) {
    if (v && typeof v === "object" && "k" in v) return msg(v);
    if (typeof v === "number") return nf(digits, sig).format(v);
    return String(v);
  }

  function fill(s, p) {
    return s.replace(/\{(\w+)(?::(\d)(s?))?\}/g, (m, name, digits, sig) =>
      p && name in p && p[name] !== undefined && p[name] !== null ? value(p[name], digits, sig) : m);
  }

  function has(key) { return key in cur || key in en; }

  // the translation of key, but only when text is still the English one (a text of your own stays)
  function same(key, text) { return en[key] === text ? t(key) : text; }

  function t(key, p) {
    if (p && "n" in p && `${key}.one` in en) key = `${key}.${rules.select(Number(p.n))}`;
    const s = key in cur ? cur[key] : key in en ? en[key] : key;
    return p ? fill(s, p) : s;
  }

  // a message from the bridge ({k, p}) or a plain string
  function msg(m) {
    if (m === null || m === undefined) return "";
    if (typeof m === "string") return m;
    return t(m.k, m.p);
  }

  // The translation of an English text from the bridge or dashboard.yaml (a button label, a group title),
  // looked up under a prefix; a text of your own (not in lang-en.json) stays as it is.
  const reverse = {};
  function known(prefix, english) {
    if (!reverse[prefix]) {
      reverse[prefix] = new Map();
      for (const [k, v] of Object.entries(en)) if (k.startsWith(prefix + ".")) reverse[prefix].set(v, k);
    }
    const key = reverse[prefix].get(english);
    return key ? t(key) : english;
  }

  function lastText(el) {
    for (let n = el.lastChild; n; n = n.previousSibling) {
      if (n.nodeType === 3 && n.nodeValue.trim()) return n;
    }
    return null;
  }

  function apply(root = document) {
    for (const el of root.querySelectorAll("[data-i18n]")) {
      const s = t(el.dataset.i18n);
      const node = lastText(el);
      if (node) node.nodeValue = s;
      else el.append(document.createTextNode(s));
    }
    for (const el of root.querySelectorAll("[data-i18n-attr]")) {
      for (const pair of el.dataset.i18nAttr.split(";")) {
        const [attr, key] = pair.split(":");
        if (attr && key) el.setAttribute(attr.trim(), t(key.trim()));
      }
    }
  }

  async function use(code) {
    if (!(code in LANGS)) code = "en";
    en = await load("en");
    cur = code === "en" ? en : await load(code);
    lang = code;
    rules = new Intl.PluralRules(LOCALE[code]);
    for (const k of Object.keys(reverse)) delete reverse[k];
    document.documentElement.lang = code;
    apply();
  }

  // the first language of the browser we have, else English
  function browser() {
    for (const l of navigator.languages || [navigator.language || "en"]) {
      const code = String(l).toLowerCase().split("-")[0];
      if (code in LANGS) return code;
    }
    return "en";
  }

  return {
    LANGS, t, msg, has, same, known, apply, use, browser, nf,
    get lang() { return lang; },
    get locale() { return LOCALE[lang] || lang; },
  };
})();
