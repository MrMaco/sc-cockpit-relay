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
        "kind": "material", "what": "Copper", "name": "Copper", "amount": 0.4, "quality": 640, "where": "Orison"}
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
    # a craft takes its part off; a lot that runs out goes, what is not there is passed over
    c = st.add({"kind": "item", "what": "salvage_part_01", "amount": 2})
    assert st.use([{"id": b["id"], "amount": 0.1}, {"id": c["id"], "amount": 2}, {"id": "gone", "amount": 1},
                   "nonsense", {"id": b["id"], "amount": "x"}]) == 2
    assert [(r["id"], r["amount"]) for r in st.lots()] == [(b["id"], 0.25)]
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
        {"kind": "material", "what": "Copper", "name": "Copper", "amount": 0.75, "best": 900, "lots": 2},
        {"kind": "item", "what": "salvage_part_01", "name": "Salvage Part", "amount": 3.0, "best": 0, "lots": 1}]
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
