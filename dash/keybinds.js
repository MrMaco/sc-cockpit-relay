// SC Cockpit Relay keybinds: your Star Citizen key bindings (actionmaps.xml) per channel, the backups of
// them, the differences, and changing single bindings. Served by the setup (bridge/setup.py, /keybinds);
// reading and writing in bridge/keybinds.py. Writing only with the game closed, after a backup.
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

// ------------------------------------------------------------------ how an input reads
const KEYNAMES = {
  lctrl: "L Ctrl", rctrl: "R Ctrl", lalt: "L Alt", ralt: "R Alt", lshift: "L Shift", rshift: "R Shift",
  space: "Space", escape: "Esc", enter: "Enter", backspace: "Backspace", tab: "Tab", capslock: "Caps",
  insert: "Ins", delete: "Del", home: "Home", end: "End", pgup: "PgUp", pgdn: "PgDn",
  up: "↑", down: "↓", left: "←", right: "→", apostrophe: "'", backslash: "\\", period: ".", comma: ",",
  semicolon: ";", slash: "/", minus: "-", equals: "=", lbracket: "[", rbracket: "]", grave: "`",
  np_add: "Num +", np_subtract: "Num −", np_multiply: "Num ×", np_divide: "Num ÷", np_period: "Num .",
  np_enter: "Num Enter", numlock: "NumLock", print: "PrtSc", scrolllock: "ScrLk", pause: "Pause",
  mwheel_up: "wheel_up", mwheel_down: "wheel_down",
};
const DIRS = { up: "↑", down: "↓", left: "←", right: "→" };

// kind: keyboard / mouse / joystick / gamepad (a "y" is a key on the keyboard and an axis on a stick)
function part(tok, kind = "keyboard") {
  if (KEYNAMES[tok] === "wheel_up") return t("kb.wheel_up");
  if (KEYNAMES[tok] === "wheel_down") return t("kb.wheel_down");
  if (KEYNAMES[tok]) return KEYNAMES[tok];
  let m;
  if ((m = tok.match(/^np_(\d)$/))) return `Num ${m[1]}`;
  if ((m = tok.match(/^mouse(\d+)$/))) return t("kb.mouse", { b: m[1] });
  if (kind === "keyboard") return /^f\d{1,2}$/.test(tok) || tok.length === 1 ? tok.toUpperCase() : tok;
  if ((m = tok.match(/^button(\d+)$/))) return t("kb.button", { b: m[1] });
  if ((m = tok.match(/^hat(\d+)_(up|down|left|right)$/))) return t("kb.hat", { h: m[1], dir: DIRS[m[2]] });
  if ((m = tok.match(/^(rot)?([xyz])$/))) return t("kb.axis", { a: (m[1] ? "Rot " : "") + m[2].toUpperCase() });
  if ((m = tok.match(/^slider(\d)$/))) return t("kb.slider", { s: m[1] });
  if ((m = tok.match(/^maxis_([xy])$/))) return t("kb.axis", { a: `Mouse ${m[1].toUpperCase()}` });
  if (/^f\d{1,2}$/.test(tok) || tok.length === 1) return tok.toUpperCase();
  return tok;
}

function fmt(input, extra, kind = "keyboard") {
  if (!input) return "";
  let s = input.split("+").map((tok) => part(tok, kind)).join(" + ");
  if (extra && extra.multiTap) s += ` ×${extra.multiTap}`;
  if (extra && extra.activationMode) s += ` (${extra.activationMode.replace(/_/g, " ")})`;
  return s;
}

// ------------------------------------------------------------------ state
const S = {
  channel: new URLSearchParams(location.search).get("channel") || "",
  info: null,           // GET /api/keybinds
  ref: "now",           // "now" or a backup id
  table: null,
  hidden: new Set(JSON.parse(localStorage.getItem("kb.hidden") || "[]")),   // device columns switched off
  pending: new Map(),   // "am/action/dev" -> {actionmap, action, device, mode, input, label, before}
  tab: "binds",
  against: "",
  busy: false,
};
const closed = () => S.info && !S.info.game.game && !S.info.game.launcher;

// ------------------------------------------------------------------ loading
async function load(keepRef = true) {
  const info = await api(`/api/keybinds?channel=${encodeURIComponent(S.channel)}`);
  const first = !S.info;
  S.info = info;
  S.channel = info.channel;
  if (first) {
    const q = new URLSearchParams(location.search).get("lang");
    const lang = q in I18N.LANGS ? q : info.language in I18N.LANGS ? info.language : I18N.browser();
    await I18N.use(lang);
  }
  renderStrip();
  renderTimeline();
  if (!keepRef || (S.ref !== "now" && !info.snapshots.some((s) => s.id === S.ref))) S.ref = "now";
  await select(S.ref);
}

async function refresh() {          // every few seconds: the game, new backups
  if (S.busy || document.hidden) return;
  try {
    const info = await api(`/api/keybinds?channel=${encodeURIComponent(S.channel)}`);
    const changed = JSON.stringify([info.now, info.snapshots.map((s) => [s.id, s.note])]) !==
      JSON.stringify([S.info.now, S.info.snapshots.map((s) => [s.id, s.note])]);
    S.info = info;
    renderStrip();
    if (changed) {
      renderTimeline();
      if (S.ref === "now" && !S.pending.size) await select("now");
    }
    renderHead();
    renderPending();
  } catch { /* the setup stopped: the page says nothing more */ }
}

async function select(ref) {
  S.ref = ref;
  for (const b of document.querySelectorAll(".snap")) b.setAttribute("aria-current", String(b.dataset.ref === ref));
  renderHead();
  try {
    S.table = await api(`/api/keybinds/table?channel=${S.channel}&ref=${encodeURIComponent(ref)}` +
      `&all=${$("#allActions").checked ? 1 : 0}`);
  } catch (err) {
    S.table = null;
    $("#binds").replaceChildren();
    showNotice(err.message, true);
    return;
  }
  renderDevs();
  renderTable();
  if (S.tab === "diff") await renderDiff();
}

// ------------------------------------------------------------------ strip and timeline
function renderStrip() {
  const box = $("#chans");
  box.replaceChildren(...S.info.channels.map((ch) => el("button", {
    type: "button", class: "chan", "aria-pressed": String(ch === S.channel), text: "",
    onclick: () => { if (ch !== S.channel) { S.channel = ch; S.pending.clear(); renderPending(); load(false); } },
  }, el("b", { text: ch }))));
  const g = S.info.game;
  const ann = $("#annGame");
  ann.dataset.s = g.game || g.launcher ? "caution" : "on";
  $("#annGameText").textContent = g.game ? t("kb.game_running_short", { channel: g.channel || "" })
    : g.launcher ? t("kb.launcher_open") : t("kb.game_closed");
}

function dayLabel(d) {
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const day = new Date(d); day.setHours(0, 0, 0, 0);
  const diff = Math.round((today - day) / 86400000);
  if (diff === 0) return t("kb.today");
  if (diff === 1) return t("kb.yesterday");
  return day.toLocaleDateString(I18N.locale, { day: "numeric", month: "long", year: day.getFullYear() !== today.getFullYear() ? "numeric" : undefined });
}
const hm = (d) => new Date(d).toLocaleTimeString(I18N.locale, { hour: "2-digit", minute: "2-digit" });
const kindText = (k) => t(`kb.kind.${k.replace(/-/g, "_")}`);

function renderTimeline() {
  const list = $("#timeline");
  const now = S.info.now;
  const items = [el("li", {}, el("button", {
    type: "button", class: "snap now", data: { ref: "now" }, "aria-current": String(S.ref === "now"),
    onclick: () => select("now"),
  }, el("i", { class: "node" }), el("span", { class: "t", text: t("kb.now") }),
  el("span", { class: "k", text: now.exists ? t("kb.changed", { when: `${dayLabel(now.changed).toLowerCase()} ${hm(now.changed)}` }) : t("kb.no_file_short") }),
  el("span", { class: "n", text: now.exists ? t("kb.own_count", { n: now.bindings }) : "" })))];
  let day = "";
  for (const s of S.info.snapshots) {
    const d = dayLabel(s.time);
    if (d !== day) {
      day = d;
      items.push(el("li", { class: "day", text: d.toUpperCase() }));
    }
    const same = now.md5 && s.md5 === now.md5;
    items.push(el("li", {}, el("button", {
      type: "button", class: `snap${s.older ? " older" : ""}`, data: { ref: s.id, kind: s.kind, ...(s.note ? { note: "1" } : {}) },
      "aria-current": String(S.ref === s.id), onclick: () => select(s.id),
    }, el("i", { class: "node" }), el("span", { class: "t", text: hm(s.time) }),
    el("span", { class: "k" }, s.note ? el("span", { class: "note", text: `${s.note} · ` }) : null, kindText(s.kind)),
    el("span", { class: "n" }, s.bindings === null ? "?" : t("kb.own_count", { n: s.bindings }),
      same ? el("span", { class: "delta", text: t("kb.same_as_now") }) : null))));
  }
  list.replaceChildren(...items);
  $("#autoNote").textContent = t("kb.auto_note", { keep: 30 });
}

// ------------------------------------------------------------------ the head of the view
function showNotice(text, bad = false) {
  const n = $("#notice");
  n.hidden = !text;
  n.textContent = text || "";
  n.classList.toggle("warn", bad);
}

function renderHead() {
  const snap = S.info.snapshots.find((s) => s.id === S.ref);
  const keys = $("#viewKeys");
  const btn = (key, onclick, cls = "", disabled = false) =>
    el("button", { type: "button", class: `key ${cls}`, text: t(key.k || key, key.p), onclick, disabled });
  if (!snap) {
    $("#viewTitle").textContent = t("kb.now_title", { channel: S.channel });
    $("#viewSub").textContent = t("kb.now_sub");
    const others = S.info.channels.filter((c) => c !== S.channel);
    keys.replaceChildren(...others.map((c) => btn({ k: "kb.copy", p: { to: c } }, () => copyTo(c), "", !closed() || !S.info.now.exists)));
  } else {
    $("#viewTitle").textContent = `${dayLabel(snap.time)} ${hm(snap.time)}${snap.note ? ` · ${snap.note}` : ""}`;
    $("#viewSub").textContent = `${kindText(snap.kind)} · ${snap.file}${snap.older ? ` · ${t("kb.older")}` : ""}`;
    const own = snap.older ? [] : [btn("kb.note", () => rename(snap)), btn("kb.delete", () => remove(snap), "danger")];
    keys.replaceChildren(
      btn("kb.restore", () => restore(snap), "go", !closed()),
      btn("kb.compare_now", () => { S.against = "now"; setTab("diff"); }),
      ...own,
    );
  }
  const notes = [];
  if (!S.info.defaults) notes.push(t("kb.no_defaults"));
  if (!S.info.now.exists && !snap) notes.push(t("kb.no_file", { channel: S.channel }));
  if (!closed() && (!snap || S.pending.size)) notes.push(t("kb.game_running"));
  showNotice(notes.join(" "), notes.length > 0 && !closed());
  $("#binds").classList.toggle("editable", !snap && S.info.now.exists);
}

// ------------------------------------------------------------------ the bindings table
function devName(d) {
  if (d.kind !== "joystick") return t(`kb.dev.${d.kind}`);
  const side = Object.entries(S.info.sticks || {}).find(([, name]) => name && d.name.toLowerCase().startsWith(name.toLowerCase()));
  return d.name.replace(/^(Thrustmaster|Logitech|VKB|Virpil|WINWING)\s+/i, "") + (side ? ` (${t(`kb.dev.${side[0]}`)})` : "");
}

function renderDevs() {
  if (!S.table) return;
  $("#devs").replaceChildren(...S.table.devices.map((d) => el("button", {
    type: "button", class: "devchip", "aria-pressed": String(!S.hidden.has(d.code)), text: devName(d),
    onclick: () => {
      if (S.hidden.has(d.code)) S.hidden.delete(d.code); else S.hidden.add(d.code);
      localStorage.setItem("kb.hidden", JSON.stringify([...S.hidden]));
      renderDevs();
      renderTable();
    },
  })));
}

function cellOf(row, code) {
  const key = `${row.actionmap}/${row.action}/${code}`;
  const p = S.ref === "now" ? S.pending.get(key) : null;
  if (p) return { ...p.preview, pending: true };
  return row.cells[code] || null;
}

function matches(row, q, devs) {
  if (!q) return true;
  const hay = [row.label, row.action, row.group];
  for (const d of devs) {
    const c = cellOf(row, d.code);
    if (c && c.input) hay.push(c.input, fmt(c.input, c.extra, d.kind));
  }
  return hay.join(" ").toLowerCase().includes(q);
}

function renderTable() {
  const table = $("#binds");
  if (!S.table) return;
  const devs = S.table.devices.filter((d) => !S.hidden.has(d.code));
  const q = $("#search").value.trim().toLowerCase();
  const onlyOwn = $("#onlyOwn").checked;
  const head = el("thead", {}, el("tr", {}, el("th", { class: "act", text: t("kb.col.action") }),
    ...devs.map((d) => el("th", {}, devName(d), el("small", { text: d.code })))));
  const body = el("tbody");
  let group = "";
  let shown = 0;
  for (const row of S.table.rows) {
    if (onlyOwn && !devs.some((d) => { const c = cellOf(row, d.code); return c && (c.source !== "default" || c.pending); })) continue;
    if (!matches(row, q, devs)) continue;
    if (row.group !== group) {
      group = row.group;
      body.append(el("tr", {}, el("th", { colspan: String(devs.length + 1), text: group })));
    }
    shown++;
    body.append(el("tr", {}, el("td", { class: "act" }, row.label, el("small", { text: `${row.actionmap} / ${row.action}` })),
      ...devs.map((d) => el("td", {}, bindButton(row, d)))));
  }
  if (!shown) body.append(el("tr", {}, el("td", { colspan: String(devs.length + 1), class: "empty-note", text: t("kb.nothing_found") })));
  table.replaceChildren(head, body);
}

function bindButton(row, dev) {
  const c = cellOf(row, dev.code);
  const cls = !c ? "empty" : c.pending ? "pending" : c.source === "cleared" ? "cleared" : c.source;
  const text = !c ? "—" : c.source === "cleared" ? t("kb.none") : fmt(c.input, c.extra, dev.kind) || t("kb.none");
  const title = [c ? t(`kb.src.${c.pending ? "pending" : c.source}`) : t("kb.src.free"),
    c && c.clash ? t("kb.clash", { names: c.clash.join(", ") }) : ""].filter(Boolean).join(" · ");
  return el("button", {
    type: "button", class: `bind ${cls}${c && c.clash ? " clash" : ""}`, title,
    onclick: () => { if (S.ref === "now" && S.info.now.exists) openEditor(row, dev); },
  }, text);
}

// ------------------------------------------------------------------ differences
function setTab(tab) {
  S.tab = tab;
  $("#tabBinds").setAttribute("aria-selected", String(tab === "binds"));
  $("#tabDiff").setAttribute("aria-selected", String(tab === "diff"));
  $("#paneBinds").hidden = tab !== "binds";
  $("#paneDiff").hidden = tab !== "diff";
  if (tab === "diff") renderDiff();
}

function againstOptions() {
  const opts = [];
  if (S.ref !== "now") opts.push(["now", t("kb.now")]);
  for (const c of S.info.channels) if (c !== S.channel) opts.push([`${c}:now`, t("kb.now_of", { channel: c })]);
  for (const s of S.info.snapshots) if (s.id !== S.ref) opts.push([s.id, `${dayLabel(s.time)} ${hm(s.time)} · ${s.note || kindText(s.kind)}`]);
  return opts;
}

async function renderDiff() {
  const sel = $("#against");
  const opts = againstOptions();
  if (!opts.some(([v]) => v === S.against)) S.against = opts.length ? opts[0][0] : "";
  sel.replaceChildren(...opts.map(([v, text]) => new Option(text, v, false, v === S.against)));
  const table = $("#diff");
  if (!S.against) { table.replaceChildren(); return; }
  let res;
  try {
    res = await api(`/api/keybinds/diff?channel=${S.channel}&a=${encodeURIComponent(S.against)}&b=${encodeURIComponent(S.ref)}`);
  } catch (err) {
    table.replaceChildren(el("tbody", {}, el("tr", {}, el("td", { class: "empty-note", text: err.message }))));
    return;
  }
  const ch = res.changes;
  $("#diffCount").textContent = ch.length ? t("kb.diff_count", { n: ch.length }) : "";
  const left = sel.selectedOptions[0] ? sel.selectedOptions[0].text : "";
  const right = S.ref === "now" ? t("kb.now") : $("#viewTitle").textContent;
  const head = el("thead", {}, el("tr", {}, el("th", { class: "act", text: t("kb.col.action") }), el("th", { text: t("kb.col.device") }),
    el("th", { text: left }), el("th", {}), el("th", { text: right })));
  const val = (v, kind) => v === null ? el("span", { class: "gone", text: t("kb.default") }) : v === "" ? t("kb.none") : fmt(v, null, kind);
  const body = el("tbody", {}, ...(ch.length ? ch.map((c) => el("tr", {},
    el("td", { class: "act" }, c.label, el("small", { text: `${c.actionmap} / ${c.action}` })),
    el("td", { text: S.table ? devName(S.table.devices.find((d) => d.code === c.device) || { kind: "joystick", name: c.device_name }) : c.device }),
    el("td", { class: "before" }, val(c.before, kindOf(c.device))), el("td", { class: "arrow", text: "→" }),
    el("td", { class: "after" }, val(c.after, kindOf(c.device)))))
    : [el("tr", {}, el("td", { colspan: "5", class: "empty-note", text: t("kb.diff_none") }))]));
  table.replaceChildren(head, body);
  return ch;
}

// ------------------------------------------------------------------ asking
function ask({ title, text, list = [], sticks = false, input = null, ok = "OK" }) {
  const dlg = $("#askDlg");
  $("#askTitle").textContent = title;
  $("#askText").textContent = text || "";
  $("#askList").replaceChildren(...list.slice(0, 60).map((x) => el("li", { text: x })));
  $("#askList").hidden = !list.length;
  $("#askStick").hidden = !sticks;
  $("#askStickBox").checked = false;
  $("#askInput").hidden = input === null;
  $("#askInput").value = input || "";
  $("#askOk").textContent = ok;
  const okBtn = $("#askOk");
  okBtn.disabled = sticks;
  $("#askStickBox").onchange = () => { okBtn.disabled = sticks && !$("#askStickBox").checked; };
  dlg.returnValue = "";
  dlg.showModal();
  if (input !== null) $("#askInput").focus();
  return new Promise((resolve) => {
    dlg.addEventListener("close", () => resolve(dlg.returnValue === "ok" ? { input: $("#askInput").value, sticks: $("#askStickBox").checked } : null), { once: true });
  });
}

async function act(fn, done) {
  S.busy = true;
  try {
    const res = await fn();
    toast(done || res.message || "OK");
  } catch (err) {
    toast(err.message, true);
  } finally {
    S.busy = false;
  }
  await load(true);
}

async function makeBackup() {
  const a = await ask({ title: t("kb.make"), text: t("kb.note_prompt"), input: "", ok: t("kb.make") });
  if (a) await act(() => api("/api/keybinds/snapshot", { channel: S.channel, note: a.input }), t("kb.made"));
}

async function rename(snap) {
  const a = await ask({ title: t("kb.note"), text: t("kb.note_prompt"), input: snap.note || "", ok: t("kb.note") });
  if (a) await act(() => api("/api/keybinds/note", { channel: S.channel, id: snap.id, note: a.input }), t("kb.noted"));
}

async function remove(snap) {
  const a = await ask({ title: t("kb.delete"), text: t("kb.delete_q"), ok: t("kb.delete") });
  if (a) { S.ref = "now"; await act(() => api("/api/keybinds/delete", { channel: S.channel, id: snap.id }), t("kb.deleted")); }
}

async function diffList(a, b) {
  const res = await api(`/api/keybinds/diff?channel=${S.channel}&a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`);
  return res.changes;
}
const KINDS = { kb: "keyboard", mo: "mouse", js: "joystick", gp: "gamepad" };
const kindOf = (code) => KINDS[String(code).slice(0, 2)] || "keyboard";
const line = (c) => `${c.label} · ${c.device_name}: ${c.before === null ? t("kb.default") : fmt(c.before, null, kindOf(c.device)) || t("kb.none")} → ` +
  `${c.after === null ? t("kb.default") : fmt(c.after, null, kindOf(c.device)) || t("kb.none")}`;

async function restore(snap) {
  const ch = await diffList("now", snap.id);
  const a = await ask({ title: t("kb.restore"), text: t("kb.restore_q", { n: ch.length }), list: ch.map(line),
    sticks: ch.some((c) => c.device.startsWith("js")), ok: t("kb.restore") });
  if (a) { S.ref = "now"; await act(() => api("/api/keybinds/restore", { channel: S.channel, id: snap.id }), t("kb.restored")); }
}

async function copyTo(dest) {
  let ch = [];
  try {
    ch = (await api(`/api/keybinds/diff?channel=${dest}&a=now&b=${S.channel}:now`)).changes;
  } catch { /* the target has no actionmaps.xml yet: everything is new there */ }
  const a = await ask({ title: t("kb.copy", { to: dest }), text: t("kb.copy_q", { from: S.channel, to: dest, n: ch.length }),
    list: ch.map(line), sticks: ch.some((c) => c.device.startsWith("js")), ok: t("kb.copy", { to: dest }) });
  if (a) await act(() => api("/api/keybinds/copy", { channel: S.channel, to: dest }), t("kb.copied", { to: dest }));
}

// ------------------------------------------------------------------ changing one binding
const CODES = {      // KeyboardEvent.code -> the game's name
  Escape: "escape", Tab: "tab", CapsLock: "capslock", Space: "space", Enter: "enter", Backspace: "backspace",
  ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right", Insert: "insert", Delete: "delete",
  Home: "home", End: "end", PageUp: "pgup", PageDown: "pgdn", Minus: "minus", Equal: "equals",
  BracketLeft: "lbracket", BracketRight: "rbracket", Backslash: "backslash", Semicolon: "semicolon",
  Quote: "apostrophe", Backquote: "grave", Comma: "comma", Period: "period", Slash: "slash",
  NumpadAdd: "np_add", NumpadSubtract: "np_subtract", NumpadMultiply: "np_multiply", NumpadDivide: "np_divide",
  NumpadDecimal: "np_period", NumpadEnter: "np_enter", NumLock: "numlock", PrintScreen: "print",
  ScrollLock: "scrolllock", Pause: "pause",
};
const MODS = { ControlLeft: "lctrl", ControlRight: "rctrl", AltLeft: "lalt", AltRight: "ralt", ShiftLeft: "lshift", ShiftRight: "rshift" };
const MOD_ORDER = ["lctrl", "rctrl", "lalt", "ralt", "lshift", "rshift"];

function keyName(code) {
  let m;
  if (CODES[code]) return CODES[code];
  if ((m = code.match(/^Key([A-Z])$/))) return m[1].toLowerCase();
  if ((m = code.match(/^Digit(\d)$/))) return m[1];
  if ((m = code.match(/^Numpad(\d)$/))) return `np_${m[1]}`;
  if ((m = code.match(/^F(\d{1,2})$/))) return `f${m[1]}`;
  return null;
}

const STICK_INPUTS = [
  ...Array.from({ length: 40 }, (_, i) => `button${i + 1}`),
  ...[1, 2, 3, 4].flatMap((h) => ["up", "down", "left", "right"].map((d) => `hat${h}_${d}`)),
  "x", "y", "z", "rotx", "roty", "rotz", "slider1", "slider2",
];

const ED = { row: null, dev: null, value: null, held: new Set(), solo: null, listening: false };

function openEditor(row, dev) {
  ED.row = row; ED.dev = dev; ED.value = null; ED.held.clear(); ED.solo = null;
  const cur = cellOf(row, dev.code);
  $("#editTitle").textContent = t("kb.edit_title", { action: row.label, device: devName(dev) });
  $("#editNow").textContent = cur ? `${t("kb.now")}: ${cur.source === "cleared" ? t("kb.none") : fmt(cur.input, cur.extra, dev.kind)} (${t(`kb.src.${cur.pending ? "pending" : cur.source}`)})`
    : t("kb.src.free");
  const stick = dev.kind === "joystick" || dev.kind === "gamepad";
  $("#capture").hidden = stick;
  $("#pick").hidden = !stick;
  $("#editWarn").hidden = dev.kind !== "joystick";
  $("#editWarn").textContent = t("kb.stick_warn");
  $("#editReset").disabled = !(row.cells[dev.code] && row.cells[dev.code].source !== "default") && !cur?.pending;
  if (stick) {
    const sel = $("#pickSel");
    sel.replaceChildren(new Option("…", ""), ...(dev.kind === "joystick" ? STICK_INPUTS : []).map((v) => new Option(part(v, "joystick"), v)));
    $("#pickText").value = cur && cur.input ? cur.input : "";
    sel.value = STICK_INPUTS.includes($("#pickText").value) ? $("#pickText").value : "";
    sel.onchange = () => { if (sel.value) $("#pickText").value = sel.value; };
  } else {
    setCapture(null);
  }
  $("#editDlg").showModal();
  if (!stick) $("#capture").focus();
}

function setCapture(value) {
  ED.value = value;
  const box = $("#capture");
  box.classList.toggle("listening", document.activeElement === box);
  box.replaceChildren(value ? fmt(value, null, ED.dev.kind) : t("kb.press"), el("small", { text: value ? t("kb.press_again") : ED.dev && ED.dev.kind === "mouse" ? t("kb.press_mouse") : t("kb.press_hint") }));
}

function captureKeys() {
  const box = $("#capture");
  box.addEventListener("focus", () => box.classList.add("listening"));
  box.addEventListener("blur", () => box.classList.remove("listening"));
  box.addEventListener("keydown", (e) => {
    if (e.code === "Escape") return;          // Escape closes the dialog
    e.preventDefault();
    if (MODS[e.code]) {
      ED.held.add(MODS[e.code]);
      ED.solo = MODS[e.code];
      return;
    }
    const k = keyName(e.code);
    if (!k) return;
    ED.solo = null;
    const mods = MOD_ORDER.filter((m) => ED.held.has(m));
    if (ED.dev.kind === "keyboard") setCapture([...mods, k].join("+"));
  });
  box.addEventListener("keyup", (e) => {
    e.preventDefault();
    if (MODS[e.code]) {
      if (ED.solo === MODS[e.code] && ED.dev.kind === "keyboard") setCapture(MODS[e.code]);
      ED.held.delete(MODS[e.code]);
      ED.solo = null;
    }
  });
  const mouse = { 0: "mouse1", 2: "mouse2", 1: "mouse3", 3: "mouse4", 4: "mouse5" };
  box.addEventListener("mousedown", (e) => {
    if (ED.dev.kind !== "mouse") return;
    e.preventDefault();
    box.focus();
    if (mouse[e.button]) setCapture(mouse[e.button]);
  });
  box.addEventListener("contextmenu", (e) => e.preventDefault());
  box.addEventListener("wheel", (e) => {
    if (ED.dev.kind !== "mouse") return;
    e.preventDefault();
    setCapture(e.deltaY < 0 ? "mwheel_up" : "mwheel_down");
  }, { passive: false });
}

function queue(mode, input) {
  const { row, dev } = ED;
  const key = `${row.actionmap}/${row.action}/${dev.code}`;
  const orig = row.cells[dev.code];
  const preview = mode === "default" ? defaultCell(row, dev)
    : mode === "clear" ? { input: "", source: "cleared" } : { input, source: "own" };
  const same = orig && ((mode === "set" && orig.source === "own" && orig.input === input) ||
    (mode === "clear" && orig.source === "cleared") || (mode === "default" && orig.source === "default"));
  if (same) S.pending.delete(key);
  else S.pending.set(key, { actionmap: row.actionmap, action: row.action, device: dev.code, mode, input, label: row.label, dev, preview });
  $("#editDlg").close();
  renderTable();
  renderPending();
}

function defaultCell(row, dev) {
  // after "back to default" the game's default shows again (the table knows it); otherwise nothing
  const c = row.cells[dev.code];
  if (c && c.source === "default") return c;
  return c && c.default ? { input: c.default, source: "default" } : null;
}

function renderPending() {
  const n = S.pending.size;
  $("#pending").hidden = !n || S.ref !== "now";
  if (!n) return;
  $("#pendingText").textContent = t("kb.pending", { n });
  $("#pendingList").textContent = [...S.pending.values()].map((p) => `${p.label} (${devName(p.dev)})`).join(", ");
  $("#save").disabled = !closed();
  $("#save").title = closed() ? "" : t("kb.game_running");
}

async function save() {
  const list = [...S.pending.values()];
  const sticks = list.some((p) => p.device.startsWith("js"));
  const text = (p) => `${p.label} · ${devName(p.dev)}: ${p.mode === "default" ? t("kb.default") : p.mode === "clear" ? t("kb.none") : fmt(p.input, null, p.dev.kind)}`;
  const a = await ask({ title: t("kb.save"), text: t("kb.save_q"), list: list.map(text), sticks, ok: t("kb.save") });
  if (!a) return;
  const changes = list.map((p) => ({ actionmap: p.actionmap, action: p.action, device: p.device, mode: p.mode, input: p.input }));
  S.busy = true;
  try {
    await api("/api/keybinds/apply", { channel: S.channel, changes, sticks_ok: a.sticks });
    S.pending.clear();
    toast(t("kb.saved"));
  } catch (err) {
    toast(err.message, true);
  } finally {
    S.busy = false;
  }
  renderPending();
  await load(true);
}

// ------------------------------------------------------------------ start
function wire() {
  $("#make").addEventListener("click", makeBackup);
  $("#tabBinds").addEventListener("click", () => setTab("binds"));
  $("#tabDiff").addEventListener("click", () => setTab("diff"));
  $("#against").addEventListener("change", (e) => { S.against = e.target.value; renderDiff(); });
  let typing = null;
  $("#search").addEventListener("input", () => { clearTimeout(typing); typing = setTimeout(renderTable, 120); });
  $("#onlyOwn").addEventListener("change", renderTable);
  $("#allActions").addEventListener("change", () => select(S.ref));
  $("#editUse").addEventListener("click", () => {
    const stick = ED.dev.kind === "joystick" || ED.dev.kind === "gamepad";
    const value = stick ? $("#pickText").value.trim().toLowerCase() : ED.value;
    if (!value || !/^[a-z0-9_]+(\+[a-z0-9_]+)*$/.test(value)) { toast(t("kb.press_first"), true); return; }
    queue("set", value);
  });
  $("#editClear").addEventListener("click", () => queue("clear", ""));
  $("#editReset").addEventListener("click", () => queue("default", null));
  $("#discard").addEventListener("click", () => { S.pending.clear(); renderPending(); renderTable(); });
  $("#save").addEventListener("click", save);
  captureKeys();
  window.addEventListener("beforeunload", (e) => { if (S.pending.size) e.preventDefault(); });
}

wire();
load(false).catch((err) => { showNotice(err.message, true); });
setInterval(refresh, 4000);
