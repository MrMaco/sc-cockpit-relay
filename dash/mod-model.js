// SC Cockpit Relay panel, module "model": the wireframe of the vehicle with its shields and flight modes
// (dash/model.js draws it), its name and where the shape comes from.
"use strict";

(() => {
  const MARKUP = { vehicle: `
    <div class="model-view">
      <canvas data-model aria-label="Wireframe of the vehicle with its shields" data-i18n-attr="aria-label:model.aria"></canvas>
      <p class="flight" data-flight>
        <span data-flight-flag="mode" hidden></span>
        <span data-flight-flag="decoupled" data-i18n="model.decoupled" hidden>Decoupled</span>
        <span data-flight-flag="cruise" data-i18n="model.cruise" hidden>Cruise</span>
        <span data-flight-flag="boost" data-i18n="model.boost" hidden>Boost</span>
        <span data-flight-flag="vtol" data-i18n="model.vtol" hidden>VTOL</span>
        <span data-flight-flag="gear" data-i18n="model.gear" hidden>Gear</span>
      </p>
    </div>
    <figcaption><span data-model-name></span><small data-model-hint></small></figcaption>
  ` };

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    if (window.ShipModel) {
      ShipModel.attach(el.querySelector("[data-model]"), el.querySelector("[data-model-name]"),
        el.querySelector("[data-model-hint]"), el.querySelector("[data-flight]"));
    }
  }

  function update(V) {
    if (window.ShipModel) ShipModel.update(V);
  }

  function relabel() {
    if (window.ShipModel && ShipModel.relabel) ShipModel.relabel();
  }

  PanelModules.register({ name: "model", mount, update, relabel, needsData: true });
})();
