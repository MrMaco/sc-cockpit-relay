// SC Cockpit Relay panel, module "readouts": the big numbers. On foot: health, oxygen (with a line
// for the air), body temperature, heart rate. In a vehicle: speed (km/h in a ground vehicle),
// vertical speed and altitude (both step aside in space), G-force; the glass look adds a speed tape,
// a trend of the speed and the G limit. A vehicle the game sends no data for gets a note instead.
"use strict";

(() => {
  const P = Panel;
  const MARKUP = { foot: `
    <div class="ro" data-k="health"><span class="lbl" data-i18n="foot.health">Health</span><b data-v>—</b><small>%</small></div>
    <div class="ro" data-k="o2"><span class="lbl" data-i18n="foot.oxygen">Oxygen</span><b data-v>—</b><small>%</small>
      <span class="air" data-air hidden><i class="dot"></i><span></span></span></div>
    <div class="ro" data-k="temp"><span class="lbl" data-i18n="foot.body_temp">Body temperature</span><b data-v>—</b><small>°C</small></div>
    <div class="ro" data-k="heart"><span class="lbl" data-i18n="foot.heart_rate">Heart rate</span><b data-v>—</b><small>BPM</small></div>
  `, vehicle: `
    <p class="vnote" data-vnote hidden data-i18n="veh.no_data">Star Citizen sends no data for this vehicle yet, only the seat you sit in. Speed, fuel and damage stay empty; the buttons work.</p>
    <div class="ro" data-k="kmh" data-only="ground"><span class="lbl" data-i18n="veh.speed">Speed</span><b data-v>—</b><small>km/h</small></div>
    <div class="ro" data-k="speed"><span class="lbl" data-i18n="veh.speed">Speed</span><b data-v>—</b><small>m/s</small>
      <span class="vtape" data-vtape aria-hidden="true"><b></b><b></b><b></b><b></b><b></b><b></b></span>
      <svg class="trend" data-trend viewBox="0 0 600 100" preserveAspectRatio="none" aria-hidden="true"><polyline points=""/></svg></div>
    <div class="ro" data-k="vspeed" data-only="ship"><span class="lbl" data-i18n="veh.vertical">Vertical</span><b data-v>—</b><small>m/s</small></div>
    <div class="ro" data-k="alt" data-only="ship"><span class="lbl">Radar altitude</span><b data-v>—</b><small>m</small></div>
    <div class="ro" data-k="g" data-only="ship"><span class="lbl" data-i18n="veh.g_force">G-force</span><b data-v>—</b><small>G</small>
      <span class="glimit" data-glimit aria-hidden="true"><i></i><em></em></span><span class="gcap" data-gcap></span></div>
  ` };
  const roots = [];
  const trend = [];
  let trendAt = 0;
  let trendShip = "";

  function mount(el, ctx) {
    const view = ctx.view(el);
    el.innerHTML = MARKUP[view] || "";
    I18N.apply(el);
    roots.push({ el, view });
  }

  function foot(el, V, ctx) {
    const health = P.ofMax(V.sc_health, V.sc_health_max);       // 5.0 gives the top: not always 100
    P.setRo(el, "health", P.fmt(health), P.level(health, 50, 25));
    const o2 = P.num(V.sc_o2);
    P.setRo(el, "o2", P.fmt(o2), P.level(o2, 35, 15));
    const temp = P.num(V.sc_suit_temp);
    P.setRo(el, "temp", P.fmt(temp, P.nf.f1), temp === null ? "" : temp < 34 || temp > 39.5 ? "warning" : temp < 35 || temp > 38 ? "caution" : "");
    const heart = P.num(V.sc_heart_rate);
    P.setRo(el, "heart", P.fmt(heart), heart === null ? "" : heart > 170 ? "warning" : heart > 140 ? "caution" : "");
    // air: a line under the oxygen
    const air = P.is1(V.sc_breathable), airKnown = V.sc_breathable !== undefined;
    for (const a of P.$$("[data-air]", el)) {
      a.hidden = !airKnown;
      P.$("span", a).textContent = ctx.t(air ? "foot.air_yes" : "foot.air_no");
      P.setDot(P.$(".dot", a), air ? "on" : "warning");
    }
  }

  function vehicle(el, V, ctx) {
    // Star Citizen 4.x sends no data for wheeled ground vehicles, only the seat (sc_no_vehicle_data):
    // the numbers step aside and a note says why
    const none = P.is1(V.sc_seated) && P.is1(V.sc_ground) && P.is1(V.sc_no_vehicle_data);
    P.setEmpty(el, ".ro", none);
    P.setHidden(el, "[data-vnote]", !none);

    P.setRo(el, "kmh", P.fmt(P.num(V.sc_speed_kmh)));
    const speed = P.num(V.sc_speed);
    P.setRo(el, "speed", P.fmt(speed === null ? null : Math.abs(speed)), P.is1(V.sc_at_limit) ? "caution" : "");
    const vs = P.num(V.sc_vspeed);
    P.setRo(el, "vspeed", vs === null ? "—" : (vs > 0 ? "+" : "") + (Math.abs(vs) < 10 ? P.nf.f1 : P.nf.f0).format(vs));

    const radar = P.num(V.sc_radar_alt);
    const alt = radar && radar > 0 ? radar : P.num(V.sc_altitude);
    const label = ctx.t(radar && radar > 0 ? "veh.radar_alt" : "veh.altitude");
    // in space there is no altitude, and vertical speed means nothing: both step aside
    P.setEmpty(el, '.ro[data-k="alt"], .ro[data-k="vspeed"]', alt === null);
    if (alt !== null && Math.abs(alt) >= 10000) {
      P.setRo(el, "alt", P.nf.f1.format(alt / 1000), "", label);
      P.setUnit(el, "alt", "km");
    } else {
      P.setRo(el, "alt", P.fmt(alt), "", label);
      P.setUnit(el, "alt", "m");
    }

    if (V.sc_g === "!!") P.setRo(el, "g", "!!", "warning");
    else {
      const g = P.num(V.sc_g);
      P.setRo(el, "g", P.fmt(g, P.nf.f1), g === null ? "" : Math.abs(g) >= 8 ? "warning" : Math.abs(g) >= 5 ? "caution" : "");
    }
    glass(el, V, ctx, speed);
  }

  // the glass look: a speed tape, the trend of the last half minute and the G limit
  function glass(el, V, ctx, speed) {
    if (document.documentElement.dataset.look !== "glass") return;
    const now = Date.now();
    if (String(V.sc_ship || "") !== trendShip) { trendShip = String(V.sc_ship || ""); trend.length = 0; }
    if (speed !== null && now - trendAt >= 500) {
      trendAt = now;
      trend.push(Math.abs(speed));
      if (trend.length > 60) trend.shift();
    }
    const top = Math.max(50, ...trend) * 1.08;
    const x0 = 600 - (trend.length - 1) * 10;
    const line = P.$("[data-trend] polyline", el);
    if (line) line.setAttribute("points", trend.map((v, i) => `${x0 + i * 10},${(100 - v / top * 96).toFixed(1)}`).join(" "));

    const tape = P.$("[data-vtape]", el);
    const h = tape ? tape.clientHeight : 0;
    if (h && speed !== null) {
      const s = Math.abs(speed), span = 240, per = h / span;            // m/s over the height of the tape
      tape.style.setProperty("--tick", `${10 * per}px`);
      tape.style.setProperty("--off", `${(h / 2 + (s % 10) * per) % (10 * per)}px`);
      const first = Math.ceil((s - span / 2) / 50) * 50;
      P.$$("b", tape).forEach((b, i) => {
        const v = first + i * 50;
        const show = v >= 0 && v <= s + span / 2;
        b.hidden = !show;
        if (show) { b.textContent = v; b.style.top = `${50 - (v - s) / span * 100}%`; }
      });
    }

    const g = P.num(V.sc_g), gmax = P.num(V.sc_g_max);
    const box = P.$("[data-glimit]", el), cap = P.$("[data-gcap]", el);
    if (!box || !cap) return;
    box.toggleAttribute("data-empty", !(gmax > 0));
    cap.toggleAttribute("data-empty", !(gmax > 0));
    if (gmax > 0) {
      const scale = Math.ceil(gmax * 1.05);
      P.$("i", box).style.width = `${Math.min(100, Math.max(0, g || 0) / scale * 100)}%`;
      P.$("em", box).style.left = `${gmax / scale * 100}%`;
      cap.textContent = ctx.t("veh.g_limit", { g: gmax });
    }
  }

  function update(V, ctx) {
    for (const r of roots) {
      if (r.view === "foot") foot(r.el, V, ctx);
      else vehicle(r.el, V, ctx);
    }
  }

  // how many numbers are shown (dash.css sizes them by it); after the shell hid what does not fit the vehicle
  function after() {
    for (const r of roots) r.el.dataset.n = [...r.el.children].filter((c) => !c.hidden && !c.hasAttribute("data-empty")).length;
  }

  PanelModules.register({ name: "readouts", mount, update, after });
})();
