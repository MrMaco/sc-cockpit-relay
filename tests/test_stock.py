"""bridge/plugins/processors/stock (what you hold, filled in by you) and the crafting window's What I can make
(crafting/make.py): the lots, the page's side, how often a recipe can be made from them and what is missing."""
import json
from types import SimpleNamespace

import pytest

from bridge import plugins
from bridge.plugins.processors.crafting import data as crafting, make, shop
from bridge.plugins.processors.stock import store
from bridge.plugins.processors.stock.window import Window
from test_crafting import LABELS, FakeCore


@pytest.fixture
def game():
    return crafting.extract(FakeCore(), LABELS, "4.10")


def lots(*rows):
    """stock.lot records: (what, amount, quality) for a material, ("item", what, pieces) for an item."""
    out = []
    for i, r in enumerate(rows):
        if r[0] == "item":
            out.append({"id": f"l{i}", "kind": "item", "what": r[1], "name": r[1], "amount": r[2], "quality": 0})
        else:
            out.append({"id": f"l{i}", "kind": "material", "what": r[0], "name": r[0], "amount": r[1], "quality": r[2]})
    return out


class FakeSetup:
    def __init__(self, project, cfg=None):
        self.project = project
        self._cfg = {"channel": "LIVE", "plugins": {}, **(cfg or {})}

    def cfg(self):
        return self._cfg

    def language(self):
        return "en"

    def kb_channel(self, channel):
        return str(channel or self._cfg["channel"]).upper()


# ---------------------------------------------------------------- the lots
def test_a_lot_is_checked():
    assert store.lot({"kind": "material", "what": "Copper", "amount": "0.4", "quality": "640", "where": " Orison "}) == {
        "kind": "material", "what": "Copper", "name": "Copper", "amount": 0.4, "quality": 640, "where": "Orison",
        "place": ""}
    assert store.lot({"what": "Iron", "amount": 1, "where": "Orison", "place": " Stanton2_Orison "})["place"] == "Stanton2_Orison"
    assert store.lot({"kind": "item", "what": "salvage_part_01", "name": "Salvage Part", "amount": 2.6})["amount"] == 3.0
    assert store.lot({"what": "Iron", "amount": 1, "quality": ""})["quality"] == 0            # empty is 0
    for bad in ({"what": "", "amount": 1}, {"what": "Iron", "amount": 0}, {"what": "Iron", "amount": "lots"},
                {"what": "Iron", "amount": 1, "quality": 1001}, {"what": "Iron", "amount": 1, "kind": "ship"},
                {"what": "Iron", "amount": store.MAX_SCU + 1}):
        with pytest.raises(ValueError):
            store.lot(bad)
    assert store.lot({"what": "Co\x00pper\n", "amount": 1})["what"] == "Copper"               # no control characters


def test_the_lots_are_kept_per_channel(tmp_path):
    assert store.store_path(tmp_path, "LIVE") == tmp_path / "cache" / "stock.json"
    assert store.store_path(tmp_path, "PTU") == tmp_path / "cache" / "stock-PTU.json"
    st = store.StockStore(tmp_path / "cache" / "stock.json")
    a = st.add({"what": "Copper", "amount": 0.5, "quality": 900, "where": "Orison"})
    b = st.add({"what": "Copper", "amount": 0.3, "quality": 400})
    st.change(b["id"], {"amount": 0.35})
    again = store.StockStore(tmp_path / "cache" / "stock.json").lots()
    assert [(r["what"], r["amount"], r["quality"]) for r in again] == [("Copper", 0.5, 900), ("Copper", 0.35, 400)]
    st.remove(a["id"])
    with pytest.raises(ValueError):
        st.remove(a["id"])
    with pytest.raises(ValueError):
        st.change("gone", {"amount": 1})
    # a craft takes its part off (a lot that runs out goes) and puts what it made on, in one write; a lot that is
    # gone or has less than it takes refuses the craft with nothing changed
    c = st.add({"kind": "item", "what": "salvage_part_01", "amount": 2})
    for bad in ([{"id": "gone", "amount": 1}], [{"id": b["id"], "amount": 0.36}], [{"id": b["id"], "amount": 0.2}] * 2,
                [], "all", ["nonsense", {"id": b["id"], "amount": "x"}]):
        with pytest.raises(ValueError):
            st.craft(bad)
    assert [(r["id"], r["amount"]) for r in st.lots()] == [(b["id"], 0.35), (c["id"], 2.0)]
    changes = st.craft([{"id": b["id"], "amount": 0.1}, {"id": c["id"], "amount": 2}],
                       {"kind": "item", "what": "BP_rifle_cls", "name": "Rifle", "amount": 1, "where": "Area18"})
    lots = st.lots()
    assert [(r["what"], r["amount"], r["where"]) for r in lots] == [("Copper", 0.25, ""), ("BP_rifle_cls", 1.0, "Area18")]
    assert [(x["id"], x["delta"]) for x in changes] == [(b["id"], -0.1), (c["id"], -2.0), (lots[1]["id"], 1.0)]
    st.craft([{"id": b["id"], "amount": 0.05}], {"kind": "item", "what": "BP_rifle_cls", "name": "Rifle", "amount": 1,
                                                 "where": "Area18"})
    assert [(r["what"], r["amount"]) for r in st.lots()] == [("Copper", 0.2), ("BP_rifle_cls", 2.0)]   # stacked
    assert st.undo(changes) == 3                        # the salvage part comes back, one rifle goes, copper back
    assert sorted((r["what"], r["amount"]) for r in st.lots()) == [("BP_rifle_cls", 1.0), ("Copper", 0.3),
                                                                   ("salvage_part_01", 2.0)]
    st.remove(next(r["id"] for r in st.lots() if r["what"] == "salvage_part_01"))
    st.remove(next(r["id"] for r in st.lots() if r["what"] == "BP_rifle_cls"))
    st.change(b["id"], {"amount": 0.25})
    # a broken or old file starts empty; a broken lot in it is dropped
    (tmp_path / "cache" / "stock.json").write_text(json.dumps({"version": 1, "lots": [
        {"id": "x", "what": "Iron", "amount": 1, "quality": 5}, {"what": "", "amount": 1}, "nope"]}))
    assert [r["id"] for r in store.StockStore(tmp_path / "cache" / "stock.json").lots()] == ["x"]
    (tmp_path / "cache" / "stock.json").write_text("{")
    assert store.StockStore(tmp_path / "cache" / "stock.json").lots() == []


def test_at_most_so_many_lots(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "MAX_LOTS", 2)
    st = store.StockStore(tmp_path / "stock.json")
    st.add({"what": "Iron", "amount": 1})
    st.add({"what": "Iron", "amount": 1})
    with pytest.raises(ValueError, match="At most 2"):
        st.add({"what": "Iron", "amount": 1})


# ---------------------------------------------------------------- the inventory page's side
def test_the_page_groups_lots_and_offers_the_names(game, tmp_path):
    crafting.write(game, tmp_path / "cache" / "sc")
    w = Window(FakeSetup(tmp_path))
    st = w.post("lot", {"op": "add", "kind": "material", "what": "Copper", "name": "Copper", "amount": 0.5,
                        "quality": 900})
    st = w.post("lot", {"op": "add", "kind": "material", "what": "Copper", "amount": 0.25, "quality": 300})
    st = w.post("lot", {"op": "add", "kind": "item", "what": "salvage_part_01", "name": "Salvage Part", "amount": 3})
    assert st["channel"] == "LIVE" and st["language"] == "en" and len(st["lots"]) == 3
    assert st["totals"] == [
        {"kind": "material", "what": "Copper", "name": "Copper", "amount": 0.75, "best": 900, "lots": 2, "avg": 700},
        {"kind": "item", "what": "salvage_part_01", "name": "Salvage Part", "amount": 3.0, "best": 0, "lots": 1, "avg": 0}]
    assert [(m["id"], m["used"]) for m in st["materials"]] == [("Aslarite", 2), ("Copper", 2), ("Iron", 4), ("Titanium", 2)]
    assert st["items"] == [{"id": "salvage_part_01", "name": "Salvage Part", "used": 1}]
    one = st["lots"][1]["id"]
    st = w.post("lot", {"op": "change", "id": one, "quality": 350})
    assert st["lots"][1]["quality"] == 350 and st["lots"][1]["amount"] == 0.25
    st = w.post("lot", {"op": "remove", "id": one})
    assert len(st["lots"]) == 2
    with pytest.raises(ValueError):
        w.post("lot", {"op": "burn"})
    with pytest.raises(ValueError):
        w.post("use", {"used": "all"})
    with pytest.raises(LookupError):
        w.get("nothing", {})
    # Made one in the crafting window says its channel: PTU keeps its own lots
    w.post("lot", {"op": "add", "what": "Iron", "amount": 1, "channel": "PTU"})
    assert len(w.state()["lots"]) == 2 and len(w.state("PTU")["lots"]) == 1
    ptu = w.state("PTU")["lots"][0]["id"]
    got = w.post("use", {"used": [{"id": ptu, "amount": 0.4}], "channel": "ptu"})
    assert got["changed"] == 1 and got["channel"] == "PTU" and got["lots"][0]["amount"] == 0.6
    assert w.channel("NOPE") == "LIVE"
    # without the game data the page still works, without names
    assert Window(FakeSetup(tmp_path / "empty")).state()["materials"] == []


# ---------------------------------------------------------------- What I can make
def test_how_often_a_recipe_can_be_made(game):
    # the rifle: frame Iron 0.3, regulator Copper 0.2, cabling Copper 0.1
    rows = {r["bp"]: r for r in make.plan(game, lots(("Iron", 1.0, 700), ("Copper", 0.35, 950), ("Copper", 0.5, 400)))}
    rifle = rows["BP_CRAFT_volt_sniper"]
    assert rifle["times"] == 2 and rifle["missing"] == []                  # copper 0.85 / 0.3; iron 1.0 / 0.3 → 3
    # one craft takes the best lots: the regulator gets 950, the cabling what is left of it (0.15 of 950)
    assert rifle["quality"] == [{"slot": "Frame", "quality": 700}, {"slot": "Regulator", "quality": 950},
                                {"slot": "Cabling", "quality": 950}]
    assert sorted((u["id"], u["amount"]) for u in rifle["uses"]) == [("l0", 0.3), ("l1", 0.3)]
    # the IonWave's case wants titanium of 500 or better: the 300 lot does not count
    rows = {r["bp"]: r for r in make.plan(game, lots(("Copper", 3, 0), ("Titanium", 5, 300), ("Titanium", 1, 600)))}
    plant = rows["BP_CRAFT_ionwave"]
    assert plant["times"] == 0 and plant["missing"] == [
        {"what": "Titanium", "unit": "scu", "amount": 1.0, "min": 500, "below": 5.0}]
    assert make.plan(game, lots(("Copper", 3, 0), ("Titanium", 4, 600)), {"BP_CRAFT_ionwave"})[0]["times"] == 2
    # nothing held: every recipe with what it lacks, the closest first
    rows = make.plan(game, [])
    assert [r["times"] for r in rows] == [0] * 5 and all(r["missing"] for r in rows)
    assert rows[-1]["bp"] == "BP_CRAFT_core"                               # three materials missing


def test_made_one_gets_per_slot_what_it_takes_and_could_take(game):
    """For the Made one window: per slot what it needs, the bridge's pick (the best lots) and every lot that could
    give all of it alone (good enough, enough of it), the best first; the class of what it makes."""
    rows = {r["bp"]: r for r in make.plan(game, lots(("Iron", 1.0, 700), ("Iron", 0.2, 990), ("Copper", 0.35, 950),
                                                     ("Copper", 0.5, 400)))}
    rifle = rows["BP_CRAFT_volt_sniper"]
    assert rifle["item"] == game["blueprints"]["BP_CRAFT_volt_sniper"]["item"]
    frame, regulator, cabling = rifle["slots"]
    assert (frame["slot"], frame["name"], frame["unit"], frame["need"], frame["min"]) == ("Frame", "Iron", "scu", 0.3, 0)
    assert [(x["id"], x["amount"], x["quality"]) for x in frame["took"]] == [("l1", 0.2, 990), ("l0", 0.1, 700)]
    assert [(x["id"], x["quality"], x["have"]) for x in frame["options"]] == [("l0", 700, 1.0)]   # 0.2 is too little
    assert [x["id"] for x in regulator["options"]] == ["l2", "l3"] and regulator["took"][0]["id"] == "l2"
    assert all(x["quality"] >= cabling["min"] for x in cabling["options"])


def test_counting_spares_better_material(game):
    """The count takes the lowest lots that are good enough, so two crafts are not spoilt by one good lot."""
    rows = {r["bp"]: r for r in make.plan(game, lots(("Copper", 1.0, 900), ("Copper", 1.0, 100),
                                                     ("Titanium", 2.0, 500), ("Titanium", 2.0, 800)))}
    plant = rows["BP_CRAFT_ionwave"]                                       # copper 1.0 any, titanium 2.0 at 500+
    assert plant["times"] == 2
    assert plant["quality"] == [{"slot": "Voltage Regulator", "quality": 900}, {"slot": "Case", "quality": 800}]


def test_a_recipe_that_asks_for_fewer_slots(game):
    """Thorn Legs ask for 1 of their 2 slots (iron 0.2, or 2 salvage parts): either will do."""
    legs = {r["bp"]: r for r in make.plan(game, lots(("item", "Salvage Part", 5)))}["BP_CRAFT_legs"]
    assert legs["times"] == 2 and legs["uses"] == [{"id": "l0", "amount": 2.0}]
    legs = {r["bp"]: r for r in make.plan(game, lots(("Iron", 1.0, 0), ("item", "salvage_part_01", 2)))}["BP_CRAFT_legs"]
    assert legs["times"] == 5                                              # the slots that make it most often
    legs = {r["bp"]: r for r in make.plan(game, lots(("Iron", 0.1, 0)))}["BP_CRAFT_legs"]
    assert legs["missing"] == [{"what": "Iron", "unit": "scu", "amount": pytest.approx(0.1), "min": 0, "below": 0}]
    assert len(make.choices({"slots": [1, 2, 3], "pick": 2})) == 3 and make.choices({"slots": [1, 2]}) == [[1, 2]]


def test_your_blueprints_only_and_at_most_99(game):
    rows = make.plan(game, lots(("Iron", 1000, 0), ("Copper", 1000, 0)), {"BP_CRAFT_volt_sniper", "BP_CRAFT_nope"})
    assert [(r["bp"], r["times"], r["owned"]) for r in rows] == [("BP_CRAFT_volt_sniper", make.MAX_TIMES, True)]
    assert make.plan(game, lots(("Iron", 1, 0)), set()) == []


def test_the_shopping_list_says_what_you_hold(game, tmp_path):
    lst = shop.ListStore(tmp_path / "list.json")
    lst.add("BP_CRAFT_volt_sniper", 2)                                     # copper 0.6 at 1,000+ …
    lst.add("BP_CRAFT_ionwave")                                            # … and 1.0 at 900+
    totals = shop.shopping(game, lst.snapshot())["totals"]
    by = {t["id"]: t for t in make.have(totals, lots(("Copper", 0.8, 1000), ("Copper", 0.5, 950), ("Copper", 2, 100)))}
    # the 1,000 row takes 0.6 of the 1,000 lot first; the 900 row gets the rest of it (0.2) and the 950 lot
    assert [(b["quality"], b["have"]) for b in by["Copper"]["by"]] == [(1000, 0.6), (900, 0.7)]
    assert by["Copper"]["have_all"] == 3.3 and by["Iron"]["have_all"] == 0
    assert all(b["have"] == 0 for b in by["Iron"]["by"])


# ---------------------------------------------------------------- between plugins: provides / provided
def test_plugins_give_what_they_keep_to_another_page(game, tmp_path):
    from bridge.plugins.processors.missions import data as missions, owned

    setup = FakeSetup(tmp_path)
    assert plugins.provided("stock.lot", setup) == ("stock", [])            # on by default: no lots yet
    store.StockStore(store.store_path(tmp_path, "LIVE")).add({"what": "Iron", "amount": 1, "quality": 5})
    name, got = plugins.provided("stock.lot", setup)
    assert name == "stock" and set(got[0]) == {"id", "what", "kind", "name", "amount", "quality", "where"}
    setup._cfg["plugins"] = {"stock": {"enabled": False}}
    assert plugins.provided("stock.lot", setup) is None
    # the blueprints you have: from missions.json and cache/blueprints.json, none without the file
    assert plugins.provided("blueprints.owned", setup) is None
    missions.write({"version": missions.VERSION, "blueprints": {"BP_CRAFT_volt_sniper": {"name": "Zenith"},
                                                                 "BP_CRAFT_core": {"name": "Explorer Core"}},
                    "defaults": ["BP_CRAFT_core"]}, tmp_path / "cache" / "sc")
    owned.Store(owned.store_path(tmp_path, "LIVE")).tick("BP_CRAFT_volt_sniper", True)
    name, got = plugins.provided("blueprints.owned", setup)
    assert name == "missions" and {r["blueprint"]: r["how"] for r in got} == {
        "BP_CRAFT_core": "start", "BP_CRAFT_volt_sniper": "tick"}
    assert plugins.provided("nothing.such", setup) is None


def test_searching_recipes_on_a_material(game, tmp_path, monkeypatch):
    """The crafting window's recipes carry what they take (window.uses), for the material filter, and which are
    your blueprints (plugin missions) for Only my blueprints."""
    from bridge import keybinds
    from bridge.plugins.processors.crafting.window import Window as CraftingWindow, uses
    from bridge.plugins.processors.missions import data as missions

    assert uses(game["blueprints"]["BP_CRAFT_volt_sniper"]) == [["m", "Iron", 0.3, 0], ["m", "Copper", 0.3, 0]]
    assert uses(game["blueprints"]["BP_CRAFT_ionwave"]) == [["m", "Copper", 1.0, 0], ["m", "Titanium", 2.0, 500]]
    assert uses(game["blueprints"]["BP_CRAFT_legs"]) == [["m", "Iron", 0.2, 0], ["i", "salvage_part_01", 2.0, 0]]
    monkeypatch.setattr(keybinds, "channels", lambda cfg: {"LIVE": None})
    crafting.write(game, tmp_path / "cache" / "sc")
    w = CraftingWindow(FakeSetup(tmp_path))
    state = w.state(None)
    assert state["owned"] is False and not any(r["mine"] for r in state["recipes"])
    assert state["items"] == {"salvage_part_01": "Salvage Part"}
    copper = sorted(r["bp"] for r in state["recipes"] if any(u[:2] == ["m", "Copper"] for u in r["uses"]))
    assert copper == ["BP_CRAFT_ionwave", "BP_CRAFT_volt_sniper"]
    missions.write({"version": missions.VERSION, "blueprints": {"BP_CRAFT_core": {"name": "Explorer Core"}},
                    "defaults": ["BP_CRAFT_core"]}, tmp_path / "cache" / "sc")
    state = w.state(None)
    assert state["owned"] is True and [r["bp"] for r in state["recipes"] if r["mine"]] == ["BP_CRAFT_core"]


def test_the_crafting_window_counts_from_your_lots(game, tmp_path):
    from bridge.plugins.processors.crafting.window import Window as CraftingWindow
    from bridge.plugins.processors.missions import data as missions

    crafting.write(game, tmp_path / "cache" / "sc")
    setup = FakeSetup(tmp_path)
    w = CraftingWindow(setup)
    st = store.StockStore(store.store_path(tmp_path, "LIVE"))
    st.add({"what": "Iron", "amount": 1.0, "quality": 600})
    st.add({"what": "Copper", "amount": 0.3, "quality": 1000})
    got = w.make(None)
    assert (got["channel"], got["stock"], got["lots"], got["owned"], got["every"]) == ("LIVE", "stock", 2, None, True)
    assert [(r["bp"], r["times"]) for r in got["rows"] if r["times"]] == [("BP_CRAFT_legs", 5), ("BP_CRAFT_volt_sniper", 1)]
    # with the plugin missions' blueprints only those, unless you ask for every recipe
    missions.write({"version": missions.VERSION, "blueprints": {"BP_CRAFT_core": {"name": "Explorer Core"}},
                    "defaults": ["BP_CRAFT_core"]}, tmp_path / "cache" / "sc")
    got = w.make(None)
    assert got["owned"] == "missions" and not got["every"] and [r["bp"] for r in got["rows"]] == ["BP_CRAFT_core"]
    assert len(w.make(None, every=True)["rows"]) == 5
    # the shopping list says what you hold; a list you share does not
    w.change_list({"op": "add", "bp": "BP_CRAFT_volt_sniper"})
    listed = w.listed("LIVE", game, w.store("LIVE").snapshot())           # what state and the list changes answer
    copper = next(t for t in listed["totals"] if t["id"] == "Copper")
    assert listed["stock"] == "stock" and copper["by"][0]["have"] == pytest.approx(0.3)
    shared = w.make_share({"name": "mine"})
    assert "have" not in json.dumps(shared) and "stock" not in json.dumps(shared)
    # without the plugin stock: no lots and nothing about holding
    setup._cfg["plugins"] = {"stock": {"enabled": False}}
    assert w.make(None)["stock"] is None and "stock" not in w.listed("LIVE", game, w.store("LIVE").snapshot())
    with pytest.raises(ValueError):
        CraftingWindow(FakeSetup(tmp_path / "nothing")).make(None)


def test_the_page_uses_known_keys():
    import re
    from pathlib import Path

    from bridge.i18n import catalog

    dash = Path(__file__).resolve().parent.parent / "dash"
    en = catalog("en")
    src = (dash / "stock.js").read_text(encoding="utf-8") + (dash / "stock.html").read_text(encoding="utf-8")
    keys = set(re.findall(r'\bt\("([a-z0-9_.]+)"', src)) | set(re.findall(r'data-i18n="([^"]+)"', src))
    keys |= {k.split(":")[1] for attr in re.findall(r'data-i18n-attr="([^"]+)"', src) for k in attr.split(";")}
    assert len(keys) > 20
    assert [k for k in keys if k not in en and f"{k}.one" not in en] == [] and "tray.stock" in en
    for page in ("stock.js", "crafting.js"):
        js = (dash / page).read_text(encoding="utf-8")
        assert not re.search(r"\?\.[a-zA-Z_(\[]|\?\?", js), page                  # Chromium 69: no ?. or ??


# ---------------------------------------------------------------- From your contracts (contracts.py)
from bridge.plugins.processors.stock import contracts                                   # noqa: E402


def done_line(t, title, kind="Contract Complete"):
    return (f'<{t}.120Z> [Notice] <SHUDEvent_OnNotification> Added notification "{kind}: {title}: " [25] to queue. '
            f'New queue size: 1, MissionId: [00000000-0000-0000-0000-000000000000], ObjectiveId: [] [Team_CoreGameplay]\n')


def fx(titles, gives=(), asks=(), random=False):
    """A contract.effects record: gives and asks as (name, amount) or (name, amount, "scu")."""
    def rows(xs):
        return [{"name": x[0], "cls": "", "amount": x[1], "unit": x[2] if len(x) > 2 else ""} for x in xs]
    return {"titles": list(titles), "gives": rows(gives), "asks": rows(asks), "random": random}


MISSIONS_FX = [
    fx(["Ship In Distress"], [("Falston Jumpsuit", 1), ("People's Alliance Hat", 1)]),
    fx(["Ship In Distress"]),                                            # the same title, later: nothing
    fx(["Tricky Ambush"], [("MG Scrip", 2)]),
    fx(["Tricky Ambush"], [("MG Scrip", 2)]),                            # the same twice: still sure
    fx(["Yellow Lvl. Contract: Protect ~mission(objects) and Escort Employees"], [("MG Scrip", 3)]),
    fx(["Yellow Lvl. Contract: Protect ~mission(objects) and Escort Employees"], [("MG Scrip", 2)]),
    fx(["Most Special Wolf"], [("Antium Helmet", 1)]),                   # missions knows his too, without asks
    fx(["Lucky Find"], random=True),
    fx(["~mission(Contractor|Title)"], [("Nothing", 1)]),                # hardly more than a placeholder
    fx(["Deliver Cargo to ~mission(Location)"]),
]
WIKELO_FX = [
    fx(["Most Special Wolf"], [("Antium Helmet", 1), ("Antium Core", 1)], [("Wikelo Favor", 5)]),
    fx(["Very Hungry"], [], [("Vestal Water", 1), ("Quantanium", 2, "scu")]),
]


def test_a_contract_title_means_this_for_your_lots():
    res = contracts.Resolver([("missions", MISSIONS_FX), ("wikelo", WIKELO_FX)])
    e = res.effect("ship in  distress")
    assert e["how"] == "gives" and e["first"] and e["key"] == "ship in distress" and e["title"] == "Ship In Distress"
    e = res.effect("Tricky Ambush")
    assert e["how"] == "gives" and not e["first"] and e["gives"][0]["amount"] == 2
    e = res.effect("Yellow Lvl. Contract: Protect Data and Escort Employees")
    assert e["how"] == "unsure" and e["title"] == "Yellow Lvl. Contract: Protect [objects] and Escort Employees"
    assert sorted(o[0]["amount"] for o in e["options"]) == [2, 3]
    e = res.effect("Most Special Wolf")                               # the plugin that says what it asks counts
    assert e["asks"] == [{"name": "Wikelo Favor", "cls": "", "amount": 5, "unit": ""}] and len(e["gives"]) == 2
    assert res.effect("Lucky Find")["how"] == "random"
    assert res.effect("Deliver Cargo to Orison") == {"title": "Deliver Cargo to [Location]", "how": "none"}
    assert res.effect("Bounty Hunting") is None and res.effect("Anything") is None      # no plugin knows these
    assert not contracts.Resolver([]) and not contracts.Resolver([("missions", [])])


def test_missions_and_wikelo_say_what_their_contracts_do():
    from bridge.plugins.processors.missions import data as missions
    from bridge.plugins.processors.wikelo import data as wikelo

    got = missions.effects({"contracts": [
        {"raw": "Ship In Distress", "items": [{"name": "Falston Jumpsuit", "kind": "Clothing", "amount": 1},
                                             {"name": "Kruger L-21 Wolf", "kind": "NOITEM Vehicle", "amount": 1}]},
        {"raw": "Snow Snipe", "alt": ["Snow Snipe Again"],
         "items": [{"name": "1× Zenith Rifle / 20× Zenith Battery", "kind": "one of", "amount": 1}]},
        {"raw": "Two Bundles", "items": [{"name": "1× A", "kind": "one of", "amount": 1},
                                         {"name": "1× B", "kind": "one of", "amount": 1}]},
        {"raw": "", "title": "[Contractor]", "items": []}]})
    assert got == [
        {"titles": ["Ship In Distress"], "gives": [{"name": "Falston Jumpsuit", "cls": "", "amount": 1, "unit": ""}],
         "asks": [], "random": False},
        {"titles": ["Snow Snipe", "Snow Snipe Again"], "asks": [], "random": False,
         "gives": [{"name": "Zenith Rifle", "cls": "", "amount": 1, "unit": ""},
                   {"name": "Zenith Battery", "cls": "", "amount": 20, "unit": ""}]},
        {"titles": ["Two Bundles"], "gives": [], "asks": [], "random": True}]
    game = {"vehicles": True, "contracts": [
        {"title": "Most Special Wolf", "kind": "vehicle",
         "asks": [{"cls": "Carryable_favor", "name": "Wikelo Favor", "min": 5},
                  {"cls": "res:Quantanium", "name": "Quantanium", "min": 2.5, "unit": "scu"}],
         "gives": [{"cls": "KRIG_Wolf", "name": "Kruger L-21 Wolf", "amount": 1, "vehicle": True},
                   {"one_of": [{"cls": "antium_helmet", "name": "Antium Helmet", "amount": 1},
                               {"cls": "KRIG_Wolf_2", "name": "Wolf Two", "amount": 1, "vehicle": True}]},
                   {"blueprints": ["Antium Helmet"], "chance": 1.0}]},
        {"title": "Two Bundles", "kind": "item", "asks": [],
         "gives": [{"one_of": [{"cls": "a", "name": "A", "amount": 1}]}, {"one_of": [{"cls": "b", "name": "B", "amount": 1}]}]}]}
    wolf, two = wikelo.effects(game)
    assert wolf == {"titles": ["Most Special Wolf"], "random": False,
                    "gives": [{"name": "Antium Helmet", "cls": "antium_helmet", "amount": 1, "unit": ""}],
                    "asks": [{"name": "Wikelo Favor", "cls": "Carryable_favor", "amount": 5, "unit": ""},
                             {"name": "Quantanium", "cls": "res:Quantanium", "amount": 2.5, "unit": "scu"}]}
    assert two["random"] and two["gives"] == []
    # a wikelo.json from before the ships were marked: nothing of what a ship contract gives
    del game["vehicles"]
    assert wikelo.effects(game)[0]["gives"] == []


def test_what_contracts_give_and_take_goes_on_your_lots_and_comes_back_off(tmp_path):
    st = store.StockStore(tmp_path / "stock.json")
    scrip = st.add({"kind": "item", "what": "MG Scrip", "amount": 10})
    lo = st.add({"kind": "item", "what": "Vestal Water", "amount": 1, "quality": 100})
    hi = st.add({"kind": "item", "what": "vestal water", "amount": 5, "quality": 900})
    quant = st.add({"kind": "material", "what": "Quantanium", "amount": 1.0, "quality": 500})
    changes, short = st.apply(
        [{"name": "MG Scrip", "amount": 270}, {"name": "Strata Helmet", "cls": "strata_helmet", "amount": 1}],
        [{"name": "Vestal Water", "amount": 2}, {"name": "Quantanium", "cls": "res:Quantanium", "amount": 2.5, "unit": "scu"},
         {"name": "Wikelo Favor", "amount": 5}])
    by = {r["name"]: r for r in st.lots()}
    assert by["MG Scrip"]["amount"] == 280 and by["MG Scrip"]["id"] == scrip["id"]        # on the first lot of it
    assert by["Strata Helmet"]["quality"] == 0 and by["Strata Helmet"]["kind"] == "item"
    assert [r["amount"] for r in st.lots() if r["what"].lower() == "vestal water"] == [4]     # the lowest quality first
    assert lo["id"] not in {r["id"] for r in st.lots()} and quant["id"] not in {r["id"] for r in st.lots()}
    assert short == [{"name": "Quantanium", "cls": "res:Quantanium", "unit": "scu", "amount": 1.5},
                     {"name": "Wikelo Favor", "cls": "", "unit": "", "amount": 5}]
    assert {(c["name"], c["delta"]) for c in changes} == {("MG Scrip", 270), ("Strata Helmet", 1), ("Vestal Water", -1),
                                                         ("vestal water", -1), ("Quantanium", -1.0)}
    # you trade 30 scrip away by hand; undo takes back only what the contract changed
    st.change(scrip["id"], {"amount": 250})
    assert st.undo(changes) == 5
    by = {(r["name"], r["quality"]): r["amount"] for r in st.lots()}
    assert by == {("Vestal Water", 100): 1, ("vestal water", 900): 5, ("Quantanium", 500): 1.0}
    lots = {r["id"]: r for r in st.lots()}
    assert lots[hi["id"]]["amount"] == 5 and lots[lo["id"]]["amount"] == 1 and lots[quant["id"]]["amount"] == 1.0
    assert "Strata Helmet" not in {r["name"] for r in st.lots()}
    assert scrip["id"] not in lots                                    # 250 - 270: nothing left of that lot
    assert st.apply([], []) == ([], [])


class ContractSetup(FakeSetup):
    def __init__(self, project, folder):
        super().__init__(project)
        self.folder = folder

    def channels(self, cfg):
        return [{"name": "LIVE", "dir": self.folder, "exe": None}] if self.folder else []


def test_the_box_from_your_contracts(tmp_path, monkeypatch, caplog):
    import logging

    folder = tmp_path / "LIVE"
    (folder / "logbackups").mkdir(parents=True)
    old = [done_line("2026-08-16T19:54:39", "Ship In Distress"), done_line("2026-08-16T20:10:00", "Tricky Ambush"),
           done_line("2026-08-16T20:10:00", "Tricky Ambush"),            # twice in the same second: twice
           done_line("2026-08-17T10:00:00", "Ship In Distress"), done_line("2026-08-17T11:00:00", "Bounty Hunting"),
           done_line("2026-08-17T12:00:00", "Yellow Lvl. Contract: Protect Data and Escort Employees"),
           done_line("2026-08-17T12:30:00", "Very Hungry"), done_line("2026-08-17T12:40:00", "Tricky Ambush", "Contract Failed")]
    (folder / "logbackups" / "Game Build(1).log").write_text("".join(old), encoding="utf-8")
    (folder / "Game.log").write_text("".join(old[3:]), encoding="utf-8")   # the same lines again: counted once
    project = tmp_path / "project"
    store.StockStore(store.store_path(project, "LIVE")).add({"kind": "item", "what": "Vestal Water", "amount": 3})
    sources = [("missions", MISSIONS_FX), ("wikelo", WIKELO_FX)]
    monkeypatch.setattr(plugins, "provided_all", lambda kind, setup, channel=None: sources if kind == "contract.effects" else [])
    w = Window(ContractSetup(project, folder))
    caplog.set_level(logging.INFO, logger="bridge.stock")
    d = w.get("contracts", {"opened": "1"})
    p = d["past"]
    assert (d["started"], d["logs"], d["read"], p["completed"], p["since"]) == ("", 2, 2, 7, "2026-08-16T19:54:39Z")
    assert p["contracts"] == 4 and p["waiting"] == 1 and p["first_titles"] == ["Ship In Distress"]
    assert [(g["name"], g["amount"]) for g in p["gives"]] == [("Falston Jumpsuit", 1), ("MG Scrip", 4),
                                                             ("People's Alliance Hat", 1)]
    assert [(a["name"], a["amount"], a["unit"]) for a in p["asks"]] == [("Quantanium", 2, "scu"), ("Vestal Water", 1, "")]
    assert [(s["title"], s["how"], s["n"]) for s in p["skipped"]] == [
        ("Yellow Lvl. Contract: Protect [objects] and Escort Employees", "unsure", 1)]
    assert not contracts.journal_path(project, "LIVE").exists()           # looking changes nothing
    line = [r.getMessage() for r in caplog.records if r.getMessage().startswith("ST01")][-1]
    assert line.startswith("ST01 OK - contracts read (LIVE): 7 completed in 2 logs (2 read now); before Count my past "
                           "contracts: 4 of them give or take something: +1 Falston Jumpsuit, +4 MG Scrip")
    assert "1 not counted; 1 not in the game data" in line
    assert w.get("contracts", {})["read"] == 0                            # a log is read again only when it changed
    # Count my past contracts: all at once, one entry, a backup of the lots as they were
    caplog.clear()
    d = w.post("contracts", {"op": "past"})
    assert d["started"] and d["counted"][0]["kind"] == "past" and d["counted"][0]["n"] == 4 and d["total"] == 4
    lots = {r["name"]: r["amount"] for r in d["state"]["lots"]}
    assert lots == {"Vestal Water": 2, "Falston Jumpsuit": 1, "People's Alliance Hat": 1, "MG Scrip": 4}
    # the form offers what contracts give and Wikelo asks for, besides the recipes' names
    assert {"MG Scrip", "Wikelo Favor", "Vestal Water"} <= {m["name"] for m in d["state"]["items"]}
    assert "Quantanium" in {m["name"] for m in d["state"]["materials"]}
    assert d["counted"][0]["short"] == [{"name": "Quantanium", "cls": "", "unit": "scu", "amount": 2}]
    backups = list((project / "backups" / "stock").glob("stock-*.json"))
    assert len(backups) == 1 and json.loads(backups[0].read_text())["lots"][0]["amount"] == 3
    msg = [r.getMessage() for r in caplog.records if r.getMessage().startswith("ST02")]
    assert msg[0].startswith("ST02 OK - past contracts counted (LIVE): 4 of 7 completed contracts: +1 Falston Jumpsuit")
    assert "not on your lots: 2 SCU Quantanium" in msg[0] and "backup: backups/stock/stock-" in msg[0]
    text = contracts.journal_path(project, "LIVE").read_text(encoding="utf-8")
    assert "Protect Data" not in text and "Bounty" not in text            # nothing of the logs' own text
    with pytest.raises(ValueError):
        w.post("contracts", {"op": "past"})
    # a new contract in the log counts when the page opens; the first-time one does not count again
    with open(folder / "Game.log", "a", encoding="utf-8") as fh:
        fh.write(done_line("2026-12-28T01:20:00", "Tricky Ambush") + done_line("2026-12-28T01:30:00", "Ship In Distress")
                 + done_line("2026-12-28T01:40:00", "Lucky Find"))
    caplog.clear()
    d = w.get("contracts", {"opened": "1"})
    assert d["read"] == 1 and [(e["title"], e["kind"]) for e in d["counted"]] == [("Tricky Ambush", "contract"),
                                                                                  ("Lucky Find", "contract")]
    assert d["counted"][1]["skipped"][0]["how"] == "random" and d["waiting"] == 1
    assert {r["name"]: r["amount"] for r in d["state"]["lots"]}["MG Scrip"] == 6
    assert [e["kind"] for e in d["entries"]] == ["contract", "contract", "past"]               # the latest first
    assert d["entries"][1]["undo"] and not d["entries"][0]["undo"] and "changes" not in d["entries"][0]
    msgs = [r.getMessage() for r in caplog.records]
    assert "ST01 OK - counted (LIVE): Tricky Ambush: +2 MG Scrip" in msgs
    assert "ST01 OK - not counted (LIVE): Lucky Find: the game picks one of several rewards" in msgs
    assert w.get("contracts", {})["counted"] == []                        # counted once
    # a trade by hand, then Undo of the past contracts: your trade stays
    scrip = next(r for r in w.state()["lots"] if r["name"] == "MG Scrip")
    w.post("lot", {"op": "change", "id": scrip["id"], "amount": 10})
    past = d["entries"][2]["id"]
    caplog.clear()
    d = w.post("contracts", {"op": "undo", "id": past})
    lots = {r["name"]: r["amount"] for r in d["state"]["lots"]}
    assert lots == {"Vestal Water": 3, "MG Scrip": 6} and d["entries"][2]["undone"] and not d["entries"][2]["undo"]
    assert caplog.records[-1].getMessage().startswith("ST02 OK - undone (LIVE): past contracts (4): -1 Falston Jumpsuit")
    with pytest.raises(ValueError):
        w.post("contracts", {"op": "undo", "id": past})
    assert caplog.records[-1].getMessage() == "ST02 FAIL - undo (LIVE): undone already"
    with pytest.raises(ValueError):
        w.post("contracts", {"op": "burn"})
    # what the journal keeps comes back after a restart
    again = Window(ContractSetup(project, folder)).get("contracts", {})
    assert again["started"] == d["started"] and len(again["entries"]) == 3 and again["counted"] == []


def test_the_box_without_logs_or_contract_data(tmp_path, monkeypatch, caplog):
    import logging

    caplog.set_level(logging.INFO, logger="bridge.stock")
    monkeypatch.setattr(plugins, "provided_all", lambda kind, setup, channel=None: [])
    d = Window(ContractSetup(tmp_path, None)).get("contracts", {"opened": "1"})
    assert d["log"] is False and d["data"] is False
    assert caplog.records[-1].getMessage().startswith("ST01 FAIL - contracts read (LIVE): no game folder for LIVE")
    folder = tmp_path / "LIVE"
    folder.mkdir()
    (folder / "Game.log").write_text(done_line("2026-12-28T01:20:00", "Tricky Ambush"), encoding="utf-8")
    w = Window(ContractSetup(tmp_path, folder))
    d = w.get("contracts", {"opened": "1"})
    assert d["log"] and d["data"] is False and d["completed"] == 1
    assert caplog.records[-1].getMessage() == ("ST01 FAIL - contracts read (LIVE): 1 completed contracts in 1 logs (1 read "
                                               "now), but no contract data: read the game files (plugins Missions or "
                                               "Wikelo collector)")
    with pytest.raises(ValueError):
        w.post("contracts", {"op": "past"})
    assert caplog.records[-1].getMessage().startswith("ST02 FAIL - past contracts (LIVE): no contract data")


def test_contract_effects_come_from_every_plugin_that_is_on(tmp_path):
    from bridge.plugins.processors.missions import data as missions
    from bridge.plugins.processors.wikelo import data as wikelo

    setup = FakeSetup(tmp_path)
    assert plugins.provided_all("contract.effects", setup) == []
    missions.write({"version": missions.VERSION, "contracts": [
        {"raw": "Tricky Ambush", "items": [{"name": "MG Scrip", "kind": "Currency", "amount": 2}], "secret": 1}]},
        tmp_path / "cache" / "sc")
    wikelo.write({"version": wikelo.VERSION, "vehicles": True, "contracts": [
        {"title": "Very Hungry", "kind": "other", "asks": [{"cls": "w", "name": "Vestal Water", "min": 1}], "gives": []}]},
        tmp_path / "cache" / "sc")
    got = plugins.provided_all("contract.effects", setup)
    assert [n for n, _ in got] == ["missions", "wikelo"]
    assert got[0][1] == [{"titles": ["Tricky Ambush"], "gives": [{"name": "MG Scrip", "cls": "", "amount": 2, "unit": ""}],
                          "asks": [], "random": False}]
    assert got[1][1][0]["asks"][0]["name"] == "Vestal Water"
    setup._cfg["plugins"] = {"wikelo": {"enabled": False}}
    assert [n for n, _ in plugins.provided_all("contract.effects", setup)] == ["missions"]


# ---------------------------------------------------------------- the materials list: lines, your home
def test_a_line_stacks_onto_the_same_quality_and_place(tmp_path):
    st = store.StockStore(tmp_path / "stock.json")
    a, was, into = st.put({"what": "iron", "name": "Iron", "quality": 612, "amount": 2.5, "where": "Orison"})
    assert was is None and into is None and a["kind"] == "material" and a["amount"] == 2.5
    b, _, into = st.put({"what": "iron", "name": "Iron", "quality": 612, "amount": 1, "where": " orison"})
    assert into["id"] == a["id"] and b["amount"] == 3.5 and len(st.lots()) == 1     # the game stacks them
    c, _, _ = st.put({"what": "iron", "name": "Iron", "quality": 612, "amount": 1, "where": "Lorville"})
    assert len(st.lots()) == 2                                                        # another place: its own line
    now, was, into = st.put({"id": c["id"], "what": "iron", "name": "Iron", "quality": 900, "amount": 1, "where": "Lorville"})
    assert was["quality"] == 612 and into is None and now["quality"] == 900
    now, was, into = st.put({"id": c["id"], "what": "iron", "name": "Iron", "quality": 612, "amount": 2, "where": "Orison"})
    assert into["id"] == a["id"] and now["amount"] == 5.5 and [r["id"] for r in st.lots()] == [a["id"]]
    with pytest.raises(ValueError):
        st.put({"id": "gone", "what": "iron", "quality": 1, "amount": 1})
    with pytest.raises(ValueError):
        st.put({"what": "iron", "quality": 1, "amount": 0})


def test_everything_to_your_home(tmp_path):
    st = store.StockStore(tmp_path / "stock.json")
    st.put({"what": "iron", "name": "Iron", "quality": 612, "amount": 2, "where": "Orison"})
    st.put({"what": "iron", "name": "Iron", "quality": 612, "amount": 1, "where": "Lorville"})
    st.put({"what": "iron", "name": "Iron", "quality": 700, "amount": 1, "where": "Lorville"})
    st.add({"kind": "item", "what": "MG Scrip", "amount": 10, "where": "Area18"})
    assert st.home("Area18") == (3, 1)
    lots = sorted((r["kind"], r["quality"], r["amount"], r["where"]) for r in st.lots())
    assert lots == [("item", 0, 10, "Area18"), ("material", 612, 3, "Area18"), ("material", 700, 1, "Area18")]
    assert st.home("Area18") == (0, 0)
    with pytest.raises(ValueError):
        st.home("  ")


def test_the_id_of_a_place_keeps_two_places_of_one_name_apart(tmp_path):
    st = store.StockStore(tmp_path / "stock.json")
    a, _, _ = st.put({"what": "iron", "name": "Iron", "quality": 612, "amount": 1, "where": "Pyro Gateway", "place": "PG_Nyx"})
    b, _, into = st.put({"what": "iron", "name": "Iron", "quality": 612, "amount": 1, "where": "Pyro Gateway",
                         "place": "PG_Stanton"})
    assert into is None and len(st.lots()) == 2                      # the same name, another station: its own lot
    _, _, into = st.put({"what": "iron", "name": "Iron", "quality": 612, "amount": 2, "where": "pyro gateway",
                         "place": "PG_Stanton"})
    assert into["id"] == b["id"] and into["amount"] == 3            # the same id: one lot
    _, _, into = st.put({"what": "iron", "name": "Iron", "quality": 612, "amount": 1, "where": "Pyro Gateway"})
    assert into["id"] == a["id"]                                     # one without an id: by the name (the first)
    assert {r["id"]: r["place"] for r in store.StockStore(tmp_path / "stock.json").lots()} == {
        a["id"]: "PG_Nyx", b["id"]: "PG_Stanton"}                  # kept in cache/stock.json
    assert st.home("Levski", "Nyx_Levski") == (2, 1)
    assert [(r["where"], r["place"], r["amount"]) for r in st.lots()] == [("Levski", "Nyx_Levski", 5)]
    assert st.home("Levski", "Nyx_Levski") == (0, 0)
    st.set_home("Levski", "Nyx_Levski")
    assert (st.home_of(), store.StockStore(tmp_path / "stock.json").home_place_of()) == ("Levski", "Nyx_Levski")
    st.set_home("home")
    assert (st.home_of(), st.home_place_of()) == ("home", "")       # a home that is not in the game's places
    st.set_home("Levski", "Nyx_Levski")
    st.add({"kind": "item", "what": "MG Scrip", "amount": 5, "where": "levski"})            # typed, no id yet
    changes, _ = st.apply([{"name": "MG Scrip", "amount": 2}, {"name": "Council Scrip", "amount": 1}], [],
                          home=st.home_of(), home_place=st.home_place_of())
    got = {r["name"]: (r["amount"], r["where"], r["place"]) for r in st.lots() if r["kind"] == "item"}
    assert got == {"MG Scrip": (7, "levski", ""), "Council Scrip": (1, "Levski", "Nyx_Levski")}
    assert {c["name"]: c["place"] for c in changes} == {"MG Scrip": "", "Council Scrip": "Nyx_Levski"}
    iron = next(r for r in st.lots() if r["kind"] == "material")
    made = st.craft([{"id": iron["id"], "amount": 5}], {"kind": "item", "what": "Gun", "amount": 1,
                                                        "where": "Levski", "place": "Nyx_Levski"})
    assert [(c["what"], c["place"], c["delta"]) for c in made] == [("iron", "Nyx_Levski", -5), ("Gun", "Nyx_Levski", 1)]
    st.undo(made)
    back = next(r for r in st.lots() if r["kind"] == "material")
    assert (back["amount"], back["where"], back["place"]) == (5, "Levski", "Nyx_Levski")   # it ran out: back with its id


def test_the_page_saves_a_line_and_moves_everything_home(tmp_path, caplog):
    import logging

    caplog.set_level(logging.INFO, logger="bridge.stock")
    w = Window(FakeSetup(tmp_path))
    store.StockStore(store.store_path(tmp_path, "LIVE")).add({"kind": "item", "what": "MG Scrip", "amount": 2})
    d = w.post("line", {"op": "put", "what": "iron", "name": "Iron", "quality": "612", "amount": 2.5, "where": "Orison"})
    assert d["done"] == "new" and d["lot"]["kind"] == "material"
    msg = caplog.records[-1].getMessage()       # the first change copies your lots first
    assert msg.startswith("ST03 OK - line saved (LIVE): Iron q612 2.5 SCU at Orison (new); backup: backups/stock/stock-")
    assert len(list((tmp_path / "backups" / "stock").glob("stock-*.json"))) == 1
    w.post("lot", {"op": "remove", "id": next(r["id"] for r in d["lots"] if r["kind"] == "item")})
    d = w.post("line", {"op": "put", "what": "iron", "name": "Iron", "quality": 900, "amount": 1, "where": "Orison"})
    assert d["totals"][0]["avg"] == round((612 * 2.5 + 900) / 3.5) and d["totals"][0]["amount"] == 3.5
    first = d["lot"]["id"]
    d = w.post("line", {"op": "put", "id": first, "what": "iron", "name": "Iron", "quality": 612, "amount": 1, "where": "Orison"})
    assert d["done"] == "merged" and d["lot"]["amount"] == 3.5 and len(d["lots"]) == 1
    assert caplog.records[-1].getMessage().endswith("(merged; went into the line of the same quality and place)")
    with pytest.raises(ValueError):
        w.post("line", {"op": "put", "what": "iron", "quality": 2000, "amount": 1})
    assert caplog.records[-1].getMessage() == "ST03 FAIL - line saved (LIVE): iron: A quality from 0 to 1000."
    # the form's Add stacks a material too
    d = w.post("lot", {"op": "add", "kind": "material", "what": "iron", "name": "Iron", "quality": 612, "amount": 1,
                       "where": "Orison"})
    assert len(d["lots"]) == 1 and d["lots"][0]["amount"] == 4.5
    w.post("lot", {"op": "add", "kind": "material", "what": "iron", "name": "Iron", "quality": 612, "amount": 1,
                   "where": "Lorville"})
    d = w.post("home", {"where": "Area18"})
    assert (d["moved"], d["merged"], d["where"]) == (2, 1, "Area18") and len(d["lots"]) == 1
    assert d["lots"][0]["amount"] == 5.5 and d["backup"].startswith("backups/stock/stock-")
    assert (tmp_path / d["backup"]).exists()
    msg = caplog.records[-1].getMessage()
    assert msg.startswith("ST04 OK - everything to your home (LIVE): 2 lots to Area18, 1 went into another of the same "
                          "quality; backup: backups/stock/stock-")
    with pytest.raises(ValueError):
        w.post("home", {"where": ""})
    assert caplog.records[-1].getMessage() == "ST04 FAIL - everything to your home (LIVE): no place given"
    d = w.post("line", {"op": "remove", "id": d["lots"][0]["id"]})
    assert d["lots"] == [] and caplog.records[-1].getMessage() == "ST03 OK - line removed (LIVE): Iron q612 5.5 SCU at Area18"
    with pytest.raises(ValueError):
        w.post("line", {"op": "remove", "id": "gone"})
    assert caplog.records[-1].getMessage().startswith("ST03 FAIL - line removed (LIVE)")


def test_your_home_is_remembered_asked_before_it_changes_and_gets_the_rewards(tmp_path, caplog):
    import logging

    caplog.set_level(logging.INFO, logger="bridge.stock")
    w = Window(FakeSetup(tmp_path))
    assert w.state()["home"] == ""
    d = w.post("home", {"where": "Area18", "only": True})                      # the first time: no question
    assert d["done"] == "set" and d["home"] == "Area18" and d["lots"] == []
    assert caplog.records[-1].getMessage() == "ST04 OK - home set (LIVE): Area18"
    assert Window(FakeSetup(tmp_path)).state()["home"] == "Area18"              # kept in cache/stock.json
    assert w.post("home", {"where": " Area18 ", "only": True})["done"] == "set"  # the same home: no question
    d = w.post("home", {"where": "Orison", "only": True})
    assert d["ask"] and d["home"] == "Area18" and d["where"] == "Orison" and w.state()["home"] == "Area18"
    assert caplog.records[-1].getMessage() == ("ST04 OK - home change asked (LIVE): from Area18 to Orison; waiting for "
                                               "yes or cancel")
    d = w.post("home", {"op": "cancel"})
    assert d["done"] == "cancelled" and d["home"] == "Area18"
    assert caplog.records[-1].getMessage() == "ST04 OK - home change cancelled (LIVE): stays Area18"
    d = w.post("home", {"where": "Orison", "only": True, "sure": True})
    assert d["home"] == "Orison"
    assert caplog.records[-1].getMessage() == "ST04 OK - home set (LIVE): Orison; home changed from Area18"
    w.post("line", {"op": "put", "what": "iron", "name": "Iron", "quality": 500, "amount": 1, "where": "Lorville"})
    d = w.post("home", {"where": "Area18"})
    assert d["ask"] and d["lots"][0]["where"] == "Lorville"                      # moving everything asks too
    d = w.post("home", {"where": "Area18", "sure": True})
    assert d["done"] == "moved" and d["home"] == "Area18" and d["lots"][0]["where"] == "Area18"
    assert "; home changed from Orison; backup: backups/stock/stock-" in caplog.records[-1].getMessage()
    # what contracts give goes on the lot at your home, else on a new one there
    st = w.store("LIVE")
    st.add({"kind": "item", "what": "MG Scrip", "amount": 5, "where": "Lorville"})
    changes, _ = st.apply([{"name": "MG Scrip", "amount": 2}], [], home=st.home_of())
    at = {r["where"]: r["amount"] for r in st.lots() if r["name"] == "MG Scrip"}
    assert at == {"Lorville": 5, "Area18": 2} and changes[0]["where"] == "Area18"
    st.apply([{"name": "MG Scrip", "amount": 3}], [], home="Area18")
    assert {r["where"]: r["amount"] for r in st.lots() if r["name"] == "MG Scrip"} == {"Lorville": 5, "Area18": 5}


def test_the_history_says_what_changed_and_where_it_came_from(tmp_path, monkeypatch):
    from bridge.plugins.processors.stock import history

    folder = tmp_path / "LIVE"
    folder.mkdir()
    (folder / "Game.log").write_text(done_line("2026-08-16T20:10:00", "Tricky Ambush"), encoding="utf-8")
    sources = [("missions", MISSIONS_FX), ("wikelo", WIKELO_FX)]
    monkeypatch.setattr(plugins, "provided_all", lambda kind, setup, channel=None: sources if kind == "contract.effects" else [])
    w = Window(ContractSetup(tmp_path, folder))
    d = w.post("line", {"op": "put", "what": "iron", "name": "Iron", "quality": 612, "amount": 2.5, "where": "Orison"})
    assert [(e["how"], e["rows"]) for e in d["history"]] == [
        ("hand", [{"kind": "material", "name": "Iron", "quality": 612, "where": "Orison", "delta": 2.5}])]
    iron = d["lot"]["id"]
    d = w.post("line", {"op": "put", "id": iron, "what": "iron", "name": "Iron", "quality": 612, "amount": 2, "where": "Orison"})
    assert d["history"][0]["rows"][0]["delta"] == -0.5                     # only what changed
    w.post("home", {"where": "Area18", "only": True})                          # no lots changed: no entry
    d = w.post("contracts", {"op": "past"})
    assert d["state"]["history"][0]["how"] == "past" and d["state"]["history"][0]["n"] == 1
    assert d["state"]["history"][0]["rows"] == [{"kind": "item", "name": "MG Scrip", "quality": 0, "where": "Area18",
                                                 "delta": 2.0}]
    assert d["total"] == 1
    d = w.post("contracts", {"op": "undo", "id": d["counted"][0]["id"]})
    assert d["state"]["history"][0]["how"] == "undo" and d["state"]["history"][0]["rows"][0]["delta"] == -2.0
    assert d["total"] == 0
    d = w.post("home", {"where": "Lorville", "sure": True})
    e = d["history"][0]
    assert e["how"] == "home" and e["title"] == "Lorville"
    assert sorted((r["where"], r["delta"]) for r in e["rows"]) == [("Lorville", 2.0), ("Orison", -2.0)]
    w.post("use", {"used": [{"id": w.state()["lots"][0]["id"], "amount": 0.5}]})
    assert w.state()["history"][0]["how"] == "craft"
    assert [e["how"] for e in w.state()["history"]] == ["craft", "home", "undo", "past", "hand", "hand"]
    # kept, and at most MAX_ROWS rows: the oldest go first
    h = history.History(history.history_path(tmp_path, "LIVE"))
    assert [e["how"] for e in h.recent()] == ["craft", "home", "undo", "past", "hand", "hand"]
    monkeypatch.setattr(history, "MAX_ROWS", 3)
    h.add("hand", [{"kind": "item", "name": "X", "quality": 0, "where": "", "delta": 1.0}])
    assert [e["how"] for e in h.recent()] == ["hand", "craft"]          # home had 2 rows: 4 > 3
    assert h.add("hand", []) is None
    assert history.diff([], []) == []


def test_made_one_has_st05_and_a_backup_first(tmp_path, caplog):
    """ST05 in setup.log for Made one: what one craft took off and what it made, whose pick; also when it is
    refused (a lot has less than it takes: nothing changes); a copy of your lots in backups/stock/ before the first
    one while the setup window is open; the History names the recipe."""
    import logging

    caplog.set_level(logging.INFO, logger="bridge.stock")

    def last():
        return [r.getMessage() for r in caplog.records if r.getMessage().startswith("ST05")][-1]

    w = Window(FakeSetup(tmp_path))
    w.post("lot", {"op": "add", "what": "Copper", "name": "Copper", "amount": 1, "quality": 500, "where": "Area18"})
    w.post("lot", {"op": "add", "kind": "item", "what": "salvage_part_01", "name": "Salvage Part", "amount": 3})
    lots = {r["what"]: r["id"] for r in w.state()["lots"]}
    rifle = {"kind": "item", "what": "volt_sniper", "name": "Zenith Laser Sniper Rifle", "amount": 1, "where": "Area18"}
    got = w.post("use", {"used": [{"id": lots["Copper"], "amount": 0.25}, {"id": lots["salvage_part_01"], "amount": 1}],
                         "made": rifle, "name": "Zenith Laser Sniper Rifle", "chosen": True})
    assert got["changed"] == 3
    assert last().startswith("ST05 OK - made one (LIVE): Zenith Laser Sniper Rifle: took off Copper q500 -0.25 SCU at "
                             "Area18, Salvage Part -1 pieces; added Zenith Laser Sniper Rifle +1 pieces at Area18; lots "
                             "chosen by you; 3 lots changed; backup: backups/stock/stock-")
    backups = list((tmp_path / "backups" / "stock").glob("stock-*.json"))
    assert len(backups) == 1 and len(json.loads(backups[0].read_text())["lots"]) == 2
    assert w.state()["history"][0]["how"] == "craft" and w.state()["history"][0]["title"] == "Zenith Laser Sniper Rifle"
    w.post("use", {"used": [{"id": lots["Copper"], "amount": 0.25}]})          # an older page: no item, no name
    assert last() == ("ST05 OK - made one (LIVE): a recipe: took off Copper q500 -0.25 SCU at Area18; added nothing; "
                      "the best lots (the bridge's pick); 1 lot changed")
    before = w.state()["lots"]
    with pytest.raises(ValueError):
        w.post("use", {"used": [{"id": lots["Copper"], "amount": 0.6}], "name": "Copper Thing"})
    assert last() == ("ST05 FAIL - made one (LIVE): Copper Thing: A lot this craft takes from has less than it takes, "
                      "or is gone: nothing changed. Open What I can make again.")
    assert w.state()["lots"] == before
    with pytest.raises(ValueError):
        w.post("use", {"used": "all"})
    assert last() == "ST05 FAIL - made one (LIVE): a recipe: the request names nothing that was used"


def test_a_made_one_can_be_undone_once(tmp_path, caplog):
    """Undo of a Made one: what it took goes back on (a lot that ran out comes back), what it made comes off; once.
    ST05 for it, also when it is refused; the History shows it as undone. An older Made one cannot be undone."""
    import logging

    caplog.set_level(logging.INFO, logger="bridge.stock")

    def last():
        return [r.getMessage() for r in caplog.records if r.getMessage().startswith("ST05")][-1]

    w = Window(FakeSetup(tmp_path))
    w.post("lot", {"op": "add", "what": "Copper", "name": "Copper", "amount": 0.25, "quality": 500, "where": "Area18"})
    w.post("lot", {"op": "add", "what": "Iron", "name": "Iron", "amount": 1, "quality": 700, "where": "Area18"})
    lots = {r["what"]: r["id"] for r in w.state()["lots"]}
    rifle = {"kind": "item", "what": "volt_sniper", "name": "Rifle", "amount": 1, "where": "Area18"}
    got = w.post("use", {"used": [{"id": lots["Copper"], "amount": 0.25}, {"id": lots["Iron"], "amount": 0.3}],
                         "made": rifle, "name": "Rifle"})
    assert sorted(r["what"] for r in got["lots"]) == ["Iron", "volt_sniper"]           # the copper ran out
    craft = got["history"][0]
    assert craft["id"] == got["entry"] and craft["can_undo"] is True and "changes" not in craft
    d = w.post("uncraft", {"id": got["entry"]})
    assert d["done"] == "undone" and d["changed"] == 3
    assert sorted((r["what"], r["amount"], r["quality"], r["where"]) for r in d["lots"]) == [
        ("Copper", 0.25, 500, "Area18"), ("Iron", 1.0, 700, "Area18")]
    assert last() == ("ST05 OK - made one undone (LIVE): Rifle: put back Copper q500 +0.25 SCU at Area18, Iron q700 "
                      "+0.3 SCU at Area18; took off Rifle -1 pieces at Area18; 3 lots changed")
    assert [e["how"] for e in d["history"][:2]] == ["uncraft", "craft"]
    assert d["history"][0]["title"] == "Rifle" and d["history"][1]["can_undo"] is False and d["history"][1]["undone"]
    with pytest.raises(ValueError, match="undone already"):
        w.post("uncraft", {"id": got["entry"]})
    assert last().startswith("ST05 FAIL - made one undone (LIVE): Rifle: undone already on 20")
    with pytest.raises(ValueError, match="not there"):
        w.post("uncraft", {"id": "nope"})
    assert last() == "ST05 FAIL - made one undone (LIVE): a recipe: no such entry"
    # kept over a restart of the setup window; an entry from before (no changes) cannot be undone
    w2 = Window(FakeSetup(tmp_path))
    assert w2.state()["history"][1]["can_undo"] is False
    h = w2.history("LIVE")
    h.entries.append({"t": "2026-12-27T10:00:00Z", "how": "craft", "title": "", "n": 0, "id": "old1",
                      "rows": [{"kind": "material", "name": "Iron", "quality": 700, "where": "", "delta": -0.3}]})
    assert w2.state()["history"][0]["can_undo"] is False
    with pytest.raises(ValueError, match="before Made one could be undone"):
        w2.post("uncraft", {"id": "old1"})
    assert last() == "ST05 FAIL - made one undone (LIVE): a recipe: made before Made one could be undone"


def test_the_form_has_st06_and_a_backup_first(tmp_path, caplog):
    """ST06 in setup.log for the form: a lot added (or onto the lot of the same quality and place), changed,
    removed, also when it is refused (nothing changes); the first change by hand while the setup window is open
    (the form or the materials list) copies your lots to backups/stock/ first; done says it for the page."""
    import logging

    caplog.set_level(logging.INFO, logger="bridge.stock")

    def last():
        return [r.getMessage() for r in caplog.records if r.getMessage().startswith("ST06")][-1]

    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "stock.json").write_text(json.dumps({"version": 1, "lots": [
        {"id": "x", "kind": "material", "what": "Iron", "name": "Iron", "amount": 1, "quality": 5, "where": ""}]}))
    w = Window(FakeSetup(tmp_path))
    d = w.post("lot", {"op": "add", "kind": "material", "what": "Copper", "name": "Copper", "amount": 2, "quality": 500,
                       "where": "Area18"})
    assert d["done"]["how"] == "added" and d["done"]["lot"]["amount"] == 2 and len(d["lots"]) == 2
    assert last().startswith("ST06 OK - lot added (LIVE): Copper q500 2 SCU at Area18 (new); backup: backups/stock/stock-")
    backups = list((tmp_path / "backups" / "stock").glob("stock-*.json"))
    assert len(backups) == 1 and [r["id"] for r in json.loads(backups[0].read_text())["lots"]] == ["x"]
    d = w.post("lot", {"op": "add", "kind": "material", "what": "Copper", "name": "Copper", "amount": 1, "quality": 500,
                       "where": "Area18"})
    assert d["done"]["how"] == "merged" and d["done"]["lot"]["amount"] == 3 and len(d["lots"]) == 2
    assert last() == ("ST06 OK - lot added (LIVE): Copper q500 1 SCU at Area18 (onto the lot of the same quality and "
                      "place: now 3 SCU)")
    copper = d["done"]["lot"]["id"]
    d = w.post("lot", {"op": "change", "id": copper, "quality": 550})
    assert d["done"]["how"] == "saved" and d["done"]["lot"]["quality"] == 550
    assert last() == "ST06 OK - lot changed (LIVE): Copper q500 3 SCU at Area18 -> Copper q550 3 SCU at Area18"
    d = w.post("lot", {"op": "add", "kind": "item", "what": "salvage_part_01", "name": "Salvage Part", "amount": 2})
    assert last() == "ST06 OK - lot added (LIVE): Salvage Part q0 2 pieces (new)"
    d = w.post("lot", {"op": "remove", "id": copper})
    assert d["done"] == {"how": "removed", "lot": {**d["done"]["lot"], "id": copper}} and len(d["lots"]) == 2
    assert last() == "ST06 OK - lot removed (LIVE): Copper q550 3 SCU at Area18"
    before = w.state()["lots"]
    for body, said in (({"op": "remove", "id": copper}, "ST06 FAIL - lot removed (LIVE): ?: That lot is gone."),
                       ({"op": "add", "what": "Gold", "amount": -1}, "ST06 FAIL - lot added (LIVE): Gold: How much?"),
                       ({"op": "change", "id": "x", "quality": 2000},
                        "ST06 FAIL - lot changed (LIVE): Iron q5 1 SCU: A quality from 0 to 1000."),
                       ({"op": "burn"}, "ST06 FAIL - a lot (LIVE): not add, change or remove")):
        with pytest.raises(ValueError):
            w.post("lot", body)
        assert last() == said
    assert w.state()["lots"] == before
    assert len(list((tmp_path / "backups" / "stock").glob("stock-*.json"))) == 1       # once while the window is open


PLACES = {"version": 1, "build": "4.5", "made": "2026-12-30T13:50:00Z", "left_out": {}, "systems": [
    {"id": "NyxStar", "name": "Nyx", "places": [{"id": "Nyx_Levski", "name": "Levski", "kind": "city"}],
     "bodies": [{"id": "PG_Nyx", "name": "Pyro Gateway", "kind": "station", "places": []}]},
    {"id": "StantonStar", "name": "Stanton", "places": [], "bodies": [
        {"id": "Stanton1", "name": "Hurston", "kind": "planet",
         "places": [{"id": "Stanton1_Lorville", "name": "Lorville", "kind": "city"}]},
        {"id": "PG_Stanton", "name": "Pyro Gateway", "kind": "station", "places": []}]}]}


def test_your_lots_get_their_place_from_the_game_files(tmp_path, caplog):
    """ST08 when the page opens; a typed place that one station or place has gets its id and the game's
    spelling; a place the page sends is checked; ST03 to ST06 write the place's path."""
    import logging

    from bridge.plugins.processors.stock import places

    caplog.set_level(logging.INFO, logger="bridge.stock")

    def last(code):
        return [r.getMessage() for r in caplog.records if r.getMessage().startswith(code)][-1]

    w = Window(FakeSetup(tmp_path))
    st = w.store("LIVE")
    for where in ("", "home", "Pyro Gateway", "Hurston", "levski"):
        st.add({"kind": "item", "what": f"Thing {where}", "amount": 1, "where": where})
    d = w.state("LIVE", opened=True)
    assert d["places"] is False and {r["pick"] for r in d["lots"]} == {""} and {r["at"] for r in d["lots"]} == {""}
    assert last("ST08") == "ST08 FAIL - places of your lots (LIVE): no places.json yet: Read the game files first (5 lots)"
    places.write(PLACES, tmp_path / "cache" / "sc")
    d = w.get("state", {"opened": "1"})
    assert d["places"] is True
    assert [(r["where"], r["at"], r["pick"]) for r in d["lots"]] == [
        ("", "", "none"), ("home", "", "unknown"), ("Pyro Gateway", "", "twice"), ("Hurston", "", "area"),
        ("levski", "Nyx \u203a Levski", "")]                                        # found by name, no id stored yet
    assert last("ST08") == ("ST08 OK - places of your lots (LIVE): 1 of 5 in the game's places, 4 to choose (1 without "
                            "a place, 1 not in the game's places, 1 with a name that is there more than once, 1 only a "
                            "planet, moon or system)")
    n = len(caplog.records)
    w.get("state", {})                                                            # not opened: no ST08
    assert not [r for r in caplog.records[n:] if r.getMessage().startswith("ST08")]
    # the form: a typed place gets its id and the game's spelling
    none = next(r for r in d["lots"] if not r["where"])
    d = w.post("lot", {"op": "change", "id": none["id"], "kind": "item", "what": none["what"], "amount": 1, "where": " LEVSKI "})
    assert (d["done"]["lot"]["where"], d["done"]["lot"]["place"]) == ("Levski", "Nyx_Levski")
    assert last("ST06").startswith("ST06 OK - lot changed (LIVE): Thing q0 1 pieces (choose a place) -> Thing q0 1 "
                                    "pieces at Levski (Nyx \u203a Levski); backup: backups/stock/stock-")
    # the materials list: a name that is there twice stays without an id; an id the page sends decides
    d = w.post("line", {"op": "put", "what": "beryl", "name": "Beryl", "quality": 951, "amount": 1, "where": "Pyro Gateway"})
    assert d["lot"]["place"] == "" and next(r for r in d["lots"] if r["id"] == d["lot"]["id"])["pick"] == "twice"
    assert last("ST03") == "ST03 OK - line saved (LIVE): Beryl q951 1 SCU at Pyro Gateway (choose a place) (new)"
    d = w.post("line", {"op": "put", "id": d["lot"]["id"], "what": "beryl", "name": "Beryl", "quality": 951, "amount": 2,
                        "where": "Pyro Gateway", "place": "PG_Stanton"})
    beryl = d["lot"]
    assert (beryl["where"], beryl["place"]) == ("Pyro Gateway", "PG_Stanton")
    assert last("ST03").startswith("ST03 OK - line saved (LIVE): Beryl q951 2 SCU at Pyro Gateway (Stanton \u203a Pyro "
                                   "Gateway) (changed; was Beryl q951 1 SCU at Pyro Gateway (choose a place))")
    with pytest.raises(ValueError, match="not in the game's places"):
        w.post("line", {"op": "put", "what": "beryl", "name": "Beryl", "quality": 1, "amount": 1, "place": "Gone"})
    assert last("ST03") == ("ST03 FAIL - line saved (LIVE): Beryl: That place is not in the game's places: Read the "
                            "game files again.")
    # your home, and what contracts give there
    d = w.post("home", {"where": "lorville", "only": True})
    assert d["home"] == "Lorville" and st.home_place_of() == "Stanton1_Lorville"
    assert last("ST04") == "ST04 OK - home set (LIVE): Lorville (Stanton \u203a Hurston \u203a Lorville)"
    with pytest.raises(ValueError, match="not in the game's places"):
        w.post("home", {"where": "Lorville", "place": "Gone", "only": True})
    assert last("ST04") == ("ST04 FAIL - home set (LIVE): Lorville: That place is not in the game's places: Read the "
                            "game files again.")
    changes, _, _ = w._count("LIVE", w.journal("LIVE"), st, [{"name": "Council Scrip", "amount": 1}], [])
    assert [(c["name"], c["where"], c["place"]) for c in changes] == [("Council Scrip", "Lorville", "Stanton1_Lorville")]
    # Made one in the crafting window: what it made gets its place too
    w.post("use", {"used": [{"id": beryl["id"], "amount": 1}], "name": "Gun",
                   "made": {"kind": "item", "what": "gun", "name": "Gun", "amount": 1, "where": "lorville"}})
    assert next(r for r in st.lots() if r["what"] == "gun")["place"] == "Stanton1_Lorville"
    assert last("ST05").startswith("ST05 OK - made one (LIVE): Gun: took off Beryl q951 -1 SCU at Pyro Gateway "
                                   "(Stanton \u203a Pyro Gateway); added Gun +1 pieces at Lorville (Stanton \u203a "
                                   "Hurston \u203a Lorville); ")
    # everything to your home: every lot gets its id (one of the 8 was at Levski already)
    d = w.post("home", {"where": "Levski", "sure": True})
    assert {(r["where"], r["place"], r["at"]) for r in d["lots"]} == {("Levski", "Nyx_Levski", "Nyx \u203a Levski")}
    assert last("ST04").startswith("ST04 OK - everything to your home (LIVE): 7 lots to Levski (Nyx \u203a Levski), ")
    assert w.state("PTU")["places"] is False                                     # PTU's game files were not read
    assert w.state("LIVE")["home_place"] == "Nyx_Levski"


def test_the_page_gets_the_game_places_for_its_three_lists(tmp_path):
    from bridge.plugins.processors.stock import places

    w = Window(FakeSetup(tmp_path))
    assert w.get("places", {}) == {"channel": "LIVE", "places": None}             # the game files not read yet
    places.write(PLACES, tmp_path / "cache" / "sc")
    d = w.get("places", {})
    assert d["channel"] == "LIVE" and d["places"]["build"] == "4.5" and d["places"]["made"] == "2026-12-30T13:50:00Z"
    assert [s["name"] for s in d["places"]["systems"]] == ["Nyx", "Stanton"] and "left_out" not in d["places"]
    assert d["places"]["systems"][0]["places"] == [{"id": "Nyx_Levski", "name": "Levski", "kind": "city"}]
    assert w.get("places", {"channel": "PTU"}) == {"channel": "PTU", "places": None}
    with pytest.raises(LookupError):
        w.get("nothing", {})
