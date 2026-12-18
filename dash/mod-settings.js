// SC Cockpit Relay panel, module "settings" (plugin details): the ship's HUD, weapon and boost settings as
// the game reports them (5.0), the weapon preset and the transformation of a ship that changes shape.
// A light per setting: on or off. These change only in the game's own menus.
"use strict";

(() => {
  const P = Panel;
  // group, key, the variable, its text
  const HUD = [["hud_nav", "sc_hud_adv_nav"], ["hud_scm", "sc_hud_adv_scm"], ["hud_labels", "sc_hud_labels"],
    ["course", "sc_course_pred"], ["light_amp", "sc_light_amp"]];
  const WEAPONS = [["precision", "sc_precision_lines"], ["staggered", "sc_staggered_fire"],
    ["magnified", "sc_magnified_ui"], ["pips_fading", "sc_pips_fading"], ["pips_lag", "sc_pips_lag"],
    ["pips_single", "sc_pips_single"], ["convergence", "sc_convergence_fallback"]];
  const BOOST = [["gsafe_boost", "sc_gsafe_by_boost"], ["brake_boost", "sc_brake_boost"]];
  const MARKUP = { vehicle: `
    <p class="lbl" data-i18n="se.hud">HUD</p>
    <dl class="facts">
      <div><dt><i class="dot" data-tdot="hud_nav"></i><span data-i18n="se.hud_nav">hud_nav</span></dt><dd data-f="se-hud_nav">—</dd></div>
      <div><dt><i class="dot" data-tdot="hud_scm"></i><span data-i18n="se.hud_scm">hud_scm</span></dt><dd data-f="se-hud_scm">—</dd></div>
      <div><dt><i class="dot" data-tdot="hud_labels"></i><span data-i18n="se.hud_labels">hud_labels</span></dt><dd data-f="se-hud_labels">—</dd></div>
      <div><dt><i class="dot" data-tdot="course"></i><span data-i18n="se.course">course</span></dt><dd data-f="se-course">—</dd></div>
      <div><dt><i class="dot" data-tdot="light_amp"></i><span data-i18n="se.light_amp">light_amp</span></dt><dd data-f="se-light_amp">—</dd></div>
    </dl>
    <p class="lbl" data-i18n="se.weapons">Weapons</p>
    <dl class="facts">
      <div><dt><i class="dot" data-tdot="precision"></i><span data-i18n="se.precision">precision</span></dt><dd data-f="se-precision">—</dd></div>
      <div><dt><i class="dot" data-tdot="staggered"></i><span data-i18n="se.staggered">staggered</span></dt><dd data-f="se-staggered">—</dd></div>
      <div><dt><i class="dot" data-tdot="magnified"></i><span data-i18n="se.magnified">magnified</span></dt><dd data-f="se-magnified">—</dd></div>
      <div><dt><i class="dot" data-tdot="pips_fading"></i><span data-i18n="se.pips_fading">pips_fading</span></dt><dd data-f="se-pips_fading">—</dd></div>
      <div><dt><i class="dot" data-tdot="pips_lag"></i><span data-i18n="se.pips_lag">pips_lag</span></dt><dd data-f="se-pips_lag">—</dd></div>
      <div><dt><i class="dot" data-tdot="pips_single"></i><span data-i18n="se.pips_single">pips_single</span></dt><dd data-f="se-pips_single">—</dd></div>
      <div><dt><i class="dot" data-tdot="convergence"></i><span data-i18n="se.convergence">convergence</span></dt><dd data-f="se-convergence">—</dd></div>
      <div><dt data-i18n="se.preset">Preset</dt><dd data-f="se-preset">—</dd></div>
    </dl>
    <p class="lbl" data-i18n="se.boost">Boost and shape</p>
    <dl class="facts">
      <div><dt><i class="dot" data-tdot="gsafe_boost"></i><span data-i18n="se.gsafe_boost">gsafe_boost</span></dt><dd data-f="se-gsafe_boost">—</dd></div>
      <div><dt><i class="dot" data-tdot="brake_boost"></i><span data-i18n="se.brake_boost">brake_boost</span></dt><dd data-f="se-brake_boost">—</dd></div>
      <div><dt data-i18n="se.boost_out">Boost output</dt><dd data-f="se-boost_out">—</dd></div>
      <div data-shape><dt data-i18n="se.shape">Transformation</dt><dd data-f="se-shape">—</dd></div>
    </dl>
  ` };
  const roots = [];

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    roots.push(el);
  }

  function update(V, ctx) {
    const seated = P.is1(V.sc_seated);
    for (const el of roots) {
      for (const [k, name] of HUD.concat(WEAPONS, BOOST)) {
        const known = seated && V[name] !== undefined && V[name] !== "";
        const on = P.is1(V[name]);
        P.setDot(P.$$(`[data-tdot="${k}"]`, el), !known ? "quiet" : on ? "on" : "");
        P.setFact(el, `se-${k}`, !known ? "—" : ctx.t(on ? "veh.on" : "veh.off"), known && !on ? "quiet" : "");
      }
      const preset = String(V.sc_weapon_preset || ""), index = P.num(V.sc_weapon_preset_index);
      P.setFact(el, "se-preset", !seated ? "—" : preset || (index !== null && index >= 0 ? `#${index + 1}` : "—"));   // the index counts from 0
      const out = P.num(V.sc_boost_output);
      P.setFact(el, "se-boost_out", seated && out !== null ? P.pct(out) : "—");
      const shape = P.num(V.sc_transform);
      P.setHidden(el, "[data-shape]", shape === null);
      P.setFact(el, "se-shape", shape === null ? "—" : ctx.t(`se.shape${Math.max(0, Math.min(2, shape))}`), shape === 2 ? "caution" : "");
    }
  }

  PanelModules.register({ name: "settings", mount, update, needsData: true });
})();
