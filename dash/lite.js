// Tablet screens (lite.html) for old tablets and phones that cannot run the panel: an iPad 2 on iOS 9
// (Safari 9), Android 4. Plain ES5 on purpose: no arrow functions, let/const, classes, fetch, Promise,
// URLSearchParams or Intl. The screens come from dashboard.yaml (tablets:, bridge/dash.py), the values
// from the same stream as the panel (EventSource), or from /dash/state once a second without it.
//
// Works the same on the PC (http://127.0.0.1:8766/dash/lite.html) and on another screen in the home
// network (bridge/remote.py, after pairing). Buttons only where that screen may press them.
(function () {
  "use strict";

  var V = {};                 // last value per variable
  var layout = null;
  var readonly = false;
  var streamUp = false;
  var screenId = "";
  var seq = 0;
  var pending = false;
  var lastMsg = 0;
  var rowsBuilt = [];         // {box, min, margin}: rows to size to the screen
  var tiles = [];             // {el, item, b, bar, text, cls}
  var buttons = [];           // {el, b, label, lit, hidden}
  var LANGS = { en: 1, nl: 1, de: 1, fr: 1 };
  var EN = {};
  var CUR = {};
  var lang = "en";
  var build = "";

  function $(id) { return document.getElementById(id); }

  // ------------------------------------------------------------------ little helpers
  function store(key, value) {
    try {
      if (arguments.length > 1) localStorage.setItem("scpanel.lite." + key, value);
      return localStorage.getItem("scpanel.lite." + key);
    } catch (e) {          // private browsing in old Safari
      return null;
    }
  }

  function param(name) {
    var m = new RegExp("[?&]" + name + "=([^&#]*)").exec(location.search);
    return m ? decodeURIComponent(m[1].replace(/\+/g, " ")) : null;
  }

  function request(method, url, done) {
    var x = new XMLHttpRequest();
    x.open(method, url, true);
    x.onreadystatechange = function () {
      if (x.readyState !== 4) return;
      var data = null;
      try { data = JSON.parse(x.responseText); } catch (e) { data = x.responseText; }
      done(x.status, data);
    };
    if (method === "POST") x.setRequestHeader("Content-Type", "application/json");
    x.send(method === "POST" ? "{}" : null);
  }

  function num(v) {
    if (v === null || v === undefined || v === "") return null;
    var n = Number(v);
    return isNaN(n) ? null : n;
  }
  function is1(v) { return v === 1 || v === true || v === "1"; }

  // ------------------------------------------------------------------ texts (lang-<code>.json)
  function t(key, params) {
    var s = CUR[key] !== undefined ? CUR[key] : EN[key] !== undefined ? EN[key] : key;
    if (params) {
      s = s.replace(/\{(\w+)(:[^}]*)?\}/g, function (all, name) {
        return params[name] !== undefined ? String(params[name]) : all;
      });
    }
    return s;
  }

  function known(prefix, english) {      // a text of dashboard.yaml in this language, if it has one
    for (var k in EN) {
      if (EN.hasOwnProperty(k) && k.indexOf(prefix + ".") === 0 && EN[k] === english) return t(k);
    }
    return english;
  }

  function wantedLang() {
    var q = param("lang");
    if (q && LANGS[q]) return q;
    var mine = null;
    try { mine = localStorage.getItem("scpanel.lang"); } catch (e) { mine = null; }
    if (mine && LANGS[mine]) return mine;
    var set = layout && layout.language;
    if (set && LANGS[set]) return set;
    var game = String(V.bridge_game_language || "");
    if (LANGS[game]) return game;
    var nav = String(navigator.language || "en").slice(0, 2).toLowerCase();
    return LANGS[nav] ? nav : "en";
  }

  function loadLang(code, then) {
    request("GET", "lang-" + code + ".json", function (status, data) {
      then(status === 200 && data && typeof data === "object" ? data : {});
    });
  }

  function useLanguage(then) {
    var want = wantedLang();
    loadLang("en", function (en) {
      EN = en;
      if (want === "en") { CUR = en; lang = "en"; return then(); }
      loadLang(want, function (cur) { CUR = cur; lang = want; then(); });
    });
  }

  function fmt(n, digits) {               // no Intl in iOS 9: the decimal sign by hand
    if (n === null) return "—";
    var s = n.toFixed(digits || 0);
    var parts = s.split(".");
    var whole = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, lang === "en" ? "," : lang === "fr" ? " " : ".");
    return whole + (parts[1] ? (lang === "en" ? "." : ",") + parts[1] : "");
  }

  // ------------------------------------------------------------------ building the screen
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.appendChild(document.createTextNode(text));
    return e;
  }

  function screens() { return (layout && layout.tablets) || []; }

  function pickScreen() {
    var list = screens();
    var want = param("screen") || store("screen") || "";
    for (var i = 0; i < list.length; i++) if (list[i].id === want) return want;
    return list.length ? list[0].id : "";
  }

  function buildTabs() {
    var nav = $("tabs");
    while (nav.firstChild) nav.removeChild(nav.firstChild);
    var list = screens();
    for (var i = 0; i < list.length; i++) {
      (function (s) {
        var b = el("button", "tab" + (s.id === screenId ? " on" : ""), known("tablet", s.title));
        b.type = "button";
        b.onclick = function () { show(s.id); };
        nav.appendChild(b);
      })(list[i]);
    }
  }

  function show(id) {
    screenId = id;
    store("screen", id);
    buildTabs();
    buildScreen();
    render();
  }

  function buildScreen() {
    var main = $("screen");
    while (main.firstChild) main.removeChild(main.firstChild);
    tiles = [];
    buttons = [];
    rowsBuilt = [];
    var scr = null;
    var list = screens();
    for (var i = 0; i < list.length; i++) if (list[i].id === screenId) scr = list[i];
    if (!scr) return;
    for (var r = 0; r < scr.rows.length; r++) {
      var row = scr.rows[r];
      var box = el("section", "row");
      if (row.title) box.appendChild(el("h2", null, known("group", row.title)));
      if (row.kind === "readouts") {
        var tl = el("div", "tiles");
        for (var k = 0; k < row.items.length; k++) tl.appendChild(makeTile(row.items[k]));
        box.appendChild(tl);
        rowsBuilt.push({ box: tl, min: 130, margin: 8 });
      } else {
        var bl = el("div", "btns" + (row.style === "keys" ? " keys" : ""));
        for (var j = 0; j < row.buttons.length; j++) bl.appendChild(makeButton(row.buttons[j], row.only));
        box.appendChild(bl);
        rowsBuilt.push({ box: bl, min: row.style === "keys" ? 110 : 150, margin: 10 });
      }
      main.appendChild(box);
    }
    sizeRows();
  }

  // Equal widths per row, as many as fit (no grid in iOS 9): the last row does not stretch.
  function sizeRows() {
    var width = $("screen").clientWidth - 20;
    for (var i = 0; i < rowsBuilt.length; i++) {
      var r = rowsBuilt[i];
      var kids = [];
      for (var c = r.box.firstChild; c; c = c.nextSibling) if (!c.hidden) kids.push(c);
      var units = 0;
      for (var k = 0; k < kids.length; k++) units += / wide/.test(kids[k].className) ? 2 : 1;
      var per = Math.max(1, Math.min(units, Math.floor(width / r.min)));
      for (var j = 0; j < kids.length; j++) {
        var span = / wide/.test(kids[j].className) ? Math.min(2, per) : 1;
        kids[j].style.width = "calc(" + (100 * span / per).toFixed(3) + "% - " + r.margin + "px)";
      }
    }
  }
  var sizeTimer = 0;
  window.addEventListener("resize", function () {     // turning the tablet
    clearTimeout(sizeTimer);
    sizeTimer = setTimeout(sizeRows, 120);
  }, false);

  function makeTile(item) {
    var d = el("div", "tile");
    d.appendChild(el("span", "lbl", t(item.key)));
    var b = el("b", null, "—");
    d.appendChild(b);
    if (item.unit && !item.bar) d.appendChild(el("small", null, item.unit));
    var bar = null;
    if (item.bar) {
      var track = el("span", "bar");
      bar = el("i");
      track.appendChild(bar);
      d.appendChild(track);
    }
    tiles.push({ el: d, item: item, b: b, bar: bar, text: "", cls: "", width: "" });
    return d;
  }

  function makeButton(b, groupOnly) {
    var label = known("label", b.label);
    var d = el("button", "btn" + (b.wide ? " wide" : "") + (b.confirm ? " danger" : "") + (b.off ? " off" : ""));
    d.type = "button";
    d.appendChild(el("span", "eng", label));
    var win = el("span", "win", t("btn.on"));
    d.appendChild(win);
    var rec = { el: d, b: b, label: label, win: win, only: b.only || groupOnly || "", lit: null, hidden: null, armed: 0 };
    if (b.off) d.title = t("btn.not_bound", { label: label });
    touch(rec);
    buttons.push(rec);
    return d;
  }

  // ------------------------------------------------------------------ pressing
  var toastTimer = 0;
  function toast(text, bad) {
    var e = $("toast");
    e.textContent = text;
    e.className = "toast show" + (bad ? " bad" : "");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { e.className = "toast" + (bad ? " bad" : ""); }, 2600);
  }

  function touch(rec) {
    var e = rec.el;
    var startX = 0;
    var startY = 0;
    var moved = false;
    var touched = 0;
    e.addEventListener("touchstart", function (ev) {
      var p = ev.touches[0];
      startX = p.clientX;
      startY = p.clientY;
      moved = false;
      e.className += " down";
    }, false);
    e.addEventListener("touchmove", function (ev) {
      var p = ev.touches[0];
      if (Math.abs(p.clientX - startX) > 12 || Math.abs(p.clientY - startY) > 12) moved = true;
    }, false);
    e.addEventListener("touchend", function (ev) {
      e.className = e.className.replace(/ down/g, "");
      ev.preventDefault();                  // no click 300 ms later, no zoom
      touched = new Date().getTime();
      if (!moved) press(rec);
    }, false);
    e.addEventListener("touchcancel", function () { e.className = e.className.replace(/ down/g, ""); }, false);
    e.addEventListener("click", function () {   // a mouse (or a browser without touch events)
      if (new Date().getTime() - touched < 600) return;
      press(rec);
    }, false);
  }

  function setClass(rec, name, on) {
    var c = " " + rec.el.className + " ";
    var has = c.indexOf(" " + name + " ") >= 0;
    if (on && !has) rec.el.className += " " + name;
    if (!on && has) rec.el.className = c.replace(" " + name + " ", " ").replace(/^\s+|\s+$/g, "");
  }

  function press(rec) {
    var b = rec.b;
    if (readonly) return toast(t("btn.view_only"), true);
    if (b.off) return toast(t("btn.not_bound", { label: rec.label }), true);
    if (b.confirm && !rec.armed) {
      rec.armed = setTimeout(function () { rec.armed = 0; setClass(rec, "armed", false); rec.win.textContent = t("btn.on"); }, 3000);
      setClass(rec, "armed", true);
      rec.win.textContent = t("btn.arm");
      return toast(t("btn.tap_again", { label: rec.label }));
    }
    if (rec.armed) {
      clearTimeout(rec.armed);
      rec.armed = 0;
      setClass(rec, "armed", false);
      rec.win.textContent = t("btn.on");
    }
    request("POST", "../key/" + encodeURIComponent(b.action), function (status, data) {
      if (status >= 200 && status < 300) {
        setClass(rec, "failed", false);
        return;
      }
      setClass(rec, "failed", true);
      setTimeout(function () { setClass(rec, "failed", false); }, 2000);
      var why = data && data.error ? data.error : typeof data === "string" && data ? data : "error " + status;
      toast(t("btn.not_sent", { label: rec.label, error: why }), true);
    });
  }

  // ------------------------------------------------------------------ showing the values
  function level(item, v) {
    if (v === null) return "";
    var x = item.abs ? Math.abs(v) : v;
    if (item.low) {
      if (x <= item.low[1]) return "warning";
      if (x <= item.low[0]) return "caution";
    }
    if (item.high) {
      if (x >= item.high[1]) return "warning";
      if (x >= item.high[0]) return "caution";
    }
    return "";
  }

  function tileText(item, raw) {
    if (item.text) return raw === null || raw === undefined || raw === "" ? "—" : String(raw);
    var v = num(raw);
    if (v === null) return "—";
    var shown = item.abs ? Math.abs(v) : v;
    var s = fmt(shown, item.digits || 0);
    if (item.bar) s += " %";
    if (item.sign && v > 0) s = "+" + s;
    return s;
  }

  function render() {
    pending = false;
    var live = streamUp && is1(V.sc_connected);
    document.body.className = live ? "" : "stale";
    var link = $("link");
    var tele = String(V.bridge_telemetry || "");
    var state = !streamUp ? "down" : live ? "live" : tele === "off" ? "down" : "game";
    link.setAttribute("data-state", state);
    $("linkText").textContent = t(!streamUp ? "link.down" : live ? "link.live" : tele === "off" ? "link.off"
      : tele === "running" ? "link.running" : "link.waiting");

    for (var i = 0; i < tiles.length; i++) {
      var tl = tiles[i];
      var raw = V[tl.item.var];
      var text = tileText(tl.item, raw);
      var v = tl.item.text ? null : num(raw);
      var cls = "tile " + level(tl.item, v) + (text === "—" ? " empty" : "");
      if (text !== tl.text) { tl.b.textContent = text; tl.text = text; }
      if (cls !== tl.cls) { tl.el.className = cls; tl.cls = cls; }
      if (tl.bar) {
        var w = v === null ? "0" : Math.max(0, Math.min(100, v)) + "%";
        if (w !== tl.width) { tl.bar.style.width = w; tl.width = w; }
      }
    }

    var ground = is1(V.sc_ground);
    var resize = false;
    for (var j = 0; j < buttons.length; j++) {
      var rec = buttons[j];
      var b = rec.b;
      var hide = (rec.only === "ship" && ground) || (rec.only === "ground" && !ground);
      if (hide !== rec.hidden) { rec.el.hidden = hide; rec.hidden = hide; resize = true; }
      var lit = false;
      if (b.state) {
        var cur = V[b.state];
        for (var n = 0; n < b.lit.length; n++) {
          if (String(b.lit[n]) === String(cur) || (num(cur) !== null && num(cur) === num(b.lit[n]))) lit = true;
        }
      }
      if (lit !== rec.lit) { setClass(rec, "lit", lit); rec.lit = lit; }
      setClass(rec, "ro", readonly);
    }
    if (resize) sizeRows();
  }

  function schedule() {
    if (pending) return;
    pending = true;
    setTimeout(render, 150);              // at most about six times a second: easy on an old tablet
  }

  // ------------------------------------------------------------------ the values from the bridge
  function apply(values, full) {
    if (full) V = {};
    for (var k in values) if (values.hasOwnProperty(k)) V[k] = values[k];
    lastMsg = new Date().getTime();
    schedule();
  }

  var es = null;
  var watch = 0;

  function listen() {
    if (!window.EventSource) return poll();
    es = new EventSource("stream");
    es.addEventListener("full", function (ev) {
      var d = JSON.parse(ev.data);
      if (build && d.build && d.build !== build) location.reload();      // the bridge was updated
      build = d.build || build;
      streamUp = true;
      apply(d.values || {}, true);
    }, false);
    es.addEventListener("diff", function (ev) {
      streamUp = true;
      apply(JSON.parse(ev.data).values || {}, false);
    }, false);
    es.onerror = function () {             // EventSource tries again by itself
      streamUp = false;
      schedule();
    };
    // the stream pings every 15 s; nothing for a minute (the tablet slept): start over
    if (!watch) {
      watch = setInterval(function () {
        if (new Date().getTime() - lastMsg > 60000) {
          lastMsg = new Date().getTime();
          es.close();
          listen();
        }
      }, 20000);
    }
  }

  function poll() {
    request("GET", "state?since=" + seq, function (status, d) {
      if (status === 401) return location.replace("pair.html");
      if (status === 200 && d && typeof d === "object") {
        streamUp = true;
        seq = d.seq || 0;
        apply(d.values || {}, d.full);
      } else {
        streamUp = false;
        schedule();
      }
      setTimeout(poll, 1000);
    });
  }

  // ------------------------------------------------------------------ start
  function start() {
    request("GET", "whoami", function (status, me) {
      if (status === 401) return location.replace("pair.html");     // not paired yet
      readonly = !(me && me.buttons);
      $("viewOnly").hidden = !readonly;
      request("GET", "layout", function (st, data) {
        layout = st === 200 && data && typeof data === "object" ? data : { tablets: [] };
        useLanguage(function () {
          document.documentElement.lang = lang;
          $("viewOnly").textContent = t("top.view_only");
          $("viewOnly").title = t("top.view_only_title");
          screenId = pickScreen();
          buildTabs();
          buildScreen();
          render();
          listen();
        });
      });
    });
  }

  start();
})();
