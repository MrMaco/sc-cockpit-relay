// SC Cockpit Relay panel, module "contract" (Star Citizen 5.0): the tracked contract with its objective
// (the game's emphasis shown bold), the steps and the time left. Shown as soon as the game sends 5.0
// values, with a note when nothing is tracked. With the plugin missions also the blueprints the contract
// can still give you (sc_mission_*); on 4.x, which sends no contract, the block then shows the contract you
// accepted last (Game.log) with only that line.
"use strict";

(() => {
  const P = Panel;
  const MARKUP = { foot: `
    <div class="chead">
      <div>
        <h2 data-c="title"></h2>
        <p class="giver" data-c="giver"></p>
      </div>
      <p class="cleft"><span class="lbl" data-i18n="contract.time_left">Time left</span><b data-c="left"></b></p>
    </div>
    <div class="objective" data-c="objective">
      <span class="lbl" data-c="step">Objective</span>
      <p class="goal" data-c="goal"></p>
    </div>
    <ol class="steps" data-c="steps" aria-hidden="true"></ol>
    <div class="bpline" data-c="bp" hidden>
      <span class="lbl" data-i18n="contract.bp">Blueprints</span>
      <p class="bpcount"><b data-c="bpnew"></b><span data-c="bpchance"></span></p>
      <p class="bpnames" data-c="bpnames"></p>
      <p class="bpgot" data-c="bpgot" hidden></p>
    </div>
    <p class="none" data-c="none" data-i18n="contract.none">No contract tracked. Pick one to track in the mobiGlas contracts app.</p>
  `, vehicle: `
    <div class="chead">
      <div>
        <h2 data-c="title"></h2>
        <p class="giver" data-c="giver"></p>
      </div>
      <p class="cleft"><span class="lbl" data-i18n="contract.time_left">Time left</span><b data-c="left"></b></p>
    </div>
    <div class="objective" data-c="objective">
      <span class="lbl" data-c="step">Objective</span>
      <p class="goal" data-c="goal"></p>
    </div>
    <ol class="steps" data-c="steps" aria-hidden="true"></ol>
    <div class="bpline" data-c="bp" hidden>
      <span class="lbl" data-i18n="contract.bp">Blueprints</span>
      <p class="bpcount"><b data-c="bpnew"></b><span data-c="bpchance"></span></p>
      <p class="bpnames" data-c="bpnames"></p>
      <p class="bpgot" data-c="bpgot" hidden></p>
    </div>
    <p class="none" data-c="none" data-i18n="contract.none">No contract tracked. Pick one to track in the mobiGlas contracts app.</p>
  ` };
  const roots = [];
  let shown = false;
  let ticking = 0;

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    roots.push(el);
    if (!ticking) ticking = setInterval(() => { if (shown) ctx.schedule(); }, 1000);     // the time left
  }

  function render(box, V, title, has50, ctx) {
    const mission = String(V.sc_mission || "");
    const fromLog = !title && !!mission;              // 4.x, or nothing tracked: the contract from Game.log
    const gotNow = Date.now() < gotUntil;             // a blueprint just came in (often right after the contract ended)
    box.hidden = !has50 && !fromLog && !gotNow;
    if (box.hidden) return;
    const shownTitle = title || mission;
    box.classList.toggle("empty", !shownTitle);
    P.$('[data-c="none"]', box).hidden = !!shownTitle || !has50;
    for (const part of P.$$(".chead", box)) part.hidden = !shownTitle;
    for (const part of P.$$(".objective, .steps", box)) part.hidden = !title;
    renderBlueprints(box, V, ctx, !!shownTitle);
    if (!shownTitle) return;
    P.$('[data-c="title"]', box).textContent = shownTitle;
    const giver = title ? V.sc_contract_giver : V.sc_mission_giver;
    P.$('[data-c="giver"]', box).textContent = giver ? ctx.t("contract.for", { giver: String(giver) }) : "";
    if (!title) { P.$('[data-c="left"]', box).parentElement.hidden = true; return; }

    const goal = String(V.sc_contract_goal || "");
    const goalEl = P.$('[data-c="goal"]', box);
    if (goalEl.dataset.raw !== goal || goalEl.dataset.lang !== I18N.lang) {
      goalEl.dataset.lang = I18N.lang;
      const changed = goalEl.dataset.raw !== undefined && goalEl.dataset.raw !== "" && goalEl.dataset.raw !== goal;
      goalEl.dataset.raw = goal;
      P.richText(goalEl, goal || ctx.t("contract.no_objective"));
      if (changed) {                      // a new objective: lit up for a moment
        const obj = P.$('[data-c="objective"]', box);
        obj.classList.remove("new");
        void obj.offsetWidth;
        obj.classList.add("new");
        clearTimeout(obj._new);
        obj._new = setTimeout(() => obj.classList.remove("new"), 3000);
      }
    }

    const done = Math.max(0, P.num(V.sc_contract_done) || 0), total = P.num(V.sc_contract_total) || 0;
    P.$('[data-c="step"]', box).textContent = total ? ctx.t("contract.step", { at: Math.min(done + 1, total), total }) : ctx.t("contract.objective");
    const steps = P.$('[data-c="steps"]', box);
    const want = total > 0 && total <= 24 ? total : 0;
    if (steps.children.length !== want) steps.replaceChildren(...Array.from({ length: want }, () => document.createElement("li")));
    [...steps.children].forEach((li, i) => { li.className = i < done ? "done" : i === done ? "now" : ""; });
    steps.hidden = !want;

    const ends = P.num(V.sc_contract_ends);
    const left = ends ? (ends - Date.now()) / 1000 : null;
    const el = P.$('[data-c="left"]', box);
    el.parentElement.hidden = left === null;
    el.textContent = left === null ? "" : left > 0 ? P.clock(left) : ctx.t("contract.expired");
    el.className = left === null ? "" : left < 60 ? "warning" : left < 300 ? "caution" : "";
  }

  // the blueprints this contract can still give you (plugin missions), and a new one lit up for a moment
  let lastBp = null;
  let gotUntil = 0;
  function renderBlueprints(box, V, ctx, withContract) {
    const line = P.$('[data-c="bp"]', box);
    const all = P.num(V.sc_mission_bp_all) || 0, fresh = P.num(V.sc_mission_bp_new) || 0;
    const known = P.num(V.sc_mission_known) > 0;
    const got = String(V.sc_bp_last || "");
    const gotNow = !!got && Date.now() < gotUntil;
    line.hidden = !(withContract && String(V.sc_mission || "") !== "") && !gotNow;
    if (line.hidden) return;
    for (const part of P.$$(".bpcount, .bpnames", line)) part.hidden = !withContract;
    const count = P.$('[data-c="bpnew"]', line), chance = P.$('[data-c="bpchance"]', line);
    line.classList.toggle("open", known && fresh > 0);
    count.textContent = !known ? ctx.t("contract.bp_unknown") : !all ? ctx.t("contract.bp_none")
      : !fresh ? ctx.t("contract.bp_all_yours", { all }) : ctx.t("contract.bp_new", { n: fresh, all });
    count.classList.toggle("quiet", !known || !fresh);
    chance.textContent = known && fresh ? ctx.t("contract.bp_chance", { p: P.num(V.sc_mission_bp_chance) || 0 }) : "";
    P.$('[data-c="bpnames"]', line).textContent = known && fresh ? String(V.sc_mission_bp_names || "") : "";
    const gotEl = P.$('[data-c="bpgot"]', line);
    gotEl.hidden = !gotNow;
    gotEl.textContent = gotNow ? ctx.t("contract.bp_got", { name: got }) : "";
    line.classList.toggle("got", gotNow);
  }

  function update(V, ctx) {
    const title = String(V.sc_contract_title || "");
    const has50 = !!title || String(V.sc_location || "") !== "" || P.num(V.sc_fps) > 0;
    const got = String(V.sc_bp_last || "");
    if (lastBp !== null && got && got !== lastBp) gotUntil = Date.now() + 8000;    // a new blueprint
    lastBp = got;
    shown = !!title || Date.now() < gotUntil;
    for (const box of roots) render(box, V, title, has50, ctx);
  }

  PanelModules.register({ name: "contract", mount, update });
})();
