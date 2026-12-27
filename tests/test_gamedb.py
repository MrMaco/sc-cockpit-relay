"""bridge/gamedb.py: one reader of the game database for every part of Read the game files (a stand-in for the
DataCore that counts what it is asked)."""
from bridge import gamedb
from bridge.gamedb import GameDB


def ref(r):
    return {"_ref": r}


class CountingCore:
    """find / find_name / instance / records_of / record / record_name / text as DataCore gives them, counting."""

    struct_index = {"SAttachableComponentParams": 1, "SEntityComponentDefaultLoadoutParams": 2,
                    "VehicleComponentParams": 3}

    def __init__(self):
        self.calls = {"find": 0, "find_name": 0, "instance": 0, "record": 0}
        comps = lambda n: [{"_ptr": "SAttachableComponentParams", "_inst": n},
                           {"_ptr": "SEntityComponentDefaultLoadoutParams", "_inst": n}]
        self.entities = [{"_record": "EntityClassDefinition.GAMA_Hyun", "Components": comps(0) + [
                              {"_ptr": "VehicleComponentParams", "_inst": 0}]},
                         {"_record": "EntityClassDefinition.POWR_Helios", "Components": comps(1)},
                         {"_record": "EntityClassDefinition.Bare", "Components": []}]
        self.refs = {"e-helios": self.entities[1], "fac": {"_record": "FactionReputation.FactionReputation_Wikelo"}}
        self.gens = [{"_record": "ContractGenerator.TheCollector", "generators": []}]
        self.records = [(0, 7), (0, 8), (0, 9)]       # (name offset, file offset): text() gives the file

    def find(self, r, depth=4):
        self.calls["find"] += 1
        return self.refs.get(r.get("_ref") if isinstance(r, dict) else r)

    def find_name(self, name, depth=4):
        self.calls["find_name"] += 1
        return next((e for e in self.entities if e["_record"] == name), None)

    def instance(self, sidx, inst, depth=4):
        self.calls["instance"] += 1
        if sidx == 1:
            return {"AttachDef": {"Type": ["Vehicle", "PowerPlant"][inst], "Size": 2,
                                  "Localization": {"Name": "@item_name_helios"}}, "depth": depth}
        if sidx == 2:
            return {"loadout": {"entries": [{"itemPortName": "hardpoint_power_plant",
                                             "entityClassName": "POWR_Helios"}] if inst == 0 else []}}
        return {"vehicleName": "@vehicle_hyun"}

    def records_of(self, name):
        self._cur = {"EntityClassDefinition": self.entities, "ContractGenerator": self.gens}.get(name, [])
        return list(range(len(self._cur)))

    def record(self, i, depth=4):
        self.calls["record"] += 1
        return self._cur[i]

    def record_name(self, i):
        return self._cur[i]["_record"]

    def text(self, off):
        return {7: "libs/foundry/records/entities/spaceships/hyun.xml",
                8: "libs/foundry/records/entities/scitem/ships/powerplant/helios.xml"}.get(off, "")


def test_what_more_than_one_part_reads_is_read_once():
    dc = CountingCore()
    db = GameDB(dc, {"item_name_helios": "Helios IP-20", "vehicle_hyun": "Hyūn"})
    hyun = db.entity("GAMA_Hyun")
    assert db.entity("GAMA_Hyun") is hyun and dc.calls["find_name"] == 1          # by class name, once
    assert db.record(ref("e-helios")) is db.record("e-helios") and dc.calls["find"] == 1   # a reference or its id
    assert db.record(ref("00000000000000000000000000000000")) is None and db.record(None) is None
    assert db.name_of(ref("fac")) == "FactionReputation_Wikelo" and db.name_of(None) == ""
    assert db.attach(hyun) == {"Type": "Vehicle", "Size": 2, "Localization": {"Name": "@item_name_helios"}}
    assert db.attach(gamedb.components(hyun)) is db.attach(hyun) and dc.calls["instance"] == 1   # record or pointers
    assert db.part(hyun, "SAttachableComponentParams", 4)["depth"] == 4            # all of it: exactly the depth asked
    assert dc.calls["instance"] == 2
    assert db.attach(db.entity("Bare")) == {} and db.part({}, "VehicleComponentParams", 1) is None
    assert db.text((db.part(hyun, "VehicleComponentParams", 1) or {}).get("vehicleName")) == "Hyūn"
    n = dc.calls["instance"]
    db.part(hyun, "VehicleComponentParams", 1)
    assert dc.calls["instance"] == n + 1                  # not of KEEP: read again, the run does not hold it
    entries = db.loadout(hyun, 16)
    assert entries == [{"itemPortName": "hardpoint_power_plant", "entityClassName": "POWR_Helios"}]
    key, item = db.entry(entries[0])
    assert key == "POWR_Helios" and item is dc.entities[1]
    assert db.entry({"entityClassReference": ref("e-helios")}) == ("e-helios", dc.entities[1])
    assert db.entry({}) == ("", None)
    assert db.text(db.attach(item)["Localization"]["Name"]) == "Helios IP-20" and db.label("@ITEM_NAME_HELIOS")


def test_every_entity_and_the_contract_givers_once():
    dc = CountingCore()
    db = GameDB(dc)
    got = db.entities()
    assert [(i, name) for i, name, _p in got] == [(0, "GAMA_Hyun"), (1, "POWR_Helios"), (2, "Bare")]
    assert got[1][2] == {"SAttachableComponentParams": 1, "SEntityComponentDefaultLoadoutParams": 1}
    n = dc.calls["record"]
    assert db.entities() is got and dc.calls["record"] == n                         # the second part: no reading
    assert db.file_of(0).endswith("hyun.xml")
    gens = db.generators()
    assert gens == [("TheCollector", dc.gens[0])] and db.generators() == gens and dc.calls["record"] == n + 1
    assert db.asked["entities"] == 1 and db.asked["records:ContractGenerator"] == 1
    db.records("EntityClassDefinition", 0)
    db.records("EntityClassDefinition", 0)
    assert db.asked["records:EntityClassDefinition"] == 2              # a table only one part reads: not kept


def test_texts_as_every_part_read_them():
    labels = {"x": "Iron", "ph": "<= PLACEHOLDER =>", "loc": "LOC_EMPTY"}
    assert gamedb.text_of("@x", labels) == "Iron" and gamedb.text_of("@X", labels) == "Iron"
    assert gamedb.text_of("@ph", labels) == "" and gamedb.text_of("@loc", labels) == ""
    assert gamedb.text_of("@missing", labels) == "" and gamedb.text_of("plain", labels) == "plain"
    assert gamedb.text_of(None, labels) == "" and gamedb.text_of("  ", labels) == ""
    assert gamedb.words("volt_sniper_energy_01") == "volt sniper energy 01"
    assert gamedb.words("SupportStructure") == "Support Structure" and gamedb.words("HaulCargoAtoB") == "Haul Cargo Ato B"
    assert gamedb.short("EntityClassDefinition.GAMA_Hyun") == "GAMA_Hyun" and gamedb.short(None) == ""
    assert gamedb.components({"Components": [{"_ptr": "A", "_inst": 3}, "x", {"_type": "B"}]}) == {"A": 3}
