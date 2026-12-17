"""Tablet screens for old tablets and phones (dash/lite.html): iPad 2 on iOS 9, Android 4."""
import copy
import json
import re
from pathlib import Path

from bridge import config, dash
from bridge.keyboard import load_razer
from bridge.plugins.links.remote.server import RemoteServer, RemoteStore

from test_input import make_runner
from test_remote import call, cookie_of, pair
from test_screens import strip_comments_and_strings

ROOT = Path(__file__).resolve().parent.parent
DASH = ROOT / "dash"
ACTIONS = load_razer(copy.deepcopy(config.DEFAULTS))


def layout_of(tmp_path, text: str) -> dict:
    p = tmp_path / "dashboard.yaml"
    p.write_text(text)
    return dash.load_layout(p, ACTIONS)


VIEWS = """
views:
  vehicle:
    groups:
      - title: Flight
        only: ship
        buttons:
          - {action: gear, label: Gear, state: sc_gear, lit: [1, 2]}
      - title: Quantum
        buttons: [quantum_spool]
"""


# ---------------------------------------------------------------- tablets: in dashboard.yaml
def test_default_tablet_screens_from_the_real_dashboard_yaml():
    layout = dash.load_layout(ROOT / "dashboard.yaml", ACTIONS)
    assert layout["problems"] == []
    tabs = {t["id"]: t for t in layout["tablets"]}
    assert list(tabs) == ["flight", "ship", "foot", "emotes"]
    first = tabs["flight"]["rows"][0]
    assert first["kind"] == "readouts" and first["items"][0] == {"id": "speed", **dash.READOUTS["speed"]}
    flight = tabs["flight"]["rows"][1]
    assert flight["kind"] == "buttons" and flight["title"] == "Flight" and flight["only"] == "ship"
    gear = next(b for b in flight["buttons"] if b["action"] == "gear")
    assert gear["lit"] == [1, 2] and gear["label"] == "Gear" and "hold_ms" in gear
    en = json.loads((DASH / "lang-en.json").read_text(encoding="utf-8"))
    for t in layout["tablets"]:
        assert en[f"tablet.{t['id']}"] == t["title"]                    # translated while unchanged
    for item in dash.READOUTS.values():
        assert item["key"] in en, item


def test_tablet_rows_of_every_kind(tmp_path):
    layout = layout_of(tmp_path, VIEWS + """
tablets:
  mine:
    title: Mine
    rows:
      - {readouts: [speed, hull, nope], title: Numbers}
      - group: vehicle/flight
      - view: vehicle
      - buttons: [{action: lights, label: Lights, state: sc_lights}, {action: not_an_action}]
        title: Own
        style: keys
      - group: vehicle/Nothing
      - something: else
  empty:
    rows: []
""")
    rows = layout["tablets"][0]["rows"]
    assert [r["kind"] for r in rows] == ["readouts", "buttons", "buttons", "buttons", "buttons"]
    assert [i["id"] for i in rows[0]["items"]] == ["speed", "hull"] and rows[0]["title"] == "Numbers"
    assert rows[1]["title"] == "Flight"                                 # the group title, any case
    assert [r["title"] for r in rows[2:4]] == ["Flight", "Quantum"]      # a whole view: each group
    assert rows[4] == {"kind": "buttons", "title": "Own", "style": "keys", "buttons": rows[4]["buttons"]}
    assert [b["action"] for b in rows[4]["buttons"]] == ["lights"]
    problems = " | ".join(layout["problems"])
    for bit in ("unknown readout 'nope'", "not_an_action", "no group 'vehicle/Nothing'",
                "needs readouts, group, view or buttons"):
        assert bit in problems, bit
    assert [t["id"] for t in layout["tablets"]] == ["mine"]             # a screen without rows is left out
    assert "lights" in dash.layout_actions(layout) and "gear" in dash.layout_actions(layout)


def test_without_tablets_the_defaults(tmp_path):
    layout = layout_of(tmp_path, VIEWS)
    assert layout["problems"] == []                     # groups your own views lack are left out quietly
    assert [t["id"] for t in layout["tablets"]] == ["flight", "ship", "foot"]     # emotes: nothing left
    flight = layout["tablets"][0]["rows"]
    assert [r.get("title") for r in flight[1:]] == ["Flight", "Quantum"]


def test_state_for_a_page_without_eventsource():
    hub = dash.DashHub()
    hub.publish({"sc_speed": 12, "sc_gear": 1})
    first = dash.state_reply(hub, "")
    assert first["full"] and first["values"] == {"sc_speed": 12, "sc_gear": 1}
    hub.publish({"sc_speed": 14})
    nxt = dash.state_reply(hub, f"since={first['seq']}")
    assert not nxt["full"] and nxt["values"] == {"sc_speed": 14} and nxt["seq"] > first["seq"]
    assert dash.state_reply(hub, f"since={nxt['seq']}")["values"] == {}
    assert dash.state_reply(hub, "since=999999")["full"]               # the bridge started again
    assert dash.state_reply(hub, "since=x")["full"]


# ---------------------------------------------------------------- on another screen
TABLET_LAYOUT = {"views": [], "screens": [], "problems": [],
                 "tablets": [{"id": "t", "title": "T", "rows": [{"kind": "buttons", "title": "",
                                                                  "buttons": [{"action": "gear"}]}]}]}


def test_other_screen_gets_the_tablet_page_and_its_buttons(cfg, tmp_path):
    cfg["remote"].update({"enabled": True, "host": "127.0.0.1", "port": 0})
    runner, _, _ = make_runner()
    hub = dash.DashHub()
    hub.publish({"sc_speed": 12})
    store = RemoteStore(tmp_path / "remote.json")
    s = RemoteServer(cfg, hub, lambda: TABLET_LAYOUT, runner, store)
    s.start()
    try:
        assert call(s, "GET", "/dash/lite.html")[1]["location"] == "/dash/pair.html"      # not paired yet
        _, h, _ = pair(s, store)
        c = {"Cookie": cookie_of(h)}
        assert call(s, "GET", "/dash/lite.html", c)[0] == 200
        st, _, body = call(s, "GET", "/dash/state", c)
        assert st == 200 and json.loads(body)["values"]["sc_speed"] == 12
        assert call(s, "GET", "/dash/state", {})[0] == 401
        # a button only on a tablet screen may be pressed too
        here = f"http://127.0.0.1:{s.port}"
        assert call(s, "POST", "/key/gear", {**c, "Origin": here})[0] == 200
        # iOS 9 may leave out Origin: then the page's address (Referer) counts
        assert call(s, "POST", "/key/gear", {**c, "Referer": f"{here}/dash/lite.html"})[0] == 200
        assert call(s, "POST", "/key/gear", {**c, "Referer": "http://evil.example/x"})[0] == 403
        assert call(s, "POST", "/key/gear", {**c, "Origin": "http://evil.example",
                                             "Referer": f"{here}/dash/lite.html"})[0] == 403
    finally:
        hub.close()
        s.stop()


# ---------------------------------------------------------------- what an old browser can run
TOO_NEW_FOR_ES5 = {
    "arrow function": re.compile(r"=>"),
    "let/const/class": re.compile(r"\b(let|const|class)\s"),
    "template literal": re.compile(r"`"),
    "async/await": re.compile(r"\b(async|await)\b"),
    "fetch": re.compile(r"\bfetch\("),
    "Promise": re.compile(r"\bPromise\b"),
    "URLSearchParams": re.compile(r"\bURLSearchParams\b"),
    "Intl": re.compile(r"\bIntl\."),
    "spread": re.compile(r"\.\.\.[A-Za-z_$]"),
    "for of": re.compile(r"\bfor\s*\([^;)]*\bof\b"),
    "classList (Android 4)": re.compile(r"\.classList\b"),
    "newer Array/Object/String": re.compile(r"\.(includes|padStart|find|findIndex|entries|assign)\("),
    "replaceChildren/append": re.compile(r"\.(replaceChildren|append|prepend)\("),
}


def test_lite_and_pair_scripts_are_plain_es5():
    """lite.js, pair.js and compat.js must run in Safari 9 (iPad 2, iOS 9.3.5)."""
    for name in ("lite.js", "pair.js", "compat.js"):
        code = strip_comments_and_strings((DASH / name).read_text(encoding="utf-8"))
        found = [what for what, rx in TOO_NEW_FOR_ES5.items() if rx.search(code)]
        if name == "compat.js":          # it fills in replaceChildren and tests for the rest by name
            found = [f for f in found if f not in ("replaceChildren/append", "newer Array/Object/String",
                                                    "Promise", "Intl")]
        assert found == [], f"{name}: {found}"


def test_lite_style_is_for_old_webkit():
    css = re.sub(r"/\*.*?\*/", "", (DASH / "lite.css").read_text(), flags=re.S)
    assert not re.search(r"display:\s*grid|\bvar\(--|--[a-z]+\s*:|\b(clamp|min|max)\(|(^|[;{\s])gap\s*:|:is\(|:has\(|"
                         r"\binset\s*:|@container|backdrop-filter", css)
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if re.search(r"display:\s*flex", body):
            assert "display: -webkit-flex" in body, selector.strip()   # older WebKit only knows the prefix
        for prop in ("flex-wrap", "flex-direction", "align-items", "justify-content"):
            if re.search(rf"(^|[;\s]){prop}\s*:", body):
                assert f"-webkit-{prop}" in body, (selector.strip(), prop)


def test_lite_page_and_the_way_there():
    html = (DASH / "lite.html").read_text()
    assert re.findall(r'<script src="([^"]+)"', html) == ["lite.js"]
    assert 'name="apple-mobile-web-app-capable"' in html and "user-scalable=no" in html
    assert (DASH / "icon-180.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    pair_html = (DASH / "pair.html").read_text()
    assert 'data-page="pair"' in pair_html                                 # compat.js leaves it alone
    compat = (DASH / "compat.js").read_text()
    assert 'location.replace("lite.html"' in compat                         # too old for the panel: here
    lite = (DASH / "lite.js").read_text()
    for path in ('"whoami"', '"layout"', '"stream"', '"state?since="', '"../key/"', '"pair.html"'):
        assert path in lite, path
