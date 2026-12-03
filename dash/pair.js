// Pairing page: sends the code from the setup window; the bridge answers with a key in a cookie.
"use strict";

const form = document.getElementById("pair");
const pin = document.getElementById("pin");
const nameInput = document.getElementById("name");
const msg = document.getElementById("msg");
const go = document.getElementById("go");

function guessName() {
  const ua = navigator.userAgent;
  if (/iPad|Tablet/i.test(ua) || (/Android/i.test(ua) && !/Mobile/i.test(ua))) return "Tablet";
  if (/iPhone|Android|Mobile/i.test(ua)) return "Phone";
  return "Screen";
}

function say(text, cls = "") {
  msg.textContent = text;
  msg.className = "msg " + cls;
}

// already paired (for example after following a saved link)? Then straight to the panel.
fetch("whoami").then((r) => { if (r.ok) location.replace("./"); }).catch(() => {});

nameInput.value = guessName();
pin.focus();

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const code = pin.value.replace(/\D/g, "");
  if (code.length !== 6) {
    say("The code has 6 digits.", "bad");
    pin.focus();
    return;
  }
  go.disabled = true;
  say("Pairing…");
  try {
    const r = await fetch("pair", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin: code, name: nameInput.value }),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `error ${r.status}`);
    say(`Paired as ${d.name}. Opening the panel…`, "good");
    setTimeout(() => location.replace("./"), 700);
  } catch (err) {
    say(err.message, "bad");
    pin.select();
  } finally {
    go.disabled = false;
  }
});
