// SC Cockpit Relay panel, module "assists" (plugin details): the flight assists as lamps, like the warning
// lamps. Lit: on and working. A ring: switched on but not working now (G-safe only works while you pull G).
// Dark: off. From 5.0 the game sends both, switched on and working; LIVE 4.x only sends some.
"use strict";

(() => {
  const P = Panel;
  // lamp, the variable "switched on", the variable "working"
  const LAMPS = [
    ["coupled", "sc_coupled_set", "sc_coupled"],
    ["esp", "sc_esp_set", "sc_esp"],
    ["gsafe", "sc_gsafe", "sc_gsafe_active"],
    ["stab", "sc_stability_set", "sc_stability"],
    ["limit", "sc_speed_limiter_set", "sc_speed_limiter"],
    ["cruise", "sc_cruise_set", "sc_cruise"],
    ["prox", "sc_prox_set", "sc_prox"],
    ["land", "sc_prox_landing_set", "sc_prox_landing"],
    ["grav", "sc_grav_comp_set", "sc_grav_comp"],
    ["wind", "sc_wind_comp_set", "sc_wind_comp"],
    ["ifcs", "sc_ifcs_core_set", "sc_ifcs_core"],
    ["cmd", "sc_command_set", "sc_command"],
  ];
  const PART = `
    <div class="annun assists">
      <span class="lamp" data-lamp="as-coupled" data-i18n-attr="title:as.coupled">COUPLED</span>
      <span class="lamp" data-lamp="as-esp" data-i18n-attr="title:as.esp">ESP</span>
      <span class="lamp" data-lamp="as-gsafe" data-i18n-attr="title:as.gsafe">G-SAFE</span>
      <span class="lamp" data-lamp="as-stab" data-i18n-attr="title:as.stab">STAB</span>
      <span class="lamp" data-lamp="as-limit" data-i18n-attr="title:as.limit">LIMIT</span>
      <span class="lamp" data-lamp="as-cruise" data-i18n-attr="title:as.cruise">CRUISE</span>
      <span class="lamp" data-lamp="as-prox" data-i18n-attr="title:as.prox">PROX</span>
      <span class="lamp" data-lamp="as-land" data-i18n-attr="title:as.land">LAND</span>
      <span class="lamp" data-lamp="as-grav" data-i18n-attr="title:as.grav">GRAV</span>
      <span class="lamp" data-lamp="as-wind" data-i18n-attr="title:as.wind">WIND</span>
      <span class="lamp" data-lamp="as-ifcs" data-i18n-attr="title:as.ifcs">IFCS</span>
      <span class="lamp" data-lamp="as-cmd" data-i18n-attr="title:as.cmd">CMD</span>
    </div>
    <p class="hint" data-i18n="as.legend">Lit: working · ring: on, waiting · dark: off</p>
  `;
  const MARKUP = { vehicle: PART };
  const roots = [];

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    roots.push(el);
  }

  function state(V, on, working) {
    if (P.is1(V[working])) return "on";
    return P.is1(V[on]) ? "armed" : "";
  }

  function update(V) {
    const seated = P.is1(V.sc_seated);
    for (const el of roots) {
      for (const [k, on, working] of LAMPS) P.setLamp(el, `as-${k}`, seated ? state(V, on, working) : "");
    }
  }

  PanelModules.register({ name: "assists", mount, update, needsData: true });
})();
