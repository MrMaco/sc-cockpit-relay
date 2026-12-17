"""bridge/plugins/processors/missions/rep.py: the reputation you set, what completed contracts add, and what you can take."""
import json

from bridge.plugins.processors.missions import rep

LADDER = [["Neutral", 0], ["Jr. Contractor", 800], ["Contractor", 2200], ["Sr. Contractor", 5800],
          ["Veteran Contractor", 15000]]
KEY = "FactionReputation_Eckhart|FactionReputationScope"
OTHER = "FactionReputation_Covalex|HaulingScope"
DATA = {
    "reps": {KEY: {"faction": "Eckhart Security", "scope": "Contractor", "ladder": LADDER},
             OTHER: {"faction": "Covalex", "scope": "Hauling", "ladder": LADDER}},
    "contracts": [
        {"id": "easy", "title": "Ambush near [Location]", "raw": "Ambush near ~mission(Location|Address)",
         "need": KEY, "min": {"name": "Neutral", "rep": 0}, "max": {"name": "Contractor", "rep": 2200},
         "rep": [{"key": KEY, "amount": 150}]},
        {"id": "hard", "title": "Ambush near [Location]", "raw": "Ambush near ~mission(Location|Address)",
         "need": KEY, "min": {"name": "Sr. Contractor", "rep": 5800}, "max": {"name": "Veteran Contractor", "rep": 15000},
         "rep": [{"key": KEY, "amount": 400}]},
        {"id": "mid", "title": "Escort the Convoy", "raw": "Escort the Convoy", "need": KEY,
         "min": {"name": "Contractor", "rep": 2200}, "rep": [{"key": KEY, "amount": 300}, {"key": OTHER, "amount": 50}]},
        {"id": "haul", "title": "Deliver Boxes", "raw": "Deliver Boxes", "need": OTHER,
         "min": {"name": "Jr. Contractor", "rep": 800}, "rep": [{"key": OTHER, "amount": 100}]},
    ],
}


def by_id(r):
    return {c["id"]: r.status(c) for c in DATA["contracts"]}


def test_the_store_keeps_what_you_set_and_forgets(tmp_path):
    path = tmp_path / "cache" / "reputation.json"
    s = rep.RepStore(path)
    assert s.values() == {}
    s.set(KEY, 2200, "2026-12-17T10:00:00Z")
    s.set(OTHER, 900)
    again = rep.RepStore(path)
    assert again.values()[KEY] == {"rep": 2200, "t": "2026-12-17T10:00:00Z"}
    assert again.values()[OTHER]["rep"] == 900
    again.set(OTHER, None)
    assert set(rep.RepStore(path).values()) == {KEY}
    path.write_text("{broken", encoding="utf-8")                       # a broken file is an empty one
    assert rep.RepStore(path).values() == {}
    path.write_text(json.dumps({"version": 1, "set": {KEY: {"rep": "lots"}}}), encoding="utf-8")
    assert rep.RepStore(path).values() == {}
    assert rep.store_path(tmp_path, "PTU").name == "reputation-PTU.json"


def test_the_standing_at_a_number():
    assert rep.standing_at(LADDER, 0) == ("Neutral", "Jr. Contractor", 800)
    assert rep.standing_at(LADDER, 2500) == ("Contractor", "Sr. Contractor", 3300)
    assert rep.standing_at(LADDER, 20000) == ("Veteran Contractor", "", None)


def test_nothing_set_only_the_start_missions_count_as_can():
    r = rep.Reputation(DATA, {}, [])
    st = by_id(r)
    assert st["easy"]["state"] == "can"
    assert (st["hard"]["state"], st["hard"]["need"]) == ("unknown", "Sr. Contractor")
    assert st["haul"]["state"] == "unknown"


def test_what_you_can_take_needs_and_outgrew():
    r = rep.Reputation(DATA, {KEY: {"rep": 2500, "t": "2026-12-17T10:00:00Z"}}, [])
    st = by_id(r)
    assert st["easy"]["state"] == "can"                 # up to Contractor (and the next one starts higher)
    assert st["mid"]["state"] == "can"
    assert (st["hard"]["state"], st["hard"]["more"], st["hard"]["have"]) == ("need", 3300, "Contractor")
    r = rep.Reputation(DATA, {KEY: {"rep": 6000, "t": "2026-12-17T10:00:00Z"}}, [])
    st = by_id(r)
    assert (st["easy"]["state"], st["easy"]["need"]) == ("past", "Contractor")
    assert st["hard"]["state"] == "can"
    assert rep.best([st["easy"], st["hard"]])["state"] == "can"
    assert rep.best([{"state": "need", "more": 50}, {"state": "need", "more": 10}, {"state": "past"}])["more"] == 10
    assert rep.best([{"state": "past"}, {"state": "unknown", "need": "X"}])["state"] == "unknown"


def test_completed_contracts_after_you_set_it_add_up():
    mine = {KEY: {"rep": 2000, "t": "2026-12-17T10:00:00Z"}, OTHER: {"rep": 700, "t": "2026-12-17T10:00:00Z"}}
    done = [
        ("2026-12-16T20:00:00Z", "Escort the Convoy"),          # before you set it: already in that number
        ("2026-12-17T11:00:00Z", "Escort the Convoy"),          # +300 Eckhart, +50 Covalex
        ("2026-12-17T11:30:00Z", "Ambush near Arial"),          # easy or hard: the least both pay, 150
        ("2026-12-17T12:00:00Z", "Something Else"),             # not known: nothing
    ]
    r = rep.Reputation(DATA, mine, done)
    e = r.now[KEY]
    assert (e["rep"], e["set"], e["gain"], e["contracts"]) == (2450, 2000, 450, 2)
    assert (e["standing"], e["next"], e["to_next"]) == ("Contractor", "Sr. Contractor", 3350)
    c = r.now[OTHER]
    assert (c["rep"], c["standing"], c["contracts"]) == (750, "Neutral", 1)
    assert by_id(r)["haul"] == {"state": "need", "need": "Jr. Contractor", "more": 50, "have": "Neutral"}
