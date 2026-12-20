"""The tray icon (bridge/tray.py): what it says about the bridge, and its menu against a fake bridge."""
from __future__ import annotations

import http.server
import json
import os
import threading

import pytest

from bridge import tray


def test_state_from_the_bridge():
    down = tray.describe(None)
    assert down["state"] == "down" and not down["running"] and down["lines"] == ["Bridge not running"]
    waiting = tray.describe({"connected": False, "companion_reachable": True, "channel": "LIVE", "values": {}})
    assert waiting["state"] == "warn" and waiting["lines"] == ["Bridge running, waiting for Star Citizen",
                                                               "Companion connected", "Channel LIVE"]
    live = tray.describe({"connected": True, "companion_reachable": True, "channel": "PTU",
                          "values": {"sc_seated": 1, "sc_ship": "GAMA_Hyun", "sc_ship_label": "Hyun"}})
    assert live["state"] == "live" and live["lines"][:2] == ["Telemetry live", "In Hyun"]
    assert live["tip"].endswith("Channel PTU")
    no_companion = tray.describe({"connected": True, "companion_reachable": False, "values": {"sc_on_foot": 1}})
    assert no_companion["state"] == "warn" and no_companion["lines"] == ["Telemetry live", "On foot", "Companion not reachable"]
    assert tray.describe(None, "nl")["lines"] == ["Brug draait niet"]
    assert tray.describe(live and {"connected": True, "values": {"sc_seated": "1"}}, "de")["lines"] == [
        "Telemetrie aktiv", "In einem Fahrzeug"]


def test_language():
    assert tray.desktop_language({"LANG": "nl_NL.UTF-8"}) == "nl"
    assert tray.desktop_language({"LANGUAGE": "fr:en", "LANG": "nl_NL.UTF-8"}) == "fr"
    assert tray.desktop_language({"LANG": "pt_BR.UTF-8"}) == "en"
    assert tray.desktop_language({}) == "en"
    assert tray.choose_language({"language": "de"}, {"LANG": "nl_NL"}) == "de"
    assert tray.choose_language({"language": "auto"}, {"LANG": "nl_NL"}) == "nl"
    assert tray.choose_language(None, {"LANG": "fr_FR"}) == "en"            # English unless you pick another
    assert tray.choose_language({"language": "klingon"}, {"LANG": "fr_FR"}) == "en"


def test_no_second_icon(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    first = tray.single_instance()
    assert first is not None and tray.single_instance() is None
    first.close()
    again = tray.single_instance()
    assert again is not None
    again.close()


def test_runs_without_the_bridge_packages():
    """The icon may run with the system Python (PySide6 from pacman): only bridge/i18n.py and bridge/system.py
    from the bridge, and those two use nothing outside the standard library at the top."""
    src = (tray.PROJECT / "bridge" / "tray.py").read_text(encoding="utf-8")
    imports = [line for line in src.splitlines() if line.startswith(("from .", "import yaml", "from . "))]
    assert imports == ["from . import system", "from .i18n import LANGS, text"]
    for name in ("system.py", "i18n.py"):
        top = [line for line in (tray.PROJECT / "bridge" / name).read_text().splitlines()
               if line.startswith(("import ", "from ")) and "__future__" not in line]
        assert all(m.split()[1].split(".")[0] in {"contextlib", "os", "sys", "tempfile", "pathlib", "typing",
                                                   "json", "re", "string", "msvcrt", "fcntl", "logging", "functools"} for m in top), (name, top)


class FakeBridge(http.server.BaseHTTPRequestHandler):
    status: dict | None = {"connected": True, "companion_reachable": True, "channel": "LIVE",
                           "values": {"sc_seated": 1, "sc_ship_label": "Hyun"}}
    posts: list[str] = []

    def log_message(self, *a):
        pass

    def _send(self, body):
        data = json.dumps(body).encode() if not isinstance(body, str) else body.encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send(self.status if self.path == "/status" else {"language": "nl"} if self.path == "/dash/layout" else {})

    def do_POST(self):
        FakeBridge.posts.append(self.path)
        self._send("ok")


@pytest.fixture
def qt_mods():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    mods = tray.qt()
    if mods is None:
        pytest.skip("no Qt for Python here")
    QtCore, QtGui, QtWidgets = mods
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    yield mods
    del app


def test_menu_against_a_fake_bridge(qt_mods):
    QtCore, QtGui, QtWidgets = qt_mods
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeBridge)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        t = tray.Tray(QtCore, QtGui, QtWidgets, f"http://127.0.0.1:{srv.server_port}")
        t.timer.stop()
        texts = [a.text() for a in t.menu.actions() if not a.isSeparator()]
        assert texts == ["Telemetrie actief", "In Hyun", "Companion verbonden", "Kanaal LIVE", "Paneel tonen of verbergen",
                         "Paneel openen in browser", "Toetsen…", "Crafting…", "Missies…", "Inventaris…",
                         "Instellingen…", "Brug herstarten", "Dit pictogram sluiten"]
        assert not t.menu.actions()[0].isEnabled()                    # the state lines are not buttons
        assert t.state["state"] == "live" and "Hyun" in t.icon.toolTip()
        t._clicked(QtWidgets.QSystemTrayIcon.ActivationReason.Trigger)   # left click
        assert FakeBridge.posts == ["/panel/toggle"]
        FakeBridge.status = {"connected": False, "values": {}}          # bridge up, no game
        t.refresh()
        assert t.state["state"] == "warn"
    finally:
        srv.shutdown()
    t.url = "http://127.0.0.1:9"                                       # nothing listens there
    t.refresh()
    assert t.state["state"] == "down" and t.menu.actions()[-2].text() in ("Start bridge", "Brug starten")


def test_icon_colours(qt_mods):
    QtCore, QtGui, QtWidgets = qt_mods
    img = tray.make_icon(QtCore, QtGui, tray.COLOURS["live"]).pixmap(64, 64).toImage()
    bar = img.pixelColor(32, 40)                                       # the bar: y 18-22 of 32
    plate = img.pixelColor(32, 20)
    assert bar.name() == tray.COLOURS["live"] and plate.name() == "#191d20"
    assert img.pixelColor(0, 0).alpha() < 255                          # rounded corners


def test_a_screen_that_asks_gets_one_message(qt_mods):
    QtCore, QtGui, QtWidgets = qt_mods
    FakeBridge.status = {"connected": True, "values": {}, "remote": {"asking": [{"name": "Samsung TV", "code": "4821"}]}}
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeBridge)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    shown = []
    try:
        t = tray.Tray(QtCore, QtGui, QtWidgets, f"http://127.0.0.1:{srv.server_port}")
        t.timer.stop()
        t.icon.showMessage = lambda title, text, *a: shown.append(text)
        t._asked = set()
        t.refresh()
        t.refresh()                                                    # the same request: no second message
        assert len(shown) == 1 and "Samsung TV" in shown[0] and "4821" in shown[0]
        opened = []
        t.open_settings = lambda: opened.append(True)
        t._message = t.open_settings
        t._message_clicked()
        assert opened == [True]
        FakeBridge.status = {"connected": True, "values": {}, "remote": {"asking": []}}
        t.refresh()
        assert t._asked == set()
    finally:
        srv.shutdown()
