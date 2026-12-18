// SC Cockpit Relay panel, module "facts": short facts with a light or a state. On foot: radiation and
// drugs. In a vehicle: quantum (its phase, the destination and the arrival from 5.0), caution and the
// speed limiter. Both: your balance (5.0).
"use strict";

(() => {
  const P = Panel;
  const MARKUP = { foot: `
    <div><dt><i class="dot" data-fdot="rad"></i><span data-i18n="foot.radiation">Radiation</span></dt><dd data-f="rad">—</dd></div>
    <div><dt><i class="dot" data-fdot="drugs"></i><span data-i18n="foot.drugs">Drugs</span></dt><dd data-f="drugs">—</dd></div>
    <div data-uec hidden><dt data-i18n="facts.uec">Balance</dt><dd data-f="uec">—</dd></div>
  `, vehicle: `
    <div data-only="ship"><dt data-i18n="veh.quantum">Quantum</dt><dd data-f="qt">—</dd></div>
    <div data-qtdest hidden><dt data-i18n="veh.destination">Destination</dt><dd data-f="qtdest">—</dd></div>
    <div data-qteta hidden><dt data-i18n="veh.arrival">Arrival</dt><dd data-f="qteta">—</dd></div>
    <div><dt data-i18n="veh.caution">Caution</dt><dd data-f="caution">—</dd></div>
    <div data-only="ship"><dt data-i18n="veh.limiter">Speed limiter</dt><dd data-f="limiter">—</dd></div>
    <div data-uec hidden><dt data-i18n="facts.uec">Balance</dt><dd data-f="uec">—</dd></div>
  ` };
  const roots = [];

  function mount(el, ctx) {
    const view = ctx.view(el);
    el.innerHTML = MARKUP[view] || "";
    I18N.apply(el);
    roots.push({ el, view });
  }

  function foot(el, V) {
    const rad = P.num(V.sc_rad_level) || 0;
    P.setDot(P.$$('[data-fdot="rad"]', el), rad === 2 ? "warning" : rad === 1 ? "caution" : "quiet", rad === 2);
    const drugs = P.num(V.sc_drugs_level) || 0;
    P.setDot(P.$$('[data-fdot="drugs"]', el), drugs === 2 ? "warning" : drugs === 1 ? "caution" : "quiet");
    const radRate = P.num(V.sc_radiation);
    P.setFact(el, "rad", radRate === null ? "—" : `${P.nf.f3.format(radRate)} REM/s`, rad === 2 ? "warning" : rad === 1 ? "caution" : "");
    const drugPct = P.num(V.sc_drugs);
    P.setFact(el, "drugs", drugPct === null ? "—" : P.pct(drugPct), drugs === 2 ? "warning" : drugs === 1 ? "caution" : "");
  }

  function vehicle(el, V, ctx) {
    const seated = P.is1(V.sc_seated);
    const phase = P.num(V.sc_qt_phase) || 0;
    const qtText = phase >= 0 && phase <= 4 ? ctx.t(`qt.${phase}`) : "—";
    P.setFact(el, "qt", seated ? qtText : "—", phase === 3 ? "caution" : "");
    const cl = P.num(V.sc_caution_level) || 0;
    P.setFact(el, "caution", !seated ? "—" : cl ? String(V.sc_caution_text || "?") : ctx.t("veh.none"), cl === 2 ? "warning" : cl === 1 ? "caution" : "");
    P.setFact(el, "limiter", !seated ? "—" : ctx.t(P.is1(V.sc_speed_limiter) ? (P.is1(V.sc_at_limit) ? "veh.at_limit" : "veh.on") : "veh.off"));

    // quantum: destination, distance, arrival (5.0)
    const dest = seated ? String(V.sc_qt_dest || "") : "";
    P.setHidden(el, "[data-qtdest]", !dest);
    P.setFact(el, "qtdest", dest || "—");
    const eta = P.num(V.sc_qt_eta), dist = P.num(V.sc_qt_dist);
    const showEta = seated && ((eta !== null && eta > 0) || (dist !== null && dist > 0));
    P.setHidden(el, "[data-qteta]", !showEta);
    P.setFact(el, "qteta", [eta > 0 ? P.clock(eta) : "", dist > 0 ? P.distance(dist) : ""].filter(Boolean).join(", ") || "—");
  }

  function update(V, ctx) {
    const uec = P.num(V.sc_uec);
    for (const r of roots) {
      if (r.view === "foot") foot(r.el, V);
      else vehicle(r.el, V, ctx);
      P.setHidden(r.el, "[data-uec]", uec === null);
      P.setFact(r.el, "uec", uec === null ? "—" : `${P.nf.f0.format(uec)} aUEC`);
    }
  }

  PanelModules.register({ name: "facts", mount, update, needsData: true });
})();
