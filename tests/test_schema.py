"""python -m bridge.schema: finding descriptors among random bytes, like in StarCitizen.exe."""
import os
import random

import pytest
from google.protobuf import descriptor_pb2

from bridge import schema
from conftest import live_fds


def live_files():
    return list(live_fds().file)


def with_trigger(files):
    """Turn the LIVE schema into a 5.0-like schema with TriggerGameAction."""
    api = descriptor_pb2.FileDescriptorProto()
    api.CopyFrom(next(f for f in files if f.name.endswith("api.proto")))
    req = api.message_type.add(name="TriggerGameActionRequest")
    req.field.add(name="action_name", number=1, type=9, label=1)
    req.field.add(name="hold_ms", number=2, type=13, label=1)
    api.message_type.add(name="TriggerGameActionResponse").field.add(name="message", number=2, type=9, label=1)
    api.service[0].method.add(name="TriggerGameAction",
                              input_type=".sc.game.telemetry.v1.TriggerGameActionRequest",
                              output_type=".sc.game.telemetry.v1.TriggerGameActionResponse")
    return [f if not f.name.endswith("api.proto") else api for f in files]


def fake_exe(files, seed=7):
    rnd = random.Random(seed)
    junk = lambda n: bytes(rnd.randrange(256) for _ in range(n))
    parts = [junk(5000), b"\x0a\x0cbroken.proto\x12\xff", junk(300)]     # looks like a name, is nothing
    for f in files:
        parts += [f.SerializeToString(), junk(rnd.randrange(1, 400))]
    # another package that is in there too, plus the same types again (smaller, cut short)
    other = descriptor_pb2.FileDescriptorProto(name="other/thing.proto", package="other")
    other.message_type.add(name="Thing")
    parts += [other.SerializeToString(), junk(64)]
    return b"".join(parts)


def test_finds_live_schema_between_junk():
    files = live_files()
    fds = schema.build_set(schema.closure(schema.scan(fake_exe(files))))
    assert [f.name for f in fds.file] == [f.name for f in files]          # imports first
    for got, want in zip(fds.file, files):
        assert got == want
    assert not any(f.package == "other" for f in fds.file)


def test_descriptors_back_to_back():
    files = live_files()
    data = b"\x00" * 10 + b"".join(f.SerializeToString() for f in files) + b"\x00" * 10
    found = schema.scan(data)
    assert found["sc/game/telemetry/v1/types.proto"] == files[0]
    assert found["sc/game/telemetry/v1/api.proto"] == files[1]


def test_report_shows_trigger_and_fields(tmp_path, capsys):
    fds = schema.build_set(schema.closure(schema.scan(fake_exe(with_trigger(live_files())))))
    ms = schema.methods(fds)
    assert any(m.endswith("GameTelemetryService/TriggerGameAction") for m in ms)
    spec = {"variables": {"sc_speed": {"path": "vehicle.state.flight.instruments.speed"},
                       "sc_shield_pct": {"path": "vehicle.state.shields.level", "status": "5.0"}}}
    have, missing = schema.field_report(fds, spec)
    assert any(h.startswith("sc_speed") for h in have)
    assert any(m.startswith("sc_shield_pct") for m in missing)
    schema.report(fds, spec)
    out = capsys.readouterr().out
    assert "TriggerGameAction): YES" in out


def test_missing_import_is_reported():
    files = live_files()
    with pytest.raises(KeyError):
        schema.closure(schema.scan(fake_exe(files[1:])))                  # types.proto is missing


def test_well_known_types_come_from_protobuf():
    fd = schema._well_known("google/protobuf/timestamp.proto")
    assert fd is not None and fd.package == "google.protobuf"
    assert schema._well_known("sc/game/x.proto") is None


def test_default_out_per_channel():
    assert schema.default_out("LIVE") == "sc.desc"
    assert schema.default_out("ptu") == "sc-PTU.desc"


def test_cli_writes_file_and_backup(tmp_path, capsys):
    exe = tmp_path / "StarCitizen.exe"
    exe.write_bytes(fake_exe(with_trigger(live_files())))
    out = tmp_path / "sc-PTU.desc"
    out.write_bytes(b"old")
    assert schema.main(["--exe", str(exe), "--out", str(out)]) == 0
    assert (tmp_path / "sc-PTU.desc.previous").read_bytes() == b"old"
    fds = descriptor_pb2.FileDescriptorSet.FromString(out.read_bytes())
    assert len(fds.file) == 2
    assert "YES" in capsys.readouterr().out


def test_per_channel_names():
    from bridge import config
    assert config.per_channel("sc.desc", "PTU") == "sc-PTU.desc"
    assert config.per_channel("cache/sc", "ptu") == "cache/sc-PTU"
    assert config.per_channel("bindings/razer_routes.yaml", "LIVE") == "bindings/razer_routes.yaml"


def test_channel_path_falls_back_to_live(tmp_path):
    from bridge import config
    live = tmp_path / "sc.desc"
    live.write_bytes(b"x")
    cfg = {"channel": "PTU"}
    assert config.channel_path(cfg, str(live)) == live                     # no sc-PTU.desc yet
    assert config.channel_path(cfg, str(live), fallback=False) == tmp_path / "sc-PTU.desc"
    (tmp_path / "sc-PTU.desc").write_bytes(b"y")
    assert config.channel_path(cfg, str(live)) == tmp_path / "sc-PTU.desc"


# ------------------------------------------------------------------ what a patch changes
def with_power_levels(files):
    """A future schema: shield_generators becomes a group with an allocation, plus a pip count."""
    types = descriptor_pb2.FileDescriptorProto()
    types.CopyFrom(next(f for f in files if f.name.endswith("types.proto")))
    power = next(m for m in types.message_type if m.name == "VehiclePowerState")
    alloc = types.message_type.add(name="PowerAllocation")
    alloc.field.add(name="enabled", number=1, type=8, label=1)
    alloc.field.add(name="allocated", number=2, type=13, label=1)
    alloc.field.add(name="maximum", number=3, type=13, label=1)
    gen = next(f for f in power.field if f.name == "shield_generators")
    gen.type, gen.type_name = 11, ".sc.game.telemetry.v1.PowerAllocation"
    power.field.add(name="free_pips", number=99, type=13, label=1)
    return [types if f.name.endswith("types.proto") else f for f in files]


def test_field_types_of_the_live_schema():
    types = schema.field_types(live_fds())
    assert types["vehicle.state.power.weapons"] == "bool"
    assert types["vehicle.state.power"] == "message"
    assert types["weapons.weapons"] == "repeated message"
    assert schema.power_levels(types) == []                 # LIVE: only on or off per system
    assert not any(p.startswith("weapons.settings") for p in schema.power_levels(types))  # aiming pips
    assert schema.power_levels({"vehicle.state.engineering_assignment": "message",
                                "vehicle.state.capacitor.weapons_assignment": "int32",
                                "vehicle.state.flight.shield_segments": "uint32"}) == [
        "vehicle.state.capacitor.weapons_assignment", "vehicle.state.flight.shield_segments"]


def test_power_levels_and_changes_of_a_new_schema():
    old = schema.field_types(live_fds())
    new = schema.field_types(schema.build_set(with_power_levels(live_files())))
    assert schema.power_levels(new) == ["vehicle.state.power.free_pips",
                                        "vehicle.state.power.shield_generators.allocated",
                                        "vehicle.state.power.shield_generators.maximum"]
    diff = schema.changes(old, new)
    assert diff["changed"] == [["vehicle.state.power.shield_generators", "bool", "message"]]
    assert "vehicle.state.power.free_pips" in diff["added"]
    assert "vehicle.state.power.shield_generators.allocated" in diff["added"]
    assert diff["removed"] == []
    assert schema.changes(new, new) == {"added": [], "removed": [], "changed": []}


def test_a_new_group_counts_once():
    old = {"a": "message", "a.x": "bool"}
    new = {"a": "message", "a.x": "bool", "b": "message", "b.y": "float", "b.z": "message", "b.z.q": "bool"}
    assert schema.changes(old, new)["added"] == ["b"]
    assert schema.changes(new, old)["removed"] == ["b"]


def test_save_keeps_the_previous_schema_only_on_a_change(tmp_path):
    out = tmp_path / "sc-PTU.desc"
    live = live_fds()
    assert schema.save(live, out) is None and not (tmp_path / "sc-PTU.desc.previous").exists()
    assert schema.save(live, out) is None                   # same schema: nothing to compare with
    new = schema.build_set(with_power_levels(live_files()))
    prev = schema.save(new, out)
    assert prev["vehicle.state.power.shield_generators"] == "bool"
    assert schema.save(new, out)["vehicle.state.power.shield_generators"] == "bool"   # .previous stays
    assert schema.load_types(tmp_path / "nothing.desc") is None
    (tmp_path / "junk.desc").write_bytes(b"no schema")
    assert schema.load_types(tmp_path / "junk.desc") is None


def test_report_mentions_power_and_changes(capsys):
    new = schema.build_set(with_power_levels(live_files()))
    schema.report(new, {"variables": {}}, previous=schema.field_types(live_fds()))
    out = capsys.readouterr().out
    assert "Power distribution: YES" in out
    assert "changed: vehicle.state.power.shield_generators (bool -> message)" in out
    schema.report(live_fds(), {"variables": {}})
    assert "Power distribution: not yet" in capsys.readouterr().out
