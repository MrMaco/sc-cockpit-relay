// SC Cockpit Relay panel, module "party" (plugin party): whether you are in a party in the game, how many
// are in it, whether you lead it, and what just happened. All of it from Game.log, which names no one here:
// the bridge passes a kind of event and a number (sc_party, sc_party_members, sc_party_here, sc_party_lead,
// sc_party_event). The count is "at least": the log has no member list.
"use strict";

(() => {
  const P = Panel;
  const roots = [];
  const PART = `
    <div class="pt">
      <p class="pt-head"><span class="dot" data-pt-dot></span><b data-pt-state></b></p>
      <p class="pt-count" data-pt-count hidden><b data-pt-n></b> <span data-pt-members></span><span class="pt-lead" data-pt-lead hidden data-i18n="pt.lead">You lead</span></p>
      <p class="pt-here" data-pt-here hidden></p>
      <p class="pt-event" data-pt-event hidden></p>
    </div>
  `;
  const MARKUP = { vehicle: PART, foot: PART };

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    roots.push(el);
  }

  function update(V, ctx) {
    const inside = P.is1(V.sc_party);
    const n = Math.max(0, Math.round(P.num(V.sc_party_members) || 0));
    const here = Math.max(0, Math.round(P.num(V.sc_party_here) || 0));
    const lead = inside && P.is1(V.sc_party_lead);
    const event = String(V.sc_party_event || "");
    for (const el of roots) {
      const box = P.$(".pt", el);
      if (!box) continue;
      box.classList.toggle("pt-off", !inside);
      P.$("[data-pt-dot]", el).setAttribute("data-s", inside ? "on" : "quiet");
      P.$("[data-pt-state]", el).textContent = ctx.t(inside ? "pt.in" : "pt.none");
      P.$("[data-pt-count]", el).hidden = !inside || !n;
      P.$("[data-pt-n]", el).textContent = String(n);
      P.$("[data-pt-members]", el).textContent = ctx.t("pt.members", { n: n });
      P.$("[data-pt-lead]", el).hidden = !lead;
      const near = P.$("[data-pt-here]", el);
      near.hidden = !inside || !here || here >= n;
      near.textContent = near.hidden ? "" : ctx.t("pt.here", { n: here });
      const ev = P.$("[data-pt-event]", el);
      const key = event === "leader" && lead ? "pt.ev.leader_you" : `pt.ev.${event}`;
      ev.hidden = !event;
      ev.textContent = event ? ctx.t(key) : "";
    }
  }

  PanelModules.register({ name: "party", mount, update });
})();
