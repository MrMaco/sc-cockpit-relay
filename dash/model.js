// SC Cockpit Relay panel: a wireframe of the vehicle with its shields, drawn on a canvas.
//
// The shape is the ship's own model (served by the bridge as a light set of edges, see bridge/models.py):
// a file in models/, or the game's own model after python -m bridge.scdata; otherwise a generic shape
// for the kind of vehicle. The shield is a
// ring around it in four faces (front, right, back, left) coloured by strength; the hull lines turn
// amber or red with the hull state and flash on a hull hit. It is seen from behind (left is left, as
// from the pilot's seat) and sways a little; drag to turn it, double-tap to go back.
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
  let canvas = null, ctx = null, nameEl = null, hintEl = null;
  let edges = null, bounds = [1, 1, 0.4];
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

  function relabel() { showCaption(); }

  function setShape(packed, label, hint) {
    edges = packed;
    let mx = 0, my = 0, mz = 0;
    for (let i = 0; i < edges.length; i += 3) {
      mx = Math.max(mx, Math.abs(edges[i]));
      my = Math.max(my, Math.abs(edges[i + 1]));
      mz = Math.max(mz, Math.abs(edges[i + 2]));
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
    setShape(m.f, m.label, m.hint);
    share(m.f);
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
      const f = new Float32Array(d.edges.length);
      for (let i = 0; i < f.length; i++) f[i] = d.edges[i] / 1000;
      const m = { f, label: d.name || cls.replace(/_/g, " "),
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

    // shield ring in four faces, behind and in front of the hull
    const hasShield = String(V.sc_has_shields) === "1" && String(V.sc_seated) === "1";
    const faces = [["front", Math.PI / 2], ["left", Math.PI], ["back", -Math.PI / 2], ["right", 0]];
    const colors = { on: css("--on"), caution: css("--caution"), warning: css("--warning"), off: css("--line") };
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
    drawFaces(false);

    // hull: near edges bright, far edges dim
    const hullState = num(V.sc_hull_state) || 0;
    const hullColor = t < hullHitUntil ? colors.warning : hullState >= 2 ? colors.warning
      : hullState === 1 ? colors.caution : css("--engrave");
    const near = new Path2D(), far = new Path2D();
    for (let i = 0; i < edges.length; i += 6) {
      const a = project(edges[i], edges[i + 1], edges[i + 2]);
      const b = project(edges[i + 3], edges[i + 4], edges[i + 5]);
      const path = a[2] + b[2] < 0 ? near : far;
      path.moveTo(a[0], a[1]);
      path.lineTo(b[0], b[1]);
    }
    ctx.lineWidth = Math.max(1, dpr);
    ctx.strokeStyle = hullColor;
    ctx.globalAlpha = 0.3;
    ctx.stroke(far);
    ctx.globalAlpha = 0.95;
    ctx.stroke(near);
    ctx.globalAlpha = 1;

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

  // ---------------------------------------------------------------- turning it by hand
  function attach(el, name, hint) {
    if (!el) return;
    canvas = el;
    ctx = el.getContext("2d");
    nameEl = name;
    hintEl = hint;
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
