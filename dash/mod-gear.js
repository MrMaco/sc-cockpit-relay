// SC Cockpit Relay panel, module "gear" (on foot): the gear from Game.log (bridge/loadout.py), each slot
// with a light. Green = something in it, an open ring = empty. The helmet row also says where the
// helmet is, and blinks red when it is not on while there is no air.
"use strict";

(() => {
  const P = Panel;
  const MARKUP = { foot: `
    <dl class="facts slots">
      <div class="slot-helmet"><dt><i class="dot" data-gdot="helmet"></i><span data-i18n="gear.helmet">Helmet</span></dt>
        <dd><span data-g="helmet">—</span><small data-g="helmet_state"></small></dd></div>
      <div data-gearrow><dt><i class="dot" data-gdot="core"></i><span data-i18n="gear.core">Core</span></dt><dd data-g="core">—</dd></div>
      <div data-gearrow><dt><i class="dot" data-gdot="arms"></i><span data-i18n="gear.arms">Arms</span></dt><dd data-g="arms">—</dd></div>
      <div data-gearrow><dt><i class="dot" data-gdot="legs"></i><span data-i18n="gear.legs">Legs</span></dt><dd data-g="legs">—</dd></div>
      <div data-gearrow><dt><i class="dot" data-gdot="undersuit"></i><span data-i18n="gear.undersuit">Undersuit</span></dt><dd data-g="undersuit">—</dd></div>
      <div data-gearrow><dt><i class="dot" data-gdot="backpack"></i><span data-i18n="gear.backpack">Backpack</span></dt><dd data-g="backpack">—</dd></div>
      <div data-gearrow><dt><i class="dot" data-gdot="hands"></i><span data-i18n="gear.hands">In hands</span></dt><dd data-g="hands">—</dd></div>
      <div data-gearrow><dt><i class="dot" data-gdot="sidearm"></i><span data-i18n="gear.sidearm">Sidearm</span></dt><dd data-g="sidearm">—</dd></div>
      <div data-gearrow><dt><i class="dot" data-gdot="back"></i><span data-i18n="gear.back">On the back</span></dt><dd data-g="back">—</dd></div>
      <div data-gearrow><dt><i class="dot" data-gdot="pens"></i><span data-i18n="gear.pens">Pens</span></dt><dd data-g="pens">—</dd></div>
      <div data-gearrow><dt><i class="dot" data-gdot="ammo"></i><span data-i18n="gear.ammo">Ammo</span></dt><dd data-g="ammo">—</dd></div>
      <div data-gearrow><dt><i class="dot" data-gdot="tools"></i><span data-i18n="gear.tools">Tools</span></dt><dd data-g="tools">—</dd></div>
    </dl>
    <p class="hint" data-gear-none data-i18n="gear.none">The rest of your gear shows here once the game log has it: when you spawn or change gear.</p>
    <p class="hint" data-gear-pockets hidden data-i18n="gear.pockets_note">Pens, grenades and magazines as the game log names them: it does not say when you use one, nor what was already in armour you put on.</p>
  ` };
  const HELMET = { on: ["helmet.on", "on"], hand: ["helmet.hand", "caution"], off: ["helmet.off", ""], none: ["helmet.none", ""] };
  const SLOTS = ["core", "arms", "legs", "undersuit", "backpack", "hands", "sidearm", "back", "tools"];
  const roots = [];

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    roots.push(el);
  }

  function setSlot(el, key, text, state, ctx) {
    for (const g of P.$$(`[data-g="${key}"]`, el)) {
      g.textContent = text || ctx.t("gear.empty");
      g.classList.toggle("none", !text);
    }
    P.setDot(P.$$(`[data-gdot="${key}"]`, el), state);
  }

  function update(V, ctx) {
    const known = P.is1(V.gear_known);
    const noAir = V.sc_breathable !== undefined && !P.is1(V.sc_breathable);
    // on or not: sc_helmet (the bridge combines the log, the oxygen outside and the HELMET key);
    // where it is when it is not on: the log
    const logState = known && HELMET[V.gear_helmet_state] ? V.gear_helmet_state : null;
    const state = V.sc_helmet === undefined ? logState || "none"
      : P.is1(V.sc_helmet) ? "on" : logState === "hand" || logState === "none" ? logState : "off";
    const danger = state !== "on" && noAir;
    const name = known ? String(V.gear_helmet || "") : "";
    for (const el of roots) {
      P.setHidden(el, "[data-gear-none]", known);
      P.setHidden(el, "[data-gear-pockets]", !known);
      P.setHidden(el, "[data-gearrow]", !known);
      for (const g of P.$$('[data-g="helmet"]', el)) g.textContent = name || (state === "none" ? "—" : ctx.t("gear.helmet"));
      for (const g of P.$$('[data-g="helmet_state"]', el)) {
        g.textContent = danger ? ctx.t("helmet.no_air", { state: ctx.t(HELMET[state][0]) }) : ctx.t(HELMET[state][0]);
        g.className = danger ? "warning" : HELMET[state][1];
      }
      P.setDot(P.$$('[data-gdot="helmet"]', el), danger ? "warning" : HELMET[state][1], danger);
      if (!known) continue;

      for (const k of SLOTS) {
        const v = V["gear_" + k] === undefined || V["gear_" + k] === null ? "" : String(V["gear_" + k]);
        setSlot(el, k, v, v ? "on" : "", ctx);
      }
      const med = P.num(V.gear_medpens) || 0, oxy = P.num(V.gear_oxypens) || 0;
      setSlot(el, "pens", [med && ctx.t("gear.medpen", { n: med }), oxy && ctx.t("gear.oxypen", { n: oxy })].filter(Boolean).join(", "),
        med ? "on" : oxy ? "caution" : "", ctx);
      const gren = P.num(V.gear_grenades) || 0, mags = P.num(V.gear_mags) || 0;
      setSlot(el, "ammo", [gren && ctx.t("gear.grenade", { n: gren }), mags && ctx.t("gear.magazine", { n: mags })].filter(Boolean).join(", "),
        gren || mags ? "on" : "", ctx);
    }
  }

  PanelModules.register({ name: "gear", mount, update });
})();
