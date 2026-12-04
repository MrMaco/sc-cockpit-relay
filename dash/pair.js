// Pairing page (bridge/remote.py), before this device has a key:
// - it asks the PC right away: a 4-digit code here, "allow" in the setup window there; checks every 2 s;
// - or a code from the setup window can be typed ("Type a code instead");
// - on a computer it offers the starters that open the panel full screen (bridge/starters.py).
// Plain ES5 (no fetch, arrow functions or async), so an old tablet (iPad 2 on iOS 9, Android 4) can pair
// too; after pairing it gets the tablet screens (lite.html), a newer device the panel.
(function () {
  "use strict";
  window.SC_STARTED = true;          // compat.js: the page runs in this browser

  function $(id) { return document.getElementById(id); }
  var form = $("pair");
  var pin = $("pin");
  var nameInput = $("name");
  var msg = $("msg");
  var go = $("go");
  var TV = document.documentElement.hasAttribute("data-tv");

  function guessName() {
    var ua = navigator.userAgent;
    if (TV) return "TV";
    if (/iPad|Tablet/i.test(ua) || (/Android/i.test(ua) && !/Mobile/i.test(ua))) return "Tablet";
    if (/iPhone|Android|Mobile/i.test(ua)) return "Phone";
    return "Screen";
  }

  function say(el, text, cls) {
    el.textContent = text;
    el.className = "msg " + (cls || "");
  }

  // POST JSON; done(error, data): error is a message (or null), data the answer
  function postJson(path, body, done) {
    var x = new XMLHttpRequest();
    x.open("POST", path, true);
    x.setRequestHeader("Content-Type", "application/json");
    x.onreadystatechange = function () {
      if (x.readyState !== 4) return;
      var d = {};
      try { d = JSON.parse(x.responseText) || {}; } catch (e) { d = {}; }
      if (x.status >= 200 && x.status < 300) return done(null, d);
      done(d.error || (x.status ? "error " + x.status : "no answer"), d);
    };
    x.send(JSON.stringify(body || {}));
  }

  function two(n) { return n < 10 ? "0" + n : String(n); }

  function opened(name) {
    say($("askMsg"), "Allowed as " + name + ". Opening the panel…", "good");
    setTimeout(function () { location.replace("./"); }, 700);
  }

  // ------------------------------------------------------------------ asking the PC
  var checkTimer = 0;
  var asks = 0;

  function ask() {
    clearTimeout(checkTimer);
    $("askAgain").hidden = true;
    $("askCode").textContent = "····";
    say($("askMsg"), "Asking the PC…");
    postJson("ask", {}, function (err, d) {
      if (err) {
        say($("askMsg"), err + ". Trying again in a moment.", "bad");
        checkTimer = setTimeout(ask, 15000);
        return;
      }
      asks += 1;
      $("askCode").textContent = d.code;
      $("starters").hidden = d.kind !== "computer";
      say($("askMsg"), "Waiting for the PC to allow this screen.");
      checkTimer = setTimeout(check, 2000);
    });
  }

  function check() {
    postJson("ask/check", {}, function (err, d) {
      if (err) {
        say($("askMsg"), "No connection to the PC: " + err, "bad");
      } else if (d.state === "paired") {
        return opened(d.name);
      } else if (d.state === "refused") {
        $("askCode").textContent = "····";
        say($("askMsg"), "The PC refused this screen.", "bad");
        $("askAgain").hidden = false;
        return;
      } else if (d.state === "gone") {       // the code expired: ask again (a TV may wait a long time)
        if (asks < 50) return ask();
        say($("askMsg"), "No answer from the PC.", "bad");
        $("askAgain").hidden = false;
        return;
      } else {
        var left = Math.max(0, d.seconds_left || 0);
        say($("askMsg"), "Waiting for the PC to allow this screen (" + Math.floor(left / 60) + ":" + two(left % 60) + ").");
      }
      checkTimer = setTimeout(check, 2000);
    });
  }

  $("askAgain").addEventListener("click", function () { asks = 0; ask(); }, false);

  // ------------------------------------------------------------------ a code from the setup window
  nameInput.value = guessName();

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var code = pin.value.replace(/\D/g, "");
    if (code.length !== 6) {
      say(msg, "The code has 6 digits.", "bad");
      pin.focus();
      return;
    }
    go.disabled = true;
    say(msg, "Pairing…");
    postJson("pair", { pin: code, name: nameInput.value }, function (err, d) {
      go.disabled = false;
      if (err) {
        say(msg, err, "bad");
        pin.select();
        return;
      }
      clearTimeout(checkTimer);
      say(msg, "Paired as " + d.name + ". Opening the panel…", "good");
      setTimeout(function () { location.replace("./"); }, 700);
    });
  }, false);
  $("byCode").addEventListener("toggle", function () { if ($("byCode").open) pin.focus(); }, false);

  // already paired (for example after following a saved link)? Then straight to the panel; else ask.
  var me = new XMLHttpRequest();
  me.open("GET", "whoami", true);
  me.onreadystatechange = function () {
    if (me.readyState !== 4) return;
    if (me.status === 200) location.replace("./");
    else ask();
  };
  me.send(null);
})();
