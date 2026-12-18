// SC Cockpit Relay panel, module "missions_input" (plugin missions): only the search box, the keys and the
// switches of the missions search; what it finds shows in the block "missions_result" (or "missions", which
// has both), here and on the other screens. The search itself is in mod-missions.js, which loads before this.
"use strict";

PanelModules.register({
  name: "missions_input",
  mount: (el, ctx) => window.MissionBlocks.mount(el, ctx, "missions_input"),
  update() {},
  relabel: () => window.MissionBlocks.relabel(),
});
