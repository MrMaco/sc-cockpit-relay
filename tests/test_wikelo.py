"""Plugin wikelo: his contracts from the game database (a stand-in for the DataCore, built as build 5.0 has them),
the tracker and what the game's logs say, the shopping list, the Wikelo page and the line in the bridge log."""
import json
import logging
import re
from pathlib import Path

from bridge.plugins.processors.wikelo import data, track, window
from test_setup import call, env, server  # noqa: F401  (the setup window's fixtures)

DASH = Path(__file__).resolve().parent.parent / "dash"
DONE = [True, False, False, False, False]


def ref(r):
    return {"_ref": r}


class FakeCore:
    """records_of / record / record_name / find / instance as DataCore gives them."""

    def __init__(self):
        self.struct_index = {"SAttachableComponentParams": 7, "VehicleComponentParams": 8}
        self.attach = {1: {"AttachDef": {"Localization": {"Name": "@item_favor"}}},
                       2: {"AttachDef": {"Localization": {"Name": "@item_carinite_pure"}}},
                       3: {"AttachDef": {"Localization": {"Name": "@item_carinite"}}},
                       4: {"AttachDef": {"Localization": {"Name": "@item_pearl"}}},
                       5: {"vehicleName": "@vehicle_f8_wikelo"},
                       6: {"AttachDef": {"Localization": {"Name": "@item_rifle"}}}}
        ent = lambda cls, n, comp="SAttachableComponentParams": {
            "_record": f"EntityClassDefinition.{cls}", "Components": [{"_ptr": comp, "_inst": n}]}
        self.refs = {
            "e-favor": ent("Carryable_1H_CY_banu_favour_Wikelo", 1),
            "e-carp": ent("Harvestable_Mineral_1H_CarinitePure", 2),
            "e-car": ent("Harvestable_Mineral_1H_Carinite", 3),
            "e-pearl": ent("Carryable_2H_FL_Vlk_Pearl_Irradiated_Super_01", 4),
            "e-f8": ent("ANVL_Lightning_F8C_Collector_Military", 5, "VehicleComponentParams"),
            "e-rifle": ent("none_rifle_multi_01_collector01", 6),
            "res-cu": {"_record": "ResourceType.Copper", "displayName": "@items_commodities_copper"},
            "fac-wikelo": {"_record": "FactionReputation.FactionReputation_Wikelo"},
            "fac-eckhart": {"_record": "FactionReputation.FactionReputation_Lawful_Eckhart"},
            "rank-good": {"_record": "SReputationStandingParams.VeryGood", "displayName": "@rank_good"},
            "rank-best": {"_record": "SReputationStandingParams.VeryBest", "displayName": "@rank_best"},
            "rep250": {"_record": "SReputationRewardAmount.Plus250", "reputationAmount": 250},
            "pool-rifle": {"_record": "BlueprintPoolRecord.BP_REWARD_rifle", "blueprintRewards": [
                {"weight": 1.0, "blueprintRecord": ref("bp-rifle")}]},
            "bp-rifle": {"_record": "CraftingBlueprintRecord.BP_CRAFT_rifle", "blueprint": {"processSpecificData": {
                "_type": "CraftingProcess_Creation", "entityClass": ref("e-rifle")}}},
            # the F8's template lists the items itself; the others take them from the contract (HaulingOverride)
            "tpl-f8": {"_record": "ContractTemplate.TheCollector_Vehicles_F8C_Milt", "objectiveTokens": [{
                "objectiveHandler": {"_type": "ObjectiveHandler_Hauling", "haulingOrders": [
                    {"_type": "HaulingOrder_Property", "haulingOrdersProperty": {"_ptr": "x", "_inst": 1}},
                    {"_type": "HaulingOrder_EntityClass", "entityClass": ref("e-favor"), "minAmount": 40, "maxAmount": 0},
                    {"_type": "HaulingOrder_EntityClass", "entityClass": ref("e-carp"), "minAmount": 4, "maxAmount": 4},
                    {"_type": "HaulingOrder_EntityClass", "entityClass": ref("e-pearl"), "minAmount": 4, "maxAmount": 4},
                    {"_type": "HaulingOrder_Resource", "resource": ref("res-cu"), "minSCU": 8.0, "maxSCU": 8.0}]}}],
                "contractProperties": [{"missionVariableName": "HaulingOverride",
                                        "value": {"_type": "MissionPropertyValue_HaulingOrders", "haulingOrderContent": []}}]},
            "tpl-std": {"_record": "ContractTemplate.TheCollector", "objectiveTokens": [{
                "objectiveHandler": {"_type": "ObjectiveHandler_Hauling", "haulingOrders": [
                    {"_type": "HaulingOrder_Property", "haulingOrdersProperty": {"_ptr": "x", "_inst": 2}}]}}],
                "contractProperties": [{"missionVariableName": "HaulingOverride",
                                        "value": {"_type": "MissionPropertyValue_HaulingOrders", "haulingOrderContent": []}}]},
        }

        def contract(cid, debug, title, asks=(), results=(), **kw):
            over = [{"missionVariableName": "HaulingOverride", "value": {
                "_type": "MissionPropertyValue_HaulingOrders", "haulingOrderContent": [
                    {"_type": "HaulingOrderContent_EntityClass", "entityClass": ref(e), "minAmount": n, "maxAmount": m}
                    for e, n, m in asks]}}] if asks else []
            return {"_type": "Contract", "id": cid, "debugName": debug, "template": ref(kw.pop("tpl", "tpl-std")),
                    "paramOverrides": {"stringParamOverrides": [{"param": "Title", "value": title}],
                                       "propertyOverrides": over},
                    "additionalPrerequisites": kw.pop("pre", []),
                    "contractResults": {"contractResults": list(results)}, **kw}

        give = lambda e, n=1: {"_type": "ContractResult_Item", "missionResults": DONE, "entityClass": ref(e), "amount": n}
        rep = {"_type": "ContractResult_LegacyReputation", "missionResults": DONE, "contractResultReputationAmounts": {
            "factionReputation": ref("fac-wikelo"), "reward": ref("rep250")}}
        self.gens = [
            {"_record": "ContractGenerator.TheCollector", "generators": [
                {"_type": "ContractGeneratorHandler_Legacy", "debugName": "TheCollector_Vehicles", "contracts": [
                    contract("f8", "TheCollector_Vehicle_Large_F8C_Milt", "@title_f8", tpl="tpl-f8",
                             results=[give("e-f8"), rep]),
                    contract("wolf", "TheCollector_Vehicle_Small_Kruger_Wolf_U", "@title_wolf",
                             asks=[("e-favor", 5, 5)], results=[give("e-f8")],
                             pre=[{"_type": "ContractPrerequisite_Reputation", "factionReputation": ref("fac-wikelo"),
                                   "minStanding": ref("rank-good"), "maxStanding": ref("rank-best")}]),
                    contract("old", "TheCollector_Vehicle_Old(DO_NOT_USE)", "@title_old", asks=[("e-favor", 1, 0)],
                             notForRelease=True)]},
                {"_type": "ContractGeneratorHandler_Legacy", "debugName": "TheCollector_Standard", "contracts": [
                    contract("favor", "TheCollector_Favours_Caranite", "@title_favor", asks=[("e-car", 50, 0)],
                             results=[give("e-favor")])]},
                {"_type": "ContractGeneratorHandler_Legacy", "debugName": "TheCollector_Small_Items", "contracts": [
                    contract("rifle", "TheCollector_NoneAssultRifle", "@title_rifle", asks=[("e-favor", 1, 0)],
                             results=[{"_type": "BlueprintRewards", "missionResults": DONE, "chance": 1.0,
                                       "blueprintPool": ref("pool-rifle")}])]},
            ]},
            {"_record": "ContractGenerator.Eckhart", "generators": [
                {"_type": "ContractGeneratorHandler_Career", "debugName": "Eckhart_ShipAmbush",
                 "factionReputation": ref("fac-eckhart"), "contracts": [
                     contract("eck", "Eckhart_ShipAmbush_Medium", "@title_eck", asks=[("e-favor", 1, 0)])]}]},
        ]

    def records_of(self, name):
        self._cur = self.gens if name == "ContractGenerator" else []
        return list(range(len(self._cur)))

    def record(self, i, depth=4):
        return self._cur[i]

    def record_name(self, i):
        return self._cur[i]["_record"]

    def find(self, r, depth=4):
        return self.refs.get((r or {}).get("_ref") if isinstance(r, dict) else r)

    def instance(self, sidx, inst, depth=4):
        return self.attach[inst]


LABELS = {"item_favor": "Wikelo Favor", "item_carinite_pure": "Carinite (Pure)", "item_carinite": "Carinite",
          "item_pearl": "Irradiated Valakkar Pearl (Grade AAA)", "vehicle_f8_wikelo": "Anvil F8C Lightning Wikelo War Special",
          "item_rifle": 'Killshot "Dominion Camo" Rifle', "items_commodities_copper": "Copper",
          "rank_good": "Very Good Customer", "rank_best": "Very Best Customer", "title_f8": "F8 War Mod",
          "title_wolf": "Most Special Wolf", "title_old": "Old Thing", "title_favor": "Turn Things to Favor",
          "title_rifle": "Your Best Shot", "title_eck": "Ambush"}


def game():
    return data.extract(FakeCore(), LABELS, "5.0")


# ------------------------------------------------------------------ the game data
def test_his_contracts_with_what_they_ask_and_give():
    d = game()
    by = {c["id"]: c for c in d["contracts"]}
    assert set(by) == {"f8", "wolf", "favor", "rifle"}              # not Eckhart's, not one not for release
    f8 = by["f8"]
    assert (f8["title"], f8["kind"], f8["min"], f8["max"], f8["rep"]) == ("F8 War Mod", "vehicle", "", "", 250)
    assert [(a["name"], a["min"], a.get("unit")) for a in f8["asks"]] == [
        ("Wikelo Favor", 40, None), ("Carinite (Pure)", 4, None), ("Irradiated Valakkar Pearl (Grade AAA)", 4, None),
        ("Copper", 8.0, "scu")]                                       # the template's own list, a commodity in SCU
    assert f8["gives"] == [{"cls": "ANVL_Lightning_F8C_Collector_Military",
                            "name": "Anvil F8C Lightning Wikelo War Special", "amount": 1}]
    assert [(a["name"], a["min"], a.get("max")) for a in by["favor"]["asks"]] == [("Carinite", 50, None)]
    assert (by["wolf"]["min"], by["wolf"]["max"]) == ("Very Good Customer", "Very Best Customer")   # the prerequisite
    assert by["wolf"]["asks"][0]["min"] == 5 and "max" not in by["wolf"]["asks"][0]
    assert by["rifle"]["kind"] == "item" and by["favor"]["kind"] == "other"
    assert by["rifle"]["gives"] == [{"blueprints": ['Killshot "Dominion Camo" Rifle'], "chance": 1.0}]
    favor = d["items"]["Carryable_1H_CY_banu_favour_Wikelo"]
    assert favor == {"name": "Wikelo Favor", "from": ["favor"]}       # which of his contracts give it
    assert d["items"]["res:Copper"] == {"name": "Copper", "unit": "scu"} and d["unknown"] == {}
    assert data.summary(d) == "4 Wikelo contracts, 4 of them with what they ask (6 different items)"


def test_the_file_is_written_and_read_back(tmp_path):
    path = data.write(game(), tmp_path)
    assert path.name == "wikelo.json" and data.load(path)["build"] == "5.0"
    path.write_text(json.dumps({"version": 99}))
    assert data.load(path) is None


# ------------------------------------------------------------------ what you hold and the shopping list
def test_the_shopping_list_counts_what_you_hold():
    d = game()
    lots = [{"what": "Wikelo Favor", "name": "Wikelo Favor", "kind": "item", "amount": 12},
            {"what": "wikelo favor", "name": "x", "kind": "item", "amount": 3},            # the case does not count
            {"what": "Copper", "name": "Copper", "kind": "material", "amount": 9.5},        # a commodity, in SCU
            {"what": "Harvestable_Mineral_1H_CarinitePure", "name": "?", "kind": "item", "amount": 4},   # its class
            {"what": "Iron", "name": "Iron", "kind": "material", "amount": 1}]
    have = window.holding(d["items"], lots)
    assert have == {"Carryable_1H_CY_banu_favour_Wikelo": 15.0, "res:Copper": 9.5,
                    "Harvestable_Mineral_1H_CarinitePure": 4.0}
    rows = window.shopping(d, ["f8", "wolf", "gone"], have)
    by = {r["name"]: r for r in rows}
    assert by["Wikelo Favor"]["need"] == 45 and by["Wikelo Favor"]["short"] == 30
    assert by["Wikelo Favor"]["for"] == ["F8 War Mod", "Most Special Wolf"]
    assert by["Wikelo Favor"]["from"] == ["Turn Things to Favor"]
    assert by["Copper"]["unit"] == "scu" and by["Copper"]["short"] == 0
    assert by["Carinite (Pure)"]["short"] == 0
    assert [r["short"] > 0 for r in rows] == [True, True, False, False]          # what you still need first
    assert window.shopping(d, [], have) == []
    # the ways to get it from his own contracts: what they cost for what you still need
    assert by["Wikelo Favor"]["ways"] == [{"id": "favor", "title": "Turn Things to Favor", "per": 1, "runs": 30,
                                           "cost": [{"name": "Carinite", "unit": "", "each": 50, "total": 1500}]}]
    assert by["Copper"]["ways"] == []
    assert window.ways(d, "Carryable_1H_CY_banu_favour_Wikelo", 0)[0]["runs"] == 0     # enough: the price each only
    assert window.own_sources(d) == ["Wikelo Favor"]


# ------------------------------------------------------------------ the tracker and the game's logs
LOG = """<2026-12-27T14:00:01.000Z> [Notice] <AccountLoginCharacterStatus_Character> Character: - name Some_Player - state STATE_CURRENT
<2026-12-27T14:05:12.123Z> [Notice] <SHUDEvent_OnNotification> Added notification "Contract Accepted: F8 War Mod: " [12] to queue. New queue size: 1, MissionId: [00000000-0000-0000-0000-000000000000]
<2026-12-27T14:06:00.000Z> [Notice] <SHUDEvent_OnNotification> Added notification "Contract Accepted: Ambush: " [13] to queue. New queue size: 1, MissionId: [0]
<2026-12-27T15:10:44.851Z> [Notice] <SHUDEvent_OnNotification> Added notification "Contract Complete: Turn Things to Favor: " [25] to queue. New queue size: 1
<2026-12-27T15:30:44.851Z> [Notice] <SHUDEvent_OnNotification> Added notification "Contract Complete: Turn Things to Favor: " [26] to queue. New queue size: 1
"""


def test_the_tracker_and_what_the_logs_say(tmp_path):
    d = game()
    titles = {data.norm(c["title"]) for c in d["contracts"]}
    chan = tmp_path / "LIVE"
    (chan / "logbackups").mkdir(parents=True)
    (chan / "Game.log").write_text(LOG, encoding="utf-8")
    store = track.TrackStore(tmp_path / "cache" / "wikelo-tracked.json")
    assert store.scan(chan, titles, d["made"]) == {"logs": 1, "read": 1, "new": 3}
    assert store.scan(chan, titles, d["made"]) == {"logs": 1, "read": 0, "new": 0}          # a log is read once
    seen = store.seen()
    assert [s[1:] for s in seen] == [["accepted", "F8 War Mod"], ["completed", "Turn Things to Favor"],
                                     ["completed", "Turn Things to Favor"]]           # Wikelo's only
    text = (tmp_path / "cache" / "wikelo-tracked.json").read_text(encoding="utf-8")
    assert "Some_Player" not in text and "Ambush" not in text                           # no handle, no other contract
    assert track.status(seen, "f8 war mod") == {"state": "accepted", "t": "2026-12-27T14:05:12Z", "done": 0,
                                                "accepted": "2026-12-27T14:05:12Z"}
    assert track.status(seen, "Turn Things to Favor")["done"] == 2
    assert track.status(seen, "Most Special Wolf")["state"] == ""

    assert store.track("f8", True) and not store.track("f8", True) and store.track("wolf", True)
    assert track.TrackStore(store.path).tracked() == ["f8", "wolf"]                       # kept on disk, in order
    assert store.track("f8", False) and not store.track("f8", False) and store.tracked() == ["wolf"]
    assert store.clear() == 1 and store.tracked() == []
    # newer game data (other titles): every log is read again
    assert store.scan(chan, titles, d["made"] + 1)["read"] == 1 and len(store.seen()) == 3
    assert store.scan(None, titles, d["made"]) == {"logs": 0, "read": 0, "new": 0}


# ------------------------------------------------------------------ the Wikelo page
def test_the_wikelo_page_looks_up_and_tracks(server, env, caplog):
    """/wikelo (on by default): without the game data it says so (WK01 FAIL); with it, every contract, the
    tracker (WK02), what the logs say and the shopping list against the inventory page; off: gone."""
    caplog.set_level(logging.INFO, logger="bridge.wikelo")
    code, _, body = call(server, "/wikelo")
    assert code == 200 and server.token.encode() in body and b"wikelo.js" in body
    assert call(server, "/wikelo.js")[0] == 200 and call(server, "/wikelo.css")[0] == 200
    state = json.loads(call(server, "/api/wikelo/state?opened=1")[2])
    assert state["exists"] is False and state["channel"] == "LIVE"
    assert any(r.getMessage().startswith("WK01 FAIL - Wikelo page opened (LIVE): no wikelo.json") for r in caplog.records)

    data.write(game(), env["project"] / "cache" / "sc")
    (env["root"] / "LIVE" / "Game.log").write_text(LOG, encoding="utf-8")
    tok = {"X-Setup-Token": server.token}
    lot = {"op": "add", "kind": "item", "what": "Wikelo Favor", "name": "Wikelo Favor", "amount": 6}
    assert call(server, "/api/stock/lot", lot, tok)[0] == 200
    caplog.clear()
    state = json.loads(call(server, "/api/wikelo/state?opened=1")[2])
    assert state["exists"] and len(state["contracts"]) == 4 and state["tracked"] == [] and state["stock"] == "stock"
    assert state["logs"]["f8"]["state"] == "accepted" and state["logs"]["favor"]["done"] == 2
    assert state["have"] == {"Carryable_1H_CY_banu_favour_Wikelo": 6.0} and state["scan"]["read"] == 1
    line = next(r.getMessage() for r in caplog.records if r.getMessage().startswith("WK01"))
    assert line.startswith("WK01 OK - Wikelo page opened (LIVE): 4 contracts, 0 tracked, 0 things still to get;")
    assert "1 of 1 logs read now, 3 Wikelo notes kept (3 new); inventory: 1 lots; 1 items his own contracts give: " \
           "Wikelo Favor" in line

    assert call(server, "/api/wikelo/track", {"op": "add", "id": "f8"})[0] == 403                # the token
    for bad in ({"op": "add", "id": "nope"}, {"op": "eat", "id": "f8"}):
        assert call(server, "/api/wikelo/track", bad, tok)[0] == 400, bad
    assert any(r.getMessage().startswith("WK02 FAIL - tracker (LIVE): no Wikelo contract nope") for r in caplog.records)
    code, _, body = call(server, "/api/wikelo/track", {"op": "add", "id": "f8"}, tok)
    got = json.loads(body)
    assert code == 200 and got["changed"] and got["tracked"] == ["f8"]
    favor = next(r for r in got["list"] if r["name"] == "Wikelo Favor")
    assert (favor["need"], favor["have"], favor["short"], favor["from"]) == (40, 6.0, 34.0, ["Turn Things to Favor"])
    assert favor["ways"][0]["runs"] == 34 and favor["ways"][0]["cost"][0]["total"] == 1700
    assert "WK02 OK - tracker (LIVE): added F8 War Mod; 1 tracked" in [r.getMessage() for r in caplog.records]
    assert (env["project"] / "cache" / "wikelo-tracked.json").exists()
    got = json.loads(call(server, "/api/wikelo/track", {"op": "clear"}, tok)[2])
    assert got["tracked"] == [] and "WK02 OK - tracker (LIVE): cleared, 1 contracts off" in [r.getMessage() for r in caplog.records]

    text = env["cfg"].read_text()
    env["cfg"].write_text(text.replace("  stock:\n    enabled: true", "  stock:\n    enabled: false"))
    state = json.loads(call(server, "/api/wikelo/state")[2])
    assert state["stock"] is None and state["have"] == {}                                # inventory off: counts nothing
    env["cfg"].write_text(text.replace("  wikelo:\n    enabled: true", "  wikelo:\n    enabled: false"))
    assert call(server, "/wikelo")[0] == 404 and call(server, "/api/wikelo/state")[0] == 404


def test_the_page_uses_known_keys():
    from bridge.i18n import catalog

    en = catalog("en")
    src = (DASH / "wikelo.js").read_text(encoding="utf-8") + (DASH / "wikelo.html").read_text(encoding="utf-8")
    keys = set(re.findall(r'\bt\("([a-z0-9_.]+)"', src)) | set(re.findall(r'data-i18n="([^"]+)"', src))
    keys |= {k.split(":")[1] for attr in re.findall(r'data-i18n-attr="([^"]+)"', src) for k in attr.split(";")}
    assert len(keys) > 40
    assert [k for k in keys if k not in en and f"{k}.one" not in en] == [] and "tray.wikelo" in en
    assert all(f"wk.kind.{k}" in en for k in ("vehicle", "item", "other"))
    assert all(f"wk.state.{s}" in en for s in ("failed", "withdrawn", "abandoned"))
    assert all(k in en for k in ("wk.each", "wk.for_n", "wk.still_from"))
    js = (DASH / "wikelo.js").read_text(encoding="utf-8")
    assert not re.search(r"\?\.[a-zA-Z_(\[]|\?\?", js)                    # Chromium 69: no ?. or ??


def test_the_page_shares_only_the_plate_with_the_setup_window():
    """setup.css styles .asks as the box of a screen that asks to be allowed (a yellow frame, a grid): a list of
    the page with that name took it over (27-12-2026). The page shares only what it means to."""
    css = re.sub(r"/\*.*?\*/", "", (DASH / "setup.css").read_text(encoding="utf-8"), flags=re.S)
    setup = set(re.findall(r"\.([a-zA-Z][\w-]*)", css))
    src = (DASH / "wikelo.js").read_text(encoding="utf-8") + (DASH / "wikelo.html").read_text(encoding="utf-8")
    used = {name for m in re.findall(r'class["\']?\s*[:=]\s*["`]([^"`]+)["`]', src)
            for name in re.findall(r"[a-zA-Z][\w-]*", m)}
    assert {"wkasks", "wkgives", "wkcard"} <= used
    assert used & setup <= {"ann", "key", "go", "plate", "small", "small-key", "strip", "toast", "where", "back", "box"}


# ------------------------------------------------------------------ while you play: the bridge log
def test_game_log_gives_a_line_for_his_contracts(cfg, tmp_path, monkeypatch, caplog):
    from bridge import config
    from pluginhost import make

    monkeypatch.setattr(config, "PROJECT_DIR", tmp_path)
    data.write(game(), tmp_path / "cache" / "sc")
    track.TrackStore(track.store_path(tmp_path, "LIVE")).track("f8", True)
    made, _ = make(cfg, "wikelo")
    wk = made[0]
    caplog.set_level(logging.INFO, logger="bridge.wikelo")
    wk.on_data("log.mission", [{"time": 1.0, "kind": "Contract Accepted", "text": "F8 War Mod", "mission": ""},
                               {"time": 2.0, "kind": "Contract Complete", "text": "Turn Things to Favor", "mission": ""},
                               {"time": 3.0, "kind": "Contract Accepted", "text": "Ambush", "mission": ""},
                               {"time": 4.0, "kind": "Received Blueprint", "text": "F8 War Mod", "mission": ""}],
               "gamelog")
    assert [r.getMessage() for r in caplog.records] == [
        "WK02 OK - Game.log: Wikelo contract F8 War Mod accepted (on your tracker)",
        "WK02 OK - Game.log: Wikelo contract Turn Things to Favor completed"]
    assert wk.status() == {"wikelo": {"state": "ready"}}
