// SC Cockpit Relay panel, module "surroundings" (plugin details): outside, around you: the temperature, the
// gravity, the pressure, whether you can breathe, and in a vehicle the density of the atmosphere.
"use strict";

(() => {
  const P = Panel;
  const ROWS = `
      <div><dt><i class="dot" data-sdot="air"></i><span data-i18n="su.air">Air</span></dt><dd data-f="su-air">—</dd></div>
      <div><dt data-i18n="su.temp">Temperature</dt><dd data-f="su-temp">—</dd></div>
      <div><dt data-i18n="su.gravity">Gravity</dt><dd data-f="su-gravity">—</dd></div>
      <div><dt data-i18n="su.pressure">Pressure</dt><dd data-f="su-pressure">—</dd></div>`;
  const MARKUP = {
    foot: `<dl class="facts">${ROWS}</dl>`,
    vehicle: `<dl class="facts">${ROWS}
      <div data-atmo><dt data-i18n="su.atmo">Atmosphere</dt><dd data-f="su-atmo">—</dd></div></dl>`,
  };
  const roots = [];

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    roots.push(el);
  }

  // one decimal, without "-0.0" for a value just under nothing
  const f1 = (n) => P.nf.f1.format(Math.round(n * 10) / 10 || 0);

  function update(V, ctx) {
    const known = V.sc_breathable !== undefined && V.sc_breathable !== "";
    const air = P.is1(V.sc_breathable);
    const temp = P.num(V.sc_ext_temp), g = P.num(V.sc_gravity), pressure = P.num(V.sc_pressure), atmo = P.num(V.sc_atmo);
    const hot = temp !== null && (temp > 45 || temp < -25);
    for (const el of roots) {
      P.setDot(P.$$('[data-sdot="air"]', el), !known ? "quiet" : air ? "on" : "caution");
      P.setFact(el, "su-air", !known ? "—" : ctx.t(air ? "su.breathable" : "su.not_breathable"), known && !air ? "caution" : "");
      P.setFact(el, "su-temp", temp === null ? "—" : `${f1(temp)} °C`, hot ? "caution" : "");
      P.setFact(el, "su-gravity", g === null ? "—" : `${f1(g)} g`);
      P.setFact(el, "su-pressure", pressure === null ? "—" : `${f1(pressure)} atm`);
      P.setFact(el, "su-atmo", atmo === null ? "—" : atmo < 0.001 ? ctx.t("su.vacuum") : `${P.nf.f3.format(atmo)} kg/m³`);
    }
  }

  PanelModules.register({ name: "surroundings", mount, update, needsData: true });
})();
