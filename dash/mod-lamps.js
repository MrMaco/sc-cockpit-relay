// SC Cockpit Relay panel, module "lamps": the warning lamps of the vehicle (an annunciator panel).
"use strict";

(() => {
  const P = Panel;
  const MARKUP = { vehicle: `
    <span class="lamp" data-lamp="pwr">PWR</span>
    <span class="lamp" data-lamp="thr">THR</span>
    <span class="lamp" data-lamp="shld" data-only="ship">SHLD</span>
    <span class="lamp" data-lamp="wpn">WPN</span>
    <span class="lamp" data-lamp="qdrv" data-only="ship">QDRV</span>
    <span class="lamp" data-lamp="cool">COOL</span>
    <span class="lamp" data-lamp="radr" data-only="ship">RADR</span>
    <span class="lamp" data-lamp="prox" data-only="ship">PROX</span>
    <span class="lamp" data-lamp="hit">HIT</span>
    <span class="lamp" data-lamp="misl">MISL</span>
    <span class="lamp" data-lamp="gear" data-only="ship">GEAR</span>
    <span class="lamp" data-lamp="decoupled" data-only="ship">DECOUPLED</span>
  ` };
  // lamp -> the variable with its level (0 normal, 1 caution, 2 warning)
  const LEVELS = [["pwr", "sc_sys_power"], ["thr", "sc_sys_engines"], ["shld", "sc_sys_shields"],
    ["wpn", "sc_sys_weapons"], ["qdrv", "sc_qdrv_lamp"], ["cool", "sc_lamp_cool"], ["radr", "sc_lamp_radar"],
    ["prox", "sc_lamp_prox"], ["hit", "sc_hit_lamp"]];
  const roots = [];

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    roots.push(el);
  }

  function update(V) {
    const flashing = P.is1(V.sc_caution_flashing);
    const seated = P.is1(V.sc_seated);
    for (const el of roots) {
      for (const [lamp, name] of LEVELS) {
        const s = P.annun(V[name]);
        P.setLamp(el, lamp, s, flashing && s === "warning");
      }
      P.setLamp(el, "misl", P.is1(V.sc_missile_warn) ? "warning" : "", true);
      P.setLamp(el, "gear", P.is1(V.sc_gear_warn) ? "caution" : "", true);
      P.setLamp(el, "decoupled", seated && V.sc_coupled !== undefined && !P.is1(V.sc_coupled) ? "caution" : "");
    }
  }

  PanelModules.register({ name: "lamps", mount, update, needsData: true });
})();
