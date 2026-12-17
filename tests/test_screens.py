"""Other screens: a TV or computer that asks to be allowed, view only or with buttons, and the starters."""
import json
import re
import time
import urllib.request

import pytest

from bridge.plugins.links.remote import server as remote, starters
from bridge.plugins.links.remote.server import PairError, RemoteStore, device_kind, guess_name
from conftest import ROOT

from test_remote import call, cookie_of, pair, srv  # noqa: F401  (srv is a fixture)

UA = {
    "samsung": "Mozilla/5.0 (SMART-TV; LINUX; Tizen 6.5) AppleWebKit/537.36 (KHTML, like Gecko) 85.0.4183.93/6.5 TV Safari/537.36",
    "lg": "Mozilla/5.0 (Web0S; Linux/SmartTV) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/87.0.4280.88 Safari/537.36 WebAppManager",
    "firetv": "Mozilla/5.0 (Linux; Android 9; AFTMM Build/PS7633) AppleWebKit/537.36 (KHTML, like Gecko) Silk/112.3.1 like Chrome/112.0.5615.213 Safari/537.36",
    "sony": "Mozilla/5.0 (Linux; Android 10; BRAVIA 4K VH2) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "googletv": "Mozilla/5.0 (Linux; Android 12; Chromecast) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36 CrKey/1.56",
    "iphone": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1",
    "ipad": "Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
    "android_phone": "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36",
    "android_tablet": "Mozilla/5.0 (Linux; Android 14; SM-X710) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "windows": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 Edg/131.0",
    "mac": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
    "pi": "Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "linux": "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
}


def test_what_kind_of_screen():
    expect = {"samsung": ("tv", "Samsung TV"), "lg": ("tv", "LG TV"), "firetv": ("tv", "Fire TV"),
              "sony": ("tv", "Sony TV"), "googletv": ("tv", "Google TV"), "iphone": ("phone", "iPhone"),
              "ipad": ("tablet", "iPad"), "android_phone": ("phone", "Phone"), "android_tablet": ("tablet", "Tablet"),
              "windows": ("computer", "Windows PC"), "mac": ("computer", "Mac"), "pi": ("computer", "Raspberry Pi"),
              "linux": ("computer", "Linux PC")}
    for key, (kind, name) in expect.items():
        assert (device_kind(UA[key]), guess_name(UA[key])) == (kind, name), key
    assert device_kind("") == "computer"


def test_the_panel_and_the_server_agree_on_what_a_tv_is():
    """compat.js decides data-tv in the browser, remote.py the kind of the device: the same browsers."""
    js = (ROOT / "dash" / "compat.js").read_text()
    pattern = re.search(r"var TV = /(.+)/i;", js).group(1)
    for key, ua in UA.items():
        assert bool(re.search(pattern, ua, re.IGNORECASE)) == (device_kind(ua) == "tv"), key


# ---------------------------------------------------------------- the store
@pytest.fixture
def store(tmp_path):
    now = [1000.0]
    s = RemoteStore(tmp_path / "remote.json", clock=lambda: now[0])
    s.now = now
    return s


def test_a_screen_asks_and_is_allowed_view_only(store):
    ask, secret = store.ask("Samsung TV", "tv", "192.168.1.40")
    assert re.fullmatch(r"\d{4}", ask["code"])
    assert [(a["name"], a["code"], a["ip"]) for a in store.asks()] == [("Samsung TV", ask["code"], "192.168.1.40")]
    assert secret not in (store.path).read_text()                       # only its hash is kept
    assert store.ask_state(secret)[0]["state"] == "waiting"
    assert store.ask_state("made-up")[0]["state"] == "gone"
    assert store.answer(ask["id"], allow=True, buttons=False)
    assert store.asks() == []
    state, token = store.ask_state(secret)
    assert state == {"state": "paired", "name": "Samsung TV", "buttons": False} and token
    device = store.device_for(token)
    assert device["kind"] == "tv" and device["buttons"] is False
    assert store.ask_state(secret)[0]["state"] == "gone"                # used once
    assert [(d["name"], d["kind"], d["buttons"]) for d in store.devices()] == [("Samsung TV", "tv", False)]
    assert store.set_buttons(device["id"], True) and store.devices()[0]["buttons"] is True
    assert not store.set_buttons("nobody", True)


def test_refused_expired_one_per_address_and_at_most_five(store):
    ask, secret = store.ask("TV", "tv", "192.168.1.40")
    assert store.answer(ask["id"], allow=False)
    assert store.ask_state(secret)[0]["state"] == "refused"
    assert not store.answer(ask["id"], allow=True)                      # answered already
    # the same address again: the old request goes
    first, s1 = store.ask("TV", "tv", "192.168.1.40")
    second, s2 = store.ask("TV", "tv", "192.168.1.40")
    assert store.ask_state(s1)[0]["state"] == "gone" and store.ask_state(s2)[0]["state"] == "waiting"
    for i in range(4):
        store.ask("Screen", "computer", f"192.168.1.{50 + i}")
    with pytest.raises(PairError) as err:
        store.ask("Screen", "computer", "192.168.1.99")
    assert err.value.code == 429
    assert len({a["code"] for a in store.asks()}) == 5                 # every code different
    store.now[0] += remote.ASK_TTL_S + 1
    assert store.asks() == [] and store.ask_state(s2)[0]["state"] == "gone"
    assert not store.answer(second["id"], allow=True)
    store.ask("Screen", "computer", "192.168.1.99")                     # room again


def test_a_tv_paired_with_a_code_starts_view_only(store):
    tv, _ = store.pair(store.start_pairing(), "TV", "tv")
    tablet, _ = store.pair(store.start_pairing(), "Tablet", "tablet")
    assert (tv["buttons"], tablet["buttons"]) == (False, True)
    # a device paired by an older version: buttons as before
    data = json.loads(store.path.read_text())
    del data["devices"][1]["buttons"], data["devices"][1]["kind"]
    store.path.write_text(json.dumps(data))
    assert [(d["kind"], d["buttons"]) for d in store.devices()] == [("tv", False), ("screen", True)]


# ---------------------------------------------------------------- the listener
def post(s, path, headers=None, body=None, origin=True):
    h = {"Content-Type": "application/json", **(headers or {})}
    if origin:
        h["Origin"] = f"http://127.0.0.1:{s.port}"
    return call(s, "POST", path, h, json.dumps(body or {}))


def test_ask_then_allowed_by_the_pc(srv):  # noqa: F811
    s, store, kb, _ = srv
    tv = {"User-Agent": UA["samsung"]}
    assert post(s, "/dash/ask", tv, origin=False)[0] == 403               # only from the page itself
    st, h, body = post(s, "/dash/ask", tv)
    d = json.loads(body)
    assert st == 200 and d["kind"] == "tv" and d["name"] == "Samsung TV" and re.fullmatch(r"\d{4}", d["code"])
    assert "HttpOnly" in h["set-cookie"] and "Max-Age=300" in h["set-cookie"]
    asking = {"Cookie": cookie_of(h), **tv}
    st, _, body = post(s, "/dash/ask/check", asking)
    assert st == 200 and json.loads(body)["state"] == "waiting"
    assert call(s, "GET", "/dash/whoami", asking)[0] == 401              # asking is not paired
    assert store.answer(store.asks()[0]["id"], allow=True, buttons=False)

    conn = __import__("http.client").client.HTTPConnection("127.0.0.1", s.port, timeout=3)
    conn.request("POST", "/dash/ask/check", "{}", {"Host": f"127.0.0.1:{s.port}", "Origin": f"http://127.0.0.1:{s.port}",
                                                   "Content-Type": "application/json", **asking})
    r = conn.getresponse()
    state = json.loads(r.read())
    cookies = [v for k, v in r.getheaders() if k.lower() == "set-cookie"]
    conn.close()
    assert state == {"state": "paired", "name": "Samsung TV", "buttons": False}
    key = next(c for c in cookies if c.startswith("scr_key="))
    assert any(c.startswith("scr_ask=;") and "Max-Age=0" in c for c in cookies)
    c = {"Cookie": key.split(";", 1)[0]}
    st, _, body = call(s, "GET", "/dash/whoami", c)
    assert json.loads(body) == {"name": "Samsung TV", "kind": "tv", "buttons": False}
    origin = {**c, "Origin": f"http://127.0.0.1:{s.port}"}
    st, _, body = call(s, "POST", "/key/gear", origin)
    assert st == 403 and "only shows" in json.loads(body)["error"]       # view only
    time.sleep(0.2)
    assert kb.log == []
    store.set_buttons(store.devices()[0]["id"], True)
    assert call(s, "POST", "/key/gear", origin)[0] == 200


def test_paired_with_a_code_from_a_tv(srv):  # noqa: F811
    s, store, _, _ = srv
    st, h, _ = call(s, "POST", "/dash/pair", {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{s.port}",
                                               "User-Agent": UA["lg"]},
                    json.dumps({"pin": store.start_pairing(), "name": "Living room"}))
    assert st == 200
    st, _, body = call(s, "GET", "/dash/whoami", {"Cookie": cookie_of(h)})
    assert json.loads(body) == {"name": "Living room", "kind": "tv", "buttons": False}


def test_starters_for_another_computer(srv):  # noqa: F811
    s, _, _, _ = srv
    st, h, body = call(s, "GET", "/dash/start/linux")                   # no key needed: only the address
    assert st == 200 and 'filename="sc-cockpit-panel.sh"' in h["content-disposition"]
    assert f'URL="http://127.0.0.1:{s.port}/dash/"' in body.decode()
    st, h, body = call(s, "GET", "/dash/start/windows")
    assert st == 200 and h["content-disposition"].endswith('"sc-cockpit-panel.cmd"') and b"\r\n" in body
    assert b"--user-data-dir" in body and b"--kiosk" not in body          # Edge kiosk would forget the key
    assert call(s, "GET", "/dash/start/mac")[0] == 200
    assert call(s, "GET", "/dash/start/amiga")[0] == 404
    assert call(s, "GET", "/dash/start/linux", host="evil.example")[0] == 403
    for public in ("/dash/compat.js", "/dash/pair.css"):
        assert call(s, "GET", public)[0] == 200, public


def test_starters_only_hold_a_plain_address():
    name, body, _ = starters.starter("linux", "192.168.1.23:8768")
    assert name == "sc-cockpit-panel.sh" and b"http://192.168.1.23:8768/dash/" in body
    assert starters.starter("mac", "[fe80::1]:8768")[1].count(b"http://[fe80::1]:8768/dash/") >= 2
    for bad in ("", "a b", 'x"; rm -rf ~', "host$(id)", "x\ny", "x%y"):
        with pytest.raises(starters.StarterError):
            starters.starter("linux", bad)
    with pytest.raises(starters.StarterError):
        starters.starter("dos", "192.168.1.23")
    win = starters.starter("windows", "pc.local:8768")[1].decode()
    assert "\n" not in win.replace("\r\n", "") and "pc.local:8768" in win


# ---------------------------------------------------------------- the setup window answers
def test_setup_window_answers_a_screen(tmp_path):
    import threading

    from bridge import setup
    from test_setup import call as scall

    project = tmp_path / "project"
    project.mkdir()
    (project / "config.example.yaml").write_text((ROOT / "config.example.yaml").read_text())
    (project / "config.yaml").write_text((ROOT / "config.example.yaml").read_text())
    s = setup.Setup(cfg_path=project / "config.yaml", project=project, home=tmp_path, proc=tmp_path / "noproc")
    store = s.remote_store()
    ask, secret = store.ask("Samsung TV", "tv", "192.168.1.40")
    srv = setup.Server(s, 0, ROOT / "dash")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        tok = {"X-Setup-Token": srv.token}
        code, _, body = scall(srv, "/api/status")
        assert [a["code"] for a in json.loads(body)["remote"]["asks"]] == [ask["code"]]
        assert scall(srv, "/api/remote/answer", {"id": ask["id"], "allow": True})[0] == 403      # no token
        code, _, body = scall(srv, "/api/remote/answer", {"id": ask["id"], "allow": True, "buttons": True}, tok)
        assert code == 200 and "with buttons" in json.loads(body)["message"]
        state, token = store.ask_state(secret)
        assert state["buttons"] is True
        dev = store.devices()[0]
        code, _, _ = scall(srv, "/api/remote/buttons", {"id": dev["id"], "on": False}, tok)
        assert code == 200 and store.devices()[0]["buttons"] is False
        assert scall(srv, "/api/remote/answer", {"id": ask["id"], "allow": True}, tok)[0] == 400   # answered
        assert scall(srv, "/api/remote/buttons", {"id": "nobody", "on": True}, tok)[0] == 400
    finally:
        srv.shutdown()
        srv.server_close()


# ---------------------------------------------------------------- the panel files run on older TVs
PANEL_JS = ("dash.js", "model.js", "i18n.js", "pair.js", "panel.js", "modules.js", "edit.js",
            *sorted(f.name for f in (ROOT / "dash").glob("mod-*.js")))
TOO_NEW = {
    "optional chaining ?.": re.compile(r"\?\.(?!\d)"),
    "?? (nullish)": re.compile(r"\?\?"),
    "catch without (e)": re.compile(r"catch\s*\{"),
    "logical assignment": re.compile(r"(\|\||&&)="),
    "private field": re.compile(r"(^|[\s(.;])#[A-Za-z_]\w*"),
    "numeric separator": re.compile(r"\d_\d"),
    ".at()": re.compile(r"\.at\("),
    "replaceAll": re.compile(r"\.replaceAll\("),
    "structuredClone": re.compile(r"structuredClone"),
    "Object.hasOwn": re.compile(r"Object\.hasOwn\b"),
    "findLast": re.compile(r"\.findLast(Index)?\("),
    "Array flat": re.compile(r"\.flat(Map)?\("),
    "Object.fromEntries": re.compile(r"Object\.fromEntries"),
    "static block": re.compile(r"static\s*\{"),
}


def strip_comments_and_strings(js: str) -> str:
    js = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
    js = re.sub(r"(?m)(^|[^:\\])//.*$", r"\1", js)
    return re.sub(r"\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'", '""', js)


def test_the_panel_script_runs_on_tvs_from_2020():
    """Chromium 69 (Samsung 2020, LG webOS 5): nothing newer than ES2017 plus what compat.js fills in."""
    for name in PANEL_JS:
        code = strip_comments_and_strings((ROOT / "dash" / name).read_text(encoding="utf-8"))
        found = [what for what, rx in TOO_NEW.items() if rx.search(code)]
        assert found == [], f"{name}: {found}"
    compat = (ROOT / "dash" / "compat.js").read_text()
    assert "=>" not in strip_comments_and_strings(compat) and not re.search(r"\b(let|const|class)\s", compat)
    for page in ("index.html", "pair.html"):
        html = (ROOT / "dash" / page).read_text()
        scripts = re.findall(r'<script src="([^"]+)"', html)
        assert scripts[0] == "compat.js", page                            # first, so it can always speak


def test_the_panel_style_has_a_plain_value_before_each_newer_one():
    """dash.css, pair.css and the modules' styles: every clamp()/min()/max()/container unit comes after a
    plain value of the same property in the same rule, so a TV from 2020 keeps a sensible size; no
    :is()/:has()/inset."""
    for name in ("dash.css", "pair.css", "edit.css", *sorted(f.name for f in (ROOT / "dash").glob("mod-*.css"))):
        css = re.sub(r"/\*.*?\*/", "", (ROOT / "dash" / name).read_text(), flags=re.S)
        # inside @container only browsers that know container queries look: no plain value needed there
        css = re.sub(r"@container[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", css)
        assert not re.search(r":is\(|:has\(|:where\(|\binset\s*:", css), name
        for rule in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            selector, body = rule
            if selector.strip().startswith("@") or "--gap" in body:
                continue
            seen = set()
            for decl in body.split(";"):
                if ":" not in decl:
                    continue
                prop, value = (x.strip() for x in decl.split(":", 1))
                newer = re.search(r"\b(clamp|min|max|color-mix)\(|\d(cqi|cqh|cqw|cqb|cqmin|cqmax)\b", value)
                if newer:
                    assert prop in seen, f"{name}: {selector.strip()[:60]} {{ {prop}: {value[:50]} }} has no plain value first"
                seen.add(prop)
