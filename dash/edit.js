// SC Cockpit Relay panel: arranging a screen in the panel itself (the edit mode), behind the Arrange key in
// the top strip. Blocks move by their handle (mouse, touch, or the arrow keys on the handle), come and go per
// column, columns come and go and get their width by the grip between them. On foot and in a vehicle each
// have their own layout: what you see in a view is what is saved for it. A screen can get a name, a new
// screen can be made, one deleted, a changed one set back to dashboard.yaml and a removed one brought back.
// Saving goes to the bridge (POST screens), which writes screens.yaml for every device (bridge/screens.py);
// every panel then loads the layout again. Only where buttons may be pressed, not on a TV.
// The panel window on the PC never takes the keyboard focus (Star Citizen keeps it, bridge/panel.py), so
// typed keys never reach it: the name has a keyboard of its own on the screen, which opens by itself
// where the page cannot get keys and with its key next to the name everywhere.
"use strict";

const PanelEdit = (() => {
  const S = window.PanelShell;
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const t = (key, p) => I18N.t(key, p);
  const VIEWS = ["foot", "vehicle"];
  const MAX_COLUMNS = 6;
  const MIN_W = 0.3;
  const SURE_MS = 3000;
  const TV = document.documentElement.hasAttribute("data-tv");

  let draft = null;        // the screen being arranged (see fromScreen)
  let version = null;      // screens.yaml as it was when arranging started
  let changed = false;
  let busy = false;

  // ------------------------------------------------------------------ the key and the bar
  const open = document.createElement("button");
  open.type = "button";
  open.className = "editopen";
  open.id = "editOpen";
  open.hidden = true;
  open.setAttribute("data-i18n-attr", "title:edit.open_title");
  // a small key next to the screen picker; its word shows where the strip has room (as the pickers' names)
  open.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M1.5 2.5h13v11h-13zM6.5 2.5v11M6.5 8h8"/></svg>' +
    '<span data-i18n="edit.open">Arrange</span>';
  const screenPick = $("#screenpick");
  if (screenPick) screenPick.after(open);

  const bar = document.createElement("div");
  bar.className = "editbar";
  bar.id = "editbar";
  bar.hidden = true;
  bar.setAttribute("role", "toolbar");
  bar.setAttribute("data-i18n-attr", "aria-label:edit.bar");
  bar.innerHTML = `
    <span class="edit-name"><label for="editName" data-i18n="edit.name">Name</label><input id="editName" maxlength="40" autocomplete="off" spellcheck="false"><button type="button" class="edit-kbd" id="editKbd" aria-pressed="false" aria-controls="editOsk" data-i18n-attr="aria-label:edit.keyboard;title:edit.keyboard"><svg viewBox="0 0 20 14" aria-hidden="true"><rect x="1" y="1" width="18" height="12" rx="2"/><path d="M4.5 4.5h1M8 4.5h1M11.5 4.5h1M15 4.5h1M4.5 7.5h1M8 7.5h1M11.5 7.5h1M15 7.5h1M6 10.5h8"/></svg></button></span>
    <p class="edit-where" id="editWhere"></p>
    <button type="button" id="editAddCol" data-i18n="edit.add_column">Add column</button>
    <span class="edit-gap"></span>
    <span class="edit-group">
      <button type="button" id="editNew" data-i18n="edit.new_screen">New screen</button>
      <select id="editRestore" hidden></select>
      <button type="button" id="editReset" hidden data-i18n="edit.reset">Back to default</button>
      <button type="button" id="editDelete" data-i18n="edit.delete">Delete screen</button>
    </span>
    <span class="edit-group">
      <button type="button" id="editCancel" data-i18n="edit.cancel">Cancel</button>
      <button type="button" class="edit-save" id="editSave" data-i18n="edit.save">Save</button>
    </span>
    <p class="edit-hint" data-i18n="edit.hint">Drag a block by its handle, or move it with the arrow keys on the handle.</p>
    <div class="edit-osk" id="editOsk" hidden role="group" data-i18n-attr="aria-label:edit.keyboard"></div>`;
  const strip = $(".strip");
  if (strip) strip.append(bar);
  I18N.apply(open);
  I18N.apply(bar);

  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    if (tag === "button") e.type = "button";
    return e;
  };

  // ------------------------------------------------------------------ the draft
  // A view's layout as compose shows it: the blocks that view has, each once, empty columns left out.
  function layoutOf(screen, vid) {
    const have = new Set(S.places(vid));          // a block of a plugin that is off stays in its place
    const own = screen[vid];
    const cols = own || screen.columns || [];
    const ws = own ? screen[`${vid}_widths`] || [] : screen.widths || [];
    const used = new Set();
    const out = { cols: [], widths: [] };
    cols.forEach((names, i) => {
      const here = names.filter((n) => have.has(n) && !used.has(n));
      for (const n of here) used.add(n);
      if (here.length) {
        out.cols.push(here);
        out.widths.push(Number(ws[i]) || 1);
      }
    });
    return out;
  }

  function withColumn(l) {
    if (!l.cols.length) {
      l.cols.push([]);
      l.widths.push(1);
    }
    return l;
  }

  function fromScreen(s) {
    return {
      id: s.id, title: s.title, shown: S.screenTitle(s), origin: s.origin || "base", isNew: false,
      views: { foot: withColumn(layoutOf(s, "foot")), vehicle: withColumn(layoutOf(s, "vehicle")) },
      options: JSON.parse(JSON.stringify(s.options || {})),
    };
  }

  function newDraft() {
    const title = t("edit.new_title");
    return {
      id: "", title, shown: title, origin: "new", isNew: true,
      views: { foot: { cols: [[]], widths: [1] }, vehicle: { cols: [[]], widths: [1] } }, options: {},
    };
  }

  // the draft as a screen for compose
  function screenOf(d) {
    const f = d.views.foot;
    const v = d.views.vehicle;
    return { id: d.id || "new", title: d.shown, columns: v.cols, widths: v.widths, vehicle: v.cols,
      vehicle_widths: v.widths, foot: f.cols, foot_widths: f.widths, options: d.options };
  }

  const round = (w) => Math.round(w * 100) / 100;

  function clean(l) {
    const out = { cols: [], widths: [] };
    l.cols.forEach((c, i) => {
      if (c.length) {
        out.cols.push(c.slice());
        out.widths.push(round(l.widths[i] || 1));
      }
    });
    return out;
  }

  // what a block is set to on this screen, apart from the first (the default) of each option
  function optionsFor(name) {
    const known = (S.layout && S.layout.block_options && S.layout.block_options[name]) || {};
    const mine = draft.options[name] || {};
    const out = {};
    for (const key of Object.keys(known)) {
      if (mine[key] && mine[key] !== known[key][0]) out[key] = mine[key];
    }
    return out;
  }

  // The draft in the form of dashboard.yaml: the vehicle's layout as the columns, on foot its own only
  // where it differs from what it would show of those columns; a view without blocks says so ([]).
  function forSaving(d) {
    const veh = clean(d.views.vehicle);
    const foot = clean(d.views.foot);
    if (!veh.cols.length && !foot.cols.length) return null;
    const entry = (n) => {
      const o = optionsFor(n);
      return Object.keys(o).length ? Object.assign({ block: n }, o) : n;
    };
    const part = (l) => {
      const p = { columns: l.cols.map((c) => c.map(entry)) };
      if (l.widths.some((w) => w !== 1)) p.widths = l.widths;
      return p;
    };
    const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
    const main = veh.cols.length ? veh : foot;
    const out = Object.assign({ title: d.title }, part(main));
    const other = veh.cols.length ? "foot" : "vehicle";
    const mine = veh.cols.length ? foot : veh;
    const follows = layoutOf({ columns: main.cols, widths: main.widths }, other);
    if (!mine.cols.length) {
      if (follows.cols.length) out[other] = [];
    } else if (!same(follows, mine)) {
      out[other] = part(mine);
    }
    return out;
  }

  function slug(title) {
    const s = String(title).toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "")
      .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 32).replace(/-+$/, "");
    return s || "screen";
  }

  // ------------------------------------------------------------------ drawing
  function touched() {
    changed = true;
  }

  function draw(focusName) {
    S.compose(screenOf(draft));
    decorate();
    refreshBar();
    if (focusName) {
      const g = $(`#view-${focusName.vid} .blk[data-holds="${focusName.name}"] .blk-grip`);
      if (g) g.focus();
    }
  }

  const colsOf = (section) => [...section.children].filter((c) => c.classList.contains("col"));
  const blksOf = (col) => [...col.children].filter((c) => c.classList.contains("blk"));

  function decorate() {
    for (const vid of VIEWS) {
      const section = $(`#view-${vid}`);
      const lay = draft.views[vid];
      colsOf(section).forEach((col, ci) => {
        col.dataset.ci = String(ci);
        const head = el("div", "col-edit");
        head.append(el("span", "col-name", t("edit.column", { n: ci + 1 })));
        if (lay.cols.length > 1) {
          const x = el("button", "col-x", "×");
          x.setAttribute("aria-label", t("edit.remove_column", { n: ci + 1 }));
          x.title = x.getAttribute("aria-label");
          x.addEventListener("click", () => {
            const go = () => {
              lay.cols.splice(ci, 1);
              lay.widths.splice(ci, 1);
              touched();
              draw();
            };
            if (!lay.cols[ci].length) go();
            else sure(x, "edit.remove_column_sure", go);
          });
          head.append(x);
        }
        col.prepend(head);
        blksOf(col).forEach((w, bi) => decorateBlock(w, vid, ci, bi));
        if (!lay.cols[ci].length) col.append(el("p", "col-drop", t("edit.drop_here")));
        const add = el("button", "col-add", t("edit.add_block"));
        add.addEventListener("click", () => openPick(add, vid, ci));
        col.append(add);
        if (ci < lay.cols.length - 1) col.append(widthGrip(section, vid, ci));
      });
    }
  }

  function decorateBlock(w, vid, ci, bi) {
    const name = w.dataset.holds;
    const old = $(".blk-edit", w);
    if (old) old.remove();
    const title = S.blockTitle(vid, name);
    const row = el("div", "blk-edit");
    const main = el("div", "blk-edit-main");
    const more = el("div", "blk-edit-more");
    const grip = el("button", "blk-grip");
    grip.setAttribute("aria-label", t("edit.move", { block: title }));
    grip.title = grip.getAttribute("aria-label");
    grip.addEventListener("pointerdown", (e) => dragStart(e, vid, ci, bi, w, name));
    grip.addEventListener("keydown", (e) => keyMove(e, vid, ci, bi, name));
    main.append(grip, el("span", "blk-edit-title", title));
    more.append(el("span", "blk-away", t("edit.away")));
    const known = (S.layout && S.layout.block_options && S.layout.block_options[name]) || {};
    for (const key of Object.keys(known)) {
      const sel = document.createElement("select");
      sel.className = "blk-option";
      sel.setAttribute("aria-label", I18N.has(`edit.option.${key}`) ? t(`edit.option.${key}`) : key);
      for (const v of known[key]) {
        sel.append(new Option(I18N.has(`edit.option.${key}.${v}`) ? t(`edit.option.${key}.${v}`) : v, v));
      }
      sel.value = (draft.options[name] || {})[key] || known[key][0];
      sel.addEventListener("change", () => {
        draft.options[name] = Object.assign({}, draft.options[name], { [key]: sel.value });
        touched();
        draw();
      });
      const label = el("label", "blk-option-label");
      label.append(el("span", "", sel.getAttribute("aria-label")), sel);
      more.append(label);
    }
    const x = el("button", "blk-x", "×");
    x.setAttribute("aria-label", t("edit.remove", { block: title }));
    x.title = x.getAttribute("aria-label");
    x.addEventListener("click", () => {
      draft.views[vid].cols[ci].splice(bi, 1);
      touched();
      draw();
    });
    main.append(x);
    row.append(main, more);
    if (Object.keys(known).length) row.classList.add("has-options");
    w.insertBefore(row, w.firstChild);
  }

  // ------------------------------------------------------------------ moving blocks
  function moveBlock(vid, from, to, name) {
    const cols = draft.views[vid].cols;
    const moved = cols[from.ci].splice(from.bi, 1)[0];
    cols[to.ci].splice(Math.min(to.bi, cols[to.ci].length), 0, moved);
    touched();
    draw(name ? { vid, name } : null);
  }

  function keyMove(e, vid, ci, bi, name) {
    const cols = draft.views[vid].cols;
    let to = null;
    if (e.key === "ArrowUp" && bi > 0) to = { ci, bi: bi - 1 };
    else if (e.key === "ArrowDown" && bi < cols[ci].length - 1) to = { ci, bi: bi + 1 };
    else if (e.key === "ArrowLeft" && ci > 0) to = { ci: ci - 1, bi: Math.min(bi, cols[ci - 1].length) };
    else if (e.key === "ArrowRight" && ci < cols.length - 1) to = { ci: ci + 1, bi: Math.min(bi, cols[ci + 1].length) };
    if (!to) return;
    e.preventDefault();
    moveBlock(vid, { ci, bi }, to, name);
  }

  // drag by the handle: a label follows the pointer, a bar shows where the block will land
  function dragStart(e, vid, ci, bi, w, name) {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    e.preventDefault();
    closePick();
    const grip = e.currentTarget;
    try { grip.setPointerCapture(e.pointerId); } catch (_err) { /* the pointer is gone already */ }
    const section = $(`#view-${vid}`);
    const ghost = el("div", "edit-ghost", S.blockTitle(vid, name));
    document.body.append(ghost);
    const mark = el("div", "edit-mark");
    w.classList.add("dragging");
    let to = { ci, bi };
    let x = e.clientX;
    let y = e.clientY;
    let raf = 0;

    const place = () => {
      ghost.style.transform = `translate(${Math.round(x + 14)}px, ${Math.round(y + 10)}px)`;
      const cols = colsOf(section);
      let col = cols.find((c) => {
        const r = c.getBoundingClientRect();
        return x >= r.left && x <= r.right;
      });
      if (!col) {
        let best = Infinity;
        for (const c of cols) {
          const r = c.getBoundingClientRect();
          const d = Math.abs(x - (r.left + r.right) / 2);
          if (d < best) { best = d; col = c; }
        }
      }
      if (!col) return;
      const blks = blksOf(col).filter((b) => b !== w);
      let i = 0;
      for (const b of blks) {
        const r = b.getBoundingClientRect();
        if (y > r.top + r.height / 2) i++;
      }
      to = { ci: Number(col.dataset.ci), bi: i };
      col.insertBefore(mark, blks[i] || $(".col-drop", col) || $(".col-add", col));
    };
    // near the top or bottom edge: scroll along (the view, or the page on a narrow screen)
    const scroller = () => (section.scrollHeight > section.clientHeight + 2 ? section : document.scrollingElement);
    const scroll = () => {
      raf = 0;
      const sc = scroller();
      const r = sc === section ? section.getBoundingClientRect() : { top: 0, bottom: innerHeight };
      const dy = y < r.top + 56 ? -14 : y > r.bottom - 56 ? 14 : 0;
      if (dy && sc) {
        const before = sc.scrollTop;
        sc.scrollTop += dy;
        if (sc.scrollTop !== before) {
          place();
          raf = requestAnimationFrame(scroll);
        }
      }
    };
    const onMove = (ev) => {
      x = ev.clientX;
      y = ev.clientY;
      place();
      if (!raf) raf = requestAnimationFrame(scroll);
    };
    const end = (ok) => {
      grip.removeEventListener("pointermove", onMove);
      grip.removeEventListener("pointerup", onUp);
      grip.removeEventListener("pointercancel", onCancel);
      removeEventListener("keydown", onKey, true);
      cancelAnimationFrame(raf);
      ghost.remove();
      mark.remove();
      w.classList.remove("dragging");
      if (ok && (to.ci !== ci || to.bi !== bi)) moveBlock(vid, { ci, bi }, to);
    };
    const onUp = () => end(true);
    const onCancel = () => end(false);
    const onKey = (ev) => {
      if (ev.key === "Escape") {
        ev.preventDefault();
        end(false);
      }
    };
    grip.addEventListener("pointermove", onMove);
    grip.addEventListener("pointerup", onUp);
    grip.addEventListener("pointercancel", onCancel);
    addEventListener("keydown", onKey, true);
    place();
  }

  // ------------------------------------------------------------------ column widths
  function widthGrip(section, vid, ci) {
    const lay = draft.views[vid];
    const g = el("button", "col-grip");
    g.setAttribute("aria-label", t("edit.width", { n: ci + 1 }));
    g.title = g.getAttribute("aria-label");
    const apply = () => section.style.setProperty("--cols", lay.widths.map((w) => `minmax(0, ${w}fr)`).join(" "));
    const set = (a, pair) => {
      const na = round(Math.min(Math.max(a, MIN_W), pair - MIN_W));
      lay.widths[ci] = na;
      lay.widths[ci + 1] = round(pair - na);
      apply();
    };
    g.addEventListener("pointerdown", (e) => {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      e.preventDefault();
      closePick();
      try { g.setPointerCapture(e.pointerId); } catch (_err) { /* the pointer is gone already */ }
      const cols = colsOf(section);
      const px = cols[ci].getBoundingClientRect().width + cols[ci + 1].getBoundingClientRect().width;
      const a0 = lay.widths[ci];
      const pair = lay.widths[ci] + lay.widths[ci + 1];
      const perPx = pair / Math.max(px, 1);
      const x0 = e.clientX;
      g.classList.add("active");
      const onMove = (ev) => set(a0 + (ev.clientX - x0) * perPx, pair);
      const onUp = () => {
        g.classList.remove("active");
        g.removeEventListener("pointermove", onMove);
        g.removeEventListener("pointerup", onUp);
        g.removeEventListener("pointercancel", onUp);
        if (lay.widths[ci] !== a0) touched();
      };
      g.addEventListener("pointermove", onMove);
      g.addEventListener("pointerup", onUp);
      g.addEventListener("pointercancel", onUp);
    });
    g.addEventListener("keydown", (e) => {
      const step = e.key === "ArrowLeft" ? -0.1 : e.key === "ArrowRight" ? 0.1 : 0;
      if (!step) return;
      e.preventDefault();
      set(lay.widths[ci] + step, lay.widths[ci] + lay.widths[ci + 1]);
      touched();
    });
    return g;
  }

  // ------------------------------------------------------------------ adding a block
  let pick = null;

  function closePick() {
    if (pick) {
      pick.remove();
      pick = null;
    }
  }

  function openPick(btn, vid, ci) {
    const again = pick && pick.dataset.at === `${vid}:${ci}`;
    closePick();
    if (again) return;
    const placed = new Set([].concat(...draft.views[vid].cols));
    const free = S.blocks(vid).filter((n) => !placed.has(n));
    pick = el("div", "edit-pick");
    pick.dataset.at = `${vid}:${ci}`;
    pick.setAttribute("role", "menu");
    if (!free.length) pick.append(el("p", "edit-pick-none", t("edit.no_blocks")));
    for (const n of free) {
      const b = el("button", "", S.blockTitle(vid, n));
      b.setAttribute("role", "menuitem");
      b.addEventListener("click", () => {
        draft.views[vid].cols[ci].push(n);
        touched();
        closePick();
        draw({ vid, name: n });
      });
      pick.append(b);
    }
    btn.after(pick);
    const first = $("button", pick);
    if (first) first.focus();
  }

  document.addEventListener("pointerdown", (e) => {
    if (pick && !pick.contains(e.target) && !e.target.classList.contains("col-add")) closePick();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && pick) closePick();
  });

  // ------------------------------------------------------------------ the bar
  // a key that does something you cannot take back asks once more, in its own label, for a moment
  function sure(btn, key, fn) {
    if (btn.dataset.sure) {
      clearTimeout(Number(btn.dataset.sure));
      delete btn.dataset.sure;
      btn.textContent = btn.dataset.was || btn.textContent;
      fn();
      return;
    }
    btn.dataset.was = btn.textContent;
    btn.textContent = t(key);
    btn.dataset.sure = String(setTimeout(() => {
      delete btn.dataset.sure;
      btn.textContent = btn.dataset.was;
    }, SURE_MS));
  }

  function refreshBar() {
    if (!draft) return;
    const name = $("#editName");
    if (document.activeElement !== name) name.value = draft.shown;
    $("#editWhere").textContent = t(S.view === "vehicle" ? "edit.where_vehicle" : "edit.where_foot");
    $("#editReset").hidden = draft.origin !== "changed";
    $("#editAddCol").disabled = draft.views[S.view === "vehicle" ? "vehicle" : "foot"].cols.length >= MAX_COLUMNS;
    const hidden = (S.layout && S.layout.hidden_screens) || [];
    const restore = $("#editRestore");
    restore.hidden = !hidden.length;
    restore.replaceChildren(new Option(t("edit.restore"), ""),
      ...hidden.map((h) => new Option(S.screenTitle(h), h.id)));
    restore.value = "";
    $("#editSave").disabled = busy;
  }

  async function post(body) {
    const r = await fetch("screens", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    let reply = {};
    try { reply = await r.json(); } catch (_err) { reply = {}; }
    if (!r.ok) {
      const err = new Error((reply.problems && reply.problems[0]) || reply.error || `error ${r.status}`);
      err.status = r.status;
      err.version = reply.version;
      throw err;
    }
    return reply;
  }

  async function act(body, done, after) {
    if (busy) return;
    busy = true;
    refreshBar();
    try {
      const reply = await post(Object.assign({ version }, body));
      busy = false;
      if (after) after(reply);
      stop();
      S.reload();
      S.toast(t(done));
    } catch (err) {
      busy = false;
      if (err.status === 409 && err.version) {
        version = err.version;                    // saving again keeps this one
        S.toast(t("edit.conflict"), true);
      } else {
        S.toast(t("edit.failed", { error: err.message }), true);
      }
      refreshBar();
    }
  }

  function save() {
    const screen = forSaving(draft);
    if (!screen) {
      S.toast(t("edit.empty"), true);
      return;
    }
    const id = draft.isNew ? slug(draft.title) : draft.id;
    act({ op: "save", id, new: draft.isNew, screen }, "edit.saved", (reply) => S.remember(reply.id || id));
  }

  // leaving what was arranged: once more if something changed
  function leave(btn, fn) {
    if (!changed) fn();
    else sure(btn, "edit.discard", fn);
  }

  function nameChanged() {
    const name = $("#editName").value.trim();
    if (name) {
      draft.title = name;
      draft.shown = name;
    }
    touched();
  }

  $("#editName").addEventListener("input", () => {
    setFresh(false);
    nameChanged();
  });

  // ------------------------------------------------------------------ the keyboard on the screen
  // Letters are added at the end; right after it opens the whole name counts as chosen (the first
  // letter replaces it, ⌫ empties it), as a selected field does. A name starts with a capital.
  const ROWS = ["1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm"];
  const ACCENTS = "éèêëáàâäóôöúùûüíîïçñßæø";
  let fresh = false;
  let shift = false;
  let accents = false;

  function setFresh(on) {
    fresh = on;
    $("#editName").classList.toggle("fresh", on);
  }

  function key(label, fn, cls) {
    const b = el("button", cls ? `osk-key ${cls}` : "osk-key", label);
    b.addEventListener("click", fn);
    return b;
  }

  function drawKeys() {
    const osk = $("#editOsk");
    const name = $("#editName");
    const upper = shift || fresh || !name.value;     // a name starts with a capital
    const typeKey = (ch) => key(upper ? ch.toUpperCase() : ch, () => {
      const was = fresh ? "" : name.value;
      if (was.length >= 40) return;
      name.value = was + (upper ? ch.toUpperCase() : ch);
      shift = false;
      setFresh(false);
      nameChanged();
      drawKeys();
    });
    const rows = (accents ? [ACCENTS.slice(0, 12), ACCENTS.slice(12)] : ROWS).map((r) => {
      const row = el("div", "osk-row");
      row.append(...[...r].map(typeKey));
      return row;
    });
    const last = rows[rows.length - 1];
    const sh = key("", () => { shift = !shift; drawKeys(); }, "osk-wide");
    sh.innerHTML = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 3 3 10.5h4V17h6v-6.5h4z"/></svg>';
    sh.setAttribute("aria-pressed", String(upper));
    sh.setAttribute("aria-label", t("edit.kbd_shift"));
    const back = key("⌫", () => {
      name.value = fresh ? "" : name.value.slice(0, -1);
      setFresh(false);
      nameChanged();
      drawKeys();
    }, "osk-wide");
    back.innerHTML = '<svg viewBox="0 0 24 20" aria-hidden="true"><path d="M8 3h13v14H8l-6-7zM11.5 7l6 6M17.5 7l-6 6"/></svg>';
    back.setAttribute("aria-label", t("edit.kbd_back"));
    last.prepend(sh);
    last.append(back);
    const bottom = el("div", "osk-row");
    const acc = key(accents ? "abc" : "àé", () => { accents = !accents; drawKeys(); }, "osk-wide");
    acc.setAttribute("aria-pressed", String(accents));
    bottom.append(acc,
      key(t("edit.kbd_space"), () => {
        if (!fresh && name.value && !name.value.endsWith(" ") && name.value.length < 40) {
          name.value += " ";
          nameChanged();
        }
      }, "osk-space"),
      key("-", () => {
        if (fresh || name.value.length >= 40) return;
        name.value += "-";
        nameChanged();
      }),
      key(t("edit.kbd_clear"), () => {
        name.value = "";
        setFresh(false);
        drawKeys();
      }, "osk-wide"),
      key(t("edit.kbd_done"), () => keyboard(false), "osk-wide osk-done"));
    osk.replaceChildren(...rows, bottom);
  }

  function keyboard(on) {
    const osk = $("#editOsk");
    if (on === !osk.hidden) return;                 // already so
    osk.hidden = !on;
    $("#editKbd").setAttribute("aria-pressed", String(on));
    shift = false;
    accents = false;
    if (on) {
      setFresh(!!$("#editName").value);
      drawKeys();
    } else {
      setFresh(false);
      if (!$("#editName").value.trim() && draft) $("#editName").value = draft.shown;   // empty: the name stays
    }
  }

  // a page that does not get keys (the panel window on the PC) opens the keyboard when the name is tapped
  const cannotType = () => !document.hasFocus();
  $("#editKbd").addEventListener("click", () => keyboard($("#editOsk").hidden));
  $("#editName").addEventListener("pointerup", () => {
    setTimeout(() => { if (draft && cannotType()) keyboard(true); }, 120);
  });
  $("#editAddCol").addEventListener("click", () => {
    const lay = draft.views[S.view === "vehicle" ? "vehicle" : "foot"];
    if (lay.cols.length >= MAX_COLUMNS) return;
    lay.cols.push([]);
    lay.widths.push(1);
    touched();
    draw();
  });
  $("#editNew").addEventListener("click", (e) => leave(e.currentTarget, () => {
    draft = newDraft();
    changed = true;
    draw();
    const name = $("#editName");
    name.value = draft.shown;
    if (cannotType()) {
      keyboard(true);
    } else {
      name.focus();
      name.select();
    }
  }));
  $("#editRestore").addEventListener("change", (e) => {
    const id = e.target.value;
    if (!id) return;
    if (changed && !confirmLeave()) {
      e.target.value = "";
      return;
    }
    act({ op: "restore", id }, "edit.restored", () => S.remember(id));
  });
  $("#editReset").addEventListener("click", (e) => sure(e.currentTarget, "edit.reset_sure",
    () => act({ op: "reset", id: draft.id }, "edit.reset_done")));
  $("#editDelete").addEventListener("click", (e) => sure(e.currentTarget, "edit.delete_sure", () => {
    if (draft.isNew) stop();
    else act({ op: "delete", id: draft.id }, "edit.deleted");
  }));
  $("#editCancel").addEventListener("click", (e) => leave(e.currentTarget, stop));
  $("#editSave").addEventListener("click", save);
  open.addEventListener("click", start);

  // a select cannot ask twice in its label: changes are lost when another screen comes back, so the
  // restore list says so in the toast and does it on a second choice
  let restoreAsked = 0;
  function confirmLeave() {
    if (Date.now() - restoreAsked < SURE_MS) return true;
    restoreAsked = Date.now();
    S.toast(t("edit.discard_restore"), true);
    return false;
  }

  // ------------------------------------------------------------------ in and out
  function allowed() {
    const l = S.layout;
    return !!l && typeof l.screens_version === "string" && !S.readonly && !TV;
  }

  function start() {
    if (!allowed() || draft) return;
    draft = fromScreen(S.current());
    version = S.layout.screens_version;
    changed = false;
    busy = false;
    open.hidden = true;
    bar.hidden = false;
    S.setEditing(true);
    draw();
  }

  function stop() {
    closePick();
    keyboard(false);
    draft = null;
    changed = false;
    bar.hidden = true;
    for (const b of $$(".blk-edit")) b.remove();
    S.setEditing(false);
    access();
  }

  function access() {
    open.hidden = !allowed() || !!draft;
    if (screenPick) screenPick.classList.toggle("with-edit", !open.hidden);
    if (draft && !allowed()) stop();
  }

  return {
    access,
    layoutChanged() {
      access();
      if (draft) refreshBar();
    },
    viewChanged() {
      closePick();
      if (draft) refreshBar();
    },
    relabel() {
      I18N.apply(open);
      I18N.apply(bar);
      if (!$("#editOsk").hidden) drawKeys();
      if (draft) draw();
    },
    get editing() { return !!draft; },
  };
})();
window.PanelEdit = PanelEdit;
