// Runs first on the panel and the pairing page. Plain ES5 on purpose, so it also runs in browsers that
// cannot run the rest (old smart TVs), and can say so instead of leaving a blank screen.
//
// - fills in what older browsers lack: Element.replaceChildren (Chromium 86), toggleAttribute (69);
// - marks the page for dash.css and dash.js:
//     data-tv      a TV: bigger letters, remote-control keys, the pointer hides (?tv=1 / ?tv=0 to force)
//     data-old     no :is() (before Chromium 88): the panel keeps its own look, the themes stay off
//     data-nogap   no gap in flexbox (before Chromium 84): margins instead
// - too old (no fetch, EventSource or ES2017 basics), or the panel did not start: a plain message.
//
// The panel needs about Chromium 69 or newer: Samsung TVs from 2020, LG TVs from 2020 (webOS 5),
// Android TV and Fire TV with a current browser, and any current computer, tablet or phone.
(function () {
  "use strict";
  var html = document.documentElement;
  var ep = window.Element && Element.prototype;

  function replaceChildren() {
    while (this.lastChild) this.removeChild(this.lastChild);
    for (var i = 0; i < arguments.length; i++) {
      var n = arguments[i];
      this.appendChild(n instanceof Node ? n : document.createTextNode(String(n)));
    }
  }
  if (ep && !ep.replaceChildren) {
    ep.replaceChildren = replaceChildren;
    if (window.DocumentFragment) DocumentFragment.prototype.replaceChildren = replaceChildren;
  }
  if (ep && !ep.toggleAttribute) {
    ep.toggleAttribute = function (name, force) {
      var on = force === undefined ? !this.hasAttribute(name) : !!force;
      if (on) this.setAttribute(name, ""); else this.removeAttribute(name);
      return on;
    };
  }

  // ------------------------------------------------------------ what kind of screen
  var TV = /SMART-?TV|SmartTV|Tizen|Web0S|webOS|NetCast|HbbTV|BRAVIA|VIDAA|Viera|Hisense|Philips|Saphi|\bAFT[A-Z0-9]|Android ?TV|Google ?TV|Chromecast|CrKey|Roku|Opera TV|Vewd|NetRange|\bTV Safari\b/i;
  var tv = TV.test(navigator.userAgent || "");
  var force = /[?&]tv=([01])/.exec(location.search);
  try {
    if (force) localStorage.setItem("scpanel.tv", force[1]);
    var kept = localStorage.getItem("scpanel.tv");
    if (kept === "1" || kept === "0") tv = kept === "1";
  } catch (e) { if (force) tv = force[1] === "1"; }
  if (tv) html.setAttribute("data-tv", "");

  var supports = window.CSS && typeof CSS.supports === "function";
  if (!supports || !CSS.supports("selector(:is(a))")) html.setAttribute("data-old", "");

  function flexGap() {
    var box = document.createElement("div");
    box.style.cssText = "display:flex;flex-direction:column;row-gap:1px;position:absolute;visibility:hidden";
    box.appendChild(document.createElement("div"));
    box.appendChild(document.createElement("div"));
    html.appendChild(box);
    var ok = box.scrollHeight === 1;
    html.removeChild(box);
    return ok;
  }
  if (!flexGap()) html.setAttribute("data-nogap", "");

  // ------------------------------------------------------------ too old?
  var ok = !!(window.fetch && window.EventSource && window.Promise && Object.entries && Object.assign &&
              String.prototype.padStart && window.Intl && Array.prototype.includes);
  window.SC_TOO_OLD = !ok;

  function tooOld(failed) {             // failed: the browser is new enough, but the panel did not run
    if (failed && window.SC_STARTED) return;
    var box = document.createElement("main");
    box.className = "tooold";
    var h = document.createElement("h1");
    h.textContent = failed ? "The cockpit panel could not start in this browser"
      : "This browser is too old for the cockpit panel";
    var p = document.createElement("p");
    p.textContent = "The panel needs a browser from about 2020 or newer (Chromium 69 or later). On a TV " +
      "that is a 2020 model or newer. Otherwise: a streaming stick with a current browser (Fire TV, " +
      "Google TV), a small computer such as a Raspberry Pi, or the TV as a monitor of a computer.";
    var small = document.createElement("small");
    small.textContent = navigator.userAgent || "";
    box.appendChild(h);
    box.appendChild(p);
    box.appendChild(small);
    document.body.innerHTML = "";
    document.body.className = "pairing";
    document.body.appendChild(box);
  }

  if (!ok) {
    if (document.body) tooOld(false);
    else document.addEventListener("DOMContentLoaded", function () { tooOld(false); });
    return;
  }
  // the rest did not run (a syntax this browser does not know): say so after a while
  window.addEventListener("load", function () {
    setTimeout(function () { tooOld(true); }, 6000);
  });
})();
