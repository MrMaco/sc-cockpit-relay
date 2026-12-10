// SC Cockpit Relay panel, module "systems": the components, each with its state (on, off, caution,
// fault; the shields with their level from 5.0; the quantum drive with its phase).
"use strict";

(() => {
  const P = Panel;
  const MARKUP = { vehicle: `
    <div data-sys="power"><dt><i class="dot"></i><span data-i18n="sys.power">Power plant</span></dt><dd>—</dd></div>
    <div data-sys="thrusters"><dt><i class="dot"></i><span data-i18n="sys.thrusters">Thrusters</span></dt><dd>—</dd></div>
    <div data-sys="coolers"><dt><i class="dot"></i><span data-i18n="sys.coolers">Coolers</span></dt><dd>—</dd></div>
    <div data-sys="shields"><dt><i class="dot"></i><span data-i18n="sys.shields">Shields</span></dt><dd>—</dd></div>
    <div data-sys="weapons"><dt><i class="dot"></i><span data-i18n="sys.weapons">Weapons</span></dt><dd>—</dd></div>
    <div data-sys="quantum" data-only="ship"><dt><i class="dot"></i><span data-i18n="sys.quantum">Quantum drive</span></dt><dd>—</dd></div>
    <div data-sys="radar"><dt><i class="dot"></i><span data-i18n="sys.radar">Radar</span></dt><dd>—</dd></div>
    <div data-sys="life"><dt><i class="dot"></i><span data-i18n="sys.life">Life support</span></dt><dd>—</dd></div>
    <div data-sys="gravity"><dt><i class="dot"></i><span data-i18n="sys.gravity">Gravity</span></dt><dd>—</dd></div>
  ` };
  const roots = [];

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    roots.push(el);
  }

  function update(V) {
    const list = P.systems(V);
    for (const el of roots) {
      for (const s of list) {
        for (const row of P.$$(`[data-sys="${s.key}"]`, el)) {
          row.toggleAttribute("data-empty", !s.show);
          const dd = P.$("dd", row);
          dd.textContent = s.text;
          dd.classList.toggle("caution", s.light === "caution");
          dd.classList.toggle("warning", s.light === "warning");
          dd.classList.toggle("quiet", s.light === "quiet");
          P.setDot(P.$(".dot", row), s.light, s.light === "warning");
        }
      }
    }
  }

  PanelModules.register({ name: "systems", mount, update, needsData: true });
})();
