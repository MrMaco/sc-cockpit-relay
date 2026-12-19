"""bridge/plugins/processors/crafting: recipes from the game database (a stand-in for the DataCore), what
quality does per slot (the 0-point), and the shopping list with the quality to look for."""
import json

import pytest

from bridge.plugins.processors.crafting import data as crafting, shop


def ref(r):
    return {"_ref": r}


def lin(a, b, lo=0, hi=1000):
    return {"_type": "CraftingGameplayPropertyModifierValueRange_Linear", "startQuality": lo, "endQuality": hi,
            "modifierAtStart": a, "modifierAtEnd": b}


def step(lo, hi, n):
    return {"_type": "CraftingGameplayPropertyModifierValueRange_LinearIntegerAdditive", "startQuality": lo,
            "endQuality": hi, "additiveModifierAtStart": n, "additiveModifierAtEnd": n}


def mods(*pairs):
    return [{"_type": "CraftingCostContext_ResultGameplayPropertyModifiers", "gameplayPropertyModifiers": {
        "gameplayPropertyModifiers": [{"gameplayPropertyRecord": ref(stat), "valueRanges": ranges}
                                      for stat, ranges in pairs]}}]


def slot(debug, cost, context=()):
    return {"_type": "CraftingCost_Select", "nameInfo": {"debugName": debug,
                                                         "displayName": f"@crafting_ui_slotname_{debug.lower()}"},
            "count": 1, "context": list(context), "options": [cost]}


def res(material, scu, minq=0):
    return {"_type": "CraftingCost_Resource", "resource": ref(material),
            "quantity": {"standardCargoUnits": scu}, "minQuality": minq}


def recipe(name, entity, category, slots, pick=None, seconds=95.0):
    return {"_record": f"CraftingBlueprintRecord.{name}", "blueprint": {
        "category": ref(category),
        "processSpecificData": {"_type": "CraftingProcess_Creation", "entityClass": ref(entity)},
        "tiers": [{"recipe": {"costs": {"craftTime": {"days": 0, "hours": 0, "minutes": 1, "seconds": seconds},
                                        "mandatoryCost": {"_type": "CraftingCost_Select", "count": pick or len(slots),
                                                          "options": slots},
                                        "optionalCosts": []}}, "research": None}]}}


class FakeCore:
    """records_of / record / record_name / find / instance as DataCore gives them."""

    def __init__(self):
        self.struct_index = {"SAttachableComponentParams": 7}
        self.attach = {}

        def ent(cls, typ, name, *has):
            n = len(self.attach) + 1
            self.attach[n] = {"AttachDef": {"Type": typ, "Size": 1, "Grade": 1, "Localization": {"Name": f"@{name}"}}}
            return {"_record": f"EntityClassDefinition.{cls}",
                    "Components": [{"_ptr": "SAttachableComponentParams", "_inst": n}]
                    + [{"_ptr": h, "_inst": 0} for h in has]}

        def stat(sid, show=""):
            return {"_record": f"CraftingGameplayPropertyDef.GPP_{sid}", "propertyName": f"@StatName_GPP_{sid}",
                    "unitFormat": "@StatUnits_Percent",
                    "displayTransformation": {"_type": f"CraftingDisplayTransformation_{show}"} if show else None}

        self.refs = {
            "e-rifle": ent("volt_sniper_energy_01", "WeaponPersonal", "item_NameSniper", "SCItemWeaponComponentParams"),
            "e-pack": ent("cds_backpack_01", "Char_Armor_Backpack", "item_NamePack"),
            "e-plant": ent("POWR_IonWave", "PowerPlant", "item_NameIonWave", "ItemResourceComponentParams",
                           "SHealthComponentParams"),
            "e-core": ent("rsi_core_01", "Char_Armor_Torso", "item_NameCore", "SCItemSuitArmorParams",
                          "SCItemClothingParams"),
            "e-legs": ent("thp_legs_01", "Char_Armor_Legs", "item_NameLegs", "SCItemSuitArmorParams",
                          "SCItemClothingParams"),
            "e-part": ent("salvage_part_01", "Misc", "item_NamePart"),
            "iron": {"_record": "ResourceType.Iron", "displayName": "@items_commodities_iron"},
            "copper": {"_record": "ResourceType.Copper", "displayName": "@items_commodities_copper"},
            "titanium": {"_record": "ResourceType.Titanium", "displayName": "@items_commodities_titanium"},
            "aslarite": {"_record": "ResourceType.Aslarite", "displayName": "@items_commodities_aslarite"},
            "dmg": stat("Weapon_Damage"), "kick": stat("Weapon_Recoil_Kick", "ConvertFactorToPercentChange"),
            "rate": stat("Weapon_FireRate"),
            "prot": stat("Armor_DamageMitigation"), "tmax": stat("Armor_TemperatureMax"),
            "power": stat("ItemResource_PowerGeneration"), "hp": stat("Health_MaxHealth"),
            "cat-fps": {"_record": "BlueprintCategoryRecord.FPSWeapons"},
            "cat-armour": {"_record": "BlueprintCategoryRecord.FPSArmours"},
            "cat-ship": {"_record": "BlueprintCategoryRecord.VehicleComponentS1"},
        }
        self.blueprints = [
            recipe("BP_CRAFT_volt_sniper", "e-rifle", "cat-fps", [
                slot("FRAME", res("iron", 0.3), mods(("kick", [lin(1.4, 0.6)]))),
                slot("REGULATOR", res("copper", 0.2), mods(("dmg", [lin(0.9, 1.1)]))),
                slot("CABLING", res("copper", 0.1), mods(("dmg", [lin(0.9, 1.06)]))),
            ]),
            recipe("BP_CRAFT_backpack", "e-pack", "cat-armour", [
                slot("SHELL", res("aslarite", 0.5), mods(("prot", [lin(0.85, 1.15)]))),
                slot("FRAME", res("iron", 0.25, 1)),
            ]),
            recipe("BP_CRAFT_ionwave", "e-plant", "cat-ship", [
                slot("VOLTAGE REGULATOR", res("copper", 1.0),
                     mods(("power", [step(0, 399, -1), step(400, 899, 0), step(900, 1000, 1)]))),
                slot("CASE", res("titanium", 2.0, 500), mods(("hp", [lin(0.8, 1.2)]))),
            ]),
            recipe("BP_CRAFT_core", "e-core", "cat-armour", [
                slot("PLATING", res("titanium", 0.4)),
                slot("INSULATIVE LINER", res("aslarite", 0.2), mods(("tmax", [lin(1.0, 1.2, 500, 1000)]))),
                slot("PANELLING", res("iron", 0.1), mods(("prot", [lin(0.85, 1.15, 500, 1000)]))),
            ]),
            recipe("BP_CRAFT_legs", "e-legs", "cat-armour", [
                slot("SEGMENT PANELING", res("iron", 0.2), mods(("prot", [lin(9.0, 1.1)]))),
                slot("PARTS", {"_type": "CraftingCost_Item", "entityClass": ref("e-part"), "quantity": 2,
                               "minQuality": 0}),
            ], pick=1),
            {"_record": "CraftingBlueprintRecord.GlobalGenericDismantle",
             "blueprint": {"processSpecificData": {"_type": "GenericCraftingProcess_Dismantle"}}},
        ]

    def records_of(self, name):
        return list(range(len(self.blueprints))) if name == "CraftingBlueprintRecord" else []

    def record(self, i, depth=4):
        return self.blueprints[i]

    def record_name(self, i):
        return self.blueprints[i]["_record"]

    def find(self, r, depth=4):
        return self.refs.get((r or {}).get("_ref") if isinstance(r, dict) else r)

    def instance(self, sidx, inst, depth=4):
        return self.attach[inst]


LABELS = {"item_namesniper": "Zenith Laser Sniper Rifle", "item_namepack": "Venture Backpack", "item_nameionwave": "IonWave",
          "item_namecore": "Explorer Core", "item_namelegs": "Thorn Legs", "item_namepart": "Salvage Part",
          "items_commodities_iron": "Iron", "items_commodities_copper": "Copper",
          "items_commodities_titanium": "Titanium", "items_commodities_aslarite": "Aslarite",
          "statname_gpp_weapon_damage": "Damage", "statname_gpp_weapon_recoil_kick": "Recoil Kick",
          "crafting_ui_slotname_frame": "Frame", "crafting_ui_slotname_regulator": "Regulator"}


@pytest.fixture
def game():
    return crafting.extract(FakeCore(), LABELS, "4.10")


def slots_of(game, bp):
    return {s["id"]: s for s in game["blueprints"][bp]["slots"]}


def test_recipes_with_their_slots_and_costs(game):
    assert set(game["blueprints"]) == {"BP_CRAFT_volt_sniper", "BP_CRAFT_backpack", "BP_CRAFT_ionwave",
                                       "BP_CRAFT_core", "BP_CRAFT_legs"}           # not the dismantle process
    rifle = game["blueprints"]["BP_CRAFT_volt_sniper"]
    assert (rifle["name"], rifle["kind"], rifle["category"], rifle["time"]) == (
        "Zenith Laser Sniper Rifle", "fps_weapon", "FPSWeapons", 155)
    frame = rifle["slots"][0]
    assert (frame["name"], frame["material"], frame["scu"], frame["min"]) == ("Frame", "Iron", 0.3, 0)
    assert rifle["slots"][2]["name"] == "Cabling"                     # no text in global.ini: its own name
    assert game["materials"]["Copper"] == {"name": "Copper"}
    assert game["stats"]["Weapon_Damage"]["name"] == "Damage"
    assert game["stats"]["Weapon_Recoil_Kick"]["better"] == -1        # less recoil is better: its curves go down
    assert game["stats"]["Armor_DamageMitigation"]["better"] == 1
    legs = game["blueprints"]["BP_CRAFT_legs"]
    part = slots_of(game, "BP_CRAFT_legs")["PARTS"]
    assert (part["item"], part["item_name"], part["count"]) == ("salvage_part_01", "Salvage Part", 2)
    assert legs["pick"] == 1                                         # the game asks for 1 of its 2 slots
    assert game["kinds"]["fps_weapon"] == ["Weapon_Damage", "Weapon_Recoil_Kick"]
    assert "backpack" not in game["kinds"]                            # no stat a backpack has
    assert "quality does nothing in 1 of them" in crafting.summary(game)


def test_what_quality_does_per_slot(game):
    rifle = slots_of(game, "BP_CRAFT_volt_sniper")
    assert rifle["FRAME"]["effect"] == "line" and rifle["FRAME"]["zero"] == 500
    # two slots change the damage: with both at the same quality it is normal from 556 (alone the cabling 625)
    assert rifle["CABLING"]["stats"][0]["zero"] == 625 and rifle["REGULATOR"]["stats"][0]["zero"] == 500
    assert rifle["CABLING"]["zero"] == rifle["REGULATOR"]["zero"] == 556
    pack = slots_of(game, "BP_CRAFT_backpack")
    assert pack["SHELL"]["effect"] == "none" and pack["SHELL"]["stats"][0]["live"] is False   # no armour on a backpack
    assert pack["SHELL"]["zero"] is None and pack["FRAME"]["effect"] == "none"
    assert pack["FRAME"]["min"] == 0                                  # quality starts at 1: no minimum
    plant = slots_of(game, "BP_CRAFT_ionwave")
    assert plant["VOLTAGE REGULATOR"]["effect"] == "steps" and plant["VOLTAGE REGULATOR"]["zero"] == 400
    assert plant["VOLTAGE REGULATOR"]["stats"][0]["best"] == 900      # every pip from 900: more buys nothing
    assert plant["CASE"]["stats"][0]["best"] == 1000 and rifle["FRAME"]["stats"][0]["best"] == 1000
    assert plant["CASE"]["min"] == 500 and plant["CASE"]["zero"] == 500
    core = slots_of(game, "BP_CRAFT_core")
    assert core["INSULATIVE LINER"]["zero"] == 0                      # normal below 500, better above it
    assert core["PANELLING"]["zero"] == 750                           # normal below 500, then 0.85 rising to 1.15
    legs = slots_of(game, "BP_CRAFT_legs")
    assert legs["SEGMENT PANELING"]["odd"] is True and legs["SEGMENT PANELING"]["zero"] is None   # 9.0: a typo?
    assert legs["PARTS"]["effect"] == "none"


def test_curves_and_zero_points():
    c = crafting.curve_of([lin(0.8, 1.2), {"bad": 1}, step(900, 1000, 1)])
    assert c == [[0, 1000, 0.8, 1.2, 0], [900, 1000, 1.0, 1.0, 1]]
    assert crafting.at(c, 500) == (1.0, 0) and crafting.at(c, 950) == pytest.approx((1.18, 1))
    assert crafting.zero_point([[[0, 1000, 0.8, 1.0, 0]]], 1) == 1000     # normal only at 1,000
    assert crafting.zero_point([[[0, 1000, 0.8, 0.99, 0]]], 1) is None    # never normal
    assert crafting.zero_point([[[0, 1000, 0.8, 0.99, 0]]], -1) == 0      # unless lower is better


def test_the_file_round_trip(game, tmp_path):
    path = crafting.write(game, tmp_path / "cache" / "sc")
    assert crafting.load(path)["blueprints"].keys() == game["blueprints"].keys()
    path.write_text(json.dumps({"version": 0}))
    assert crafting.load(path) is None
    assert crafting.file_for(tmp_path, "PTU") == tmp_path / "cache" / "sc" / "crafting.json"


# ---------------------------------------------------------------- the shopping list
def lines(result, bp):
    item = next(r for r in result["items"] if r["bp"] == bp)
    return {s["name"]: s for s in item["slots"]}


def test_the_quality_to_look_for_per_slot(game, tmp_path):
    store = shop.ListStore(tmp_path / "list.json")
    for bp in ("BP_CRAFT_volt_sniper", "BP_CRAFT_backpack", "BP_CRAFT_ionwave", "BP_CRAFT_legs"):
        store.add(bp)
    out = shop.shopping(game, store.snapshot())
    rifle = lines(out, "BP_CRAFT_volt_sniper")
    assert (rifle["Regulator"]["quality"], rifle["Regulator"]["why"]) == (1000, "important")   # damage: ticked
    assert (rifle["Frame"]["quality"], rifle["Frame"]["why"]) == (500, "zero")                 # recoil: not
    pack = lines(out, "BP_CRAFT_backpack")
    assert (pack["Shell"]["quality"], pack["Shell"]["why"], pack["Shell"]["important"]) == (0, "none", False)
    plant = lines(out, "BP_CRAFT_ionwave")
    assert (plant["Voltage Regulator"]["quality"], plant["Voltage Regulator"]["why"]) == (900, "best")   # all pips
    assert (plant["Case"]["quality"], plant["Case"]["why"]) == (500, "zero")
    legs = lines(out, "BP_CRAFT_legs")
    assert (legs["Segment Paneling"]["quality"], legs["Segment Paneling"]["why"]) == (1000, "important")

    store.set_quality(800)                                               # your own quality for important slots
    store.set_item_tick("BP_CRAFT_volt_sniper", "Weapon_Damage", False)  # this rifle: damage does not matter
    store.set_tick("fps_weapon", "Weapon_Recoil_Kick", True)             # FPS weapons: recoil does
    store.set_tick("armour", "Armor_DamageMitigation", False)
    out = shop.shopping(game, store.snapshot())
    rifle = lines(out, "BP_CRAFT_volt_sniper")
    assert (rifle["Frame"]["quality"], rifle["Frame"]["why"]) == (800, "important")
    assert (rifle["Cabling"]["quality"], rifle["Cabling"]["why"]) == (556, "zero")
    assert lines(out, "BP_CRAFT_ionwave")["Voltage Regulator"]["quality"] == 800
    legs = lines(out, "BP_CRAFT_legs")["Segment Paneling"]
    assert (legs["quality"], legs["why"]) == (500, "check")              # no clear 0-point: 500, marked
    store.set_kind_quality("power_plant", 950)                         # power plants: their own quality …
    store.set_tick("power_plant", "Health_MaxHealth", True)
    plant = next(r for r in shop.shopping(game, store.snapshot())["items"] if r["bp"] == "BP_CRAFT_ionwave")
    assert (plant["quality"], plant["quality_from"]) == (950, "kind")
    assert [(s["quality"], s["why"]) for s in plant["slots"]] == [(900, "best"), (950, "important")]
    store.set_item_quality("BP_CRAFT_ionwave", 700)                    # … and this one its own
    plant = next(r for r in shop.shopping(game, store.snapshot())["items"] if r["bp"] == "BP_CRAFT_ionwave")
    assert (plant["quality"], plant["quality_from"], plant["own_quality"]) == (700, "item", 700)
    assert [s["quality"] for s in plant["slots"]] == [700, 700]
    store.set_item_quality("BP_CRAFT_ionwave", None)
    store.set_kind_quality("power_plant", None)
    store.set_tick("power_plant", "Health_MaxHealth", None)
    assert next(r for r in shop.shopping(game, store.snapshot())["items"]
                if r["bp"] == "BP_CRAFT_ionwave")["quality_from"] == "general"
    store.set_quality(300)
    case = lines(shop.shopping(game, store.snapshot()), "BP_CRAFT_ionwave")["Case"]
    assert (case["quality"], case["why"]) == (500, "zero")               # never below the recipe's minimum
    assert shop.target({"effect": "line", "min": 500}, True, 300) == (500, "min")
    assert shop.target({"effect": "steps", "min": 950}, True, 1000, 900) == (950, "min")
    assert shop.target({"effect": "none", "min": 800}, False, 1000) == (800, "min")


def test_totals_per_material_and_quality(game, tmp_path):
    store = shop.ListStore(tmp_path / "list.json")
    store.add("BP_CRAFT_volt_sniper", 2)
    store.add("BP_CRAFT_ionwave")
    store.add("BP_CRAFT_legs", 3)
    out = shop.shopping(game, store.snapshot())
    by = {t["id"]: t for t in out["totals"]}
    copper = by["Copper"]                                 # rifle 2 × (0.2 + 0.1) at 1,000, plant 1.0 at 900
    assert copper["amount"] == pytest.approx(1.6) and copper["by"] == [
        {"quality": 1000, "amount": pytest.approx(0.6), "for": ["Zenith Laser Sniper Rifle"]},
        {"quality": 900, "amount": pytest.approx(1.0), "for": ["IonWave"]}]
    iron = by["Iron"]
    assert [(b["quality"], b["amount"]) for b in iron["by"]] == [(1000, pytest.approx(0.6)), (500, pytest.approx(0.6))]
    assert by["salvage_part_01"] == {"kind": "item", "id": "salvage_part_01", "name": "Salvage Part", "amount": 6,
                                     "by": [{"quality": 0, "amount": 6, "for": ["Thorn Legs"]}]}
    assert [t["kind"] for t in out["totals"]][-1] == "item"            # materials first
    legs = next(r for r in out["items"] if r["bp"] == "BP_CRAFT_legs")
    assert (legs["pick"], legs["of"], legs["time"]) == (1, 2, 465)
    assert out["time"] == 2 * 155 + 155 + 465


def test_the_list_is_kept(game, tmp_path):
    path = tmp_path / "cache" / "crafting-list.json"
    store = shop.ListStore(path)
    store.add("BP_CRAFT_core")
    store.add("BP_CRAFT_core", 2)
    store.set_tick("armour", "Armor_DamageMitigation", True)           # as it starts: nothing to keep
    store.set_tick("armour", "Armor_TemperatureMax", True)
    store.set_kind_quality("armour", 800)
    store.set_item_quality("BP_CRAFT_core", 650)
    again = shop.ListStore(path).snapshot()
    assert again["items"] == [{"bp": "BP_CRAFT_core", "count": 3, "ticks": {}, "quality": 650}]
    assert again["ticks"] == {"armour": {"Armor_TemperatureMax": True}} and again["qualities"] == {"armour": 800}
    with pytest.raises(ValueError):
        store.set_kind_quality("armour", 1200)
    store.set_kind_quality("armour", None)
    store.set_tick("armour", "Armor_TemperatureMax", None)
    store.set_count("BP_CRAFT_core", 0)
    again = shop.ListStore(path).snapshot()
    assert again["items"] == [] and again["ticks"] == {} and again["qualities"] == {}
    with pytest.raises(ValueError):
        store.set_count("BP_CRAFT_core", 2)
    with pytest.raises(ValueError):
        store.set_quality(1001)
    out = shop.shopping(game, {"quality": 1000, "items": [{"bp": "BP_gone", "count": 1}]})
    assert out["missing"] == ["BP_gone"] and out["items"] == []
    assert shop.store_path(tmp_path, "PTU") == tmp_path / "cache" / "crafting-list-PTU.json"
    path.write_text("{broken")
    assert shop.ListStore(path).snapshot()["items"] == []


def test_the_page_uses_known_keys():
    """dash/crafting.*: every text key it uses is in the languages, and every kind of item has a name."""
    import re
    from pathlib import Path

    from bridge.i18n import catalog

    dash = Path(__file__).resolve().parent.parent / "dash"
    en = catalog("en")
    src = (dash / "crafting.js").read_text(encoding="utf-8") + (dash / "crafting.html").read_text(encoding="utf-8")
    keys = set(re.findall(r'\bt\("([a-z0-9_.]+)"', src)) | set(re.findall(r'data-i18n="([^"]+)"', src))
    keys |= {k.split(":")[1] for attr in re.findall(r'data-i18n-attr="([^"]+)"', src) for k in attr.split(";")}
    assert len(keys) > 50
    assert [k for k in keys if k not in en and f"{k}.one" not in en] == []
    assert [k for k in crafting.KINDS if f"cr.kind.{k}" not in en] == []


# ---------------------------------------------------------------- sharing the list
def test_a_list_to_share_and_back(game, tmp_path):
    from bridge.plugins.processors.crafting import share

    store = shop.ListStore(tmp_path / "list.json")
    store.add("BP_CRAFT_volt_sniper", 2)
    store.add("BP_CRAFT_ionwave")
    payload = share.make(shop.shopping(game, store.snapshot()), "  Pioneer\tkit\x07 ", "4.10.2")
    assert payload["name"] == "Pioneer kit" and payload["build"] == "4.10.2"
    assert payload["items"] == [{"name": "Zenith Laser Sniper Rifle", "count": 2}, {"name": "IonWave", "count": 1}]
    copper = next(t for t in payload["need"] if t["name"] == "Copper")
    assert copper == {"kind": "material", "name": "Copper",
                      "by": [{"quality": 1000, "amount": 0.6}, {"quality": 900, "amount": 1.0}]}
    assert "handle" not in json.dumps(payload) and "ticks" not in payload
    code = share.encode(payload)
    assert code.startswith("SCCR1.") and len(code) < 600
    back = share.decode(f"\n  {code[:40]}\n{code[40:]}  ")          # line breaks from a chat do not matter
    assert back["name"] == "Pioneer kit" and back["need"] == payload["need"] and back["items"] == payload["items"]
    assert share.decode(json.dumps(payload, indent=1))["items"] == payload["items"]   # the file works too
    for bad in ("", "hello", "SCCR1.!!!!", code[:-10], json.dumps({"format": "other"}), "x" * 70_000,
                json.dumps({"format": "sccr-list", "v": 1, "items": [], "need": []})):
        with pytest.raises(ValueError):
            share.decode(bad)
    with pytest.raises(ValueError, match="another version"):
        share.decode(json.dumps({**payload, "v": 2}))


def test_what_someone_else_sends_is_cut_to_size(tmp_path):
    from bridge.plugins.processors.crafting import share

    evil = {"format": "sccr-list", "v": 1, "name": "<b>x</b>" * 40, "build": 7,
            "items": [{"name": "A" * 500, "count": 10_000}, {"name": ""}, "nope"] + [{"name": "B", "count": 1}] * 300,
            "need": [{"kind": "script", "name": "Iron", "by": [{"quality": 2000, "amount": 1}, {"quality": 500, "amount": -1},
                                                               {"quality": 900, "amount": 0.5}, {"quality": True, "amount": 1}]},
                     {"name": "Gold", "by": [{"quality": 1, "amount": float("nan")}]}]}
    got = share.decode(json.dumps(evil))
    assert len(got["name"]) == 60 and got["build"] == "7"
    assert got["items"][0] == {"name": "A" * 80, "count": 1} and len(got["items"]) == 200
    assert got["need"] == [{"kind": "material", "name": "Iron", "by": [{"quality": 900, "amount": 0.5}]}]
    import zlib, base64
    bomb = share.PREFIX + base64.urlsafe_b64encode(zlib.compress(b"[" + b" " * 2_000_000 + b"]", 9)).decode()
    with pytest.raises(ValueError):
        share.decode(bomb)                                          # unpacks to more than it may


def test_lists_from_others_are_kept_with_what_you_found(tmp_path):
    from bridge.plugins.processors.crafting import share

    text = json.dumps({"format": "sccr-list", "v": 1, "name": "Kit", "items": [{"name": "IonWave", "count": 1}],
                       "need": [{"kind": "material", "name": "Copper", "by": [{"quality": 900, "amount": 1.0}]}]})
    path = share.store_path(tmp_path)
    store = share.SharedStore(path)
    first = store.add(text)
    second = store.add(text)
    assert (first["id"], second["id"]) == ("l1", "l2") and first["found"] == [] and first["added"].endswith("Z")
    key = share.found_key("material", "Copper", 900)
    store.mark("l1", key, True)
    with pytest.raises(ValueError):
        store.mark("l1", "material:Gold:1", True)
    store.remove("l2")
    again = share.SharedStore(path).lists()
    assert [li["id"] for li in again] == ["l1"] and again[0]["found"] == [key] and again[0]["name"] == "Kit"
    store.mark("l1", key, False)
    assert share.SharedStore(path).lists()[0]["found"] == []
    with pytest.raises(ValueError):
        store.remove("l9")
    path.write_text("{broken")
    assert share.SharedStore(path).lists() == []


# ---------------------------------------------------------------- the panel's block "blueprint"
def test_the_panel_shows_one_recipe_in_full(game):
    """GET /dash/recipe?bp=…: the slots with what to look for, the materials added up, and per stat what the
    quality does with all its slots at the same quality (factors multiplied)."""
    from bridge.plugins.processors.crafting import panel

    r = panel.recipe(game, "BP_CRAFT_volt_sniper", shop.defaults())
    assert r["found"] and (r["name"], r["kind"], r["time"]) == ("Zenith Laser Sniper Rifle", "fps_weapon", 155)
    assert [(s["name"], s["what"], s["amount"], s["unit"]) for s in r["slots"]] == [
        ("Frame", "Iron", 0.3, "scu"), ("Regulator", "Copper", 0.2, "scu"), ("Cabling", "Copper", 0.1, "scu")]
    assert all("quality" in s and "why" in s for s in r["slots"])
    assert r["materials"] == [{"what": "Iron", "amount": 0.3, "unit": "scu"}, {"what": "Copper", "amount": 0.3, "unit": "scu"}]
    stats = {s["stat"]: s for s in r["stats"]}
    dmg = stats["Weapon_Damage"]
    assert dmg["at"] == [0.81, 0.98, 1.166] and dmg["slots"] == ["Regulator", "Cabling"] and not dmg["steps"]
    assert stats["Weapon_Recoil_Kick"]["at"] == [1.4, 1.0, 0.6]
    assert dmg["zero"] == crafting.zero_point([[[0, 1000, 0.9, 1.1, 0]], [[0, 1000, 0.9, 1.06, 0]]], 1)
    assert panel.recipe(game, "BP_CRAFT_nothing", shop.defaults()) == {"ready": True, "bp": "BP_CRAFT_nothing", "found": False}
    json.dumps(r)


def test_the_missions_search_gets_the_materials_of_its_rows(game):
    """GET /dash/recipe?bps=a,b: only the materials, for the rows of the missions search; unknown ones left out."""
    from bridge.plugins.processors.crafting import panel

    out = panel.short(game, ["BP_CRAFT_volt_sniper", "BP_CRAFT_nothing"])
    assert list(out["recipes"]) == ["BP_CRAFT_volt_sniper"]
    assert out["recipes"]["BP_CRAFT_volt_sniper"]["materials"][0] == {"what": "Iron", "amount": 0.3, "unit": "scu"}


def test_the_recipe_endpoint_reads_the_files_and_shares_what_you_tap(game, tmp_path, monkeypatch):
    """The plugin answers GET /dash/recipe from crafting.json, and share=1 sends the blueprint to every panel."""
    from types import SimpleNamespace

    import bridge.plugins.processors.crafting as plugin_mod
    from bridge import config

    path = crafting.write(game, tmp_path)
    monkeypatch.setattr(plugin_mod, "data_file", lambda cfg: path)
    monkeypatch.setattr(config, "PROJECT_DIR", tmp_path)
    sent = []
    host = SimpleNamespace(cfg={"channel": "LIVE"}, to_panel=lambda v, once=False: sent.append(v))
    p = plugin_mod.Crafting(host)
    code, r = p.dash_get("recipe", "bp=BP_CRAFT_volt_sniper&share=1")
    assert code == 200 and r["found"] and sent == [{"sc_bp_pick": "BP_CRAFT_volt_sniper"}]
    assert p.dash_get("recipe", "bp=BP_CRAFT_nothing&share=1")[1]["found"] is False and len(sent) == 1
    assert list(p.dash_get("recipe", "bps=BP_CRAFT_volt_sniper,BP_CRAFT_core")[1]["recipes"]) == [
        "BP_CRAFT_volt_sniper", "BP_CRAFT_core"]
    assert p.dash_get("recipe", "")[0] == 400
    monkeypatch.setattr(plugin_mod, "data_file", lambda cfg: tmp_path / "missing.json")
    assert p.dash_get("recipe", "bp=BP_CRAFT_volt_sniper")[1] == {"ready": False}


def test_the_blueprint_block_uses_known_keys():
    """dash/mod-blueprint.js: every text key it uses is in the languages."""
    import re
    from pathlib import Path

    from bridge.i18n import catalog

    src = (Path(__file__).resolve().parent.parent / "dash" / "mod-blueprint.js").read_text(encoding="utf-8")
    en = catalog("en")
    keys = set(re.findall(r'\bt\("([a-z0-9_.]+)"', src)) | set(re.findall(r'data-i18n="([^"]+)"', src))
    assert len(keys) > 15
    assert [k for k in keys if k not in en and f"{k}.one" not in en] == []
    assert [w for w in ("important", "best", "zero", "check", "min", "none") if f"cr.why.{w}" not in en] == []
