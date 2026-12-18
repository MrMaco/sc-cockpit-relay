// SC Cockpit Relay panel, module "perf" (plugin details): how the game runs. Your PC (FPS and frame time,
// GPU, main and render thread, video memory), the connection (ping, packet loss, data in and out) and the
// server (its FPS, its frame times, hitches, the shard). From 5.0, once "Game Telemetry Debug Info" is on in
// the game's options; the top bar keeps warning on its own when FPS, server FPS, ping or VRAM are poor.
"use strict";

(() => {
  const P = Panel;
  const PART = `
    <p class="hint" data-pf-off data-i18n="pf.off">Turn on Game Telemetry Debug Info in the game's options</p>
    <p class="lbl" data-i18n="pf.pc">Your PC</p>
    <dl class="facts">
      <div><dt><i class="dot" data-pdot="fps"></i><span data-i18n="pf.fps">fps</span></dt><dd data-f="pf-fps">—</dd></div>
      <div><dt><i class="dot" data-pdot="gpu"></i><span data-i18n="pf.gpu">gpu</span></dt><dd data-f="pf-gpu">—</dd></div>
      <div><dt><i class="dot" data-pdot="main"></i><span data-i18n="pf.main">main</span></dt><dd data-f="pf-main">—</dd></div>
      <div><dt><i class="dot" data-pdot="render"></i><span data-i18n="pf.render">render</span></dt><dd data-f="pf-render">—</dd></div>
      <div><dt><i class="dot" data-pdot="vram"></i><span data-i18n="pf.vram">vram</span></dt><dd data-f="pf-vram">—</dd></div>
    </dl>
    <p class="lbl" data-i18n="pf.net">Connection</p>
    <dl class="facts">
      <div><dt><i class="dot" data-pdot="ping"></i><span data-i18n="pf.ping">ping</span></dt><dd data-f="pf-ping">—</dd></div>
      <div><dt><i class="dot" data-pdot="loss"></i><span data-i18n="pf.loss">loss</span></dt><dd data-f="pf-loss">—</dd></div>
      <div><dt><i class="dot" data-pdot="data"></i><span data-i18n="pf.data">data</span></dt><dd data-f="pf-data">—</dd></div>
    </dl>
    <p class="lbl" data-i18n="pf.server">Server</p>
    <dl class="facts">
      <div><dt><i class="dot" data-pdot="sfps"></i><span data-i18n="pf.sfps">sfps</span></dt><dd data-f="pf-sfps">—</dd></div>
      <div><dt><i class="dot" data-pdot="sframe"></i><span data-i18n="pf.sframe">sframe</span></dt><dd data-f="pf-sframe">—</dd></div>
      <div><dt><i class="dot" data-pdot="hitches"></i><span data-i18n="pf.hitches">hitches</span></dt><dd data-f="pf-hitches">—</dd></div>
      <div><dt><i class="dot" data-pdot="shard"></i><span data-i18n="pf.shard">shard</span></dt><dd data-f="pf-shard">—</dd></div>
    </dl>
  `;
  const MARKUP = { vehicle: PART, foot: PART };
  const roots = [];

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    roots.push(el);
  }

  // the same limits as the top bar's warning (dash.js PERF)
  const grade = (v, poor, bad) => (v === null ? "quiet" : bad(v) ? "warning" : poor(v) ? "caution" : "on");
  const ms = (v) => (v === null ? "—" : `${P.nf.f1.format(v)} ms`);

  function update(V) {
    const fps = P.num(V.sc_fps), frame = P.num(V.sc_frame_ms), gpu = P.num(V.sc_gpu_ms);
    const main = P.num(V.sc_main_thread_ms), render = P.num(V.sc_render_thread_ms);
    const used = P.num(V.sc_vram_used), budget = P.num(V.sc_vram_budget);
    const ping = P.num(V.sc_ping), loss = P.num(V.sc_packet_loss), din = P.num(V.sc_net_in), dout = P.num(V.sc_net_out);
    const sfps = P.num(V.sc_server_fps), smin = P.num(V.sc_server_frame_min), smax = P.num(V.sc_server_frame_max);
    const hitches = P.num(V.sc_server_hitches), shard = String(V.sc_shard || V.sc_shard_id || "");
    const vram = used && budget ? used / budget : null;
    const off = fps === null && ping === null && sfps === null;
    const rows = {
      fps: [fps === null ? "—" : `${P.nf.f0.format(fps)} FPS` + (frame !== null ? ` · ${ms(frame)}` : ""),
        grade(fps, (v) => v > 0 && v < 25, (v) => v < 15)],
      gpu: [ms(gpu), gpu === null ? "quiet" : ""],
      main: [ms(main), main === null ? "quiet" : ""],
      render: [ms(render), render === null ? "quiet" : ""],
      vram: [vram === null ? "—" : `${P.nf.f0.format(used)} / ${P.nf.f0.format(budget)} MB`,
        grade(vram, (v) => v > 0.9, (v) => v > 0.97)],
      ping: [ping === null ? "—" : `${P.nf.f0.format(ping)} ms`, grade(ping, (v) => v > 200, (v) => v > 350)],
      loss: [loss === null ? "—" : `${P.nf.f1.format(loss)} %`, grade(loss, (v) => v > 1, (v) => v > 5)],
      data: [din === null && dout === null ? "—" : `↓ ${P.nf.f0.format(din || 0)} · ↑ ${P.nf.f0.format(dout || 0)} kbit/s`,
        din === null ? "quiet" : ""],
      sfps: [sfps === null ? "—" : `${P.nf.f0.format(sfps)} FPS`, grade(sfps, (v) => v > 0 && v < 10, (v) => v < 5)],
      sframe: [smin === null && smax === null ? "—" : `${ms(smin)} – ${ms(smax)}`, smax === null ? "quiet" : ""],
      hitches: [hitches === null ? "—" : P.nf.f0.format(hitches), hitches > 0 ? "caution" : hitches === null ? "quiet" : ""],
      shard: [shard || "—", shard ? "" : "quiet"],
    };
    for (const el of roots) {
      P.setHidden(el, "[data-pf-off]", !off);
      for (const [k, [text, s]] of Object.entries(rows)) {
        P.setDot(P.$$(`[data-pdot="${k}"]`, el), s === "on" || s === "caution" || s === "warning" ? s : "quiet");
        P.setFact(el, `pf-${k}`, text, s === "caution" || s === "warning" ? s : s === "quiet" ? "quiet" : "");
      }
    }
  }

  PanelModules.register({ name: "perf", mount, update });
})();
