"""Every plugin can be missing altogether: the core, the setup window and the other plugins go on without it.
And what sends data out of this PC does not come into the public project by accident."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from bridge import plugins

ROOT = Path(__file__).resolve().parent.parent
FOLDER = {kind: folder for folder, kind in plugins.KINDS.items()}
GONE = """
import copy, importlib, json, sys
sys.path[:0] = [{root!r}, {tests!r}]
gone = {gone!r}
class Blocker:
    def find_spec(self, name, path=None, target=None):
        if gone and (name == gone or name.startswith(gone + ".")):
            raise ModuleNotFoundError(f"No module named {{name!r}}", name=name)
sys.meta_path.insert(0, Blocker())
from pathlib import Path
from bridge import config, main, plugins, settings, setup, simulate, tray, scdata, dash, api
found = plugins.known()
assert gone.rsplit(".", 1)[-1] not in found
cfg = copy.deepcopy(config.DEFAULTS)
settings.describe(cfg)
# the setup window: its whole state, without a game or a service
import subprocess, tempfile
tmp = Path(tempfile.mkdtemp())
def no_run(*a, **k):
    raise OSError("not in a test")
s = setup.Setup(tmp / "config.yaml", project=tmp, home=tmp, run=no_run, which=lambda n: None, proc=tmp, session=lambda: ({{}}, None))
state = s.status()
assert {{p["id"] for p in state["plugins"]}} == set(found)
assert (state["remote"] is None) == gone.endswith(".remote")
# the bridge: every other plugin made, a frame, the panel and a key
from pluginhost import make
from conftest import ship_frame
quiet = [n for n in found if n != "sticks"]            # sticks reads real devices
for n in quiet:                                        # on; made, not started: no ports, no threads
    section, key = plugins.switch_of(found[n])
    cfg[section][key] = True
made, runner = make(cfg, *quiet)
frame = ship_frame()
for p in made:
    p.frame(frame, 1.0); p.values({{"sc_speed": 1}}, False); p.tick(1.0); p.status()
made.dashboard.publish({{"sc_speed": 1}}, False)
made.dashboard.close()
print(json.dumps(sorted(p.name for p in made)))
"""


@pytest.mark.parametrize("name", ["", *sorted(plugins.known())])
def test_the_rest_goes_on_without(name):
    import json

    cls = plugins.known().get(name)
    gone = f"bridge.plugins.{FOLDER[cls.kind]}.{name}" if cls else ""
    code = GONE.format(root=str(ROOT), tests=str(ROOT / "tests"), gone=gone)
    res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, cwd=ROOT,
                         env={**os.environ, "SCCR_PRIVATE": "0"})
    assert res.returncode == 0, res.stderr[-1500:]
    needs_it = {n for n, c in plugins.known().items() if name in c.requires}
    assert set(json.loads(res.stdout.splitlines()[-1])) == set(plugins.known()) - {name, "sticks"} - needs_it


def test_a_plugin_of_your_own_is_found_with_its_settings(tmp_path):
    """private/plugins/: found, off, with its settings, help and button; gone without the folder."""
    own = tmp_path / "links" / "mine"
    own.mkdir(parents=True)
    (own / "__init__.py").write_text(
        "from bridge.plugins import Plugin\n"
        "class Mine(Plugin):\n"
        "    name, title, about, default = 'mine', 'Mine', 'A try.', False\n"
        "    own_settings, settings_help, secrets = {'url': '', 'n': 3}, {'url': 'where', 'n': 'how many'}, ('url',)\n"
        "    try_label = 'Try'\n"
        "    @classmethod\n"
        "    def try_it(cls, cfg): return f\"tried {cfg['mine']['n']}\"\n"
        "PLUGIN = Mine\n")
    code = ("from bridge import config, plugins, settings\n"
            "c = config.load('/nonexistent.yaml'); k = plugins.known()\n"
            "print(sorted(plugins.own()), k.get('mine') and (k['mine'].kind, plugins.on(c, k['mine']), k['mine'].try_it(c)))\n"
            "print([(s['kind'], s['help']) for s in settings.describe(c)['plugins'].get('mine', [])])\n"
            "print(config.place_in_file(('mine', 'n'), {}))\n")

    def run(folder):
        res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT, timeout=60,
                             env={**os.environ, "SCCR_PRIVATE": folder})
        assert res.returncode == 0, res.stderr
        return res.stdout.splitlines()

    assert run(str(tmp_path)) == ["['mine'] ('link', False, 'tried 3')", "[('secret', 'where'), ('int', 'how many')]",
                                  "('plugins', 'mine', 'n')"]
    assert run("0")[:2] == ["[] None", "[]"]


def test_settings_of_a_plugin_that_is_not_here_stay_in_config_yaml():
    from bridge import config

    old = {"plugins": {"gone_plugin": {"enabled": False, "share": ["ship"]}}}
    assert config.to_file(old) == old


# What may reach beyond this PC in the public project. CIG's developer terms (section 5) keep telemetry on the
# player's device and connected local peripherals; a new name here is a decision, not a detail.
OUTBOUND = {"remote", "loaners", "shipprices"}   # shipprices asks UEX for public prices: no telemetry goes


def test_nothing_that_sends_telemetry_out_is_in_the_public_project():
    assert {n for n, c in plugins.known().items() if c.outbound} <= OUTBOUND
    assert {n for n, c in plugins.known().items() if c.kind == "link"} == {"companion", "remote"}
    try:
        files = subprocess.run(["git", "ls-files"], capture_output=True, text=True, cwd=ROOT, timeout=30, check=True).stdout.split("\n")
    except (OSError, subprocess.SubprocessError):
        pytest.skip("not a git checkout")
    assert not [f for f in files if f.startswith("private/")], "private/ must never be in git"
    marks = ("api/" + "webhooks", "discord" + "-ipc", "SET_" + "ACTIVITY")
    for f in files:
        if f.endswith((".py", ".js", ".html", ".yaml")) and (ROOT / f).is_file():
            text = (ROOT / f).read_text(encoding="utf-8", errors="ignore")
            assert not [m for m in marks if m in text], f"{f} talks to a service outside this PC"
