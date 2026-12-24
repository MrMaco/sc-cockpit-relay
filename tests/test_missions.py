"""bridge/plugins/processors/missions/data.py: contracts and their rewards from the game database (a stand-in for the DataCore)."""
import json

from bridge.plugins.processors.missions import data as missions


def ref(r):
    return {"_ref": r}


class FakeCore:
    """records_of / record / record_name / find / instance as DataCore gives them."""

    def __init__(self):
        attach = {
            1: {"AttachDef": {"Type": "Char_Armor_Helmet", "Size": 1, "Grade": 1,
                              "Localization": {"Name": "@item_NameHelmet"}}},
            2: {"AttachDef": {"Type": "PowerPlant", "Size": 1, "Grade": 2,
                              "Localization": {"Name": "@item_NameDeltaMax"}}},
            3: {"AttachDef": {"Type": "FPS_Consumable", "Localization": {"Name": "@item_NameMedPen"}}},
        }
        self.struct_index = {"SAttachableComponentParams": 7}
        self.attach = attach
        ent = lambda cls, n: {"_record": f"EntityClassDefinition.{cls}",
                              "Components": [{"_ptr": "SAttachableComponentParams", "_inst": n}]}
        bp = lambda name, entity: {"_record": f"CraftingBlueprintRecord.{name}", "blueprint": {
            "processSpecificData": {"_type": "CraftingProcess_Creation", "entityClass": ref(entity)}}}
        self.refs = {
            "e-helmet": ent("cds_helmet_01", 1), "e-delta": ent("POWR_DeltaMax", 2), "e-pen": ent("crlf_medpen", 3),
            "bp-helmet": bp("BP_CRAFT_cds_helmet_01", "e-helmet"),
            "bp-delta": bp("BP_CRAFT_POWR_DeltaMax", "e-delta"),
            "bp-dismantle": {"_record": "CraftingBlueprintRecord.GlobalGenericDismantle",
                             "blueprint": {"processSpecificData": {"_type": "GenericCraftingProcess_Dismantle"}}},
            "pool-a": {"_record": "BlueprintPoolRecord.BP_MISSIONREWARD_Test", "blueprintRewards": [
                {"weight": 3.0, "blueprintRecord": ref("bp-helmet")}, {"weight": 1.0, "blueprintRecord": ref("bp-delta")}]},
            "fac": {"_record": "FactionReputation.FactionReputation_Lawful_Eckhart", "displayName": "@Eckhart_Name"},
            "rank2": {"_record": "SReputationStandingParams.Rank2", "displayName": "@Rank2", "minReputation": 2200},
            "rank6": {"_record": "SReputationStandingParams.Rank6", "displayName": "@Rank6", "minReputation": 95250},
            "rep150": {"_record": "SReputationRewardAmount.Plus150", "reputationAmount": 150},
            "rank0": {"_record": "SReputationStandingParams.Neutral", "displayName": "@Rank0", "minReputation": 0},
            "rankx": {"_record": "SReputationStandingParams.NotEligible", "displayName": "@RankX",
                      "minReputation": -1000},
            "scope": {"_record": "SReputationScopeParams.FactionReputationScope", "displayName": "@Scope_Name",
                      "standingMap": {"standings": [ref("rankx"), ref("rank0"), ref("rank6"), ref("rank2")]}},
            "loc-nyx": {"_record": "MissionLocality.Nyx", "_type": "MissionLocality",
                        "availableLocations": [ref("smo-nyxstar"), ref("smo-nyx1"), ref("smo-nyx1-l1")]},
            "loc-hurston": {"_record": "MissionLocality.Stanton1", "_type": "MissionLocality",
                            "availableLocations": [ref("smo-st1"), ref("smo-st1a")]},
            "smo-nyxstar": {"_record": "StarMapObject.NyxStar", "name": "@Nyx_Star", "navIcon": "Star"},
            "smo-nyx1": {"_record": "StarMapObject.Nyx1", "name": "@Nyx1", "navIcon": "Planet"},
            "smo-nyx1-l1": {"_record": "StarMapObject.Nyx1_L1", "name": "@Nyx1_L1", "navIcon": "Default"},
            "smo-st1": {"_record": "StarMapObject.Stanton1", "name": "@Stanton1", "navIcon": "Planet"},
            "smo-st1a": {"_record": "StarMapObject.Stanton1a", "name": "@Stanton1a", "navIcon": "Moon"},
            "tpl": {"_record": "ContractTemplate.ShipAmbush", "contractDisplayInfo": {"type": ref("mt-merc")}},
            "mt-merc": {"_record": "MissionType.Mercenary", "LocalisedTypeName": "@mobiglas_ui_Mercenary"},
        }
        done = [True, False, False, False, False]
        failed = [False, True, False, False, False]
        contract = lambda cid, debug, title, **kw: {
            "_type": "CareerContract", "id": cid, "debugName": debug, "template": ref("tpl"),
            "paramOverrides": {"stringParamOverrides": [{"param": "Title", "value": title}]},
            "minStanding": ref("rank2"), "maxStanding": ref("rank6"), "additionalPrerequisites": [],
            "contractResults": {"contractResults": [
                {"_type": "ContractResult_CalculatedReward", "missionResults": done},
                {"_type": "BlueprintRewards", "missionResults": done, "chance": 0.5, "blueprintPool": ref("pool-a")},
                {"_type": "ContractResult_Item", "missionResults": done, "entityClass": ref("e-pen"), "amount": 2},
                {"_type": "ContractResult_Reward", "missionResults": failed,
                 "contractReward": {"reward": 999, "currencyType": "UEC"}},
                {"_type": "ContractResult_LegacyReputation", "missionResults": done,
                 "contractResultReputationAmounts": {"factionReputation": ref("fac"), "reputationScope": ref("scope"),
                                                     "reward": ref("rep150")}},
            ]}, **kw}
        self.gens = [
            {"_record": "ContractGenerator.Eckhart_ShipAmbush", "generators": [{
                "_type": "ContractGeneratorHandler_Career", "debugName": "Eckhart_ShipAmbush_Nyx",
                "factionReputation": ref("fac"), "reputationScope": ref("scope"),
                "defaultAvailability": {"prerequisites": [
                    {"_type": "ContractPrerequisite_Locality", "localityAvailable": ref("loc-nyx")}]},
                "contracts": [
                    contract("c1", "Eckhart_ShipAmbush_Nyx_Medium", "@Ambush_title",
                             subContracts=[contract("c3", "Eckhart_Sub_Hard", "@Sub_title")]),
                    contract("c2", "Eckhart_ShipAmbush_Nyx_Test", "@Ambush_title", notForRelease=True),
                ],
                "introContracts": [{**contract("c4", "Eckhart_Intro", "@Intro_title"),
                                    "_type": "Contract",
                                    "additionalPrerequisites": [{"_type": "ContractPrerequisite_Location",
                                                                 "locationAvailable": ref("loc-hurston")}]}],
            }, {"_type": "ContractGeneratorHandler_List", "debugName": "Unreleased", "notForRelease": True,
                "contracts": [contract("c9", "x", "@x")]}]},
        ]
        self.blueprint_records = [self.refs["bp-helmet"], self.refs["bp-delta"], self.refs["bp-dismantle"]]
        self.globals = [{"_record": "CraftingGlobalParams.CraftingGlobalParams",
                         "defaultBlueprintSelection": {"blueprintRecords": [ref("bp-helmet")]}}]

    def records_of(self, name):          # record(i) and record_name(i) answer from the table listed last
        self._cur = {"ContractGenerator": self.gens, "CraftingBlueprintRecord": self.blueprint_records,
                     "CraftingGlobalParams": self.globals,
                     "SReputationScopeParams": [self.refs["scope"]]}.get(name, [])
        return list(range(len(self._cur)))

    def record(self, i, depth=4):
        return self._cur[i]

    def record_name(self, i):
        return self._cur[i]["_record"]

    def find(self, r, depth=4):
        return self.refs.get((r or {}).get("_ref") if isinstance(r, dict) else r)

    def instance(self, sidx, inst, depth=4):
        return self.attach[inst]


LABELS = {"item_namehelmet": "Corbel Helmet", "item_namedeltamax": "DeltaMax", "item_namemedpen": "MedPen",
          "eckhart_name": "Eckhart Security", "rank2": "Jr. Contractor", "rank6": "Elite Contractor",
          "rank0": "Neutral", "rankx": "Not Eligible", "scope_name": "Contractor",
          "nyx_star": "Nyx System", "nyx1": "Nyx I", "stanton1": "Hurston", "stanton1a": "Arial",
          "mobiglas_ui_mercenary": "Mercenary", "ambush_title": "Ambush near ~mission(Location|Address)",
          "sub_title": "Follow-up", "intro_title": "Meet Eckhart"}


def test_contracts_with_what_they_pay():
    data = missions.extract(FakeCore(), LABELS, "4.10")
    by = {c["id"]: c for c in data["contracts"]}
    assert set(by) == {"c1", "c3", "c4"}                       # not for release: neither c2 nor c9
    c = by["c1"]
    assert c["title"] == "Ambush near [Location]" and c["raw"] == "Ambush near ~mission(Location|Address)"
    assert (c["tab"], c["type"], c["faction"], c["difficulty"]) == ("Mercenary", "Ship Ambush", "Eckhart Security",
                                                                     "Medium")
    assert c["where"] == ["Nyx"] and c["systems"] == ["Nyx"]   # a locality around a star is the whole system
    assert c["min"] == {"name": "Jr. Contractor", "rep": 2200} and c["max"]["name"] == "Elite Contractor"
    assert c["blueprints"] == [{"pool": "BP_MISSIONREWARD_Test", "chance": 0.5}]
    assert c["items"] == [{"name": "MedPen", "kind": "Consumable", "amount": 2}]
    assert c["auec"] is None                                   # the 999 is paid when it fails
    assert c["rep"] == [{"faction": "Eckhart Security", "amount": 150,
                         "key": "FactionReputation_Lawful_Eckhart|FactionReputationScope"}]
    assert by["c3"]["title"] == "Follow-up" and by["c3"]["difficulty"] == "Hard"
    assert by["c4"]["where"] == ["Nyx", "Hurston", "Arial"] and by["c4"]["systems"] == ["Nyx", "Stanton"]


def test_blueprints_pools_and_defaults():
    data = missions.extract(FakeCore(), LABELS)
    assert data["pools"] == {"BP_MISSIONREWARD_Test": [["BP_CRAFT_cds_helmet_01", 3.0], ["BP_CRAFT_POWR_DeltaMax", 1.0]]}
    b = data["blueprints"]
    assert set(b) == {"BP_CRAFT_cds_helmet_01", "BP_CRAFT_POWR_DeltaMax"}      # the dismantle record makes no item
    assert b["BP_CRAFT_cds_helmet_01"] == {"cls": "cds_helmet_01", "name": "Corbel Helmet", "type": "Char_Armor_Helmet",
                                            "kind": "Armor", "size": 1, "grade": 1, "missions": 3}
    assert b["BP_CRAFT_POWR_DeltaMax"]["kind"] == "Ship component"
    assert data["defaults"] == ["BP_CRAFT_cds_helmet_01"]
    assert missions.summary(data) == "3 contracts, 3 of them with blueprints (2 different, of 2 blueprints in the game)"


def test_write_and_load(tmp_path):
    data = missions.extract(FakeCore(), LABELS)
    path = missions.write(data, tmp_path)
    assert path.name == "missions.json" and missions.load(path) == json.loads(json.dumps(data))
    path.write_text('{"version": 0}')
    assert missions.load(path) is None


def test_titles_and_words():
    assert missions.show_title("Alert: ~mission(Location) under attack") == "Alert: [Location] under attack"
    p = missions.title_pattern("Alert: ~mission(Location) under attack")
    assert p.match("Alert: Ruin Station under attack") and not p.match("Alert: Ruin Station")
    assert missions.words("Eckhart_KillNPC") == "Eckhart Kill NPC"
    assert missions.words("HaulCargoAtoB") == "Haul Cargo Ato B"
    assert missions.text_of("@missing", {}) == "" and missions.text_of("@x", {"x": "<= PLACEHOLDER =>"}) == ""


def test_the_reputation_a_contract_needs_and_pays():
    """need: the faction and scope whose standing a contract asks for; reps: their names and ladder."""
    data = missions.extract(FakeCore(), LABELS, "4.10")
    key = "FactionReputation_Lawful_Eckhart|FactionReputationScope"
    assert data["reps"] == {key: {"faction": "Eckhart Security", "scope": "Contractor",
                                  "ladder": [["Neutral", 0], ["Jr. Contractor", 2200], ["Elite Contractor", 95250]]}}
    by = {c["id"]: c for c in data["contracts"]}
    assert {c["need"] for c in by.values()} == {key}
    assert by["c1"]["rep"][0]["key"] == key and by["c1"]["rep"][0]["amount"] == 150
    json.dumps(data)


def test_the_contracts_not_for_release_go_apart_and_count_for_nothing():
    """24-12-2026: the Mirage shield is only in EckhartSecurity_EscortShips_Nyx(NFR). Not for release (the
    contract, or its whole handler) is kept in off_contracts for the missions window, never in contracts."""
    data = missions.extract(FakeCore(), LABELS)
    off = {c["id"]: c for c in data["off_contracts"]}
    assert set(off) == {"c2", "c9"} and not set(off) & {c["id"] for c in data["contracts"]}
    assert off["c2"]["faction"] == "Eckhart Security" and off["c2"]["blueprints"] == [{"pool": "BP_MISSIONREWARD_Test",
                                                                                        "chance": 0.5}]
    assert data["off_pools"] == {}                               # its pool is in pools already (c1 uses it)
    assert data["blueprints"]["BP_CRAFT_cds_helmet_01"]["missions"] == 3      # the off ones do not count
    assert missions.summary(data) == "3 contracts, 3 of them with blueprints (2 different, of 2 blueprints in the game)"


def test_a_pool_only_off_contracts_use_is_in_off_pools():
    core = FakeCore()
    nfr = core.gens[0]["generators"][1]["contracts"][0]
    nfr["contractResults"]["contractResults"][1]["blueprintPool"] = {"_ref": "pool-off"}
    core.refs["pool-off"] = {**core.refs["pool-a"], "_record": "BlueprintPoolRecord.BP_REWARDS_Off"}
    data = missions.extract(core, LABELS)
    assert list(data["off_pools"]) == ["BP_REWARDS_Off"] and "BP_REWARDS_Off" not in data["pools"]
