from bridge.mapper import FieldMap, get_path, MISSING

from conftest import ship_frame


def fm(spec, **opts):
    return FieldMap({"variables": spec, "enums": {"seated": {"ACTOR_LOCOMOTION_STATE_SEATED": 1, "default": 0}}},
                    options=opts)


def test_missing_field_is_zero():
    m = fm({"sc_lights": {"path": "vehicle.state.lights_enabled", "transform": "bool"},
            "sc_speed": {"path": "vehicle.state.flight.instruments.speed", "transform": "number", "round": 0}})
    assert m.map({}) == {"sc_lights": 0, "sc_speed": 0}
    assert m.map({"vehicle": {"state": {"lights_enabled": True}}})["sc_lights"] == 1


def test_number_rounding_and_sentinel():
    m = fm({"sc_alt": {"path": "a", "transform": "number", "round": 0},
            "sc_g": {"path": "b", "transform": "number"}})
    assert m.map({"a": 3.4028235e38, "b": 1.26}) == {"sc_alt": "", "sc_g": 1.3}
    assert m.map({"a": 123.6})["sc_alt"] == 124


def test_pct_and_deploy_and_annunciator():
    m = fm({"h2": {"path": "h", "transform": "pct01"},
            "gear": {"path": "g", "transform": "deploy"},
            "lamp": {"path": "l", "transform": "annunciator"}})
    assert m.map({"h": 0.9934, "g": "VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTING",
                  "l": "ANNUNCIATOR_STATE_MAJOR_FLASHING"}) == {"h2": 99, "gear": 2, "lamp": 2}
    # gear is 'optional': missing = the ship has no gear
    assert m.map({})["gear"] == ""
    assert m.map({"l": "ANNUNCIATOR_STATE_OFF"})["lamp"] == 0


def test_g_clamp():
    m = fm({"sc_g": {"path": "g.current", "transform": "g_clamp"}}, g_clamp_factor=3, g_clamp_max=20)
    assert m.map({"g": {"current": 4.2, "max": 6.7}})["sc_g"] == 4.2
    assert m.map({"g": {"current": 235.0, "max": 6.7}})["sc_g"] == "!!"
    assert m.map({"g": {"current": 19.0, "max": 5.0}})["sc_g"] == "!!"   # > 3x max
    assert m.map({"g": {"max": 5.0}})["sc_g"] == 0


def test_select_countermeasures():
    m = fm({"d": {"path": "weapons.countermeasures", "select": {"type": "COUNTERMEASURE_TYPE_DECOY"}, "field": "amount"},
            "n": {"path": "weapons.countermeasures", "select": {"type": "COUNTERMEASURE_TYPE_NOISE"}, "field": "amount"}})
    out = m.map(ship_frame(decoy=23, noise=3))
    assert out == {"d": 23, "n": 3}
    assert m.map({}) == {"d": 0, "n": 0}


def test_weapon_list():
    m = fm({"w": {"path": "weapons.weapons", "transform": "weapon_list"}})
    weapons = [{"is_powered": True, "ready_to_fire": True}, {"is_powered": True}, {}]
    out = m.map({"weapons": {"weapons": weapons}})
    assert out["sc_weapons_total"] == 3 and out["sc_weapons_ready"] == 1
    assert [out[f"sc_wpn{i}"] for i in range(1, 9)] == [2, 1, 0, -1, -1, -1, -1, -1]
    # more than 8: the last block is the worst of the rest
    many = [{"is_powered": True, "ready_to_fire": True}] * 9 + [{}]
    out = m.map({"weapons": {"weapons": many}})
    assert out["sc_wpn8"] == 0 and out["sc_weapons_total"] == 10


def test_empty_until_seen():
    m = fm({"qt": {"path": "q", "transform": "pct01", "empty_until_seen": True}})
    assert m.map({})["qt"] == ""
    assert m.map({"q": 0.5})["qt"] == 50
    assert m.map({})["qt"] == 0          # seen once: missing = 0
    m.reset_seen()
    assert m.map({})["qt"] == ""


def test_shield_faces_and_auto_scale():
    m = fm({"f": {"path": "s.faces", "transform": "shield_faces"},
            "p": {"path": "s.level", "transform": "pct_auto"}},
           shield_faces=["front", "back", "left", "right"], shield_scale="auto")
    out = m.map({"s": {"level": 0.8, "faces": [1.0, 0.5]}})
    assert out["p"] == 80
    assert (out["sc_shield_front"], out["sc_shield_back"], out["sc_shield_left"]) == (100, 50, "")
    assert m.map({"s": {"level": 73.0}})["p"] == 73
    one = m.map({"s": {"level": 0.9, "faces": [0.9]}})                 # one bubble (Anvil Arrow, PTU 18-12-2026)
    assert [one[f"sc_shield_{side}"] for side in ("front", "back", "left", "right")] == [90, 90, 90, 90]


def test_schema_check(fields_spec, live_schema):
    m = FieldMap(fields_spec, schema=live_schema)
    # LIVE 4.10.3 has no shields, hull or master mode
    assert "sc_shield_pct" in m.unavailable and "sc_master_mode_game" in m.unavailable
    assert m.available("sc_gear") and m.available("sc_cm_decoy")
    # all non-5.0 fields from fields.yaml must exist in the LIVE schema
    wrong = [n for n, p in m.unavailable.items() if str(fields_spec["variables"][n].get("status")) != "5.0"]
    assert wrong == []
    assert live_schema.has_path("vehicle.state.flight.instruments.g_meter.max")
    assert not live_schema.has_path("vehicle.state.flight.instruments.g_meter.max.x")
    assert m.retyped == {}                                 # every field is still what fields.yaml expects
    assert live_schema.field_type("vehicle.state.power.weapons") == "bool"
    assert live_schema.field_type("weapons.weapons") == "repeated message"
    assert live_schema.field_type("vehicle.state.power.nothing") is None


def test_field_that_became_a_group(tmp_path, caplog):
    """After a patch power.shield_generators is {enabled, allocated, maximum} instead of a bool."""
    from test_schema import live_files, with_power_levels

    from bridge import schema as schema_mod
    from bridge.telemetry import Schema

    desc = tmp_path / "future.desc"
    desc.write_bytes(schema_mod.build_set(with_power_levels(live_files())).SerializeToString())
    spec = {"variables": {
        "sc_pwr_shields": {"path": "vehicle.state.power.shield_generators", "transform": "bool"},
        "sc_pwr_weapons": {"path": "vehicle.state.power.weapons", "transform": "bool"},
        "sc_has_power": {"path": "vehicle.state.power", "transform": "present"},
    }}
    with caplog.at_level("WARNING"):
        m = FieldMap(spec, schema=Schema(desc))
    assert m.retyped == {"sc_pwr_shields": "vehicle.state.power.shield_generators"}
    assert "group of fields" in caplog.text
    assert m.available("sc_pwr_shields")                   # still mapped, so nothing else breaks


def test_get_path():
    assert get_path({"a": {"b": 1}}, "a.b") == 1
    assert get_path({"a": {}}, "a.b") is MISSING


def test_compass_ids_and_kbps():
    m = fm({"dir": {"path": "h", "transform": "compass"},
            "ids": {"path": "loc", "transform": "ids"},
            "kb": {"path": "b", "transform": "kbps"}})
    out = m.map({"h": 224.0, "loc": [{"id": "stanton", "display_name": "Stanton"}, {"display_name": "no id"},
                                     {"id": "hurston"}], "b": 123456})
    assert out == {"dir": "SW", "ids": "stanton › hurston", "kb": 123}
    assert m.map({"h": 359.0})["dir"] == "N" and m.map({"h": 22.0})["dir"] == "N" and m.map({"h": 23.0})["dir"] == "NE"
    assert m.map({}) == {"dir": "", "ids": "", "kb": 0}


def test_weapon_counts_from_5_0():
    m = fm({"w": {"path": "weapons.weapons", "transform": "weapon_list"}})
    out = m.map({"weapons": {"weapons": [{"is_powered": True, "ready_to_fire": True, "contained_in_preset": True},
                                         {"is_powered": True}, {"contained_in_preset": True}]}})
    assert (out["sc_weapons_total"], out["sc_weapons_ready"], out["sc_weapons_powered"], out["sc_weapons_in_preset"]) == (3, 1, 2, 2)


def test_every_5_0_field_is_in_the_5_0_schema(fields_spec):
    """The new fields (step 5) point at real fields of the 5.0 PTU schema."""
    from pathlib import Path

    from bridge import schema
    from conftest import ROOT

    desc = ROOT / "sc-PTU.desc"
    if not desc.exists():
        import pytest
        pytest.skip("no sc-PTU.desc here")
    types = schema.load_types(Path(desc))
    for name, e in fields_spec["variables"].items():
        if e.get("status") == "5.0" and "path" in e:
            assert e["path"] in types, (name, e["path"])


def test_degrees_wrap_at_360():
    m = fm({"h": {"path": "h", "transform": "degrees"}})
    assert [m.map({"h": v})["h"] for v in (359.6, 359.4, 0.2, 181.5, -10.0)] == [0, 359, 0, 182, 350]
    assert m.map({})["h"] == 0
