"""Plugins (bridge/plugins/, docs/plugins.md): found, switched on or off, kept apart from the core and from
each other, and switched in the setup window."""
import ast
import logging
import threading
import time
from pathlib import Path

import pytest
import yaml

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
        section, key = plugins.switch_of(cls)
        assert key in config.DEFAULTS[section], name                    # its switch has a default in config.py
        assert config.switch_place(name) == (section, key), name        # config.py knows where it lives
        example = yaml.safe_load((ROOT / "config.example.yaml").read_text())
        assert "enabled" in example["plugins"][name], name               # and the example has it, the new way
    assert set(found) >= {"blackbox", "companion", "panelwin", "remote", "scan"}
    assert plugins.switch_of(found["remote"]) == ("remote", "enabled")     # kept from before it was a plugin


def test_on_and_off(cfg):
    assert plugins.is_on({}, "companion") is True
    assert plugins.is_on({"plugins": {"companion": False}}, "companion") is False
    assert plugins.is_on({"plugins": {"companion": "off"}}, "companion") is False
    assert plugins.is_on({"plugins": {"companion": "on"}}, "companion", default=False) is True
    only = {"companion": plugins.known()["companion"]}
    cfg["plugins"]["companion"] = False
    assert plugins.create(host(cfg), only) == []
    cfg["plugins"]["companion"] = True
    made = plugins.create(host(cfg), only)
    assert [p.name for p in made] == ["companion"]
    # the defaults: everything on but the panel in the home network
    assert {n: plugins.on(config.DEFAULTS, c) for n, c in plugins.known().items()} == {
        "blackbox": True, "companion": True, "gamelog": True, "keybinds": True, "models": True,
        "missions": True, "crafting": True, "stock": True, "wikelo": True, "fleet": False, "hangarxplor": False, "loaners": False, "shipprices": False, "checks": False, "panelwin": True, "remote": False, "scan": True, "compass": True, "details": True, "figure": True, "party": True, "sticks": False,
        "org": False}                                                     # your org: when you fill it in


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
    """The core uses the plugins only through the base (bridge.plugins); simulate.py is the test bench of the
    Companion pages, and the setup window manages the pairing store of remote (also while the bridge is
    stopped). Both go on when that plugin is not there (test_without_a_plugin.py)."""
    allowed = {"simulate.py": "plugins.links.companion", "setup.py": "plugins.links.remote"}
    for f in sorted((ROOT / "bridge").glob("*.py")):
        tree = ast.parse(f.read_text())
        for node in ast.walk(tree):
            if (isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("plugins.")
                    and node.module != "plugins.catalogue"):          # the data kinds: part of the base
                assert node.module.startswith(allowed.get(f.name, "-")), f"{f.name} imports {node.module}"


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
    assert "off" in reply["message"] and "plugins:\n  companion:\n    enabled: false" in cfg.read_text()
    assert "channel: LIVE" in cfg.read_text()                       # the rest of the file stays
    assert {p["id"]: p["on"] for p in s.plugins(s.cfg())}["companion"] is False
    s.set_plugin("companion", True)
    assert "    enabled: true" in cfg.read_text()
    with pytest.raises(SetupError):
        s.set_plugin("nonsense", True)


# ---------------------------------------------------------------- the other plugins
class Request:
    """Stands in for the endpoints' handler."""
    def __init__(self):
        self.replies = []

    def reply(self, code, body, ctype=None):
        self.replies.append((code, body))


def test_scan_answers_and_tells_everyone(cfg, monkeypatch):
    from bridge import signatures

    published = []
    monkeypatch.setattr(signatures, "reply", lambda sigs, q, last: (
        {"ready": True, "q": q, "mode": last.get("sc_op_mode")},
        {"sc_scan_value": 17080, "sc_scan_text": "4 × Iron"} if q.get("set") else {}))
    p = plugins.known()["scan"](host(cfg, published))
    assert p.blocks == ("scan", "scan_input", "scan_result") and plugins.routes([p]).keys() == {"scan"}
    code, answer = plugins.routes([p])["scan"]("value=17080")
    assert code == 200 and answer["q"] == {"value": ["17080"]} and published == []
    plugins.routes([p])["scan"]("value=17080&set=1")
    assert published == [({"sc_scan_value": 17080, "sc_scan_text": "4 × Iron"}, False)]


def test_the_black_box_plugin_feeds_the_recap_and_the_panel(cfg):
    panel = []
    h = host(cfg)
    h.replay = True                                     # no files in logs/
    h.to_panel = lambda values, once=False: panel.append((values, once))
    p = plugins.known()["blackbox"](h)
    assert p.box is None
    p.collisions.feed = lambda frame, t: {"kind": "crash", "before": 120, "after": 0}
    p.deaths.feed = lambda now, last, frame: {"kind": "dead", "cause": "crash"}
    p.frame({"x": 1}, 10.0)
    kinds = [next(iter(v)) for v, once in panel]
    assert kinds == ["bridge_collision", "bridge_recap"] and all(once for _, once in panel)
    p.deaths.respawned = lambda now, where: {"kind": "dead", "after": "respawned", "where": where}
    p.respawned(11.0, "Orison")
    assert panel[-1][0]["bridge_recap"]["where"] == "Orison"
    p.deaths.notice = lambda now, title: {"kind": "down"}
    p.notification(0, "Incapacitated", 12.0)            # an old notification (when = 1970) does not count
    assert len(panel) == 3
    r = Request()
    assert p.post("/blackbox", r) and r.replies[0][0] == 404          # nothing kept in a replay
    assert p.post("/other", r) is False


def test_the_home_network_panel_serves_the_cores_panel(cfg):
    """No plugin needs another one now: the panel is part of the core, and the home-network panel uses it."""
    from pluginhost import make

    assert all(not getattr(cls, "requires", ()) for cls in plugins.known().values())
    cfg["remote"].update({"enabled": True, "host": "127.0.0.1", "port": 0})
    made, _ = make(cfg, "remote", "models")
    remote = made[0] if made[0].name == "remote" else made[1]
    assert remote.server.hub is made.dashboard.hub and remote.server.screens is made.dashboard.screens
    assert "model" in remote.server.routes()                 # a plugin's /dash/<name>: the same there
    remote.start()
    try:
        st = remote.status()["remote"]
        assert st["listening"] and st["port"] and st["asking"] == []
    finally:
        remote.stop()
        made.dashboard.close()


def test_the_ship_models_are_a_plugin(cfg, tmp_path):
    """The shape of the ship (models/ or the game's), and the wireframe block that shows it."""
    from pluginhost import make

    cls = plugins.known()["models"]
    assert cls.blocks == ("model",) and cls.dash_paths == ("model",)
    made, _ = make(cfg, "models")
    code, body = plugins.routes(made)["model"]("ship=NOPE_Nothing")
    assert code == 404                                       # nothing for that class: the panel draws a generic one
    made[0].models.get = lambda ship: {"file": "x.stl", "edges": [0, 0, 0, 1, 1, 1]}
    code, body = plugins.routes(made)["model"]("ship=AEGS_Vulture")
    assert code == 200 and body["file"] == "x.stl"
    off, _ = make(cfg, off=("models",))
    assert off.dashboard.layout()["blocks_off"] == ["model"] and "model" in off.dashboard.off()


def test_the_panel_windows_follow_the_game_and_the_tray(cfg, monkeypatch):
    from bridge import panel

    spawned = []
    monkeypatch.setattr(panel, "spawn", spawned.append)
    h = host(cfg)
    p = plugins.known()["panelwin"](h)                  # host() is a dry run, not a replay: it watches the game
    p.with_game.spawn = spawned.append
    p.with_game.procs = lambda: [(1, ["/x/StarCitizen.exe"])]
    p.with_game.load = lambda path: {"panel": {"with_game": "show"}}
    p.with_game.was = False
    p.tick(10_000.0)
    r = Request()
    assert p.post("/panel/hide", r) and r.replies == [(200, "ok")]
    assert p.post("/panel/explode", r) is False
    assert spawned == ["--show", "--hide"]
    assert plugins.prefixes_of(type(p)) == ("panel",)


def test_blocks_of_plugins_that_are_off_leave_the_panel(cfg, tmp_path):
    """The layout says which blocks belong to a plugin that is off; the panel leaves them out."""
    from bridge import config as cfgmod

    js = (ROOT / "dash" / "dash.js").read_text()
    assert "blocks_off" in js and "!off.has(n)" in js
    known = plugins.known()
    cfg = cfgmod.deep_merge(cfg, {"plugins": {"scan": False, "gamelog": False}})
    off = sorted({b for cls in known.values() if not plugins.on(cfg, cls) for b in cls.blocks})
    assert off == ["gear", "scan", "scan_input", "scan_result"]   # the gear block: only Game.log fills it


def test_game_log_tells_the_recap_and_the_panel(cfg):
    """Game.log's gear goes to the panel, the helmet to everyone, a respawn to the other plugins."""
    from pluginhost import make

    emitted, panel, published = [], [], []
    made, _ = make(cfg, "gamelog")
    p = made[0]
    p.host.offer = lambda source, kind, records: emitted.append((kind, records))
    p.host.to_panel = lambda values, once=False: panel.append(values)
    p.host.publish = lambda values, once=False: published.append(values)
    p.loadout.feed = lambda line: None
    p.loadout.values = lambda: {"gear_helmet_state": "on", "gear_helmet": "Pembroke"}
    p.loadout.spawn_t = time.time()
    p.check_gear()
    assert panel[-1]["gear_helmet"] == "Pembroke" and published                  # helmet from the log
    assert emitted and emitted[0][0] == "log.respawn"
    p.on_notification(1.0, "Incapacitated")
    assert emitted[-1] == ("log.notification", [{"time": 1.0, "title": "Incapacitated"}])


def test_the_stick_buttons_set_the_work_mode(cfg):
    from pluginhost import make

    published = []
    assert make(cfg, "sticks", published=published)[0] == []    # off by default: 5.0 reports the mode itself
    cfg["sticks"]["follow"] = True
    made, _ = make(cfg, "sticks", published=published)
    p = made[0]
    assert p.watch is None                                     # a replay: no sticks watched
    p.host.engine.stick_toggle = lambda op: "mining" if op == "mining" else None
    p.on_press("right", "button5", "mining")
    p.on_press("right", "button6", None)
    assert published == [({"sc_op_mode": "mining"}, True)]


def test_the_core_runs_without_any_plugin(cfg):
    """Every plugin off: the bridge still reads the telemetry, presses keys and serves the panel."""
    from pluginhost import plugin_api
    import http.client

    a, made = plugin_api(cfg)
    try:
        conn = http.client.HTTPConnection("127.0.0.1", a.port, timeout=2)
        conn.request("POST", "/key/gear")
        assert conn.getresponse().status == 200 and made == []
        conn.close()
        conn = http.client.HTTPConnection("127.0.0.1", a.port, timeout=2)
        conn.request("GET", "/dash/")
        assert conn.getresponse().status == 200
        conn.close()
    finally:
        made.dashboard.close()
        a.stop()


def _links(md: Path):
    """Relative links in a markdown file: (target file, anchor or '')."""
    import re

    for target in re.findall(r"\]\(([^)\s]+)\)", md.read_text(encoding="utf-8")):
        if "://" in target or target.startswith("mailto:"):
            continue
        path, _, anchor = target.partition("#")
        yield (md.parent / path).resolve() if path else md.resolve(), anchor


def _anchors(md: Path) -> set[str]:
    """GitHub's anchors for the headings of a markdown file."""
    import re

    out = set()
    for line in md.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            title = line.lstrip("#").strip().lower()
            out.add(re.sub(r"[^\w\- ]", "", title).replace(" ", "-"))
    return out


def test_every_plugin_has_the_kind_of_its_folder():
    """bridge/plugins/<folder>/<name>/: the folder says what a plugin is (sources read, processors work out,
    links send, tools stand alone); nothing else lives as a plugin package in bridge/plugins/."""
    found = plugins.known()
    for name, cls in found.items():
        assert cls.kind in plugins.KINDS.values(), name
        folder = next(f for f, k in plugins.KINDS.items() if k == cls.kind)
        assert (ROOT / "bridge" / "plugins" / folder / name / "__init__.py").is_file(), name
    loose = [p.name for p in (ROOT / "bridge" / "plugins").iterdir()
             if p.is_dir() and p.name not in plugins.KINDS and not p.name.startswith("__")]
    assert loose == [], f"plugin folders outside a kind folder: {loose}"
    assert found["gamelog"].kind == "source" and found["missions"].kind == "processor"
    assert found["companion"].kind == "link" and found["keybinds"].kind == "tool"


def test_every_plugin_is_described_and_linked():
    readme = ROOT / "README.md"
    main = readme.read_text(encoding="utf-8")
    folder = {kind: f for f, kind in plugins.KINDS.items()}
    for name, cls in plugins.known().items():
        own = ROOT / "bridge" / "plugins" / folder[cls.kind] / name / "README.md"
        assert own.is_file(), f"{name} has no README.md"
        text = own.read_text(encoding="utf-8")
        assert text.startswith(f"# {cls.title} (plugin `{name}`)"), name
        switch = f"`plugins: {{{name}: {{enabled: {'true' if not cls.default else 'false'}}}}}`"
        assert switch in text, f"{name}: its README does not say how to switch it ({switch})"
        assert "## When it is off" in text, name
        assert "\n- **Status:** " in text, f"{name}: its README does not say whether it was tried (- **Status:** …)"
        for needed in getattr(cls, "requires", ()):
            assert f"plugin [`{needed}`]" in text or f"plugin `{needed}`" in text, f"{name} needs {needed}"
        assert f"](bridge/plugins/{folder[cls.kind]}/{name}/README.md)" in main, f"README.md does not link {name}"
        assert f"### {cls.title}" in main, f"README.md has no section for {name}"


def test_the_links_in_the_descriptions_lead_somewhere():
    files = [ROOT / "README.md", ROOT / "docs" / "plugins.md", ROOT / "dash" / "README.md",
             *sorted((ROOT / "bridge" / "plugins").glob("*/*/README.md"))]
    assert "](dash/README.md)" in files[0].read_text(encoding="utf-8")       # the core's panel, described apart
    for md in files:
        for target, anchor in _links(md):
            assert target.exists(), f"{md.relative_to(ROOT)}: {target} does not exist"
            if anchor and target.suffix == ".md":
                assert anchor in _anchors(target), f"{md.relative_to(ROOT)}: no #{anchor} in {target.name}"


def test_plugins_bring_their_values_pages_and_game_data(cfg):
    """A plugin's own variables, setup window pages and part of python -m bridge.scdata come and go with it."""
    from bridge import scdata
    from bridge.main import build_engine

    assert "sc_mission_bp_new" in plugins.variables(cfg) and "missions" in plugins.pages(cfg)
    assert "sc_mission_bp_new" in build_engine(cfg, None).variable_names()
    assert "missions" in [cls.name for cls in scdata.plugin_parts(cfg)]
    cfg["plugins"]["missions"] = False
    assert "sc_mission_bp_new" not in plugins.variables(cfg) and "missions" not in plugins.pages(cfg)
    assert "sc_mission_bp_new" not in build_engine(cfg, None).variable_names()
    assert "missions" not in [cls.name for cls in scdata.plugin_parts(cfg)]
    assert "sc_mission_bp_new" in plugins.variables()                 # without cfg: every plugin's


def test_scdata_gives_the_plugins_that_are_on_the_game_files(tmp_path, monkeypatch):
    """extract_game_data hands the game database to Plugin.game_data, after its own parts (even when those fail)."""
    from bridge import datacore, scanim, scgeom, scdata, shippower, signatures

    class Pak:
        entries = []
        path = tmp_path / "Data.p4k"

        def find(self, suffix):
            return object()

        def read(self, entry):
            return b""

    def fails(*a, **k):
        raise KeyError("not in this test")

    monkeypatch.setattr(datacore, "DataCore", lambda raw: "the database")
    for mod, fn in ((signatures, "extract"), (shippower, "extract")):
        monkeypatch.setattr(mod, fn, fails)
    monkeypatch.setattr(scgeom, "vehicles", lambda dc, labels, read, db=None: {})  # the ship models do their part
    monkeypatch.setattr(scanim, "add_poses", lambda found, read: 0)
    monkeypatch.setattr(scgeom, "index", lambda *a: {"vehicles": {"V": {"parts": [[0, 0, 0, "x"]]}}, "files": {}})
    monkeypatch.setattr(scgeom, "write", lambda index, out: None)
    seen = []

    class Mine(Plugin):
        name = "mine"

        @classmethod
        def game_data(cls, game):
            seen.append((game.dc, game.labels, game.out_dir, game.build, game.read("x")))
            return ["mine → mine.json"]

    class Broken(Plugin):
        name = "broken_data"

        @classmethod
        def game_data(cls, game):
            raise RuntimeError("no")

    Pak.path.write_bytes(b"")
    notes = scdata.extract_game_data(Pak(), {"a": "b"}, tmp_path, "4.10", (Mine, Broken))
    assert seen == [("the database", {"a": "b"}, tmp_path, "4.10", None)]
    assert "mine → mine.json" in notes and any(n.startswith("broken_data: the game files could not be read") for n in notes)
    # the last line: GD01, each part with its time, the ones that failed
    assert notes[-1].startswith("GD01 FAIL - game data read in ")
    assert "3 of 6 parts failed (signatures, power, broken_data): the database " in notes[-1]
    assert "TH02 FAIL - makers: no vehicles found, so the panel's theme goes by the ship's name" in notes
    assert all(f"{p} " in notes[-1] for p in ("signatures", "vehicle shapes", "power", "mine", "broken_data"))


def test_game_log_says_gl01_when_pockets_are_counted_again(cfg, caplog):
    """GL01 in bridge.log when a piece with pockets goes on or comes off (not in a replay or the demo)."""
    import logging

    from pluginhost import make

    caplog.set_level(logging.INFO, logger="bridge.gamelog")
    made, _ = make(cfg, "gamelog")
    p = made[0]
    p.host.offer = lambda source, kind, records: None
    p.host.to_panel = lambda values, once=False: None
    p.host.publish = lambda values, once=False: None
    p.host.replay = p.host.demo = False
    p.loadout.pockets_note = ("Armor_Legs", "new", 3)
    p.check_gear()
    p.check_gear()                                                    # said once
    got = [r.getMessage() for r in caplog.records if r.getMessage().startswith("GL01")]
    assert got == ["GL01 OK - gear: legs put on: its pockets counted again from what the log names (3 dropped)"]
    assert p.loadout.pockets_note is None


def test_game_log_writes_gear_json_and_says_gl02(cfg, caplog, tmp_path):
    """gear.json from the game data: which cores carry a backpack, and what each pocket item is (type and name key);
    GL02 in bridge.log."""
    import logging

    from pluginhost import make
    from types import SimpleNamespace

    from test_figure import Core

    from bridge.plugins.sources.gamelog import GameLogPlugin, gear

    class Ports(Core):
        def __init__(self, items):
            super().__init__([(n, f, k, []) for n, f, k, _p, _a in items])
            self.struct_index = {**Core.struct_index, "SItemPortContainerComponentParams": 4}
            self.port_lists = [{"Ports": [{"Name": p} for p in ps]} for _n, _f, _k, ps, _a in items]
            for i, rec in enumerate(self.recs):
                rec["Components"].append({"_ptr": "SItemPortContainerComponentParams", "_inst": i})
                self.attach[i]["AttachDef"].update(items[i][4])

        def instance(self, sidx, inst, depth=0):
            return self.port_lists[inst] if sidx == 4 else super().instance(sidx, inst, depth)

    base = "libs/foundry/records/entities/scitem/characters/human/armor/x.xml"
    item = "libs/foundry/records/entities/scitem/carryables/x.xml"
    dc = Ports([("mrai_flightsuit_01_05_01", base, "Char_Armor_Undersuit", ["Armor_Helmet"], {}),
                ("rrs_core", base, "Char_Armor_Torso", ["backpack", "grenade_attach_1"], {}),
                ("kap_core", base, "Char_Armor_Torso", ["grenade_attach_1"], {}),
                ("gun", "libs/foundry/records/entities/scitem/weapons/x.xml", "Char_Armor_Torso", ["backpack"], {}),
                ("Carryable_1H_CU_Glowstick_Blue", item, "WeaponPersonal", [],
                 {"SubType": "Grenade", "Localization": {"Name": "@item_Nameun_portable_light_1_a_cyan"}}),
                ("crlf_consumable_healing_01", item, "FPS_Consumable", [],
                 {"SubType": "MedPack", "Localization": {"Name": "@item_Namecrlf_consumable_healing_01"}}),
                ("food", item, "Food", [], {})])
    notes = GameLogPlugin.game_data(SimpleNamespace(dc=dc, build="4.10", out_dir=tmp_path))
    assert notes[0].startswith("2 cores (1 with a backpack) and 2 pocket items → ")
    ports = gear.Ports(tmp_path / gear.FILE)
    assert ports("RRS_Core") == {"backpack"} and ports("kap_core") == set() and ports("mrai_flightsuit_01_05_01") is None
    items = gear.Items(tmp_path / gear.FILE)
    assert items("Carryable_1H_CU_Glowstick_Blue") == ("WeaponPersonal/Grenade", "un_portable_light_1_a_cyan")
    assert items("crlf_consumable_healing_01") == ("FPS_Consumable/MedPack", "crlf_consumable_healing_01")
    assert items("food") is None and items("x") is None

    caplog.set_level(logging.INFO, logger="bridge.gamelog")
    made, _ = make(cfg, "gamelog")
    p = made[0]
    p.host.offer = lambda source, kind, records: None
    p.host.to_panel = lambda values, once=False: None
    p.host.publish = lambda values, once=False: None
    p.host.replay = p.host.demo = False
    for note in [("undersuit changed", ["core", "arms", "legs", "backpack", "6 pocket items"]),
                 ("undersuit taken off", ["helmet"]), ("undersuit changed", []), ("core taken off", ["backpack"])]:
        p.loadout.dropped_note = note
        p.check_gear()
    got = [r.getMessage() for r in caplog.records if r.getMessage().startswith("GL02")]
    assert got == ["GL02 OK - gear: undersuit changed: core, arms, legs, backpack and 6 pocket items taken off "
                   "(no line in Game.log)",
                   "GL02 OK - gear: undersuit taken off: helmet taken off (no line in Game.log)",
                   "GL02 OK - gear: undersuit changed: nothing else was on",
                   "GL02 OK - gear: core taken off: backpack with it (no line in Game.log)"]

def test_game_log_tells_the_pips_which_ship_you_got(cfg, caplog):
    """A ship from a terminal: the plugin gives the pips its class and the hash of its number; the log line has
    the class only."""
    import logging

    from pluginhost import make

    from bridge.shippower import ship_key

    caplog.set_level(logging.INFO, logger="bridge.gamelog")
    made, _ = make(cfg, "gamelog")
    p = made[0]
    got = []
    p.host.engine.pips.retrieved = lambda cls, key: got.append((cls, key)) or False
    p.on_ship(0.0, "GAMA_Hyun", "2000000001748")
    assert got == [("GAMA_Hyun", ship_key("2000000001748"))]
    msg = [r.getMessage() for r in caplog.records if r.getMessage().startswith("Ship retrieved")]
    assert msg == ["Ship retrieved (Game.log): GAMA_Hyun, not known to the bridge yet: the power pips at the base"]
    assert "1748" not in msg[0]


def test_rm02_when_the_home_network_panel_does_not_start(cfg, caplog):
    """remote on, but the panel cannot run: with --no-api, or its port taken. An RM02 FAIL (WARNING) each."""
    import logging
    import socket
    import types

    from pluginhost import make

    from bridge.plugins.links.remote import Remote

    caplog.set_level(logging.INFO, logger="bridge.remote")
    assert Remote(types.SimpleNamespace(endpoints=False)).server is None
    taken = socket.socket()
    taken.bind(("127.0.0.1", 0))
    taken.listen()
    try:
        cfg["remote"].update({"enabled": True, "host": "127.0.0.1", "port": taken.getsockname()[1]})
        made, _ = make(cfg, "remote")
        made[0].start()
        assert made[0].server is None and not made[0].status()["remote"]["listening"]
        made.dashboard.close()
    finally:
        taken.close()
    fails = [r for r in caplog.records if r.getMessage().startswith("RM02 FAIL - the panel for the home network")]
    assert [r.getMessage().split(": ", 1)[1].split(" (")[0] for r in fails] == [
        "the bridge runs with --no-api", f"port {cfg['remote']['port']} cannot be opened"]
    assert all(r.levelno == logging.WARNING for r in fails)
