// SC Cockpit Relay panel, module "shields": the four shield faces around the ship, the hull in its
// middle. Star Citizen 5.0 reports the levels; before that only whether the shield system has power and
// its warning lamp, the same on every side. The ship in the middle is its own model from above, drawn by
// model.js (a file in models/ or the game's own) with what the ship does: the gear out or moving, landed,
// the glow in NAV, the thrusters and their exhaust; else the drawn outline of a ship.
"use strict";

(() => {
  const P = Panel;
  const MARKUP = { vehicle: `
    <svg viewBox="0 0 200 200" aria-hidden="true">
      <path class="track" d="M47.1 34.7A84 84 0 0 1 152.9 34.7"/>
      <path class="track" d="M165.3 47.1A84 84 0 0 1 165.3 152.9"/>
      <path class="track" d="M152.9 165.3A84 84 0 0 1 47.1 165.3"/>
      <path class="track" d="M34.7 152.9A84 84 0 0 1 34.7 47.1"/>
      <path class="arc" data-arc="front" d="M47.1 34.7A84 84 0 0 1 152.9 34.7"/>
      <path class="arc" data-arc="right" d="M165.3 47.1A84 84 0 0 1 165.3 152.9"/>
      <path class="arc" data-arc="back" d="M152.9 165.3A84 84 0 0 1 47.1 165.3"/>
      <path class="arc" data-arc="left" d="M34.7 152.9A84 84 0 0 1 34.7 47.1"/>
      <path class="hullship" data-hullship d="M100 50L109 67L111 87L136 104L138 118L112 114L110 132L122 143L122 150L100 146L78 150L78 143L90 132L88 114L62 118L64 104L89 87L91 67Z"/>
      <foreignObject class="hullmodel" x="50" y="50" width="100" height="100">
        <canvas data-hullplan aria-hidden="true"></canvas>
      </foreignObject>
      <text class="facepct" x="100" y="40" data-arcpct="front"></text>
      <text class="facepct" x="155" y="104" data-arcpct="right"></text>
      <text class="facepct" x="100" y="173" data-arcpct="back"></text>
      <text class="facepct" x="45" y="104" data-arcpct="left"></text>
    </svg>
    <figcaption>
      <span><span data-i18n="veh.shields">Shields</span> <b data-shieldtxt>—</b></span>
      <span><span data-i18n="veh.hull">Hull</span> <b data-hullpct>—</b></span>
    </figcaption>
    <p class="dnote" data-dnote hidden data-i18n="def.no_levels">Shield and hull levels come with Star Citizen 5.0; until then the shield system's state.</p>
  ` };
  const FACES = ["front", "right", "back", "left"];
  const roots = [];
  let plan = false;             // the ship's own model is there (model.js draws it in [data-hullplan])

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    roots.push(el);
    if (window.ShipModel && ShipModel.attachPlan) ShipModel.attachPlan(P.$("[data-hullplan]", el));
    if (roots.length === 1 && window.ShipModel) ShipModel.onShape(planView);
    else showPlan(el);
  }

  function planView(f) {
    plan = !!f;
    for (const el of roots) showPlan(el);
  }

  function showPlan(el) {
    el.classList.toggle("ownship", plan);
  }

  function setArc(arc, p) {
    let len = 100;
    try { len = arc.getTotalLength() || 100; } catch (_err) { /* not drawn yet */ }
    const on = (len * Math.max(0, Math.min(100, p))) / 100;
    arc.style.strokeDasharray = `${on} ${len}`;
    arc.style.strokeDashoffset = String(-(len - on) / 2);        // grows from the middle of the side
  }

  function update(V, ctx) {
    const seated = P.is1(V.sc_seated);
    const ground = seated && P.is1(V.sc_ground);
    const none = ground && P.is1(V.sc_no_vehicle_data);
    const total = P.num(V.sc_shield_pct);
    const levels = P.is1(V.sc_has_shields) && total !== null;
    const hull = P.is1(V.sc_has_hull) ? P.num(V.sc_hull_pct) : null;
    const power = V.sc_pwr_shields === undefined || V.sc_pwr_shields === "" ? null : P.num(V.sc_pwr_shields);
    const lamp = P.num(V.sc_sys_shields) || 0;
    const sys = !seated || power === null ? "" : !power ? "quiet" : lamp === 2 ? "warning" : lamp === 1 ? "caution" : "on";
    for (const fig of roots) {
      // a ground vehicle or a gravlev bike has no shields: the block stays for its hull (from 5.0)
      if (!none) fig.toggleAttribute("data-empty", ground && !P.is1(V.sc_has_hull));
      for (const face of FACES) {
        const own = levels ? P.num(V["sc_shield_" + face]) : null;
        const v = own !== null ? own : levels ? total : null;
        const state = !seated ? "" : v !== null ? (P.level(v, 40, 15) || "on") : sys;
        const arc = P.$(`[data-arc="${face}"]`, fig);
        setArc(arc, !seated ? 0 : v !== null ? v : sys && sys !== "quiet" ? 100 : 0);
        arc.setAttribute("class", `arc ${state}`.trim());
        P.$(`[data-arcpct="${face}"]`, fig).textContent = seated && own !== null ? P.pct(own) : "";
      }
      const hullState = seated && hull !== null ? P.level(hull, 75, 25) || "on" : "";
      P.$("[data-hullship]", fig).setAttribute("class", `hullship ${hullState}`.trim());
      P.$("[data-hullpct]", fig).textContent = seated && hull !== null ? P.pct(hull) : "—";
      const words = { on: "sys.on", quiet: "sys.off", warning: "sys.fault", caution: "sys.caution" };
      P.$("[data-shieldtxt]", fig).textContent = !seated ? "—" : levels ? P.pct(total) : sys ? ctx.t(words[sys]) : "—";
      P.$("[data-dnote]", fig).hidden = !(seated && !levels && hull === null);
    }
  }

  PanelModules.register({ name: "shields", mount, update, needsData: true });
})();
