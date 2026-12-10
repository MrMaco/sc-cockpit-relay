// SC Cockpit Relay panel: modules. A module is a block that brings its own markup, styles and code
// (dash/mod-<name>.js and dash/mod-<name>.css) instead of living in index.html and dash.js. It registers
// itself here; dash.js hands it its empty block (data-block="<name>" in index.html) once, calls update on
// every render and relabel when the language changes. Where a block goes is the screen's choice
// (dashboard.yaml, like every block). The plan for turning all blocks into modules: docs/modules.md.
//
//   PanelModules.register({
//     name: "pips",                      // the block name (bridge/dash.py BLOCKS, block.<name> for its title)
//     mount(el, ctx) {},                 // fill the block once
//     update(V, ctx) {},                 // the bridge's values, on every render
//     relabel(ctx) {},                   // optional: texts again after a language change
//   });
//
// ctx: t(key, params) translates (dash/lang-*.json), press(action, label, el) sends /key/<action> as a
// panel button does (view-only devices say so instead), readonly tells whether this device may press.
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
