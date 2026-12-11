// SC Cockpit Relay panel, module "body" (on foot): nutrition and hydration as tapes.
"use strict";

(() => {
  const P = Panel;
  const MARKUP = { foot: `
    <div class="tape" data-k="hunger"><span class="lbl" data-i18n="foot.nutrition">Nutrition</span><span class="bar"><i></i></span><b data-v>—</b></div>
    <div class="tape" data-k="thirst"><span class="lbl" data-i18n="foot.hydration">Hydration</span><span class="bar"><i></i></span><b data-v>—</b></div>
  ` };
  const roots = [];

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    roots.push(el);
  }

  function update(V) {
    const hunger = P.ofMax(V.sc_hunger, V.sc_hunger_max), thirst = P.ofMax(V.sc_thirst, V.sc_thirst_max);
    for (const el of roots) {
      P.setTape(el, "hunger", hunger, P.level(hunger, 30, 15));
      P.setTape(el, "thirst", thirst, P.level(thirst, 30, 15));
    }
  }

  PanelModules.register({ name: "body", mount, update });
})();
