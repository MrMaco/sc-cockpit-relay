"""The Companion module's side of the bridge: variable definitions and the value stream."""
import http.client
import json
import logging

import httpx
import pytest

from bridge import dash
from bridge.api import BridgeAPI
from bridge.plugins.links.companion.client import MODULE_WAIT_S, CompanionClient
from bridge.plugins.links.companion.module import LABEL, ModuleClients, plain, variables, version  # noqa: F401
from bridge.demo import PERIOD, frame_at
from bridge.engine import COMPANION_VARIABLES
from bridge.joystick import FaderRouter

from test_dash import make_runner


def test_definitions_cover_everything_the_bridge_sends(full_engine):
    """Every value the bridge sends to Companion during a demo loop is a module variable; what
    Companion keeps itself (sc_op_mode, the faders ...) is not: buttons set those."""
    defs = variables(full_engine)
    ids = {d["id"] for d in defs}
    assert not ids & set(COMPANION_VARIABLES)
    assert {"sc_speed", "sc_ground", "sc_no_vehicle_data", "sc_wpn1_name", "sc_ship_label", "sc_page"} <= ids
    assert all(d["name"].startswith(d["id"] + " · ") for d in defs)
    sent = set()
    t = 0.0
    while t < PERIOD:
        up = full_engine.process(frame_at(t), 1000.0 + t)
        sent |= set(up.values) | set(up.once)
        t += 1 / 5
    assert sent - set(COMPANION_VARIABLES) <= ids, sorted(sent - set(COMPANION_VARIABLES) - ids)


def test_version_changes_with_the_variables():
    a = [{"id": "sc_a", "name": "a"}, {"id": "sc_b", "name": "b"}]
    assert version(a) == version([dict(d, name="other text") for d in a])   # only the names count
    assert version(a) != version(a + [{"id": "sc_c", "name": "c"}])


def test_plain_values():
    assert plain(None) == "" and plain(3) == 3 and plain(1.5) == 1.5 and plain("x") == "x" and plain(True) is True
    assert plain([1, 2]) == "[1, 2]"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_client_feeds_the_module_hub_and_picks_the_route_itself(caplog):
    """With the module connected a custom variable that exists keeps its value (your own buttons), one that
    does not is the module's and is not tried again; without the module it is tried again after a while."""
    hub = dash.DashHub()
    clients = ModuleClients()
    posted = []

    def handler(request):
        name = request.url.path.split("/")[3]
        posted.append(name)
        return httpx.Response(200 if name in ("sc_op_mode", "sc_gear") else 404, text="")

    clock = Clock()
    c = CompanionClient(transport=httpx.MockTransport(handler), hub=hub, module_active=clients.active,
                        kept=("sc_op_mode",), clock=clock, max_rate_hz=0)
    c.update({"sc_speed": 12, "sc_gear": 1, "sc_op_mode": "none"})
    c.send_once({"sc_caution_ack": 0})
    assert hub.snapshot()[1] == {"sc_speed": 12, "sc_gear": 1, "sc_op_mode": "none", "sc_caution_ack": 0}
    caplog.set_level(logging.INFO, logger="bridge.companion")
    with clients:
        c.flush()
        assert sorted(posted) == ["sc_caution_ack", "sc_gear", "sc_op_mode", "sc_speed"]
        assert "Companion module connected" in caplog.text
        posted.clear()
        clock.t += 120
        c.update({"sc_speed": 30, "sc_gear": 0})
        c.flush()
        assert posted == ["sc_gear"]                        # sc_speed is the module's: not tried again
    posted.clear()
    clock.t += 1
    c.flush()                                               # the module went: tried again at once
    assert posted == ["sc_speed"] and "does not exist in Companion" not in caplog.text   # it may come back
    clock.t += MODULE_WAIT_S + 1
    c.flush()
    assert "1 variable(s) do not exist in Companion (sc_speed) and its module did not connect" in caplog.text


def test_a_start_waits_for_the_module_before_it_warns(caplog):
    """18-12-2026: the module connects a second after the bridge, which logged 26 false warnings each start."""
    clients = ModuleClients()
    transport = httpx.MockTransport(lambda request: httpx.Response(404, text="Not found"))
    clock = Clock()
    c = CompanionClient(transport=transport, module_active=clients.active, kept=("sc_op_mode",), clock=clock,
                        max_rate_hz=0)
    caplog.set_level(logging.INFO, logger="bridge.companion")
    c.update({"sc_speed": 12, "sc_gear": 1})
    c.flush()
    clock.t += 1
    with clients:                                          # there it is
        c.flush()
        clock.t += 20
        c.flush()
    assert "does not exist in Companion" not in caplog.text
    lone = CompanionClient(transport=transport, clock=clock, max_rate_hz=0)
    lone.update({"sc_speed": 12, "sc_gear": 1})
    lone.flush()
    assert "does not exist" not in caplog.text
    clock.t += MODULE_WAIT_S + 1
    lone.flush()
    assert caplog.text.count("do not exist in Companion") == 1 and "2 variable(s)" in caplog.text
    lone.update({"sc_new": 1})
    lone.flush()                                           # later, still no module: one line for that one
    assert "Variable 'sc_new' does not exist in Companion" in caplog.text


def test_empty_strip_value_is_no_error(cfg):
    """A strip variable that exists but has no value yet ('' from Companion) crashed the reader."""
    moved = []
    joy = type("Joy", (), {"axis": lambda self, a, v: moved.append((a, v))})()
    r = FaderRouter(joy, cfg)
    r.update({"sc_fader_left": "", "sc_fader_right": "", "sc_op_mode": "mining"})
    r.update({"sc_fader_left": 128, "sc_fader_right": "", "sc_op_mode": "mining"})
    assert moved and moved[0][0] == "x"


# ---------------------------------------------------------------- via HTTP
@pytest.fixture
def module_api(cfg):
    """The Companion plugin (dry run: nothing goes to Companion) behind the local endpoints."""
    import threading

    from bridge.main import build_engine
    from bridge.plugins import Host
    from bridge.plugins.links.companion import Companion

    cfg["api"]["port"] = 0
    runner, _, _ = make_runner()
    host = Host(cfg=cfg, engine=build_engine(cfg, None), lock=threading.RLock(), publish=lambda *a: None,
                set_input=lambda n, v: v, dry_run=True)
    plugin = Companion(host)
    defs = [{"id": "sc_speed", "name": "sc_speed · m/s"}, {"id": "sc_ground", "name": "sc_ground · 0/1"}]
    plugin.defs = defs
    a = BridgeAPI(runner, lambda: {"ok": True}, cfg, plugins=[plugin], plugin_names=["companion"])
    a.start()
    yield a, plugin.hub, plugin.clients, defs
    plugin.hub.close()
    a.stop()


def get(a, path):
    conn = http.client.HTTPConnection("127.0.0.1", a.port, timeout=2)
    conn.request("GET", path)
    r = conn.getresponse()
    body = r.read()
    conn.close()
    return r.status, body


def read_event(r) -> tuple[str, dict]:
    raw = b""
    while not raw.endswith(b"\n\n"):
        raw += r.read(1)
    lines = dict(line.split(": ", 1) for line in raw.decode().strip().splitlines() if not line.startswith(":"))
    return lines["event"], json.loads(lines["data"])


def test_variables_over_http(module_api):
    a, _, _, defs = module_api
    status, body = get(a, "/companion/variables")
    data = json.loads(body)
    assert status == 200 and data["label"] == LABEL == "scb"
    assert data["variables"] == defs and data["version"] == version(defs)
    assert get(a, "/companion/other")[0] == 404


def test_stream_over_http_counts_the_module(module_api):
    a, hub, clients, defs = module_api
    hub.publish({"sc_speed": 42, "sc_ship_label": None})
    conn = http.client.HTTPConnection("127.0.0.1", a.port, timeout=2)
    conn.request("GET", "/companion/stream")
    r = conn.getresponse()
    assert r.status == 200 and r.getheader("Content-Type").startswith("text/event-stream")
    kind, data = read_event(r)
    assert kind == "full" and data["values"] == {"sc_speed": 42, "sc_ship_label": ""}
    assert data["build"] == version(defs) and clients.active()
    hub.publish({"sc_speed": 43})
    kind, data = read_event(r)
    assert kind == "diff" and data["values"] == {"sc_speed": 43}
    conn.close()


def test_no_module_support_gives_404(cfg):
    cfg["api"]["port"] = 0
    runner, _, _ = make_runner()
    a = BridgeAPI(runner, dict, cfg)
    off = BridgeAPI(runner, dict, cfg, plugin_names=["companion"])       # the plugin is there but off
    a.start()
    off.start()
    try:
        assert get(a, "/companion/variables")[0] == 404
        status, body = get(off, "/companion/stream")
        assert status == 404 and b"off" in body
    finally:
        a.stop()
        off.stop()


def test_connection_state_in_companion():
    from bridge.plugins.links.companion.module import connection_state

    assert connection_state(None)[0] is False
    assert "not added" in connection_state([{"label": "obs", "moduleId": "obs-studio"}])[1]
    good, text = connection_state([{"label": "scb_2", "moduleId": "sc-cockpit-relay", "enabled": True}])
    assert not good and "rename it to 'scb'" in text
    good, text = connection_state([{"label": "scb", "moduleId": "sc-cockpit-relay", "enabled": False}])
    assert not good and "switched off" in text
    assert connection_state([{"label": "scb", "moduleId": "sc-cockpit-relay", "enabled": True}])[0]


def test_the_log_says_which_page_the_razer_should_show_and_whether_it_follows(cfg, caplog):
    """18-12-2026: the Razer did not follow NAV <-> SCM for a while. Companion switches the page itself, so
    the log says what the bridge asked for, and whether the automatic (MODE / AUTO) was on."""
    import logging
    import threading

    from bridge.main import build_engine
    from bridge.plugins import Host
    from bridge.plugins.links.companion import Companion

    host = Host(cfg=cfg, engine=build_engine(cfg, None), lock=threading.RLock(), publish=lambda *a: None,
                set_input=lambda n, v: v, dry_run=True)
    plugin = Companion(host)
    pages = host.engine.pages
    with caplog.at_level(logging.INFO, logger="bridge.companion"):
        plugin.values({"sc_page": pages["scm"]}, once=False)        # the first: nothing to compare with
        plugin.on_input("sc_auto_page", 1)
        plugin.values({"sc_page": pages["nav"], "sc_speed": 3}, once=False)
        plugin.values({"sc_page": pages["nav"]}, once=False)        # the same page: no line
        plugin.on_input("sc_auto_page", 0)
        plugin.values({"sc_page": pages["scm"]}, once=False)
        plugin.on_input("sc_auto_page", "1")
    lines = [r.getMessage() for r in caplog.records if r.name == "bridge.companion"]
    assert lines == [
        f"Razer: automatic on, it follows the game (page scm ({pages['scm']}))",
        f"Razer page: nav ({pages['nav']}), was scm ({pages['scm']})",
        "Razer: automatic off (the MODE button): it stays on its page until you press AUTO or BACK",
        f"Razer page: scm ({pages['scm']}), was nav ({pages['nav']}) (the automatic is off: the Razer stays "
        "where it is until AUTO)",
        f"Razer: automatic on, it follows the game (page scm ({pages['scm']}))",
    ]
    plugin.hub.close()
