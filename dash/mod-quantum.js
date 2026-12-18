// SC Cockpit Relay panel, module "quantum" (plugin details): the quantum drive. Spool and calibration as
// tapes, then the state, where it goes, how far and when you arrive. All from 5.0; LIVE 4.x has only the state.
"use strict";

(() => {
  const P = Panel;
  const MARKUP = { vehicle: `
    <div class="tapes">
      <div class="tape" data-k="qspool"><span class="lbl" data-i18n="qd.spool">Spool</span><span class="bar"><i></i></span><b data-v>—</b></div>
      <div class="tape" data-k="qcalib"><span class="lbl" data-i18n="qd.calib">Calibration</span><span class="bar"><i></i></span><b data-v>—</b></div>
    </div>
    <dl class="facts">
      <div><dt data-i18n="qd.state">State</dt><dd data-f="qd-state">—</dd></div>
      <div><dt data-i18n="veh.destination">Destination</dt><dd data-f="qd-dest">—</dd></div>
      <div><dt data-i18n="qd.distance">Distance</dt><dd data-f="qd-dist">—</dd></div>
      <div><dt data-i18n="veh.arrival">Arrival</dt><dd data-f="qd-eta">—</dd></div>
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
    const spool = seated ? P.num(V.sc_qt_spool) : null, calib = seated ? P.num(V.sc_qt_calib) : null;
    const phase = P.num(V.sc_qt_phase) || 0;
    const dest = seated ? String(V.sc_qt_dest || "") : "";
    const dist = seated ? P.num(V.sc_qt_dist) : null, eta = seated ? P.num(V.sc_qt_eta) : null;
    for (const el of roots) {
      P.setTape(el, "qspool", spool, "");
      P.setTape(el, "qcalib", calib, "");
      P.setFact(el, "qd-state", seated && phase >= 0 && phase <= 4 ? ctx.t(`qt.${phase}`) : "—", phase === 3 ? "caution" : "");
      P.setFact(el, "qd-dest", dest || "—", dest ? "" : "quiet");
      P.setFact(el, "qd-dist", dist !== null && dist > 0 ? P.distance(dist) : "—");
      P.setFact(el, "qd-eta", eta !== null && eta > 0 ? P.clock(eta) : "—");
    }
  }

  PanelModules.register({ name: "quantum", mount, update, needsData: true });
})();
