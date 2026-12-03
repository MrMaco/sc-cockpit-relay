"""Weapon names and the system power variables (components and weapons block)."""
from __future__ import annotations

import gzip
import json
from pathlib import Path

from bridge.loadout import load_names
from bridge.weapons import weapon_class, weapon_label, weapon_pretty, weapon_size, weapon_variables

DATA = Path(__file__).parent / "data"


def _gun(name, powered=True, ready=True, group=True):
    return {"name": name, "is_powered": powered, "ready_to_fire": ready, "contained_in_preset": group}


def test_class_size_and_readable_name():
    assert weapon_class("TOAG_LaserRepeater_S3_957435481393") == "TOAG_LaserRepeater_S3"
    assert weapon_class("KLWE_LaserRepeater_S3") == "KLWE_LaserRepeater_S3"            # no serial: as it is
    assert weapon_size("TOAG_LaserRepeater_S3") == 3
    assert weapon_size("MRCK_S02_BEHR_Dual_S02") == 2
    assert weapon_size("hrst_laserbeam_bespoke") == ""
    assert weapon_pretty("TOAG_LaserRepeater_S3") == "Laser Repeater"                   # maker and size dropped
    assert weapon_pretty("GATS_BallisticGatling_S1") == "Ballistic Gatling"
    assert weapon_pretty("hrst_laserbeam_bespoke") == "Laserbeam Bespoke"


def test_names_from_the_game_texts(tmp_path):
    ini = tmp_path / "global.ini"
    ini.write_text("﻿item_NameTOAG_LaserRepeater_S3=Yeng’tu Repeater\n"
                   "item_NameKLWE_LaserRepeater_S3=CF-337 Panther Repeater\n"
                   "item_NameKLWE_LaserRepeater_S3_short=Panther\n"
                   "item_NameBEHR_LaserCannon_S2=@missing_text\n", encoding="utf-8")
    names = load_names(ini)
    assert load_names(ini) is names                                                   # read once, shared
    assert weapon_label("TOAG_LaserRepeater_S3", names) == "Yeng’tu Repeater"
    assert weapon_label("KLWE_LaserRepeater_S3", names) == "CF-337 Panther Repeater"  # the full name
    assert weapon_label("BEHR_LaserCannon_S2", names) == "Laser Cannon"                # @key: not a name
    assert weapon_label("", names) == ""


def test_slots_follow_the_telemetry():
    names = {"toag_laserrepeater_s3": "Yeng’tu Repeater"}
    raw = [_gun("TOAG_LaserRepeater_S3_957435481393"), _gun("TOAG_LaserRepeater_S3_957435481394"),
           _gun("BEHR_LaserCannon_S2_957435481395", group=False)]
    v = weapon_variables(raw, names)
    assert v["sc_wpn1_name"] == v["sc_wpn2_name"] == "Yeng’tu Repeater"
    assert (v["sc_wpn1_size"], v["sc_wpn1_group"]) == (3, 1)
    assert (v["sc_wpn3_name"], v["sc_wpn3_size"], v["sc_wpn3_group"]) == ("Laser Cannon", 2, 0)
    assert (v["sc_wpn4_name"], v["sc_wpn4_size"], v["sc_wpn4_group"]) == ("", "", "")
    assert len(v) == 24
    empty = weapon_variables(None, names)
    assert set(empty.values()) == {""}


def test_more_than_eight_weapons():
    raw = [_gun(f"AEGS_Gun_S2_{1000000 + i}") for i in range(10)]
    v = weapon_variables(raw, {})
    assert v["sc_wpn8_name"] == "Gun" and v["sc_wpn8_size"] == 2                      # all the same: its name
    raw[-1] = _gun("BEHR_LaserCannon_S4_1234567", group=False)
    v = weapon_variables(raw, {})
    assert (v["sc_wpn8_name"], v["sc_wpn8_size"], v["sc_wpn8_group"]) == ("Other weapons", "", 1)


def test_engine_sends_names_and_power(cfg, fields_spec, ships_spec):
    from conftest import make_engine

    e = make_engine(cfg, fields_spec, ships_spec)
    e._items_fn = lambda: {"toag_laserrepeater_s3": "Yeng’tu Repeater"}
    frame = {"vehicle": {"state": {"name": "GAMA_Hyun_1", "class_name": "GAMA_Hyun",
                                   "power": {"powerplants": True, "life_support": True, "sensors": True}}},
             "weapons": {"weapons": [_gun("TOAG_LaserRepeater_S3_957435481393")]},
             "actor": {"state": {"locomotion": "ACTOR_LOCOMOTION_STATE_SEATED"}}}
    v = e.process(frame, 1.0).values
    assert v["sc_wpn1_name"] == "Yeng’tu Repeater" and v["sc_wpn1"] == 2
    assert (v["sc_pwr_main"], v["sc_pwr_life"], v["sc_pwr_sensors"], v["sc_pwr_gravity"]) == (1, 1, 1, 0)
    on_foot = e.process({"actor": {"state": {"locomotion": "ACTOR_LOCOMOTION_STATE_ON_FOOT"}}}, 2.0).values
    assert on_foot["sc_wpn1_name"] == ""
    for name in ("sc_wpn1_name", "sc_wpn8_size", "sc_wpn3_group", "sc_pwr_life", "sc_pwr_gravity"):
        assert name in e.variable_names()


def test_recorded_hyun_has_four_named_guns():
    """The Hyun recording: four TOAG repeaters, all in the group; names follow the class."""
    with gzip.open(DATA / "recording_hyun.jsonl.gz", "rt") as f:
        frame = next(json.loads(line) for line in f if '"weapons"' in line)
    v = weapon_variables(frame["weapons"]["weapons"], {"toag_laserrepeater_s3": "Yeng’tu Repeater"})
    assert [v[f"sc_wpn{i}_name"] for i in range(1, 6)] == ["Yeng’tu Repeater"] * 4 + [""]
    assert {v[f"sc_wpn{i}_size"] for i in range(1, 5)} == {3}
