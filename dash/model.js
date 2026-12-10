// SC Cockpit Relay panel: a wireframe of the vehicle with its shields, drawn on a canvas.
//
// The shape is the ship's own model (served by the bridge as a light set of edges, see bridge/models.py):
// a file in models/, or the game's own model after python -m bridge.scdata; otherwise a generic shape
// for the kind of vehicle. The shield is a
// ring around it in four faces (front, right, back, left) coloured by strength; the hull lines turn
// amber or red with the hull state and flash on a hull hit. It is seen from behind (left is left, as
// from the pilot's seat) and sways a little; drag to turn it, double-tap to go back.
// A game model comes with its parts in groups (bridge/scgeom.py), and the drawing shows what the ship does:
// the landing gear out, in (gone) or moving (blinking); the VTOL thrusters lit when VTOL is on; the main
// thrusters glowing with an exhaust on boost; the hull in the NAV colour with a glow in NAV, more glow and
// streaks going by in a quantum jump, the shield ring only in SCM. Small flags over the drawing name the
// mode and say decoupled, cruise, boost, VTOL and gear. When the game moves parts of the hull for landing
// or VTOL (wings that fold up, a hull that opens, legs that unfold, a ship that stands on its tail), the
// model comes in those poses too ('poses': landed, vtol), and the drawing takes the one that fits.
// ShipModel.onShape(cb) shares the ship's own model (or null for a generic one) with the shields block,
// which draws it from above between its four shield faces (dash.js).
"use strict";

const ShipModel = (() => {
  // ---------------------------------------------------------------- generic shapes
  // Model space: x to the right, y forward (nose), z up. Every shape is scaled to fit a unit sphere.
  function loft(stations, ring) {
    // stations: [y, halfWidth, halfHeight, zOffset]; ring: unit cross-section points [x, z]
    const e = [];
    const pts = stations.map(([y, w, h, dz]) => ring.map(([x, z]) => [x * w, y, z * h + (dz || 0)]));
    for (const p of pts) for (let i = 0; i < p.length; i++) e.push([p[i], p[(i + 1) % p.length]]);
    for (let s = 1; s < pts.length; s++) for (let i = 0; i < ring.length; i++) e.push([pts[s - 1][i], pts[s][i]]);
    return e;
  }

  function polygon(n, rx = 1, rz = 1) {
    return Array.from({ length: n }, (_, i) => {
      const a = (i / n) * Math.PI * 2 + Math.PI / n;
      return [Math.cos(a) * rx, Math.sin(a) * rz];
    });
  }

  function cylinder(center, axis, r, len, n = 12) {
    // axis "x" or "y"; two rings and n/2 lines between them
    const e = [];
    const ring = (off) => Array.from({ length: n }, (_, i) => {
      const a = (i / n) * Math.PI * 2;
      const u = Math.cos(a) * r, v = Math.sin(a) * r;
      return axis === "x" ? [center[0] + off, center[1] + u, center[2] + v]
        : [center[0] + u, center[1] + off, center[2] + v];
    });
    const a = ring(-len / 2), b = ring(len / 2);
    for (let i = 0; i < n; i++) {
      e.push([a[i], a[(i + 1) % n]], [b[i], b[(i + 1) % n]]);
      if (i % 2 === 0) e.push([a[i], b[i]]);
    }
    return e;
  }

  function box(x0, x1, y0, y1, z0, z1) {
    const c = [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0], [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]];
    return [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]]
      .map(([a, b]) => [c[a], c[b]]);
  }

  function plate(outline, z0, z1) {
    // a flat part (wing, fin) from a 2D outline in the x/y plane with a thickness
    const e = [];
    const lo = outline.map(([x, y]) => [x, y, z0]), hi = outline.map(([x, y]) => [x, y, z1]);
    for (let i = 0; i < outline.length; i++) {
      const j = (i + 1) % outline.length;
      e.push([lo[i], lo[j]], [hi[i], hi[j]], [lo[i], hi[i]]);
    }
    return e;
  }

  const mirror = (edges) => edges.map(([a, b]) => [[-a[0], a[1], a[2]], [-b[0], b[1], b[2]]]);

  function ship() {
    const oct = polygon(8);
    const e = loft([[-1, 0.2, 0.13], [-0.75, 0.27, 0.17], [-0.25, 0.3, 0.19], [0.25, 0.24, 0.16],
      [0.65, 0.13, 0.09], [0.95, 0.03, 0.02]], oct);
    // canopy
    e.push(...loft([[0.05, 0.1, 0.05, 0.16], [0.25, 0.11, 0.07, 0.15], [0.45, 0.07, 0.04, 0.11]], polygon(6, 1, 1)));
    // wings and a fin
    const wing = plate([[0.27, 0.05], [0.92, -0.42], [0.92, -0.62], [0.27, -0.6]], -0.05, -0.01);
    e.push(...wing, ...mirror(wing));
    const fin = [[0, -0.5, 0.15], [0, -0.96, 0.13], [0, -0.98, 0.42], [0, -0.84, 0.42]];
    for (let i = 0; i < fin.length; i++) e.push([fin[i], fin[(i + 1) % fin.length]]);
    // engines
    for (const x of [-0.13, 0.13]) e.push(...cylinder([x, -0.98, 0], "y", 0.09, 0.22, 10));
    return e;
  }

  function ground() {
    const e = [];
    e.push(...box(-0.42, 0.42, -0.85, 0.85, -0.05, 0.25));
    // cab: a box with a sloped front
    const cab = [[-0.36, -0.45, 0.25], [0.36, -0.45, 0.25], [0.36, 0.35, 0.25], [-0.36, 0.35, 0.25],
      [-0.33, -0.35, 0.58], [0.33, -0.35, 0.58], [0.33, 0.05, 0.58], [-0.33, 0.05, 0.58]];
    for (const [a, b] of [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]]) {
      e.push([cab[a], cab[b]]);
    }
    for (const x of [-0.52, 0.52]) for (const y of [-0.55, 0.55]) e.push(...cylinder([x, y, -0.08], "x", 0.24, 0.2, 14));
    return e;
  }

  function gravlev() {
    const e = loft([[-0.95, 0.06, 0.06, 0.1], [-0.5, 0.13, 0.1, 0.12], [0.1, 0.15, 0.12, 0.14],
      [0.6, 0.1, 0.09, 0.12], [0.95, 0.03, 0.03, 0.08]], polygon(6));
    e.push(...cylinder([0, 0.55, -0.08], "y", 0.12, 0.4, 12), ...cylinder([0, -0.55, -0.08], "y", 0.12, 0.4, 12));
    e.push([[-0.3, 0.35, 0.32], [0.3, 0.35, 0.32]], [[0, 0.3, 0.2], [0, 0.35, 0.32]]);
    return e;
  }

  function boat() {
    const hull = [[-1, 0.3], [-0.95, 0], [0, -0.35], [0.95, 0], [1, 0.3]];
    const e = [];
    const st = [[-0.95, 0.42, 0.85], [-0.4, 0.45, 1], [0.3, 0.4, 0.9], [0.75, 0.22, 0.6], [0.98, 0.02, 0.3]];
    const pts = st.map(([y, w, h]) => hull.map(([x, z]) => [x * w, y, z * h]));
    for (const p of pts) for (let i = 0; i < p.length - 1; i++) e.push([p[i], p[i + 1]]);
    for (let s = 1; s < pts.length; s++) for (let i = 0; i < hull.length; i++) e.push([pts[s - 1][i], pts[s][i]]);
    e.push([pts[0][0], pts[0][4]]);
    e.push(...box(-0.25, 0.25, -0.5, 0.05, 0.27, 0.55));
    return e;
  }

  const GENERIC = { ship, ground, gravlev, boat };

  function pack(edges) {
    const out = new Float32Array(edges.length * 6);
    let r = 0;
    edges.forEach(([a, b], i) => {
      out.set([a[0], a[1], a[2], b[0], b[1], b[2]], i * 6);
      r = Math.max(r, Math.hypot(...a), Math.hypot(...b));
    });
    if (r > 0) for (let i = 0; i < out.length; i++) out[i] /= r;
    return out;
  }

  // ---------------------------------------------------------------- state
  // groups of parts that are always there (the gear and the legs come and go)
  const ALWAYS = ["body", "weapons", "mav", "main", "vtol"];
  let canvas = null, ctx = null, nameEl = null, hintEl = null, flagsEl = null;
  let edges = null, bounds = [1, 1, 0.4];
  let parts = {};               // group -> its edges, like edges (game models only)
  let nozzles = {};             // group -> [[x, y, z, r]]: where the exhaust comes out (main: back, vtol: down)
  let poses = {};               // name (landed, vtol) -> {f, parts, nozzles}: the same ship in another pose
  let kind = "", shipClass = "", loading = "";
  const own = new Map();        // class -> {f, label, hint} of its own model, once loaded
  const listeners = [];
  let shared = null;            // the own model's edges that the listeners have, or null
  let V = {};
  const HOME = [0.42, 0.38];          // from behind, a little to the left and above
  let [yaw, pitch] = HOME;
  let baseYaw = yaw, swayT = 0;
  let drag = null, idleSince = -1e9, lastFrame = 0, lastTap = 0;
  let hitUntil = 0, hullHitUntil = 0, prevHit = "0", prevHullHit = "0";
  const reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;

  function css(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || "#ccc";
  }

  const tr = (key, english) => (window.I18N ? I18N.t(key) : english);     // dash/i18n.js
  let caption = ["", ""];                    // name and hint as keys or text, to translate them again

  function showCaption() {
    const [label, hint] = caption.map((c) => (c && c.k ? tr(c.k, c.en) : c || ""));
    if (nameEl) nameEl.textContent = label;
    if (hintEl) hintEl.textContent = hint;
  }

  function relabel() {
    showCaption();
    showFlags();
  }

  function setShape(packed, label, hint, own = null) {
    edges = packed;
    parts = (own && own.parts) || {};
    nozzles = (own && own.nozzles) || {};
    poses = (own && own.poses) || {};
    let mx = 0, my = 0, mz = 0;
    for (const f of [edges, ...ALWAYS.map((g) => parts[g]).filter(Boolean)]) {
      for (let i = 0; i < f.length; i += 3) {
        mx = Math.max(mx, Math.abs(f[i]));
        my = Math.max(my, Math.abs(f[i + 1]));
        mz = Math.max(mz, Math.abs(f[i + 2]));
      }
    }
    bounds = [mx || 0.5, my || 1, mz || 0.3];
    caption = [label, hint];
    showCaption();
  }

  function share(f) {
    if (f === shared) return;
    shared = f;
    for (const cb of listeners) cb(f);
  }

  function onShape(cb) {
    listeners.push(cb);
    cb(shared);
  }

  function generic(k) {
    const make = GENERIC[k] || GENERIC.ship;
    setShape(pack(make()), shipClass ? shipClass.replace(/_/g, " ") : { k: "model.none", en: "No vehicle" },
      shipClass ? { k: "model.hint",
        en: "Generic shape. The game's own: python -m bridge.scdata; your own model: models/README.md" } : "");
    share(null);
  }

  function useOwn(m) {
    setShape(m.f, m.label, m.hint, m);
    share(m.plan);
  }

  function joined(list) {
    const out = new Float32Array(list.reduce((n, f) => n + f.length, 0));
    let at = 0;
    for (const f of list) {
      out.set(f, at);
      at += f.length;
    }
    return out;
  }

  async function loadOwn(cls) {
    loading = cls;
    try {
      const r = await fetch(`model?ship=${encodeURIComponent(cls)}`);
      if (loading !== cls) return;
      if (r.status === 404) return;                    // none: asked again when you take that seat again
      if (!r.ok) throw new Error(`error ${r.status}`);
      const d = await r.json();
      if (loading !== cls) return;
      const scaled = (list) => {
        const f = new Float32Array(list.length);
        for (let i = 0; i < f.length; i++) f[i] = list[i] / 1000;
        return f;
      };
      const unpack = (p) => {
        const parts = {}, nozzles = {};
        for (const [g, list] of Object.entries(p.parts || {})) if (Array.isArray(list) && list.length) parts[g] = scaled(list);
        for (const [g, list] of Object.entries(p.nozzles || {})) {
          if (Array.isArray(list)) nozzles[g] = list.filter((n) => Array.isArray(n) && n.length === 4).map((n) => n.map((v) => v / 1000));
        }
        return { f: scaled(p.edges), parts, nozzles };
      };
      const { f, parts, nozzles } = unpack(d);
      const poses = {};
      for (const [name, p] of Object.entries(d.poses || {})) {
        if (p && Array.isArray(p.edges) && p.edges.length) poses[name] = unpack(p);
      }
      const m = { f, parts, nozzles, poses, label: d.name || cls.replace(/_/g, " "),
        plan: joined([f, ...ALWAYS.filter((g) => parts[g]).map((g) => parts[g])]),
        hint: d.source === "game" ? { k: "model.game", en: "Shape from your game files" } : `Own model: ${d.file}` };
      own.set(cls, m);
      if (shipClass === cls) useOwn(m);
    } catch (_err) {
      // keep the generic shape; try again when the ship changes
    } finally {
      if (loading === cls) loading = "";
    }
  }

  function update(values) {
    V = values;
    const seated = String(V.sc_seated) === "1";
    const cls = seated ? String(V.sc_ship || "") : "";
    const k = seated ? String(V.sc_vehicle_type || "ship").replace("spaceship", "ship") : "ship";
    if (cls !== shipClass || k !== kind || !edges) {
      shipClass = cls;
      kind = k;
      const known = own.get(cls);
      if (known) useOwn(known);
      else {
        generic(k);
        if (cls && loading !== cls) loadOwn(cls);
      }
    }
    const now = performance.now();
    const hit = String(V.sc_hit || "0"), hullHit = String(V.sc_hit_hull || "0");
    if (hit === "1" && prevHit !== "1") hitUntil = now + 450;
    if (hullHit === "1" && prevHullHit !== "1") hullHitUntil = now + 600;
    prevHit = hit;
    prevHullHit = hullHit;
    showFlags();
  }

  // ---------------------------------------------------------------- what the ship does
  function flight() {
    const state = (v) => (v === undefined || v === null || v === "" ? null : Number(v));
    const phase = num(V.sc_qt_phase) || 0;
    const master = String(V.sc_master_mode || "");
    const mode = phase === 4 || String(V.sc_qt_travel) === "1" ? "quantum"
      : master === "NAV" ? "nav" : master === "STEALTH" ? "stealth" : master === "SCM" ? "scm" : "";
    let gear = state(V.sc_gear);
    if (gear === null) gear = String(V.sc_landed) === "1" ? 1 : 0;     // not reported: out when landed
    return {
      ship: String(V.sc_seated) === "1" && kind === "ship",
      mode, master, spool: phase === 1, gear, vtol: state(V.sc_vtol),
      boost: String(V.sc_boost_engaged) === "1",
      cruise: String(V.sc_cruise) === "1",
      decoupled: V.sc_coupled !== undefined && V.sc_coupled !== "" && String(V.sc_coupled) !== "1",
    };
  }

  function showFlags() {
    if (!flagsEl) return;
    const F = flight();
    const set = (name, show, state = "", text = null) => {
      const el = flagsEl.querySelector(`[data-flight-flag="${name}"]`);
      if (!el) return;
      el.hidden = !(F.ship && show);
      if (el.dataset.state !== state) el.dataset.state = state;
      if (text !== null && el.textContent !== text) el.textContent = text;
    };
    set("mode", !!F.mode, F.spool ? "spool" : F.mode,
      F.mode === "quantum" ? tr("model.quantum", "Quantum") : F.master);
    set("decoupled", F.decoupled);
    set("cruise", F.cruise);
    set("boost", F.boost);
    set("vtol", F.vtol === 1 || F.vtol === 2, F.vtol === 2 ? "moving" : "");
    set("gear", F.gear === 1 || F.gear === 2, F.gear === 2 ? "moving" : "");
  }

  // the pose to draw: landed while the gear is out or moving, VTOL while that is on, else in flight
  function pose(F) {
    if ((F.gear === 1 || F.gear === 2) && poses.landed) return poses.landed;
    if ((F.vtol === 1 || F.vtol === 2) && poses.vtol) return poses.vtol;
    return { f: edges, parts, nozzles };
  }

  // ---------------------------------------------------------------- drawing
  function level(v) {
    if (v === null) return "off";
    return v < 15 ? "warning" : v < 40 ? "caution" : "on";
  }

  function num(v) {
    if (v === "" || v === null || v === undefined) return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }

  function frame(t) {
    requestAnimationFrame(frame);
    if (!canvas || !edges || canvas.offsetParent === null || document.hidden) return;
    if (t - lastFrame < 33) return;             // about 30 frames a second is plenty
    const dt = Math.min(0.1, (t - lastFrame) / 1000);
    lastFrame = t;
    if (!drag && !reduce && t - idleSince > 3000) {
      swayT += dt;
      const ease = Math.min(1, swayT / 3);
      yaw = baseYaw + Math.sin(swayT * 0.4) * 0.32 * ease;
    }

    const dpr = window.devicePixelRatio || 1;
    const w = Math.round(canvas.clientWidth * dpr), h = Math.round(canvas.clientHeight * dpr);
    if (!w || !h) return;
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    ctx.clearRect(0, 0, w, h);

    const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    const scale = Math.min(w, h) * 0.4;
    const ox = w / 2, oy = h / 2;
    const D = 4.2;
    const project = (x, y, z) => {
      const x1 = x * cy - y * sy, y1 = x * sy + y * cy;        // turn around the up axis
      const y2 = y1 * cp - z * sp, z2 = y1 * sp + z * cp;      // tilt towards the viewer
      const f = D / (D + y2);
      return [ox + x1 * scale * f, oy - z2 * scale * f, y2];
    };

    // shield ring in four faces, behind and in front of the hull: in SCM (not in NAV or a quantum jump)
    const F = flight();
    const hasShield = String(V.sc_has_shields) === "1" && String(V.sc_seated) === "1"
      && F.mode !== "nav" && F.mode !== "quantum";
    const faces = [["front", Math.PI / 2], ["left", Math.PI], ["back", -Math.PI / 2], ["right", 0]];
    const colors = { on: css("--on"), caution: css("--caution"), warning: css("--warning"), off: css("--line"),
      nav: css("--nav"), boost: css("--boost") };
    const flash = t < hitUntil;
    const ra = bounds[0] * 1.2 + 0.1, rb = bounds[1] * 1.08 + 0.1;
    const ring = (from, to, z, k) => {
      const pts = [];
      for (let i = 0; i <= 18; i++) {
        const a = from + ((to - from) * i) / 18;
        pts.push(project(Math.cos(a) * ra * k, Math.sin(a) * rb * k, z));
      }
      return pts;
    };
    const drawFaces = (front) => {
      if (!hasShield) return;
      for (const [face, mid] of faces) {
        const v = num(V["sc_shield_" + face]);
        const lv = level(v);
        for (const [z, k, wdt] of [[0, 1, 3], [bounds[2] * 0.7, 0.82, 1.5], [-bounds[2] * 0.7, 0.82, 1.5]]) {
          const pts = ring(mid - Math.PI / 4 + 0.06, mid + Math.PI / 4 - 0.06, z, k);
          const depth = pts[9][2];
          if ((depth < 0) !== front) continue;
          ctx.beginPath();
          pts.forEach(([px, py], i) => (i ? ctx.lineTo(px, py) : ctx.moveTo(px, py)));
          ctx.strokeStyle = flash ? "#ffffff" : colors[lv];
          ctx.globalAlpha = (lv === "off" ? 0.35 : front ? 0.95 : 0.4) * (k < 1 ? 0.6 : 1);
          ctx.lineWidth = wdt * dpr;
          ctx.setLineDash(lv === "off" ? [4 * dpr, 6 * dpr] : []);
          ctx.stroke();
        }
      }
      ctx.setLineDash([]);
      ctx.globalAlpha = 1;
    };
    if (F.mode === "quantum" && !reduce) streaks(t, project, colors.nav, dpr);
    drawFaces(false);

    // hull and parts: near edges bright, far edges dim; in NAV the NAV colour with a halo, more of it
    // in a quantum jump, pulsing while the quantum drive spools
    const hullState = num(V.sc_hull_state) || 0;
    const modeColor = F.mode === "nav" || F.mode === "quantum" ? colors.nav : css("--engrave");
    const hullColor = t < hullHitUntil ? colors.warning : hullState >= 2 ? colors.warning
      : hullState === 1 ? colors.caution : modeColor;
    const wave = reduce ? 0.5 : 0.5 + 0.5 * Math.sin((t / 1000) * Math.PI * 1.6);
    const halo = F.mode === "quantum" ? [6, 0.8] : F.spool ? [3 + 3 * wave, 0.2 + 0.5 * wave]
      : F.mode === "nav" ? [3, 0.3] : [0, 0];
    const blink = reduce || Math.floor(t / 380) % 2 === 0;
    const S = pose(F), P = S.parts, N = S.nozzles;
    const vtolGroup = P.vtol ? "vtol" : "main";             // no VTOL thrusters of their own: the main ones turn
    const vtolOn = F.vtol === 1 || (F.vtol === 2 && blink);
    const lit = {};                                          // group -> its colour while it works
    if (vtolOn) lit[vtolGroup] = colors.on;
    if (F.boost) lit.main = colors.boost;
    const stroke = (list, color, alpha, [width, strength]) => {
      const near = new Path2D(), far = new Path2D();
      for (const f of list) trace(f, project, near, far);
      ctx.strokeStyle = color;
      if (strength > 0) {
        ctx.lineWidth = width * dpr;
        ctx.globalAlpha = 0.22 * strength * alpha;
        ctx.stroke(near);
      }
      ctx.lineWidth = Math.max(1, dpr);
      ctx.globalAlpha = 0.3 * alpha;
      ctx.stroke(far);
      ctx.globalAlpha = 0.95 * alpha;
      ctx.stroke(near);
      ctx.globalAlpha = 1;
    };
    stroke([S.f, ...ALWAYS.filter((g) => P[g] && !lit[g]).map((g) => P[g])], hullColor, 1, halo);
    // the landing gear: out, moving (blinking) or in (gone; legs that stay outside the hull stay, faint)
    const gearAlpha = F.gear === 1 ? 1 : F.gear === 2 ? (blink ? 1 : 0.25) : 0;
    if (P.gear && gearAlpha) stroke([P.gear], hullColor, gearAlpha, halo);
    if (P.legs) stroke([P.legs], hullColor, Math.max(gearAlpha, 0.3), halo);
    // thrusters at work, and their exhaust
    for (const [g, color] of Object.entries(lit)) if (P[g]) stroke([P[g]], color, 1, [5, 1]);
    if (F.boost) plumes(N.main, "back", colors.boost, t, project, dpr);
    if (vtolOn && P.vtol) plumes(N.vtol, "down", colors.on, t, project, dpr);

    drawFaces(true);

    // shield values next to their face
    if (hasShield) {
      ctx.font = `700 ${Math.round(13 * dpr)}px ${css("--sans")}`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      for (const [face, mid] of faces) {
        const v = num(V["sc_shield_" + face]);
        const [px, py] = project(Math.cos(mid) * ra * 1.18, Math.sin(mid) * rb * 1.14, 0);
        ctx.fillStyle = colors[level(v)];
        ctx.fillText(v === null ? "—" : `${Math.round(v)}%`, px, py);
      }
    }
  }

  function trace(f, project, near, far) {
    for (let i = 0; i < f.length; i += 6) {
      const a = project(f[i], f[i + 1], f[i + 2]);
      const b = project(f[i + 3], f[i + 4], f[i + 5]);
      const path = a[2] + b[2] < 0 ? near : far;
      path.moveTo(a[0], a[1]);
      path.lineTo(b[0], b[1]);
    }
  }

  // exhaust: a flickering cone out of each nozzle ([x, y, z, r]), to the back or down
  function plumes(list, dir, color, t, project, dpr) {
    if (!list || !list.length) return;
    const path = new Path2D();
    list.forEach(([x, y, z, r0], i) => {
      const r = Math.max(r0, 0.012) * 0.8;
      const flicker = reduce ? 1 : 0.85 + 0.15 * Math.sin(t / 55 + i * 1.7);
      const len = (dir === "down" ? 0.12 + r * 1.5 : 0.2 + r * 2.5) * flicker;
      const tip = dir === "down" ? project(x, y, z - len) : project(x, y - len, z);
      const ring = [];
      for (let k = 0; k < 8; k++) {
        const a = (k / 8) * Math.PI * 2, c = Math.cos(a) * r, s = Math.sin(a) * r;
        ring.push(dir === "down" ? project(x + c, y + s, z) : project(x + c, y, z + s));
      }
      ring.forEach((p, k) => {
        const q = ring[(k + 1) % ring.length];
        path.moveTo(p[0], p[1]);
        path.lineTo(q[0], q[1]);
        path.moveTo(p[0], p[1]);
        path.lineTo(tip[0], tip[1]);
      });
    });
    ctx.strokeStyle = color;
    ctx.globalAlpha = 0.25;
    ctx.lineWidth = 5 * dpr;
    ctx.stroke(path);
    ctx.globalAlpha = 0.9;
    ctx.lineWidth = Math.max(1, dpr);
    ctx.stroke(path);
    ctx.globalAlpha = 1;
  }

  // a quantum jump: streaks going by from nose to tail, all round the ship
  function streaks(t, project, color, dpr) {
    const path = new Path2D();
    const rx = bounds[0] * 1.3 + 0.2, rz = bounds[2] * 1.6 + 0.25;
    const front = bounds[1] + 0.6, span = 2 * front;
    for (let i = 0; i < 18; i++) {
      const a = i * 2.39996;                                 // the golden angle: spread evenly
      const k = 0.55 + ((i * 0.618) % 1) * 0.6;
      const x = Math.cos(a) * rx * k, z = Math.sin(a) * rz * k;
      const y = front - (((t / 1000) * 2.2 + i * 0.37) % 1) * span;
      const p = project(x, y, z), q = project(x, y + 0.45, z);
      path.moveTo(p[0], p[1]);
      path.lineTo(q[0], q[1]);
    }
    ctx.strokeStyle = color;
    ctx.globalAlpha = 0.45;
    ctx.lineWidth = Math.max(1, dpr);
    ctx.stroke(path);
    ctx.globalAlpha = 1;
  }

  // ---------------------------------------------------------------- turning it by hand
  function attach(el, name, hint, flags) {
    if (!el) return;
    canvas = el;
    ctx = el.getContext("2d");
    nameEl = name;
    hintEl = hint;
    flagsEl = flags || null;
    generic("ship");
    el.addEventListener("pointerdown", (e) => {
      drag = { x: e.clientX, y: e.clientY, yaw, pitch };
      el.setPointerCapture(e.pointerId);
      const now = performance.now();
      if (now - lastTap < 320) {                          // double-tap: back to the start view
        [yaw, pitch] = HOME;
        drag = { x: e.clientX, y: e.clientY, yaw, pitch };
      }
      lastTap = now;
    });
    el.addEventListener("pointermove", (e) => {
      if (!drag) return;
      yaw = drag.yaw + (e.clientX - drag.x) * 0.01;
      pitch = Math.max(-1.3, Math.min(1.3, drag.pitch + (e.clientY - drag.y) * 0.01));
    });
    const end = () => {
      drag = null;
      baseYaw = yaw;
      swayT = 0;
      idleSince = performance.now();
    };
    el.addEventListener("pointerup", end);
    el.addEventListener("pointercancel", end);
    requestAnimationFrame(frame);
  }

  return { attach, update, relabel, onShape, GENERIC, pack };
})();
window.ShipModel = ShipModel;      // a top-level const is not a property of window by itself
