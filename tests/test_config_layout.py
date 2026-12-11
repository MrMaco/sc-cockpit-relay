"""config.yaml in the new layout (core and plugins apart), the older one, and moving between them."""
import copy

import pytest
import yaml

from bridge import config, setup
from bridge.settings import help_for
from conftest import ROOT

OLD = """\
channel: LIVE
paths:
  wine_prefix: ~/Games/star-citizen
telemetry:
  address: 127.0.0.1:2942
  passphrase: "very-secret"
companion:
  port: 8001
  surface: "emulator:abc"
thresholds:
  hit_threshold: 0.7
  landing_speed: 25
  qt_spool_estimate_s: 5
  rad_danger: 70
pages:
  scm: 3
shields:
  scale: auto
faders:
  left_max: 240
plugins:
  scan: false
panel:
  with_game: show_hide
  windows: "DP-1=instruments"
remote:
  enabled: true
keybinds:
  backup: false
sticks:
  follow: false
dash:
  models: my-models
log:
  level: DEBUG
audio:
  step: 5%
"""


def inside(text):
    cfg = config.deep_merge(config.DEFAULTS, config.to_internal(yaml.safe_load(text))[0])
    return cfg


def test_the_old_layout_still_works_and_says_what_moves():
    cfg, moved = config.to_internal(yaml.safe_load(OLD))
    assert cfg["companion"]["port"] == 8001 and cfg["pages"]["scm"] == 3 and cfg["remote"]["enabled"] is True
    assert any(m.startswith("companion: moves to plugins.companion") for m in moved)
    assert any(m.startswith("audio: not used any more") for m in moved)
    assert any(m.startswith("dash.models") for m in moved)
    assert config.to_internal(yaml.safe_load((ROOT / "config.example.yaml").read_text()))[1] == []


def test_the_new_layout_lands_in_the_same_places():
    new = config.to_file(yaml.safe_load(OLD))
    assert new["plugins"]["companion"] == {"port": 8001, "surface": "emulator:abc", "pages": {"scm": 3},
                                           "faders": {"left_max": 240}}
    assert new["plugins"]["keybinds"] == {"enabled": False} and new["plugins"]["sticks"] == {"enabled": False}
    assert new["plugins"]["remote"] == {"enabled": True} and new["plugins"]["scan"] == {"enabled": False}
    assert new["plugins"]["panelwin"] == {"with_game": "show_hide", "windows": "DP-1=instruments"}
    assert new["plugins"]["models"] == {"folder": "my-models"}
    assert new["advanced"] == {"hits_and_hull": {"hit_threshold": 0.7},
                               "warnings": {"landing_speed": 25, "rad_danger": 70},
                               "quantum_4x": {"qt_spool_estimate_s": 5}, "reading": {"scale": "auto"},
                               "log": {"level": "DEBUG"}}
    assert list(new)[:3] == ["channel", "paths", "telemetry"] and new["audio"] == {"step": "5%"}
    text = config.file_text(new)
    assert inside(text) == inside(OLD)                                   # the very same settings
    assert "# --- The core: always on" in text and "# on or off; the bridge restarts to apply it" in text


def test_the_newer_place_wins_and_the_short_switch_still_works():
    text = OLD + "advanced:\n  warnings: {landing_speed: 40}\nplugins_extra: 1\n"
    data = yaml.safe_load(text)
    data["plugins"] = {"scan": False, "companion": {"enabled": False, "port": 8002}}
    cfg = config.deep_merge(config.DEFAULTS, config.to_internal(data)[0])
    assert cfg["thresholds"]["landing_speed"] == 40 and cfg["companion"]["port"] == 8002
    assert cfg["plugins"]["companion"] is False and cfg["plugins"]["scan"] is False


def test_where_the_setup_window_writes():
    new = yaml.safe_load((ROOT / "config.example.yaml").read_text())
    old = yaml.safe_load(OLD)
    assert config.place_in_file(("panel", "with_game"), new) == ("plugins", "panelwin", "with_game")
    assert config.place_in_file(("panel", "with_game"), old) == ("panel", "with_game")
    assert config.place_in_file(("remote", "enabled"), new) == ("plugins", "remote", "enabled")
    assert config.place_in_file(("remote", "enabled"), old) == ("remote", "enabled")
    assert config.place_in_file(("plugins", "scan"), old) == ("plugins", "scan")          # a short switch
    assert config.place_in_file(("plugins", "scan"), new) == ("plugins", "scan", "enabled")
    assert config.place_in_file(("plugins", "companion"), {}) == ("plugins", "companion", "enabled")
    assert config.place_in_file(("keybinds", "backup"), new) == ("plugins", "keybinds", "enabled")
    assert config.place_in_file(("thresholds", "landing_speed"), {}) == ("advanced", "warnings", "landing_speed")
    assert config.place_in_file(("shields", "scale"), {}) == ("advanced", "reading", "scale")
    assert config.place_in_file(("channel",), new) == ("channel",)
    short = {"plugins": {"panelwin": True}}                               # its settings cannot go under a bool
    assert config.place_in_file(("panel", "windows"), short) == ("panel", "windows")


def test_set_lines_at_any_depth():
    lines = ["plugins:\n", "  companion:         # mine\n", "    port: 8000      # web\n", "  scan:\n",
             "    enabled: true\n", "channel: LIVE\n"]
    out = setup.set_lines(lines, ("plugins", "companion", "port"), "8001")
    assert out[2] == "    port: 8001      # web\n" and out[1] == lines[1]
    out = setup.set_lines(lines, ("plugins", "scan", "enabled"), "false")
    assert out[4] == "    enabled: false\n"
    out = setup.set_lines(lines, ("plugins", "remote", "enabled"), "true")
    assert yaml.safe_load("".join(out))["plugins"]["remote"] == {"enabled": True}
    out = setup.set_lines(lines, ("plugins", "companion", "surface"), '"x"')
    assert yaml.safe_load("".join(out))["plugins"]["companion"] == {"port": 8000, "surface": "x"}
    out = setup.set_lines([], ("plugins", "remote", "enabled"), "true")
    assert out == ["plugins:\n", "  remote:\n", "    enabled: true\n"]
    with pytest.raises(setup.SetupError):
        setup.set_lines(["plugins:\n", "  remote: {port: 1}\n"], ("plugins", "remote", "enabled"), "true")


def test_edit_config_writes_the_new_place_in_a_new_file(tmp_path):
    target = tmp_path / "config.yaml"
    target.write_text((ROOT / "config.example.yaml").read_text())
    setup.edit_config(target, ("panel", "with_game"), "show")
    setup.edit_config(target, ("remote", "enabled"), True)
    cfg = config.load(target)
    assert cfg["panel"]["with_game"] == "show" and cfg["remote"]["enabled"] is True and cfg["_moved"] == []
    old = tmp_path / "old.yaml"
    old.write_text(OLD)
    setup.edit_config(old, ("panel", "with_game"), "off")
    assert 'panel:\n  with_game: "off"' in old.read_text() and "plugins:\n  scan: false" in old.read_text()


def test_migrate_keeps_a_backup_and_changes_nothing_else(tmp_path, monkeypatch):
    target = tmp_path / "config.yaml"
    target.write_text(OLD)
    text, backup = config.migrate(target)
    assert backup is None and target.read_text() == OLD                  # only shown
    text, backup = config.migrate(target, write=True, backups=tmp_path / "backups")
    assert backup.read_text() == OLD and backup.name.startswith("config-") and target.read_text() == text
    assert inside(text) == inside(OLD) and config.load(target)["_moved"] == [
        "audio: not used any more (the volume plugin left the bridge on 10-12-2026); you can remove it"]
    target.write_text(OLD)
    monkeypatch.setattr(config, "to_file", lambda user: {"channel": "PTU"})
    with pytest.raises(ValueError):
        config.migrate(target, write=True, backups=tmp_path / "backups")
    assert target.read_text() == OLD


def test_migrate_command_hides_the_passphrase(tmp_path, capsys):
    target = tmp_path / "config.yaml"
    target.write_text(OLD)
    assert config.main(["--migrate", "--config", str(target)]) == 0
    out = capsys.readouterr().out
    assert "very-secret" not in out and "passphrase: <hidden>" in out and "Nothing was written" in out
    assert target.read_text() == OLD


def test_every_setting_has_a_line():
    missing = []

    def walk(node, path):
        for key, value in node.items():
            here = path + (str(key),)
            if not (len(here) == 2 and here[0] == "plugins") and help_for(".".join(here)) is None:
                missing.append(".".join(here))
            if isinstance(value, dict) and key not in ("pages", "faders"):
                walk(value, here)

    walk(config.to_file(copy.deepcopy(config.DEFAULTS)), ())
    assert missing == []
