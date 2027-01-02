// SC Cockpit Relay panel, module "figure" (on foot; plugin figure): Body status. A figure that lights up with
// the gear you wear (Game.log: helmet, core, arms, legs, backpack, undersuit), its outline in the colour of
// your health (the game sends one health for the whole body), and next to it health, oxygen, temperature,
// radiation and intoxication with the colours the big numbers and the facts use. Health counts against 100:
// an injury lowers its top, and then a line says you are probably injured (the game names no limb or tier).
// The figure's shapes come from your game files where the plugin could make them (GET figure?body=…: the
// body's parts and the armour you wear as silhouettes from the front, asked again when figure_rev changes);
// else, and for the head and the backpack, the block draws its own. The screen picks a man's or a woman's
// figure (dashboard.yaml or the edit mode: - {block: figure, body: female}).
"use strict";

(() => {
  const P = Panel;
  // the block's own figure (front view; the backpack sits behind the shoulders)
  const TORSO = '<path d="M33 42 Q50 37 67 42 L70 58 L66 98 Q50 102 34 98 L30 58 Z"/>';
  const ARM_L = '<rect x="17" y="44" width="11" height="62" rx="5.5" transform="rotate(7 22.5 44)"/>';
  const ARM_R = '<rect x="72" y="44" width="11" height="62" rx="5.5" transform="rotate(-7 77.5 44)"/>';
  const LEG_L = '<rect x="35" y="100" width="13" height="74" rx="6"/>';
  const LEG_R = '<rect x="52" y="100" width="13" height="74" rx="6"/>';
  const TITLE = {                               // a name for each zone (shown when you point at it)
    backpack: '<title data-i18n="gear.backpack">Backpack</title>', undersuit: '<title data-i18n="gear.undersuit">Undersuit</title>',
    core: '<title data-i18n="gear.core">Core</title>', arms: '<title data-i18n="gear.arms">Arms</title>',
    legs: '<title data-i18n="gear.legs">Legs</title>', helmet: '<title data-i18n="gear.helmet">Helmet</title>',
  };
  const DRAWN = { view: "0 0 100 180", inner: `
        <g data-z="backpack" class="fg-pack">${TITLE.backpack}<rect x="30" y="35" width="40" height="62" rx="8"/></g>
        <g data-z="undersuit" class="fg-suit">${TITLE.undersuit}${TORSO}${ARM_L}${ARM_R}${LEG_L}${LEG_R}</g>
        <g data-z="core" class="fg-armour">${TITLE.core}${TORSO}</g>
        <g data-z="arms" class="fg-armour">${TITLE.arms}${ARM_L}${ARM_R}</g>
        <g data-z="legs" class="fg-armour">${TITLE.legs}${LEG_L}${LEG_R}</g>
        <g data-z="helmet" class="fg-head">${TITLE.helmet}<circle cx="50" cy="20" r="13"/></g>` };
  const MARKUP = { foot: `
    <div class="fg">
      <svg class="fg-fig" viewBox="${DRAWN.view}" role="img" aria-label="Body status" data-i18n-attr="aria-label:block.figure" data-fg-fig>${DRAWN.inner}</svg>
      <dl class="facts fg-vals">
        <div><dt data-i18n="foot.health">Health</dt><dd data-f="fg_health">—</dd></div>
        <div><dt data-i18n="foot.oxygen">Oxygen</dt><dd data-f="fg_o2">—</dd></div>
        <div><dt data-i18n="figure.temp">Temperature</dt><dd data-f="fg_temp">—</dd></div>
        <div><dt data-i18n="foot.radiation">Radiation</dt><dd data-f="fg_rad">—</dd></div>
        <div><dt data-i18n="foot.drugs">Drugs</dt><dd data-f="fg_drugs">—</dd></div>
      </dl>
    </div>
    <p class="fg-hurt" data-fg-hurt hidden></p>
    <p class="hint" data-fg-none data-i18n="figure.no_gear">The figure lights up with your gear once the game log has it: when you spawn or change gear.</p>
  ` };
  const ZONES = ["core", "arms", "legs", "undersuit", "backpack"];
  const STATES = ["on", "hand", "off", "none"];
  const PATH_OK = /^[MLZ0-9 .\-]*$/;            // only what the plugin's paths hold (shapes.py)
  const HURT_BELOW = 99.5;                      // the top of health under this: probably injured (as FG04)
  const roots = [];
  let last = null;

  // the figure from the game files: the body's parts; armour you wear over them (its own shape, else the
  // part it covers); the head and the backpack stay the block's own (the game has no head in the body set)
  function gameInner(s) {
    const path = (d) => (typeof d === "string" && d && PATH_OK.test(d) ? `<path fill-rule="evenodd" d="${d}"/>` : "");
    const body = s.body || {}, armour = s.armour || {};
    const parts = (names) => names.map((n) => path(body[n])).join("");
    const own = (slot, names) => (armour[slot] && PATH_OK.test(armour[slot]) ? path(armour[slot]) : parts(names));
    return `
        <g data-z="backpack" class="fg-pack">${TITLE.backpack}<rect x="-190" y="-1600" width="380" height="560" rx="60"/></g>
        <g data-z="undersuit" class="fg-suit">${TITLE.undersuit}${parts(["torso", "arml", "armr", "legl", "legr"])}</g>
        <g data-z="core" class="fg-armour">${TITLE.core}${own("core", ["torso"])}</g>
        <g data-z="arms" class="fg-armour">${TITLE.arms}${own("arms", ["arml", "armr"])}</g>
        <g data-z="legs" class="fg-armour">${TITLE.legs}${own("legs", ["legl", "legr"])}</g>
        <g data-z="helmet" class="fg-head">${TITLE.helmet}${armour.helmet && PATH_OK.test(armour.helmet)
          ? path(armour.helmet) : '<ellipse cx="0" cy="-1700" rx="105" ry="140"/>'}</g>`;
  }

  function draw(r, s) {
    const fig = P.$("[data-fg-fig]", r.el);
    if (!fig) return;
    const game = !!(s && s.body && Object.keys(s.body).length && Array.isArray(s.view) && s.view.length === 4);
    fig.setAttribute("viewBox", game ? s.view.join(" ") : DRAWN.view);
    fig.innerHTML = game ? gameInner(s) : DRAWN.inner;
    fig.toggleAttribute("data-game", game);
    if (fig.parentNode) fig.parentNode.toggleAttribute("data-game", game);
    I18N.apply(fig);
    if (last) apply(r.el, last);
  }

  // ask the plugin for the shapes when they changed (figure_rev) or the screen wants the other figure
  function ask(r, V) {
    const body = r.el.dataset.body === "female" ? "female" : "male";
    const rev = V.figure_rev === undefined || V.figure_rev === null ? "" : String(V.figure_rev);
    if (r.asking || (r.done && r.rev === rev && r.body === body)) return;
    r.asking = true;
    r.rev = rev;
    r.body = body;
    fetch(`figure?body=${body}`)
      .then((res) => (res.ok ? res.json() : null))
      .catch(() => null)
      .then((s) => {
        r.asking = false;
        r.done = true;
        draw(r, s);
      });
  }

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    if (P.$("[data-fg-fig]", el)) roots.push({ el, rev: null, body: null, asking: false, done: false });
  }

  // on, hand, off or none: the gear block's rule (dash/mod-gear.js), so both say the same
  function helmetState(V, known) {
    const logState = known && STATES.indexOf(V.gear_helmet_state) >= 0 ? V.gear_helmet_state : null;
    if (V.sc_helmet === undefined) return logState || "none";
    if (P.is1(V.sc_helmet)) return "on";
    return logState === "hand" || logState === "none" ? logState : "off";
  }

  function apply(el, V) {
    const known = P.is1(V.gear_known);
    const noAir = V.sc_breathable !== undefined && !P.is1(V.sc_breathable);
    const helmet = helmetState(V, known);
    const danger = helmet !== "on" && noAir;
    const health = P.health100(V);                              // against 100: an injury shows
    const o2 = P.num(V.sc_o2), temp = P.num(V.sc_suit_temp);
    const rad = P.num(V.sc_rad_level) || 0, radRate = P.num(V.sc_radiation);
    const drugs = P.num(V.sc_drugs_level) || 0, drugPct = P.num(V.sc_drugs);
    const levelOf = (n) => (n === 2 ? "warning" : n === 1 ? "caution" : "");
    const fig = P.$("[data-fg-fig]", el);
    if (!fig) return;
    fig.setAttribute("data-h", P.level(health, 50, 25) || "ok");
    for (const z of ZONES) {
      const g = P.$(`[data-z="${z}"]`, fig);
      const v = V["gear_" + z];
      if (g) g.setAttribute("data-s", known && v !== undefined && v !== null && String(v) !== "" ? "on" : "");
    }
    const head = P.$('[data-z="helmet"]', fig);
    if (head) {
      head.setAttribute("data-s", danger ? "warning" : helmet === "on" ? "on" : helmet === "hand" ? "caution" : "");
      if (danger) head.setAttribute("data-blink", "");
      else head.removeAttribute("data-blink");
    }
    P.setHidden(el, "[data-fg-none]", known);
    // an injury lowers the top of your health (5.0): the game says no more (no limb, no tier), so "probably"
    const top = P.num(V.sc_health_max);
    const hurt = P.$("[data-fg-hurt]", el);
    if (hurt) {
      hurt.hidden = !(top !== null && top > 0 && top < HURT_BELOW);
      if (!hurt.hidden) hurt.textContent = I18N.t("figure.hurt", { max: P.nf.f0.format(top), drop: P.nf.f0.format(Math.round(100 - top)) });
    }

    P.setFact(el, "fg_health", health === null ? "—" : P.pct(health), P.level(health, 50, 25));
    P.setFact(el, "fg_o2", o2 === null ? "—" : P.pct(o2), P.level(o2, 35, 15));
    P.setFact(el, "fg_temp", temp === null ? "—" : `${P.nf.f1.format(temp)}\u00a0°C`,
      temp === null ? "" : temp < 34 || temp > 39.5 ? "warning" : temp < 35 || temp > 38 ? "caution" : "");
    P.setFact(el, "fg_rad", radRate === null ? "—" : `${P.nf.f3.format(radRate)}\u00a0REM/s`, levelOf(rad));
    P.setFact(el, "fg_drugs", drugPct === null ? "—" : P.pct(drugPct), levelOf(drugs));
  }

  function update(V) {
    last = V;
    for (const r of roots) {
      ask(r, V);
      apply(r.el, V);
    }
  }

  PanelModules.register({ name: "figure", mount, update });
})();
