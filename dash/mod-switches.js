// SC Cockpit Relay panel, module "switches": the buttons from dashboard.yaml ("views": groups of buttons
// per view). A button sends /key/<action> like Companion, so it follows the Razer routes; one with a
// state lights while that state is on, one that needs confirming is tapped twice.
"use strict";

(() => {
  const P = Panel;
  const roots = [];
  let layout = null;

  function mount(el) {
    roots.push(el);
  }

  function build(ctx) {
    const views = {};
    for (const v of (layout && layout.views) || []) views[v.id] = v;
    for (const host of roots) {
      const v = views[host.dataset.switches];
      host.replaceChildren();
      if (!v) continue;
      for (const group of v.groups) {
        const fs = document.createElement("fieldset");
        fs.className = "group" + (group.style === "keys" ? " keys" : "");
        if (group.only) fs.dataset.only = group.only;
        const lg = document.createElement("legend");
        lg.textContent = I18N.known("group", group.title);
        fs.append(lg);
        for (const b of group.buttons) fs.append(makeSwitch(b, ctx));
        host.append(fs);
      }
    }
  }

  function makeSwitch(b, ctx) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "sw" + (b.confirm ? " danger" : "") + (b.wide ? " wide" : "");
    if (b.only === "ship" || b.only === "ground") btn.dataset.only = b.only;
    btn.innerHTML = '<span class="eng"></span><span class="cap"><span class="win hi"></span><span class="win lo"></span></span>';
    const label = I18N.known("label", b.label);     // in the panel's language; a label of your own stays as it is
    btn._label = label;
    P.$(".eng", btn).textContent = label;
    P.$(".win.hi", btn).textContent = b.confirm ? ctx.t("btn.arm") : "";
    P.$(".win.lo", btn).textContent = b.state ? ctx.t("btn.on") : "";
    P.$(".eng", btn).dataset.armedText = ctx.t("btn.armed");       // shown by some looks while armed (theme-*.css)
    const title = b.confirm ? ctx.t("btn.tap_twice", { label }) : label;
    btn.title = b.off ? ctx.t("btn.not_bound", { label }) : b.game ? ctx.t("btn.through_game", { label: title }) : title;
    if (b.off) btn.disabled = true;
    btn._b = b;
    btn.addEventListener("click", () => press(btn, ctx));
    return btn;
  }

  async function press(btn, ctx) {
    const b = btn._b;
    if (ctx.readonly) {
      ctx.toast(ctx.t("btn.view_only"), true);
      return;
    }
    if (b.confirm && !("armed" in btn.dataset)) {
      btn.dataset.armed = "";
      ctx.toast(ctx.t("btn.tap_again", { label: btn._label }));
      btn._disarm = setTimeout(() => delete btn.dataset.armed, 3000);
      return;
    }
    clearTimeout(btn._disarm);
    delete btn.dataset.armed;
    await ctx.send(b.action, btn._label, btn);
  }

  function update(V) {
    for (const host of roots) {
      for (const btn of P.$$(".sw", host)) {
        const b = btn._b;
        if (!b || !b.state) continue;
        const v = V[b.state];
        btn.dataset.on = v !== undefined && b.lit.some((x) => String(x) === String(v)) ? "1" : "0";
      }
    }
  }

  PanelModules.register({
    name: "switches", mount, update,
    layout(l, ctx) { layout = l; build(ctx); },
    relabel(ctx) { if (layout) build(ctx); },
  });
})();
