// SC Cockpit Relay panel, module "compass" (plugin compass): the heading as a tape like the HUD's, with the
// number and the direction above it. The game sends only the heading (sc_heading, 0..359 degrees): no
// pitch, roll or position, so there is no horizon and no bearing to a target. The heading is a planet's:
// in space (sc_heading_on 0) the bridge leaves it empty and the block says why. On foot the game sends
// none at all. With Star Citizen 5.0 the quantum destination and how far it is come under the tape.
"use strict";

(() => {
  const P = Panel;
  const SPAN = 120;              // degrees the tape shows: 60 either side of the heading
  const UNIT = 2;                // svg units per degree
  const WIDTH = SPAN * UNIT;
  const POINTS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
  const roots = [];

  // the scale from -180 to 540 degrees, so any heading has 60 degrees of it on both sides
  function scale() {
    let out = "";
    for (let d = -180; d <= 540; d += 5) {
      const x = d * UNIT, deg = ((d % 360) + 360) % 360;
      const point = deg % 45 === 0, big = deg % 15 === 0;
      out += `<line x1="${x}" x2="${x}" y1="2" y2="${point ? 17 : big ? 13 : 9}"${point ? ' class="cp-pt"' : ""}/>`;
      if (point) out += `<text x="${x}" y="31" class="cp-word${deg % 90 === 0 ? " cp-main" : ""}">${POINTS[deg / 45]}</text>`;
      else if (deg % 30 === 0) out += `<text x="${x}" y="31" class="cp-deg">${deg}</text>`;
    }
    return out;
  }
  const SCALE = scale();

  const MARKUP = { vehicle: `
    <div class="cp">
      <p class="cp-read"><b data-cp-deg>—</b><span class="cp-unit">°</span><span class="cp-dir" data-cp-dir></span></p>
      <svg class="cp-tape" viewBox="0 0 ${WIDTH} 42" aria-hidden="true">
        <line class="cp-line" x1="${WIDTH / 2}" x2="${WIDTH / 2}" y1="0" y2="20"/>
        <g class="cp-scale" data-cp-scale>${SCALE}</g>
        <path class="cp-mark" d="M${WIDTH / 2 - 5} 42H${WIDTH / 2 + 5}L${WIDTH / 2} 35Z"/>
      </svg>
      <p class="cp-dest" data-cp-dest hidden><span data-i18n="cp.to">To</span> <b data-cp-to></b> <small data-cp-far></small></p>
      <p class="cp-none" data-cp-none></p>
    </div>
  ` };

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    roots.push(el);
  }

  function update(V, ctx) {
    const seated = P.is1(V.sc_seated);
    const h = seated ? P.num(V.sc_heading) : null;
    const space = seated && String(V.sc_heading_on) === "0";
    const dest = seated ? String(V.sc_qt_dest || "") : "";
    const far = seated ? P.num(V.sc_qt_dist) : null;
    for (const el of roots) {
      const cp = P.$(".cp", el);
      if (!cp) continue;
      cp.classList.toggle("cp-off", h === null);
      const none = P.$("[data-cp-none]", el);
      none.hidden = h !== null;
      none.textContent = h !== null ? "" : ctx.t(space ? "cp.space" : "cp.none");
      P.$("[data-cp-deg]", el).textContent = h === null ? "—" : String(Math.round(h) % 360).padStart(3, "0");
      P.$("[data-cp-dir]", el).textContent = h === null ? "" : String(V.sc_heading_dir || POINTS[Math.round(h / 45) % 8]);
      const at = h === null ? 0 : ((h % 360) + 360) % 360;
      P.$("[data-cp-scale]", el).setAttribute("transform", `translate(${(WIDTH / 2 - at * UNIT).toFixed(1)} 0)`);
      P.$("[data-cp-dest]", el).hidden = !dest;
      P.$("[data-cp-to]", el).textContent = dest;
      P.$("[data-cp-far]", el).textContent = far !== null && far > 0 ? P.distance(far) : "";
    }
  }

  PanelModules.register({ name: "compass", mount, update, needsData: true });
})();
