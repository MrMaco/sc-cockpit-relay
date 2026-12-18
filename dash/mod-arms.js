// SC Cockpit Relay panel, module "arms": decoys and noise, how many weapons are ready (a pip per
// weapon), the weapons by name (grouped when the same gun sits next to the same gun, in the game's
// order) and the weapon group.
"use strict";

(() => {
  const P = Panel;
  const MARKUP = { vehicle: `
    <div class="cm" data-k="decoy" data-only="ship"><span class="lbl" data-i18n="veh.decoys">Decoys</span><b data-v>—</b></div>
    <div class="cm" data-k="noise" data-only="ship"><span class="lbl" data-i18n="veh.noise">Noise</span><b data-v>—</b></div>
    <div class="guns"><span class="lbl" data-i18n="veh.weapons_ready">Weapons ready</span><b data-guns>—</b><span class="pips" data-pips></span></div>
    <p class="wpreset" data-wpreset hidden></p>
    <dl class="facts wlist" data-wlist hidden></dl>
  ` };
  const roots = [];

  function mount(el, ctx) {
    el.innerHTML = MARKUP[ctx.view(el)] || "";
    I18N.apply(el);
    roots.push(el);
  }

  function weaponRows(V, ctx) {
    const total = P.num(V.sc_weapons_total) || 0;
    const rows = [];
    for (let i = 1; i <= 8; i++) {
      const raw = String(V[`sc_wpn${i}_name`] || "");
      const name = raw === "Other weapons" ? ctx.t("wpn.other") : raw;           // bridge/weapons.py
      const s = P.num(V["sc_wpn" + i]);
      if (!name || s === null || s < 0) continue;
      const size = P.num(V[`sc_wpn${i}_size`]);
      const group = V[`sc_wpn${i}_group`] === undefined || V[`sc_wpn${i}_group`] === "" ? true : P.is1(V[`sc_wpn${i}_group`]);
      const count = i === 8 && total > 8 ? total - 7 : 1;               // the last slot stands for the rest
      const last = rows[rows.length - 1];
      if (last && last.name === name && last.size === size && last.group === group && count === 1) {
        last.states.push(s);
        last.count += 1;
      } else rows.push({ name, size, group, count, states: [s] });
    }
    return rows;
  }

  function weaponState(row, ctx) {
    if (!row.group) return [ctx.t("wpn.not_in_group"), "quiet"];
    const n = row.states.length;
    const ready = row.states.filter((s) => s === 2).length;
    if (ready === n) return [ctx.t("wpn.ready"), "on"];
    if (ready) return [ctx.t("wpn.some_ready", { ready, total: n }), "caution"];
    if (row.states.some((s) => s === 1)) return [ctx.t("wpn.not_ready"), "caution"];
    return [ctx.t("wpn.no_power"), "quiet"];
  }

  function listRow(r) {
    const row = document.createElement("div");
    const dt = document.createElement("dt");
    const dot = document.createElement("i");
    dot.className = "dot";
    const name = document.createElement("span");
    name.className = "wname";
    name.textContent = r.name;
    name.title = r.name;
    dt.append(dot, name);
    if (r.size !== null) {
      const size = document.createElement("small");
      size.className = "wsize";
      size.textContent = `S${r.size}`;
      dt.append(size);
    }
    if (r.count > 1) {
      const count = document.createElement("small");
      count.className = "wcount";
      count.textContent = `×${r.count}`;
      dt.append(count);
    }
    row.append(dt, document.createElement("dd"));
    return row;
  }

  // a count with what the ship holds at most: "18/48" (the most seen since you sat down)
  function ofMax(el, key, n, max) {
    if (n === null || !max || max < n) return;
    for (const b of P.$$(`.cm[data-k="${key}"] [data-v]`, el)) b.textContent = `${P.nf.f0.format(n)}/${P.nf.f0.format(max)}`;
  }

  function update(V, ctx) {
    const decoy = P.num(V.sc_cm_decoy), noise = P.num(V.sc_cm_noise), total = P.num(V.sc_weapons_total);
    const states = [];
    for (let i = 1; i <= 8; i++) {
      const s = P.num(V["sc_wpn" + i]);
      if (s !== null && s >= 0) states.push(s);
    }
    const rows = P.is1(V.sc_seated) ? weaponRows(V, ctx) : [];
    const key = JSON.stringify([I18N.lang, rows.map((r) => [r.name, r.size, r.count, r.group])]);
    const preset = P.is1(V.sc_seated) ? String(V.sc_weapon_preset || "") : "";
    for (const el of roots) {
      P.setCount(el, "decoy", decoy, decoy === 0 ? "warning" : P.is1(V.sc_cm_decoy_low) ? "caution" : "");
      P.setCount(el, "noise", noise, noise === 0 ? "warning" : P.is1(V.sc_cm_noise_low) ? "caution" : "");
      ofMax(el, "decoy", decoy, P.num(V.sc_cm_decoy_max));
      ofMax(el, "noise", noise, P.num(V.sc_cm_noise_max));
      for (const g of P.$$("[data-guns]", el)) g.textContent = total ? `${P.fmt(P.num(V.sc_weapons_ready))} / ${total}` : "—";
      for (const pips of P.$$("[data-pips]", el)) {
        if (pips.childElementCount !== states.length) pips.innerHTML = "<i></i>".repeat(states.length);
        states.forEach((s, i) => { pips.children[i].dataset.s = s; });
      }
      for (const list of P.$$("[data-wlist]", el)) {
        list.hidden = !rows.length;
        if (list.dataset.key !== key) {
          list.dataset.key = key;
          list.replaceChildren(...rows.map(listRow));
        }
        rows.forEach((r, i) => {
          const row = list.children[i];
          const [text, light] = weaponState(r, ctx);
          row.classList.toggle("out", !r.group);
          const dd = P.$("dd", row);
          dd.textContent = text;
          dd.classList.toggle("caution", light === "caution");
          dd.classList.toggle("quiet", light === "quiet");
          P.setDot(P.$(".dot", row), light);
        });
      }
      for (const p of P.$$("[data-wpreset]", el)) {
        p.hidden = !preset || !rows.length;
        p.textContent = preset ? ctx.t("wpn.group", { name: preset }) : "";
      }
    }
  }

  PanelModules.register({ name: "arms", mount, update, needsData: true });
})();
