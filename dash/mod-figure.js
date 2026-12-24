// SC Cockpit Relay panel, module "figure" (on foot; plugin figure): Body status. A figure of its own that
// lights up with the gear you wear (Game.log: helmet, core, arms, legs, backpack, undersuit), its outline in
// the colour of your health (the game sends one health for the whole body), and next to it health, oxygen,
// body temperature, radiation and intoxication with the colours the big numbers and the facts use.
"use strict";

(() => {
  const P = Panel;
  // front view; the backpack sits behind the shoulders, the undersuit is the body under the armour
  const TORSO = '<path d="M33 42 Q50 37 67 42 L70 58 L66 98 Q50 102 34 98 L30 58 Z"/>';
  const ARM_L = '<rect x="17" y="44" width="11" height="62" rx="5.5" transform="rotate(7 22.5 44)"/>';
  const ARM_R = '<rect x="72" y="44" width="11" height="62" rx="5.5" transform="rotate(-7 77.5 44)"/>';
  const LEG_L = '<rect x="35" y="100" width="13" height="74" rx="6"/>';
  const LEG_R = '<rect x="52" y="100" width="13" height="74" rx="6"/>';
  const MARKUP = { foot: `
    <div class="fg">
      <svg class="fg-fig" viewBox="0 0 100 180" role="img" aria-label="Body status" data-i18n-attr="aria-label:block.figure" data-fg-fig>
        <g data-z="backpack" class="fg-pack"><title data-i18n="gear.backpack">Backpack</title><rect x="30" y="35" width="40" height="62" rx="8"/></g>
        <g data-z="undersuit" class="fg-suit"><title data-i18n="gear.undersuit">Undersuit</title>${TORSO}${ARM_L}${ARM_R}${LEG_L}${LEG_R}</g>
        <g data-z="core" class="fg-armour"><title data-i18n="gear.core">Core</title>${TORSO}</g>
        <g data-z="arms" class="fg-armour"><title data-i18n="gear.arms">Arms</title>${ARM_L}${ARM_R}</g>
        <g data-z="legs" class="fg-armour"><title data-i18n="gear.legs">Legs</title>${LEG_L}${LEG_R}</g>
        <g data-z="helmet" class="fg-head"><title data-i18n="gear.helmet">Helmet</title><circle cx="50" cy="20" r="13"/></g>
      </svg>
      <dl class="facts fg-vals">
        <div><dt data-i18n="foot.health">Health</dt><dd data-f="fg_health">—</dd></div>
        <div><dt data-i18n="foot.oxygen">Oxygen</dt><dd data-f="fg_o2">—</dd></div>
        <div><dt data-i18n="figure.temp">Temperature</dt><dd data-f="fg_temp">—</dd></div>
        <div><dt data-i18n="foot.radiation">Radiation</dt><dd data-f="fg_rad">—</dd></div>
        <div><dt data-i18n="foot.drugs">Drugs</dt><dd data-f="fg_drugs">—</dd></div>
      </dl>
    </div>
    <p class="hint" data-fg-none data-i18n="figure.no_gear">The figure lights up with your gear once the game log has it: when you spawn or change gear.</p>
  ` };
  const ZONES = ["core", "arms", "legs", "undersuit", "backpack"];
  const STATES = ["on", "hand", "off", "none"];
  const roots = [];

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    roots.push(el);
  }

  // on, hand, off or none: the gear block's rule (dash/mod-gear.js), so both say the same
  function helmetState(V, known) {
    const logState = known && STATES.indexOf(V.gear_helmet_state) >= 0 ? V.gear_helmet_state : null;
    if (V.sc_helmet === undefined) return logState || "none";
    if (P.is1(V.sc_helmet)) return "on";
    return logState === "hand" || logState === "none" ? logState : "off";
  }

  function update(V) {
    const known = P.is1(V.gear_known);
    const noAir = V.sc_breathable !== undefined && !P.is1(V.sc_breathable);
    const helmet = helmetState(V, known);
    const danger = helmet !== "on" && noAir;
    const health = P.ofMax(V.sc_health, V.sc_health_max);       // 5.0 gives the top: not always 100
    const o2 = P.num(V.sc_o2), temp = P.num(V.sc_suit_temp);
    const rad = P.num(V.sc_rad_level) || 0, radRate = P.num(V.sc_radiation);
    const drugs = P.num(V.sc_drugs_level) || 0, drugPct = P.num(V.sc_drugs);
    const levelOf = (n) => (n === 2 ? "warning" : n === 1 ? "caution" : "");
    for (const el of roots) {
      const fig = P.$("[data-fg-fig]", el);
      if (!fig) continue;
      fig.setAttribute("data-h", P.level(health, 50, 25) || "ok");
      for (const z of ZONES) {
        const g = P.$(`[data-z="${z}"]`, fig);
        const v = V["gear_" + z];
        g.setAttribute("data-s", known && v !== undefined && v !== null && String(v) !== "" ? "on" : "");
      }
      const head = P.$('[data-z="helmet"]', fig);
      head.setAttribute("data-s", danger ? "warning" : helmet === "on" ? "on" : helmet === "hand" ? "caution" : "");
      if (danger) head.setAttribute("data-blink", "");
      else head.removeAttribute("data-blink");
      P.setHidden(el, "[data-fg-none]", known);

      P.setFact(el, "fg_health", health === null ? "—" : P.pct(health), P.level(health, 50, 25));
      P.setFact(el, "fg_o2", o2 === null ? "—" : P.pct(o2), P.level(o2, 35, 15));
      P.setFact(el, "fg_temp", temp === null ? "—" : `${P.nf.f1.format(temp)}\u00a0°C`,
        temp === null ? "" : temp < 34 || temp > 39.5 ? "warning" : temp < 35 || temp > 38 ? "caution" : "");
      P.setFact(el, "fg_rad", radRate === null ? "—" : `${P.nf.f3.format(radRate)}\u00a0REM/s`, levelOf(rad));
      P.setFact(el, "fg_drugs", drugPct === null ? "—" : P.pct(drugPct), levelOf(drugs));
    }
  }

  PanelModules.register({ name: "figure", mount, update });
})();
