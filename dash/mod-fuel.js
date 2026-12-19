// SC Cockpit Relay panel, module "fuel": hydrogen (fuel in a ground vehicle), quantum fuel (from 5.0;
// a recording from 4.x has none, so it steps aside) and boost, as tapes.
"use strict";

(() => {
  const P = Panel;
  const MARKUP = { vehicle: `
    <div class="tape" data-k="h2"><span class="lbl">Hydrogen</span><span class="bar"><i></i></span><b data-v>—</b></div>
    <div class="tape" data-k="qt" data-only="ship"><span class="lbl" data-i18n="veh.qt_fuel">Quantum fuel</span><span class="bar"><i></i></span><b data-v>—</b></div>
    <div class="tape" data-k="boost"><span class="lbl" data-i18n="veh.boost">Boost</span><span class="bar"><i></i></span><b data-v>—</b></div>
  ` };
  const roots = [];

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    roots.push(el);
  }

  function update(V, ctx) {
    const h2 = P.num(V.sc_h2_pct), qt = P.num(V.sc_qt_fuel_pct), boost = P.num(V.sc_boost_pct);
    for (const el of roots) {
      for (const lbl of P.$$('.tape[data-k="h2"] .lbl', el)) lbl.textContent = ctx.t(P.is1(V.sc_ground) ? "veh.fuel" : "veh.hydrogen");
      P.setTape(el, "h2", h2, P.level(h2, 25, 10));
      P.setTape(el, "qt", qt, P.level(qt, 25, 10));
      P.setEmpty(el, '.tape[data-k="qt"]', qt === null);
      P.setTape(el, "boost", boost, P.is1(V.sc_boost_critical) ? "warning" : "");
    }
  }

  PanelModules.register({ name: "fuel", mount, update, needsData: true });
})();
