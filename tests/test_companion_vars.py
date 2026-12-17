import re

from bridge.plugins.links.companion import variables as cv
from bridge.engine import COMPANION_VARIABLES


def test_export_has_every_variable(full_engine, tmp_path):
    data = cv.build_export(full_engine)
    assert data["version"] == 12 and data["type"] == "full"
    assert "pages" not in data and "triggers" not in data          # buttons and triggers stay untouched
    variables = data["custom_variables"]
    assert set(full_engine.variable_names()) | set(COMPANION_VARIABLES) == set(variables)
    for name, info in variables.items():
        assert re.fullmatch(r"\w+", name), name                     # Companion: only letters, digits, _
        assert set(info) == {"description", "defaultValue", "persistCurrentValue", "sortOrder", "collectionId"}
        assert isinstance(info["description"], str) and info["persistCurrentValue"] is False
    orders = sorted(v["sortOrder"] for v in variables.values())
    assert orders == list(range(len(variables)))
    ids = {c["id"] for c in data["customVariablesCollections"]}
    assert {v["collectionId"] for v in variables.values()} <= ids
    assert all(variables[n]["collectionId"] == "scb-companion" for n in COMPANION_VARIABLES)
    assert "scb-other" not in ids                                   # everything falls into a group
    assert variables["sc_op_mode"]["defaultValue"] == "none"
    assert variables["sc_connected"]["defaultValue"] == 0
    assert variables["sc_caution_text"]["defaultValue"] == "OK"
    out = tmp_path / "x.companionconfig"
    cv.write_companion_file(data, out)
    assert out.read_bytes()[:2] == b"\x1f\x8b"                       # gzip, like Companion itself
    assert cv.read_companion_file(out) == data


def test_merge_keeps_own_variables(full_engine):
    existing = {
        "type": "full",
        "custom_variables": {
            "my_counter": {"description": "own", "defaultValue": 3, "persistCurrentValue": True, "sortOrder": 5},
            "sc_gear": {"description": "old", "defaultValue": 9, "persistCurrentValue": False, "sortOrder": 6},
        },
        "customVariablesCollections": [{"id": "own", "label": "Own", "sortOrder": 0, "children": [], "metaData": None}],
    }
    data = cv.build_export(full_engine, merge=existing)
    v = data["custom_variables"]
    assert v["my_counter"]["persistCurrentValue"] is True and v["my_counter"]["defaultValue"] == 3
    assert v["sc_gear"]["description"] != "old"                     # bridge variable is refreshed
    assert data["customVariablesCollections"][0]["id"] == "own"
    assert sorted(x["sortOrder"] for x in v.values()) == list(range(len(v)))
