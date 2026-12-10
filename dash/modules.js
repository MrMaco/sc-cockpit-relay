// SC Cockpit Relay panel: modules. Every block of the panel is a module: it brings its own markup and
// code (dash/mod-<name>.js) and, if it needs any beyond the shared kit, its own styles (mod-<name>.css).
// It registers itself here; dash.js (the shell) hands it each of its empty places (data-block="<name>"
// in index.html, one per view) once, calls update on every render and relabel when the language changes.
// Where a block goes is the screen's choice (dashboard.yaml). More, and how to write one: docs/modules.md.
//
//   PanelModules.register({
//     name: "pips",                      // the block name (bridge/dash.py BLOCKS, block.<name> for its title)
//     mount(el, ctx) {},                 // fill the place once (ctx.view(el): foot or vehicle)
//     update(V, ctx) {},                 // the bridge's values, on every render
//     relabel(ctx) {},                   // optional: texts again after a language change
//     layout(layout, ctx) {},            // optional: dashboard.yaml was (re)loaded (the switches)
//     after(V, ctx) {},                  // optional: after every module's update (count what is shown)
//     needsData: true,                   // optional: step aside in a ground vehicle the game sends nothing for
//   });
//
// ctx: t(key, params) translates (dash/lang-*.json); press(action, label, el) sends /key/<action> as a
// panel button does (view-only devices say so instead); readonly tells whether this device may press;
// send(action, label, el) sends without that check; toast(text, bad); schedule() draws again (clocks);
// view(el) is the view a place is in. The building blocks (numbers, tapes, lights, facts): dash/panel.js.
"use strict";

const PanelModules = (() => {
  const list = [];

  function register(mod) {
    if (!mod || typeof mod.name !== "string" || typeof mod.update !== "function") return;
    if (list.some((m) => m.name === mod.name)) return;
    list.push(mod);
  }

  return { register, list };
})();
window.PanelModules = PanelModules;      // a top-level const is not a property of window by itself
