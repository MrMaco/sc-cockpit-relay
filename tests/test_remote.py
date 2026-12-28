"""The panel on a tablet or phone: pairing, keys per device and the guards of the separate listener."""
import http.client
import json
import logging
import time

import pytest

from bridge import dash
from bridge.plugins.links.remote import server as remote
from bridge.plugins.links.remote.server import PairError, RemoteServer, RemoteStore, home_network, host_ok

from test_input import make_runner

LAYOUT = {"views": [{"id": "vehicle", "groups": [{"title": "Flight", "buttons": [{"action": "gear"}]}]}],
          "screens": [], "problems": []}


# ---------------------------------------------------------------- who may connect
def test_home_network_only():
    for ok in ("192.168.1.20", "10.0.0.5", "172.16.3.4", "127.0.0.1", "fe80::1", "fd12::5", "::ffff:192.168.1.2"):
        assert home_network(ok), ok
    for bad in ("8.8.8.8", "100.64.1.1", "2001:4860::8888", "nonsense"):
        assert not home_network(bad), bad


def test_host_header_must_be_an_address_or_this_pc():
    names = {"gamepc", "gamepc.local"}
    assert host_ok("192.168.1.10:8768", names)
    assert host_ok("[fe80::1]:8768", names)
    assert host_ok("gamepc.local:8768", names)
    assert not host_ok("evil.example:8768", names)          # DNS rebinding
    assert not host_ok("", names)


# ---------------------------------------------------------------- the store
def test_pairing_code_tries_and_expiry(tmp_path):
    now = [1000.0]
    store = RemoteStore(tmp_path / "remote.json", clock=lambda: now[0])
    with pytest.raises(PairError) as err:
        store.pair("123456", "Tablet")
    assert err.value.code == 409                             # no code open
    pin = store.start_pairing()
    wrong = "000000" if pin != "000000" else "111111"
    for _ in range(4):
        with pytest.raises(PairError):
            store.pair(wrong, "Tablet")
    with pytest.raises(PairError) as err:
        store.pair(wrong, "Tablet")
    with pytest.raises(PairError) as err:
        store.pair(pin, "Tablet")                            # five wrong: the code is dead
    assert err.value.code == 429
    pin = store.start_pairing()
    now[0] += 301
    with pytest.raises(PairError) as err:
        store.pair(pin, "Tablet")
    assert err.value.code == 409                             # expired
    pin = store.start_pairing()
    device, token = store.pair(f"{pin[:3]} {pin[3:]}", "  <b>Tablet</b>  ")
    assert device["name"] == "bTabletb"                      # only plain characters, at most 40
    assert store.device_for(token)["id"] == device["id"]
    assert store.device_for("guess") is None and store.device_for(None) is None
    assert token not in (tmp_path / "remote.json").read_text()   # only the hash is kept
    assert (tmp_path / "remote.json").stat().st_mode & 0o777 == 0o600
    assert store.pairing()["active"] is False                # used up
    assert [d["name"] for d in store.devices()] == [device["name"]]
    assert store.remove(device["id"]) and store.device_for(token) is None
    assert not store.remove(device["id"])


def test_seen_is_written_now_and_then(tmp_path):
    now = [1000.0]
    store = RemoteStore(tmp_path / "remote.json", clock=lambda: now[0])
    pin = store.start_pairing()
    device, _ = store.pair(pin, "Phone")
    first = store.devices()[0]["seen"]
    now[0] += 10
    store.touch(device["id"])
    assert store.devices()[0]["seen"] == first               # too soon to write again
    now[0] += 400
    store.touch(device["id"])
    assert store.devices()[0]["seen"] != first


# ---------------------------------------------------------------- the listener
@pytest.fixture
def srv(cfg, tmp_path):
    cfg["remote"].update({"enabled": True, "host": "127.0.0.1", "port": 0})
    runner, kb, _ = make_runner()
    hub = dash.DashHub()
    hub.publish({"sc_speed": 12})
    store = RemoteStore(tmp_path / "remote.json")
    s = RemoteServer(cfg, hub, lambda: LAYOUT, runner, store)
    s.start()
    yield s, store, kb, hub
    hub.close()
    s.stop()


def call(s, method, path, headers=None, body=None, host=None):
    conn = http.client.HTTPConnection("127.0.0.1", s.port, timeout=3)
    h = {"Host": host or f"127.0.0.1:{s.port}", **(headers or {})}
    conn.request(method, path, body=body, headers=h)
    r = conn.getresponse()
    data = r.read()
    conn.close()
    return r.status, {k.lower(): v for k, v in r.getheaders()}, data


def pair(s, store, pin=None, origin=True):
    pin = pin or store.start_pairing()
    h = {"Content-Type": "application/json"}
    if origin:
        h["Origin"] = f"http://127.0.0.1:{s.port}"
    return call(s, "POST", "/dash/pair", h, json.dumps({"pin": pin, "name": "Tablet"}))


def cookie_of(headers):
    return headers["set-cookie"].split(";", 1)[0]


def test_unpaired_device_only_sees_the_pairing_page(srv):
    s, store, _, _ = srv
    st, h, _ = call(s, "GET", "/")
    assert st == 302 and h["location"] == "/dash/pair.html"
    assert call(s, "GET", "/dash/")[1]["location"] == "/dash/pair.html"
    for public in ("/dash/pair.html", "/dash/pair.js", "/dash/dash.css"):
        assert call(s, "GET", public)[0] == 200, public
    for private in ("/dash/layout", "/dash/stream", "/dash/dash.js", "/dash/whoami", "/dash/model?ship=X"):
        assert call(s, "GET", private)[0] == 401, private
    assert call(s, "GET", "/status")[0] == 404                # nothing of the bridge itself
    assert call(s, "GET", "/actions")[0] == 404


def test_pair_then_use_the_panel(srv):
    s, store, kb, _ = srv
    st, h, body = pair(s, store)
    assert st == 200 and json.loads(body)["name"] == "Tablet"
    assert "HttpOnly" in h["set-cookie"] and "SameSite=Lax" in h["set-cookie"]
    c = {"Cookie": cookie_of(h)}
    assert call(s, "GET", "/", c)[1]["location"] == "/dash/"
    assert call(s, "GET", "/dash/whoami", c)[0] == 200
    st, _, body = call(s, "GET", "/dash/layout", c)
    assert st == 200 and json.loads(body)["views"][0]["id"] == "vehicle"
    assert call(s, "GET", "/dash/", c)[0] == 200
    origin = {**c, "Origin": f"http://127.0.0.1:{s.port}"}
    assert call(s, "POST", "/key/gear", origin)[0] == 200
    deadline = time.monotonic() + 2
    while ("np_1", True) not in kb.log and time.monotonic() < deadline:    # the whole combination, not its first key
        time.sleep(0.02)
    assert ("np_1", True) in kb.log
    assert call(s, "POST", "/key/exit", origin)[0] == 403     # not a button on the panel
    assert call(s, "POST", "/key/gear", c)[0] == 403          # no Origin: not from the page
    assert call(s, "POST", "/key/gear", {**c, "Origin": "http://evil.example"})[0] == 403
    assert call(s, "POST", "/blackbox", origin)[0] == 404     # nothing else of the bridge on this port


def test_guards(srv):
    s, store, _, _ = srv
    assert call(s, "GET", "/dash/pair.html", host="evil.example:8768")[0] == 403
    assert pair(s, store, origin=False)[0] == 403
    st, _, body = pair(s, store, pin="12345x")
    assert st in (403, 409)
    assert call(s, "POST", "/key/gear", {"Origin": f"http://127.0.0.1:{s.port}"})[0] == 401
    assert call(s, "GET", "/dash/layout", {"Cookie": "scr_key=made-up"})[0] == 401


def test_removed_device_is_locked_out(srv):
    s, store, _, _ = srv
    _, h, _ = pair(s, store)
    c = {"Cookie": cookie_of(h)}
    assert call(s, "GET", "/dash/whoami", c)[0] == 200
    store.remove(store.devices()[0]["id"])
    assert call(s, "GET", "/dash/whoami", c)[0] == 401


def test_stream_sends_values(srv):
    s, store, _, hub = srv
    _, h, _ = pair(s, store)
    conn = http.client.HTTPConnection("127.0.0.1", s.port, timeout=3)
    conn.request("GET", "/dash/stream", headers={"Host": f"127.0.0.1:{s.port}", "Cookie": cookie_of(h)})
    r = conn.getresponse()
    assert r.status == 200 and r.getheader("Content-Type").startswith("text/event-stream")
    first = r.fp.readline() + r.fp.readline()
    assert b"event: full" in first and b"sc_speed" in first
    conn.close()


# ---------------------------------------------------------------- RM02, RM03 in logs/bridge.log (docs/log-codes.md)
def test_rm02_rm03_lines_never_hold_a_code_a_name_or_an_address(srv, caplog):
    """Pairing (wrong code, the right one), a screen that asks and is allowed, buttons: a coded line each, and
    never the pairing code, the screen's code, its name ("Manuel's phone") or its address."""
    s, store, _, _ = srv
    caplog.set_level(logging.INFO, logger="bridge.remote")
    page = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{s.port}"}
    pin = store.start_pairing()
    wrong = "1" * len(pin) if pin != "1" * len(pin) else "2" * len(pin)
    assert call(s, "POST", "/dash/pair", page, json.dumps({"pin": wrong, "name": "Manuel's phone"}))[0] == 403
    st, h, _ = call(s, "POST", "/dash/pair", page, json.dumps({"pin": pin, "name": "Manuel's phone"}))
    assert st == 200
    c = {**page, "Cookie": cookie_of(h)}
    assert call(s, "POST", "/key/gear", c)[0] == 200
    assert call(s, "POST", "/key/exit", c)[0] == 403
    st, h, body = call(s, "POST", "/dash/ask", page, json.dumps({"name": "Manuel's TV"}))
    assert st == 200
    code = json.loads(body)["code"]
    assert store.answer(store.asks()[0]["id"], allow=True, buttons=True)
    assert call(s, "POST", "/dash/ask/check", {**page, "Cookie": cookie_of(h)})[0] == 200
    lines = [r.getMessage() for r in caplog.records if r.name == "bridge.remote"]
    assert any(line.startswith("RM02 FAIL - pairing of a screen on the home network refused: Wrong code (")
               for line in lines), lines
    assert "RM02 OK - a screen on the home network is paired with the pairing code" in lines
    assert "RM03 OK - action gear (tap) from a screen on the home network" in lines
    assert "RM03 FAIL - button exit from a screen on the home network refused: not a button on the panel" in lines
    assert ("RM02 OK - a screen on the home network asks to show the panel; answer in the setup window "
            "(its code is not logged)") in lines
    assert "RM02 OK - a screen on the home network is paired: with buttons" in lines
    for line in lines:
        assert "Manuel" not in line and "127.0.0.1" not in line and pin not in line and code not in line, line
    refused = [r for r in caplog.records if r.getMessage().startswith(("RM02 FAIL", "RM03 FAIL"))]
    assert refused and all(r.levelno == logging.WARNING for r in refused)
