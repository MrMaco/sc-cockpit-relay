// SC Cockpit Relay panel, module "contract" (Star Citizen 5.0): the tracked contract with its objective
// (the game's emphasis shown bold), the steps and the time left. Shown as soon as the game sends 5.0
// values, with a note when nothing is tracked.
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
    box.hidden = !has50;
    if (!has50) return;
    box.classList.toggle("empty", !title);
    P.$('[data-c="none"]', box).hidden = !!title;
    for (const part of P.$$(".chead, .objective, .steps", box)) part.hidden = !title;
    if (!title) return;
    P.$('[data-c="title"]', box).textContent = title;
    P.$('[data-c="giver"]', box).textContent = V.sc_contract_giver ? ctx.t("contract.for", { giver: String(V.sc_contract_giver) }) : "";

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

  function update(V, ctx) {
    const title = String(V.sc_contract_title || "");
    const has50 = !!title || String(V.sc_location || "") !== "" || P.num(V.sc_fps) > 0;
    shown = !!title;
    for (const box of roots) render(box, V, title, has50, ctx);
  }

  PanelModules.register({ name: "contract", mount, update });
})();
