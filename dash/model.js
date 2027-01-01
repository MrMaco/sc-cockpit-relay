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
// model comes in those poses too ('poses': landed, vtol), and the drawing moves from one to the other
// while the gear goes out or in (the same lines, moved: 'morph'; a ship that stands up also turns).
// ShipModel.attachPlan(canvas) draws the same ship from straight above, in the same pose and with the same
// glow and exhaust, for the shields block; onShape(cb) tells it whether there is a model of its own.
// A model from the bridge also has its hull as triangles ('faces'): both drawings fill them as one shape in
// the hull's colour under the lines, like the body figure (a hologram rather than a wireframe).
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
  const plans = new Set();      // canvases of the shields block: the ship seen from above (attachPlan)
  let edges = null, bounds = [1, 1, 0.4], planR = 1;
  let parts = {};               // group -> its edges, like edges (game models only)
  let nozzles = {};             // group -> [[x, y, z, r]]: where the exhaust comes out (main: back, vtol: down)
  let poses = {};               // name (landed, vtol) -> {f, faces, parts, nozzles, morph, turn}: the same ship in another pose
  let hullFaces = null;         // the hull's triangles (9 numbers each), filled under the lines; null: lines only
  let partFaces = {};           // group -> its triangles, filled like the hull's (a part without them: lines only)
  // the hologram look (Manuel, 01-01-2027: the "strong" preview): how much the filled hull shows, and the hull's
  // lines over it (their alpha is multiplied by this)
  const HOLO = { fill: 0.5, lines: 0.25 };
  let kind = "", shipClass = "", loading = "";
  const own = new Map();        // class -> {f, label, hint} of its own model, once loaded
  const listeners = [];
  let shared = null;            // the own model's edges that the listeners have, or null
  let V = {};
  const HOME = [0.42, 0.38];          // from behind, a little to the left and above
  // left alone (3 s), the ship turns round and tilts, to show every side (Manuel, 01-01-2027): one turn in
  // about 40 s, and up and down between 50 degrees from above and 50 from below in about 30 s; not with
  // reduced motion
  const TURN = { seconds: 40 };
  const TILT = { degrees: 50, seconds: 30 };
  let [yaw, pitch] = HOME;
  let baseYaw = yaw, basePitch = pitch, swayT = 0;
  let drag = null, idleSince = -1e9, lastFrame = 0, lastTap = 0, looping = false;
  let hitUntil = 0, hullHitUntil = 0, prevHit = "0", prevHullHit = "0";
  const reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  // Moving between poses: how far the ship is from flight (0) to landed or VTOL (1). The game takes about
  // 3.4 s for the gear (seen in the telemetry); VTOL is not timed yet. 'settled' is the last state that was
  // not moving, to tell deploying from retracting (the telemetry says only "moving").
  const MOVE_S = { landed: 3.4, vtol: 2 };
  const prog = { landed: 0, vtol: 0 };
  const settled = { landed: null, vtol: null };
  let snap = true;              // a new ship or seat: straight to the pose it is in, no moving
  let vtolMoved = false;        // this ship's VTOL was seen other than deployed: the game reports it truly
  const bufs = new Map();       // the drawing between two poses, made once per frame (key -> Float32Array)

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
    hullFaces = (own && own.faces) || null;
    partFaces = (own && own.partFaces) || {};
    let mx = 0, my = 0, mz = 0, r = 0;
    for (const f of [edges, ...ALWAYS.map((g) => parts[g]).filter(Boolean)]) {
      for (let i = 0; i < f.length; i += 3) {
        mx = Math.max(mx, Math.abs(f[i]));
        my = Math.max(my, Math.abs(f[i + 1]));
        mz = Math.max(mz, Math.abs(f[i + 2]));
      }
    }
    // from above the drawing must hold every pose (a gear that sticks out, a ship standing on its tail)
    for (const S of [{ f: edges, parts }, ...Object.values(poses)]) {
      for (const f of [S.f, ...Object.values(S.parts || {})]) {
        for (let i = 0; i < f.length; i += 3) r = Math.max(r, Math.hypot(f[i], f[i + 1]));
      }
    }
    bounds = [mx || 0.5, my || 1, mz || 0.3];
    planR = r || 1;
    bufs.clear();
    snap = true;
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

  let base = "";                              // where "model?ship=" is asked: the panel's own path, or another page's
  function setBase(b) { base = String(b || ""); }   // the fleet page: "/api/fleet/" (its plugin serves the same model)

  async function loadOwn(cls) {
    loading = cls;
    try {
      const r = await fetch(`${base}model?ship=${encodeURIComponent(cls)}`);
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
        const partFaces = {};
        for (const [g, list] of Object.entries(p.part_faces || {})) {
          if (Array.isArray(list) && list.length >= 9) partFaces[g] = scaled(list);
        }
        const out = { f: scaled(p.edges), parts, nozzles, partFaces, morph: null, turn: null,
          faces: Array.isArray(p.faces) && p.faces.length >= 9 ? scaled(p.faces) : null };
        // lines that follow flight's one for one (bridge/models.py), and a ship that stands up when landed
        if (Array.isArray(p.morph)) out.morph = p.morph.filter((k) => typeof k === "string");
        if (Array.isArray(p.turn) && p.turn.length === 3 && p.turn.every(Number.isFinite)) {
          out.turn = [p.turn[0], p.turn[1] / 1000, p.turn[2] / 1000];
        }
        return out;
      };
      const { f, parts, nozzles, faces, partFaces } = unpack(d);
      const poses = {};
      for (const [name, p] of Object.entries(d.poses || {})) {
        if (p && Array.isArray(p.edges) && p.edges.length) poses[name] = unpack(p);
      }
      const m = { f, faces, parts, partFaces, nozzles, poses, label: d.name || cls.replace(/_/g, " "),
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
      vtolMoved = false;
      settled.landed = settled.vtol = null;
      const known = own.get(cls);
      if (known) useOwn(known);
      else {
        generic(k);
        if (cls && loading !== cls) loadOwn(cls);
      }
      snap = true;
    }
    const vtol = state(V.sc_vtol);
    if (vtol === 0 || vtol === 2) vtolMoved = true;
    const F = flight();
    if (F.gear === 0 || F.gear === 1) settled.landed = F.gear;
    if (F.vtol === 0 || F.vtol === 1) settled.vtol = F.vtol;
    const now = performance.now();
    const hit = String(V.sc_hit || "0"), hullHit = String(V.sc_hit_hull || "0");
    if (hit === "1" && prevHit !== "1") hitUntil = now + 450;
    if (hullHit === "1" && prevHullHit !== "1") hullHitUntil = now + 600;
    prevHit = hit;
    prevHullHit = hullHit;
    showFlags();
  }

  // ---------------------------------------------------------------- what the ship does
  function state(v) {
    return v === undefined || v === null || v === "" ? null : Number(v);
  }

  // The game reports VTOL as deployed for every ship that cannot do it (seen in the Mustang, Pisces, Hyūn,
  // Pitbull, Dragonfly): only a ship with VTOL thrusters or a VTOL pose, or one whose VTOL was seen
  // changing, counts as having it on.
  function vtolKnown() {
    return !!(poses.vtol || parts.vtol || vtolMoved);
  }

  function flight() {
    const phase = num(V.sc_qt_phase) || 0;
    const master = String(V.sc_master_mode || "");
    const mode = phase === 4 || String(V.sc_qt_travel) === "1" ? "quantum"
      : master === "NAV" ? "nav" : master === "STEALTH" ? "stealth" : master === "SCM" ? "scm" : "";
    let gear = state(V.sc_gear);
    if (gear === null) gear = String(V.sc_landed) === "1" ? 1 : 0;     // not reported: out when landed
    return {
      ship: String(V.sc_seated) === "1" && kind === "ship",
      mode, master, spool: phase === 1, gear, vtol: vtolKnown() ? state(V.sc_vtol) : null,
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

  // Where each pose is going: out (1) or in (0); "moving" goes away from where it settled last.
  function aim(v, last) {
    if (v === 1) return 1;
    if (v === 2) return last === 1 ? 0 : 1;
    return 0;
  }

  function advance(F, dt) {
    const goal = { landed: aim(F.gear, settled.landed), vtol: aim(F.vtol, settled.vtol) };
    for (const name of ["landed", "vtol"]) {
      if (snap || reduce) prog[name] = goal[name];
      else {
        const step = dt / MOVE_S[name];
        prog[name] = goal[name] > prog[name] ? Math.min(goal[name], prog[name] + step)
          : Math.max(goal[name], prog[name] - step);
      }
    }
    snap = false;
  }

  function mix(key, a, b, s) {
    let out = bufs.get(key);
    if (!out || out.length !== a.length) {
      out = new Float32Array(a.length);
      bufs.set(key, out);
    }
    for (let i = 0; i < a.length; i++) out[i] = a[i] + (b[i] - a[i]) * s;
    return out;
  }

  // The ship as it stands now: in flight, landed, in VTOL, or on its way from one to the other. Poses whose
  // lines follow flight's (morph) are moved bit by bit; others switch halfway.
  function posed() {
    const base = { f: edges, faces: hullFaces, parts, partFaces, nozzles, morph: null, turn: null, s: 0 };
    const name = prog.landed > 0.001 && poses.landed ? "landed" : prog.vtol > 0.001 && poses.vtol ? "vtol" : "";
    if (!name) return base;
    const P = poses[name], s = prog[name];
    if (!P.morph || !P.morph.length || P.f.length !== edges.length) return s >= 0.5 ? Object.assign({ s }, P) : base;
    if (s >= 0.999) return Object.assign({ s }, P);
    const out = { f: mix(name + ":f", edges, P.f, s), parts: {}, partFaces: {}, nozzles: {}, morph: P.morph, s,
      turn: P.turn ? [P.turn[0] * s, P.turn[1] * s, P.turn[2] * s] : null, faces: null };
    if (hullFaces && P.faces && P.faces.length === hullFaces.length && P.morph.indexOf("faces") >= 0) {
      out.faces = mix(name + ":faces", hullFaces, P.faces, s);
    } else {
      out.faces = s < 0.5 ? hullFaces : P.faces;
    }
    for (const g of new Set(Object.keys(parts).concat(Object.keys(P.parts)))) {
      const a = parts[g], b = P.parts[g];
      if (a && b && a.length === b.length && P.morph.indexOf(g) >= 0) out.parts[g] = mix(name + ":" + g, a, b, s);
      else if (s < 0.5 ? a : b) out.parts[g] = s < 0.5 ? a : b;
    }
    const theirs = P.partFaces || {};
    for (const g of new Set(Object.keys(partFaces).concat(Object.keys(theirs)))) {     // a group's triangles: as its lines
      const a = partFaces[g], b = theirs[g];
      if (a && b && a.length === b.length && P.morph.indexOf(g) >= 0) out.partFaces[g] = mix(name + ":pf:" + g, a, b, s);
      else if (s < 0.5 ? a : b) out.partFaces[g] = s < 0.5 ? a : b;
    }
    for (const g of new Set(Object.keys(nozzles).concat(Object.keys(P.nozzles)))) {
      const a = nozzles[g], b = P.nozzles[g];
      if (a && b && a.length === b.length) out.nozzles[g] = a.map((n, i) => n.map((v, k) => v + (b[i][k] - v) * s));
      else if (s < 0.5 ? a : b) out.nozzles[g] = s < 0.5 ? a : b;
    }
    return out;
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

  function shown(el) {                      // on the page and not hidden (works inside the SVG too)
    return !!el && el.isConnected && el.getClientRects().length > 0;
  }

  function frame(t) {
    requestAnimationFrame(frame);
    if (document.hidden || !edges) return;
    if (t - lastFrame < 33) return;             // about 30 frames a second is plenty
    const dt = Math.min(0.1, (t - lastFrame) / 1000);
    lastFrame = t;
    const F = flight();
    advance(F, dt);
    const main = shown(canvas);
    const tops = [...plans].filter(shown);
    for (const c of plans) if (!c.isConnected) plans.delete(c);
    if (!main && !tops.length) return;
    const S = posed();
    const look = looks(F, t);
    if (main) drawMain(t, dt, F, S, look);
    for (const c of tops) drawPlan(c, t, F, S, look);
  }

  // what the two drawings share: the colours, the glow and what is lit
  function looks(F, t) {
    const colors = { on: css("--on"), caution: css("--caution"), warning: css("--warning"), off: css("--line"),
      nav: css("--nav"), boost: css("--boost"), engrave: css("--engrave") };
    const hullState = num(V.sc_hull_state) || 0;
    const modeColor = F.mode === "nav" || F.mode === "quantum" ? colors.nav : colors.engrave;
    const hullColor = t < hullHitUntil ? colors.warning : hullState >= 2 ? colors.warning
      : hullState === 1 ? colors.caution : modeColor;
    const wave = reduce ? 0.5 : 0.5 + 0.5 * Math.sin((t / 1000) * Math.PI * 1.6);
    // the glow around the hull: in NAV, more of it in a quantum jump, pulsing while the drive spools
    const halo = F.mode === "quantum" ? [7, 1] : F.spool ? [3 + 4 * wave, 0.3 + 0.6 * wave]
      : F.mode === "nav" ? [4, 0.6] : [0, 0];
    const blink = reduce || Math.floor(t / 380) % 2 === 0;
    return { colors, hullColor, halo, blink };
  }

  // The hull, the parts, the gear and the thrusters at work, with their exhaust, through 'project'.
  function drawShip(g, project, F, S, L, t, dpr, view) {
    const P = S.parts, N = S.nozzles;
    const vtolGroup = P.vtol ? "vtol" : "main";             // no VTOL thrusters of their own: the main ones turn
    const vtolOn = F.vtol === 1 || (F.vtol === 2 && L.blink);
    const lit = {};                                          // group -> its colour while it works
    if (vtolOn) lit[vtolGroup] = L.colors.on;
    if (F.boost) lit.main = L.colors.boost;
    const thin = view === "plan" ? 0.75 : 1;
    const stroke = (list, color, alpha, [width, strength]) => {
      const near = new Path2D(), far = new Path2D();
      for (const f of list) trace(f, project, near, far);
      g.strokeStyle = color;
      if (strength > 0) {
        g.lineWidth = width * dpr * thin;
        g.globalAlpha = 0.22 * strength * alpha;
        g.stroke(near);
      }
      g.lineWidth = Math.max(1, dpr) * thin;
      g.globalAlpha = 0.3 * alpha;
      g.stroke(far);
      g.globalAlpha = 0.95 * alpha;
      g.stroke(near);
      g.globalAlpha = 1;
    };
    // filled (a model from the bridge has its triangles): the hull and its parts as one shape in the hull's
    // colour, the lines faint over it; the gear and the legs on their own, fading with their lines
    const PF = S.partFaces || {};
    const fill = (lists, alpha) => {
      const shape = new Path2D();
      let any = false;
      for (const f of lists) {
        if (!f || f.length < 9) continue;
        any = true;
        for (let i = 0; i + 8 < f.length; i += 9) {
          const a = project(f[i], f[i + 1], f[i + 2]), b = project(f[i + 3], f[i + 4], f[i + 5]);
          const c = project(f[i + 6], f[i + 7], f[i + 8]);
          // every triangle the same way round on the screen: else the front and the back of a closed part
          // (a leg, a gun) cancel out and it stays empty (Manuel, 01-01-2027: filled evenly)
          const round = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
          shape.moveTo(a[0], a[1]);
          if (round >= 0) {
            shape.lineTo(b[0], b[1]);
            shape.lineTo(c[0], c[1]);
          } else {
            shape.lineTo(c[0], c[1]);
            shape.lineTo(b[0], b[1]);
          }
          shape.closePath();
        }
      }
      if (!any || alpha <= 0) return;
      g.fillStyle = L.hullColor;
      g.globalAlpha = HOLO.fill * alpha * (view === "plan" ? 0.9 : 1);
      g.fill(shape, "nonzero");
      g.globalAlpha = 1;
    };
    const filled = (f) => !!(f && f.length >= 9);
    fill([S.faces, ...ALWAYS.map((k) => PF[k])], 1);
    const lineAlpha = (view === "plan" ? 0.8 : 1) * (filled(S.faces) ? HOLO.lines : 1);
    stroke([S.f, ...ALWAYS.filter((k) => P[k] && !lit[k]).map((k) => P[k])], L.hullColor, lineAlpha, L.halo);
    // the landing gear: out, on its way (moving with the pose, or blinking when the pose cannot move) or in
    // (gone; legs that stay outside the hull stay, faint)
    const moving = !!(poses.landed && poses.landed.morph && poses.landed.morph.length);
    const gearAlpha = moving ? (prog.landed <= 0.001 ? 0 : Math.min(1, 0.2 + prog.landed))
      : F.gear === 1 ? 1 : F.gear === 2 ? (L.blink ? 1 : 0.25) : 0;
    const legsAlpha = Math.max(gearAlpha, 0.3);
    if (P.gear && gearAlpha) fill([PF.gear], gearAlpha);
    if (P.legs) fill([PF.legs], legsAlpha);
    if (P.gear && gearAlpha) stroke([P.gear], L.hullColor, gearAlpha * (filled(PF.gear) ? HOLO.lines : 1), L.halo);
    if (P.legs) stroke([P.legs], L.hullColor, legsAlpha * (filled(PF.legs) ? HOLO.lines : 1), L.halo);
    // thrusters at work, and their exhaust
    for (const [k, color] of Object.entries(lit)) if (P[k]) stroke([P[k]], color, 1, [6, 1.2]);
    if (F.boost) plumes(g, N.main, "back", L.colors.boost, t, project, dpr, view);
    if (vtolOn && P.vtol) plumes(g, N.vtol, "down", L.colors.on, t, project, dpr, view);
  }

  // a ship that stands up when it lands turns about x on its way (S.turn: angle, then a move in y and z)
  function turning(S, project) {
    if (!S.turn) return project;
    const c = Math.cos(S.turn[0]), s = Math.sin(S.turn[0]), ty = S.turn[1], tz = S.turn[2];
    return (x, y, z) => project(x, c * y - s * z + ty, s * y + c * z + tz);
  }

  function drawMain(t, dt, F, S, L) {
    if (!drag && !reduce && t - idleSince > 3000) {
      swayT += dt;
      const ease = Math.min(1, swayT / 3);
      const turned = swayT < 3 ? (swayT * swayT) / 6 : swayT - 1.5;     // up to speed in 3 s, then even
      yaw = baseYaw + (turned * 2 * Math.PI) / TURN.seconds;
      const tilt = Math.sin((swayT * 2 * Math.PI) / TILT.seconds) * (TILT.degrees * Math.PI / 180);
      pitch = basePitch + (tilt - basePitch) * ease;                   // from where it was, into the tilt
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
    const hasShield = String(V.sc_has_shields) === "1" && String(V.sc_seated) === "1"
      && F.mode !== "nav" && F.mode !== "quantum";
    const faces = [["front", Math.PI / 2], ["left", Math.PI], ["back", -Math.PI / 2], ["right", 0]];
    const colors = L.colors;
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
    if (F.mode === "quantum" && !reduce) streaks(ctx, t, project, colors.nav, dpr);
    drawFaces(false);
    drawShip(ctx, turning(S, project), F, S, L, t, dpr, "main");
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

  // The shields block: the ship from straight above, nose up, as big as the middle of the ring allows.
  function drawPlan(c, t, F, S, L) {
    const dpr = window.devicePixelRatio || 1;
    const box = c.getBoundingClientRect();
    const w = Math.round(box.width * dpr), h = Math.round(box.height * dpr);
    if (!w || !h) return;
    if (c.width !== w || c.height !== h) {
      c.width = w;
      c.height = h;
    }
    const g = c.getContext("2d");
    g.clearRect(0, 0, w, h);
    const scale = (Math.min(w, h) / 2) * 0.96 / planR;
    const ox = w / 2, oy = h / 2;
    const project = (x, y, z) => [ox + x * scale, oy - y * scale, -z];   // the top is nearest
    if (F.mode === "quantum" && !reduce) streaks(g, t, project, L.colors.nav, dpr);
    drawShip(g, turning(S, project), F, S, L, t, dpr, "plan");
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

  // exhaust: a flickering cone out of each nozzle ([x, y, z, r]), to the back or down, with a longer and
  // fainter flame around it
  function plumes(g, list, dir, color, t, project, dpr, view) {
    if (!list || !list.length) return;
    const core = new Path2D(), flame = new Path2D();
    list.forEach(([x, y, z, r0], i) => {
      const r = Math.max(r0, 0.014) * 0.85;
      const flicker = reduce ? 1 : 0.8 + 0.2 * Math.sin(t / 45 + i * 1.7) * Math.sin(t / 131 + i);
      const len = (dir === "down" ? 0.14 + r * 2 : 0.3 + r * 3.5) * flicker;
      for (const [path, k, n] of [[core, 1, 8], [flame, 1.7, 6]]) {
        const tip = dir === "down" ? project(x, y, z - len * k) : project(x, y - len * k, z);
        const ring = [];
        for (let m = 0; m < n; m++) {
          const a = (m / n) * Math.PI * 2, c = Math.cos(a) * r * (k > 1 ? 0.7 : 1), s = Math.sin(a) * r * (k > 1 ? 0.7 : 1);
          ring.push(dir === "down" ? project(x + c, y + s, z) : project(x + c, y, z + s));
        }
        ring.forEach((p, m) => {
          const q = ring[(m + 1) % ring.length];
          path.moveTo(p[0], p[1]);
          path.lineTo(q[0], q[1]);
          path.moveTo(p[0], p[1]);
          path.lineTo(tip[0], tip[1]);
        });
      }
    });
    const thin = view === "plan" ? 0.7 : 1;
    g.strokeStyle = color;
    g.globalAlpha = 0.18;
    g.lineWidth = 9 * dpr * thin;
    g.stroke(flame);
    g.globalAlpha = 0.35;
    g.lineWidth = Math.max(1, dpr) * thin;
    g.stroke(flame);
    g.globalAlpha = 0.3;
    g.lineWidth = 6 * dpr * thin;
    g.stroke(core);
    g.globalAlpha = 0.95;
    g.lineWidth = Math.max(1, dpr) * thin;
    g.stroke(core);
    g.globalAlpha = 1;
  }

  // a quantum jump: streaks going by from nose to tail, all round the ship
  function streaks(g, t, project, color, dpr) {
    const path = new Path2D();
    const rx = bounds[0] * 1.3 + 0.2, rz = bounds[2] * 1.6 + 0.25;
    const front = bounds[1] + 0.6, span = 2 * front;
    for (let i = 0; i < 24; i++) {
      const a = i * 2.39996;                                 // the golden angle: spread evenly
      const k = 0.55 + ((i * 0.618) % 1) * 0.6;
      const x = Math.cos(a) * rx * k, z = Math.sin(a) * rz * k;
      const y = front - (((t / 1000) * 2.2 + i * 0.37) % 1) * span;
      const p = project(x, y, z), q = project(x, y + 0.45, z);
      path.moveTo(p[0], p[1]);
      path.lineTo(q[0], q[1]);
    }
    g.strokeStyle = color;
    g.globalAlpha = 0.5;
    g.lineWidth = Math.max(1, dpr);
    g.stroke(path);
    g.globalAlpha = 1;
  }

  function loop() {
    if (looping) return;
    looping = true;
    requestAnimationFrame(frame);
  }

  // ---------------------------------------------------------------- turning it by hand
  function attach(el, name, hint, flags) {
    if (!el) return;
    canvas = el;
    ctx = el.getContext("2d");
    nameEl = name;
    hintEl = hint;
    flagsEl = flags || null;
    if (!edges) generic("ship");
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
      basePitch = pitch;
      swayT = 0;
      idleSince = performance.now();
    };
    el.addEventListener("pointerup", end);
    el.addEventListener("pointercancel", end);
    loop();
  }

  // a canvas of the shields block, drawn with the ship seen from above in every frame
  function attachPlan(el) {
    if (!el) return;
    plans.add(el);
    if (!edges) generic("ship");
    loop();
  }

  return { attach, attachPlan, update, relabel, onShape, setBase, GENERIC, pack };
})();
window.ShipModel = ShipModel;      // a top-level const is not a property of window by itself
