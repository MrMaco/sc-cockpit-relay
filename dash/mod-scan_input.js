// SC Cockpit Relay panel, module "scan_input" (plugin scan): only the number, the place and the keys of the
// scan lookup; what it is shows in the block "scan_result" (or "scan", which has both). The lookup itself
// is in mod-scan.js, which loads before this.
"use strict";

PanelModules.register({
  name: "scan_input",
  mount: (el, ctx) => window.ScanBlocks.mount(el, ctx, "scan_input"),
  update() {},
  relabel: (ctx) => window.ScanBlocks.relabel(ctx),
});
