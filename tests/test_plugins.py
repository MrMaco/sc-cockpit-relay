"""Plugins (bridge/plugins/, docs/plugins.md): found, switched on or off, kept apart from the core and from
each other, and switched in the setup window."""
import ast
import logging
import threading
from pathlib import Path

import pytest

from bridge import config, plugins
from bridge.main import build_engine, parse_args
from bridge.plugins import Host, Plugin

ROOT = Path(__file__).resolve().parent.parent


def host(cfg, published=None):
    return Host(cfg=cfg, engine=build_engine(cfg, None), lock=threading.RLock(),
                publish=lambda values, once=False: (published if published is not None else []).append((values, once)),
                set_input=lambda name, value: value, dry_run=True)


def test_every_plugin_is_found_with_its_name_and_texts():
    found = plugins.known()
    assert "companion" in found
    for name, cls in found.items():
        assert issubclass(cls, Plugin) and cls.name == name
        assert cls.title and cls.about, name
        assert name in config.DEFAULTS["plugins"], name                  # a default in config.py
        assert f"  {name}:" in (ROOT / "config.example.yaml").read_text()     # and in the example


def test_on_and_off(cfg):
    assert plugins.is_on({}, "companion") is True
    assert plugins.is_on({"plugins": {"companion": False}}, "companion") is False
    assert plugins.is_on({"plugins": {"companion": "off"}}, "companion") is False
    assert plugins.is_on({"plugins": {"companion": "on"}}, "companion", default=False) is True
    cfg["plugins"]["companion"] = False
    assert plugins.create(host(cfg)) == []
    cfg["plugins"]["companion"] = True
    made = plugins.create(host(cfg))
    assert [p.name for p in made] == ["companion"]


class Broken(Plugin):
    name = "broken"
    title = "Broken"
    about = "Fails at everything."

    def values(self, values, once):
        raise RuntimeError("boom")


class Fine(Plugin):
    name = "fine"
    title = "Fine"
    about = "Keeps what it gets."

    def __init__(self, h):
        super().__init__(h)
        self.got = []

    def values(self, values, once):
        self.got.append(values)


class Unmakeable(Plugin):
    name = "unmakeable"

    def __init__(self, h):
        raise ValueError("no")


def test_a_plugin_that_fails_does_not_stop_the_others(cfg, caplog, monkeypatch):
    cfg["plugins"] = {}
    made = plugins.create(host(cfg), {"unmakeable": Unmakeable, "broken": Broken, "fine": Fine})
    assert [p.name for p in made] == ["broken", "fine"]                 # the one that cannot be made is left out
    monkeypatch.setattr(plugins, "_failed", {})
    caplog.set_level(logging.ERROR, logger="bridge.plugins")
    for i in range(5):
        plugins.call(made, "values", {"sc_speed": i}, False)
    assert made[1].got[-1] == {"sc_speed": 4} and len(made[1].got) == 5
    assert caplog.text.count("Plugin broken: values failed") == 1        # once, not for every frame


def test_the_core_does_not_import_a_plugin():
    """Only bridge/main.py knows that plugins exist (through bridge.plugins); simulate.py is the test bench
    of the Companion pages and may use them."""
    allowed = {"main.py", "simulate.py", "setup.py"}
    for f in sorted((ROOT / "bridge").glob("*.py")):
        tree = ast.parse(f.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and "plugins" in node.module.split("."):
                assert f.name in allowed, f"{f.name} imports {node.module}"
                if f.name == "main.py":
                    assert node.module == "plugins" or not node.module.startswith("plugins."), node.module


def test_command_line_tools_come_from_the_plugins(tmp_path, cfg):
    args = parse_args(["--companion-page", "scm", str(tmp_path / "scm.companionconfig")])
    assert args.companion_page == ["scm", str(tmp_path / "scm.companionconfig")]
    cfg["plugins"]["companion"] = False                     # a tool works while the plugin is off
    assert plugins.known()["companion"].command(args, cfg) == 0
    assert (tmp_path / "scm.companionconfig").exists()
    assert plugins.known()["companion"].command(parse_args([]), cfg) is None


def test_the_companion_plugin_sends_values_and_reads_inputs_back(cfg):
    published = []
    h = host(cfg, published)
    inputs = []
    h.set_input = lambda name, value: inputs.append((name, value)) or ("scm" if value == "guns" else value)
    p = plugins.known()["companion"](h)
    p.values({"sc_speed": 12}, False)
    assert p.hub.snapshot()[1]["sc_speed"] == 12                       # what the Companion module streams
    p.on_input("sc_op_mode", "guns")                                  # an old name, set back to the new one
    assert inputs == [("sc_op_mode", "guns")]
    st = p.status()
    assert set(st) == {"companion_reachable", "companion_missing", "companion_module"}
    p.hub.close()


# ---------------------------------------------------------------- the setup window
@pytest.fixture
def setup_env(tmp_path):
    from bridge import setup

    project = tmp_path / "project"
    project.mkdir()
    (project / "config.example.yaml").write_text((ROOT / "config.example.yaml").read_text())
    cfg = project / "config.yaml"
    cfg.write_text("channel: LIVE\n")
    s = setup.Setup(cfg_path=cfg, project=project, home=tmp_path / "home", proc=tmp_path / "noproc",
                    session=lambda: ({"XDG_RUNTIME_DIR": "/run/user/1000"}, None))
    return s, cfg


def test_the_setup_window_lists_and_switches_plugins(setup_env):
    from bridge.setup import SetupError

    s, cfg = setup_env
    listed = {p["id"]: p for p in s.plugins(s.cfg())}
    assert listed["companion"]["on"] is True and listed["companion"]["title"] == "Bitfocus Companion"
    reply = s.set_plugin("companion", False)
    assert "off" in reply["message"] and "plugins:\n  companion: false" in cfg.read_text()
    assert "channel: LIVE" in cfg.read_text()                       # the rest of the file stays
    assert {p["id"]: p["on"] for p in s.plugins(s.cfg())}["companion"] is False
    s.set_plugin("companion", True)
    assert "companion: true" in cfg.read_text()
    with pytest.raises(SetupError):
        s.set_plugin("nonsense", True)
