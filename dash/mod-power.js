// SC Cockpit Relay panel, module "power": one light per system under the buttons (lit when it has
// power, dark when not, amber or red for a caution or fault). The same systems as the "systems" block.
"use strict";

(() => {
  const P = Panel;
  const MARKUP = { vehicle: `
    <span class="pip" role="listitem" data-sys="power"><i class="dot"></i><small>PWR</small></span>
    <span class="pip" role="listitem" data-sys="thrusters"><i class="dot"></i><small>THR</small></span>
    <span class="pip" role="listitem" data-sys="coolers"><i class="dot"></i><small>COOL</small></span>
    <span class="pip" role="listitem" data-sys="shields"><i class="dot"></i><small>SHLD</small></span>
    <span class="pip" role="listitem" data-sys="weapons"><i class="dot"></i><small>WPN</small></span>
    <span class="pip" role="listitem" data-sys="quantum" data-only="ship"><i class="dot"></i><small>QDRV</small></span>
    <span class="pip" role="listitem" data-sys="radar"><i class="dot"></i><small>RADR</small></span>
    <span class="pip" role="listitem" data-sys="life"><i class="dot"></i><small>LIFE</small></span>
    <span class="pip" role="listitem" data-sys="gravity"><i class="dot"></i><small>GRAV</small></span>
  ` };
  const roots = [];

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    roots.push(el);
  }

  function update(V, ctx) {
    const list = P.systems(V);
    for (const el of roots) {
      for (const s of list) {
        for (const pip of P.$$(`[data-sys="${s.key}"]`, el)) {
          pip.toggleAttribute("data-empty", !s.show);
          pip.title = `${ctx.t(`sys.${s.key}`)}: ${s.text}`;
          P.setDot(P.$(".dot", pip), s.light, s.light === "warning");
        }
      }
    }
  }

  PanelModules.register({ name: "power", mount, update, needsData: true });
})();
