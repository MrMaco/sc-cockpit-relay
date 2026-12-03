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
