// Pairing page (bridge/remote.py), before this device has a key:
// - it asks the PC right away: a 4-digit code here, "allow" in the setup window there; checks every 2 s;
// - or a code from the setup window can be typed ("Type a code instead");
// - on a computer it offers the starters that open the panel full screen (bridge/starters.py).
"use strict";
window.SC_STARTED = true;          // compat.js: the page runs in this browser

const $ = (id) => document.getElementById(id);
const form = $("pair");
const pin = $("pin");
const nameInput = $("name");
const msg = $("msg");
const go = $("go");
const TV = document.documentElement.hasAttribute("data-tv");

function guessName() {
  const ua = navigator.userAgent;
  if (TV) return "TV";
  if (/iPad|Tablet/i.test(ua) || (/Android/i.test(ua) && !/Mobile/i.test(ua))) return "Tablet";
  if (/iPhone|Android|Mobile/i.test(ua)) return "Phone";
  return "Screen";
}

function say(el, text, cls = "") {
  el.textContent = text;
  el.className = "msg " + cls;
}

async function postJson(path, body) {
  const r = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) {
    const err = new Error(d.error || `error ${r.status}`);
    err.status = r.status;
    throw err;
  }
  return d;
}

function opened(name) {
  say($("askMsg"), `Allowed as ${name}. Opening the panel…`, "good");
  setTimeout(() => location.replace("./"), 700);
}

// ------------------------------------------------------------------ asking the PC
let checkTimer = 0;
let asks = 0;

async function ask() {
  clearTimeout(checkTimer);
  $("askAgain").hidden = true;
  $("askCode").textContent = "····";
  say($("askMsg"), "Asking the PC…");
  try {
    const d = await postJson("ask", {});
    asks += 1;
    $("askCode").textContent = d.code;
    $("starters").hidden = d.kind !== "computer";
    say($("askMsg"), "Waiting for the PC to allow this screen.");
    checkTimer = setTimeout(check, 2000);
  } catch (err) {
    say($("askMsg"), `${err.message} Trying again in a moment.`, "bad");
    checkTimer = setTimeout(ask, 15000);
  }
}

async function check() {
  try {
    const d = await postJson("ask/check", {});
    if (d.state === "paired") return opened(d.name);
    if (d.state === "refused") {
      $("askCode").textContent = "····";
      say($("askMsg"), "The PC refused this screen.", "bad");
      $("askAgain").hidden = false;
      return;
    }
    if (d.state === "gone") {                 // the code expired: ask again (a TV may wait a long time)
      if (asks < 50) return ask();
      say($("askMsg"), "No answer from the PC.", "bad");
      $("askAgain").hidden = false;
      return;
    }
    const left = Math.max(0, d.seconds_left || 0);
    say($("askMsg"), `Waiting for the PC to allow this screen (${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}).`);
  } catch (err) {
    say($("askMsg"), `No connection to the PC: ${err.message}`, "bad");
  }
  checkTimer = setTimeout(check, 2000);
}

$("askAgain").addEventListener("click", () => { asks = 0; ask(); });

// ------------------------------------------------------------------ a code from the setup window
nameInput.value = guessName();

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const code = pin.value.replace(/\D/g, "");
  if (code.length !== 6) {
    say(msg, "The code has 6 digits.", "bad");
    pin.focus();
    return;
  }
  go.disabled = true;
  say(msg, "Pairing…");
  try {
    const d = await postJson("pair", { pin: code, name: nameInput.value });
    clearTimeout(checkTimer);
    say(msg, `Paired as ${d.name}. Opening the panel…`, "good");
    setTimeout(() => location.replace("./"), 700);
  } catch (err) {
    say(msg, err.message, "bad");
    pin.select();
  } finally {
    go.disabled = false;
  }
});
$("byCode").addEventListener("toggle", () => { if ($("byCode").open) pin.focus(); });

// already paired (for example after following a saved link)? Then straight to the panel; else ask.
fetch("whoami").then((r) => {
  if (r.ok) location.replace("./");
  else ask();
}).catch(() => ask());
