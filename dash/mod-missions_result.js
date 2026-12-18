// SC Cockpit Relay panel, module "missions_result" (plugin missions): only what the missions search found,
// with what was searched above it: from the block "missions_input" or "missions" on this screen or another
// one. The search itself is in mod-missions.js, which loads before this.
"use strict";

PanelModules.register({
  name: "missions_result",
  mount: (el, ctx) => window.MissionBlocks.mount(el, ctx, "missions_result"),
  update() {},
  relabel: () => window.MissionBlocks.relabel(),
});
