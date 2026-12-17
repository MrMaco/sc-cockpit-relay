// SC Cockpit Relay panel, module "scan_result" (plugin scan): only what the number is: the rocks or wrecks
// it fits, how many and how rare, with the number itself small on top. Type it in the block "scan_input"
// (or "scan", which has both), or with a keyboard there. The lookup itself is in mod-scan.js.
"use strict";

PanelModules.register({
  name: "scan_result",
  mount: (el, ctx) => window.ScanBlocks.mount(el, ctx, "scan_result"),
  update() {},
  relabel: (ctx) => window.ScanBlocks.relabel(ctx),
});
