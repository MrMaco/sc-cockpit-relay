"""The own dashboard: passing values on, serving files, only the own page may send buttons."""
import http.client
import json
import threading
import time

import pytest

from bridge import config, dash
from bridge.keyboard import load_razer

from conftest import ROOT
from test_input import make_runner


# ---------------------------------------------------------------- DashHub
def test_hub_gives_only_changes():
    hub = dash.DashHub()
    hub.publish({"sc_speed": 10, "sc_gear": 1})
    seq, values = hub.snapshot()
    assert values == {"sc_speed": 10, "sc_gear": 1}
    hub.publish({"sc_speed": 10, "sc_gear": 0})          # speed equal: no change
    seq2, diff = hub.changes(seq, 0.01)
    assert diff == {"sc_gear": 0} and seq2 > seq
    assert hub.changes(seq2, 0.01) == (seq2, {})          # nothing new after the timeout


def test_hub_once_repeats_equal_values():
    hub = dash.DashHub()
    hub.publish({"sc_op_mode": "missile"})
    seq, _ = hub.snapshot()
    hub.publish({"sc_op_mode": "missile"}, once=True)
    assert hub.changes(seq, 0.01)[1] == {"sc_op_mode": "missile"}


def test_hub_wakes_waiting_viewer():
    hub = dash.DashHub()
    got = []
    t = threading.Thread(target=lambda: got.append(hub.changes(0, 2.0)[1]))
    t.start()
    time.sleep(0.05)
    hub.publish({"sc_lights": 1})
    t.join(1.0)
    assert got == [{"sc_lights": 1}]


def test_stream_sends_full_then_diffs():
    hub = dash.DashHub()
    hub.publish({"sc_speed": 1})
    out = []

    def write(data):
        out.append(data.decode())
        if len(out) == 1:
            hub.publish({"sc_speed": 2})
        elif len(out) == 2:
            hub.close()

    dash.stream(hub, write, max_hz=100, keepalive_s=0.5, build="abc")
    assert out[0].startswith("event: full\n")
    full = json.loads(out[0].split("data: ", 1)[1])
    assert full["values"] == {"sc_speed": 1} and full["build"] == "abc"
    assert out[1].startswith("event: diff\n")
    assert json.loads(out[1].split("data: ", 1)[1])["values"] == {"sc_speed": 2}


# ---------------------------------------------------------------- files
def test_static_files_only_flat_known_names(tmp_path):
    (tmp_path / "index.html").write_text("<p>hoi</p>")
    (tmp_path / "secret.yaml").write_text("x: 1")
    assert dash.static_file("", tmp_path) == (b"<p>hoi</p>", "text/html; charset=utf-8")
    assert dash.static_file("secret.yaml", tmp_path) is None          # unknown extension
    assert dash.static_file("../config.yaml", tmp_path) is None
    assert dash.static_file("sub/index.html", tmp_path) is None
    assert dash.static_file("Index.HTML", tmp_path) is None            # only lower case
    assert dash.static_file("doesnotexist.js", tmp_path) is None


def test_dash_folder_is_complete():
    for name in ("index.html", "dash.css", "dash.js", "favicon.svg",
                 "b612-400.woff2", "b612-700.woff2", "b612-mono-400.woff2", "b612-mono-700.woff2"):
        assert dash.static_file(name) is not None, name
    assert (ROOT / "dash" / "OFL-B612.txt").exists()                  # licence of the font
    html = (ROOT / "dash" / "index.html").read_text()
    assert "http://" not in html and "https://" not in html            # load nothing from outside


def test_modules_are_wired_in():
    """Every block is a module (dash/mod-<name>.js): it registers under its block name, has its place
    in the page and its script after the shared kit and modules.js and before dash.js (which mounts
    them). Its own styles (mod-<name>.css), if it has any, load after dash.css and before the themes."""
    import re

    html = (ROOT / "dash" / "index.html").read_text()
    mods = sorted((ROOT / "dash").glob("mod-*.js"))
    assert sorted(f.stem[len("mod-"):] for f in mods) == sorted(dash.BLOCKS)
    assert dash.static_file("modules.js") is not None and dash.static_file("panel.js") is not None
    assert html.index('src="panel.js"') < html.index('src="modules.js"')
    first_theme = html.index('href="theme-')
    for f in mods:
        name = f.stem[len("mod-"):]
        js = f.read_text()
        assert f'name: "{name}"' in js, name
        assert f'data-block="{name}"' in html, name
        assert html.index('src="modules.js"') < html.index(f'src="mod-{name}.js"') < html.index('src="dash.js"')
        if name not in ("power", "systems"):                            # data-sys belongs to those two
            assert not re.search(r"data-sys|dataset\.sys", js), name
        if (ROOT / "dash" / f"mod-{name}.css").exists():
            assert html.index('href="dash.css"') < html.index(f'href="mod-{name}.css"') < first_theme, name
    for f in (ROOT / "dash").glob("mod-*.css"):
        assert f.with_suffix(".js").exists(), f.name                    # no styles without their module
        assert f'href="{f.name}"' in html, f.name


def test_arranging_is_wired_in():
    """The edit mode (dash/edit.js) comes after the shell it uses, its styles after the modules' and before
    the themes; it saves through POST screens and never presses a key while arranging."""
    html = (ROOT / "dash" / "index.html").read_text()
    assert html.index('src="dash.js"') < html.index('src="edit.js"')
    assert html.index('href="mod-lamps.css"') < html.index('href="edit.css"') < html.index('href="theme-')
    for name in ("edit.js", "edit.css"):
        assert dash.static_file(name) is not None
    js = (ROOT / "dash" / "dash.js").read_text()
    assert "if (editing) return;" in js[js.index("async function sendAction"):]
    edit = (ROOT / "dash" / "edit.js").read_text()
    assert 'fetch("screens"' in edit
    # the panel window on the PC never gets typed keys: the name has a keyboard on the screen
    assert 'id="editOsk"' in edit and "document.hasFocus()" in edit


def test_the_page_holds_only_empty_blocks():
    """The modules bring their own markup: a block in index.html is an empty place to mount into."""
    import re

    html = (ROOT / "dash" / "index.html").read_text()
    places = re.findall(r'<(\w+)\b[^>]*\bdata-block="(\w+)"[^>]*>(.*?)</\1>', html, re.S)
    assert len(places) == html.count("data-block=")
    assert [name for _, name, inner in places if inner.strip()] == []


def test_build_id_changes_with_files(tmp_path):
    (tmp_path / "dash.js").write_text("a")
    first = dash.build_id(tmp_path)
    assert first == dash.build_id(tmp_path)
    (tmp_path / "dash.js").write_text("ab")
    assert dash.build_id(tmp_path) != first


def test_themes_are_complete():
    import json
    import re

    from bridge import ships

    html = (ROOT / "dash" / "index.html").read_text()
    js = (ROOT / "dash" / "dash.js").read_text()
    block = js[js.index("const THEMES = ["):js.index("];", js.index("const THEMES = ["))]
    table = re.findall(r'\["(\w+)", "[^"]+", "(\w*)", "[^"]+"\]', block)       # dash.js THEMES: id, look
    assert [t for t, _ in table] == list(dash.THEMES)                        # the same list as the bridge
    looks = {look for _, look in table} - {"", "panel"}
    makers = (ROOT / "dash" / "theme-makers.css").read_text()
    for name in ["theme-fonts.css", "theme-makers.css"] + [f"theme-{look}.css" for look in sorted(looks)]:
        assert f'href="{name}"' in html and dash.static_file(name) is not None, name
        text = (ROOT / "dash" / name).read_text()
        for font in re.findall(r'url\("([^"]+)"\)', text):
            assert dash.static_file(font) is not None, (name, font)          # every font is in dash/
        assert "http://" not in text and "https://" not in text
        for rule in re.findall(r"^[^\s/@}][^{]*\{", text, re.M):            # every top-level rule is scoped
            assert rule.startswith(("[data-look=", "[data-theme=")), (name, rule)
    for theme, look in table:
        if theme in ("overhead", "maker"):
            continue
        source = (ROOT / "dash" / "theme-glass.css").read_text() if theme == "glass" else makers
        assert f'[data-theme="{theme}"] {{' in source, theme                 # its colours
    for licence in ("OFL-IBM-Plex-Mono.txt", "OFL-IBM-Plex-Sans-Condensed.txt", "OFL-Big-Shoulders.txt",
                    "OFL-Saira.txt", "OFL-Jost.txt", "OFL-Exo-2.txt"):
        assert (ROOT / "dash" / licence).exists(), licence
    # every maker the bridge can name has a theme, and dash.js knows the same class codes
    assert set(ships.MAKER_WORDS.values()) | set(ships.MAKER_CODES.values()) <= set(dash.THEMES)
    codes = json.loads("{" + re.sub(r"(\w+):", r'"\1":', re.search(r"MAKER_CODES = \{([^}]+)\}", js).group(1)) + "}")
    assert codes == ships.MAKER_CODES


def test_the_maker_themes_are_readable():
    """Every maker theme's text (engrave, faint) and accent (ink) on its plates: at least 4.5:1 (WCAG AA)."""
    import re

    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

    css = (ROOT / "dash" / "theme-makers.css").read_text()
    seen = 0
    for m in re.finditer(r'^\[data-theme="(\w+)"\] \{(.*?)\}', css, re.DOTALL | re.MULTILINE):
        v = dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})\b", m.group(2)))
        if "panel" not in v:
            continue
        seen += 1
        for key in ("engrave", "faint", "ink"):
            hi, lo = sorted((lum(v[key]), lum(v["panel"])), reverse=True)
            assert (hi + 0.05) / (lo + 0.05) >= 4.5, (m.group(1), key, v[key], v["panel"])
    assert seen >= 22


def test_the_panel_counts_the_tools_as_the_bridge_does():
    """Mining and salvage take their segments in every SCM mode (the game's power screen, 25-12-2026; the MFD said
    02/21 free with salvage off, 01-01-2027): the panel's bar counts them as engine._powered does, so the bar and
    PW01 agree (17 against 19 before)."""
    import inspect

    from bridge import engine

    js = (ROOT / "dash" / "mod-pips.js").read_text()
    assert 'sys === "tools" ? master !== "NAV"' in js and "sc_op_mode" not in js
    assert 'on["tools"] = main and master != "NAV"' in inspect.getsource(engine.Engine._powered)


def test_a_makers_other_record_has_the_shapes_of_its_theme():
    """Every theme with "_" in its id (rsi_classic, mirai_classic, origin_2026 from bridge/makers.py THEMES;
    drake_classic by hand) has its own colours and every rule of its base theme besides the colours."""
    import re

    from bridge import makers
    from bridge.ships import MAKER_CODES, MAKER_WORDS

    css = (ROOT / "dash" / "theme-makers.css").read_text()
    variants = [t for t in dash.THEMES if "_" in t]
    assert set(makers.THEMES.values()) < set(variants) and "drake_classic" in variants
    for theme in variants:
        base = theme.split("_", 1)[0]
        assert base in dash.THEMES and f'\n[data-theme="{theme}"] {{\n' in css, theme
        rules = [line for line in css.split("\n")
                 if line.startswith(f'[data-theme="{base}"] ') and not line.startswith(f'[data-theme="{base}"] {{')]
        for rule in rules:
            assert f'[data-theme="{theme}"] ' in rule, (theme, rule)
    # drake_classic only by hand: no maker record, code or name leads to it
    assert "drake_classic" not in set(makers.THEMES.values()) | set(MAKER_CODES.values()) | set(MAKER_WORDS.values())
    assert makers.theme_of("DRAK", MAKER_CODES) == "drake"
    # the rugged look's stripes have a colour of their own only where a theme sets it (drake_classic): Drake and
    # Tumbril keep theirs (--hazard)
    rugged = (ROOT / "dash" / "theme-rugged.css").read_text()
    assert "repeating-linear-gradient(-45deg, var(--stripe, var(--hazard)) 0 7px" in rugged
    blocks = dict(re.findall(r'^\[data-theme="(\w+)"\] \{(.*?)\}', css, re.DOTALL | re.MULTILINE))
    assert [t for t, body in blocks.items() if "--stripe:" in body] == ["drake_classic"]
    assert "--hazard: #39ff3b" in blocks["drake_classic"] and "--stripe: #ff9e39" in blocks["drake_classic"]
    assert "--panel: #10240f" in blocks["drake_classic"] and "--panel: #36250f" in blocks["drake"]   # green, Drake brown


def test_layout_theme(tmp_path, cfg):
    assert dash.load_layout(ROOT / "dashboard.yaml", load_razer(cfg))["theme"] == "overhead"
    p = tmp_path / "dashboard.yaml"
    p.write_text("theme: Drake\nviews: {}\n")
    assert dash.load_layout(p, {})["theme"] == "drake"
    p.write_text("theme: pink\nviews: {}\n")
    layout = dash.load_layout(p, {})
    assert layout["theme"] == "overhead" and "theme 'pink'" in layout["problems"][0]


# ---------------------------------------------------------------- layout
def test_layout_uses_razer_actions(cfg):
    actions = load_razer(cfg)
    layout = dash.load_layout(ROOT / "dashboard.yaml", actions)
    assert layout["problems"] == []
    ids = [v["id"] for v in layout["views"]]
    assert ids == ["foot", "vehicle"]
    buttons = {b["action"]: b for v in layout["views"] for g in v["groups"] for b in g["buttons"]}
    assert buttons["gear"]["lit"] == [1, 2] and buttons["gear"]["state"] == "sc_gear"
    assert buttons["eject"]["confirm"] is True
    assert buttons["lights"]["lit"] == [1]                              # default 1
    assert all(isinstance(b["off"], bool) for b in buttons.values())


def test_layout_vehicle_view_adapts(cfg):
    layout = dash.load_layout(ROOT / "dashboard.yaml", load_razer(cfg))
    vehicle = next(v for v in layout["views"] if v["id"] == "vehicle")
    groups = {g["title"]: g for g in vehicle["groups"]}
    assert groups["Flight"]["only"] == "ship" and groups["Drive"]["only"] == "ground"
    assert "only" not in groups["Power"]                                 # shown for every vehicle
    engines = [b for b in groups["Power"]["buttons"] if b["action"] == "engines"]
    assert {b["only"]: b["label"] for b in engines} == {"ship": "Thrusters", "ground": "Engines"}
    shown = lambda kind: {b["action"] for g in vehicle["groups"] if g.get("only", kind) == kind
                          for b in g["buttons"] if b.get("only", kind) == kind}
    assert {"horn", "auto_brake", "exit", "lights"} <= shown("ground")
    assert not {"gear", "quantum_spool", "eject", "shields"} & shown("ground")
    assert {"gear", "quantum_spool", "eject", "exit"} <= shown("ship") and "horn" not in shown("ship")


def test_screens_from_dashboard_yaml(cfg):
    layout = dash.load_layout(ROOT / "dashboard.yaml", load_razer(cfg))
    screens = {s["id"]: s for s in layout["screens"]}
    assert list(screens) == ["all", "instruments", "ship", "buttons", "scan", "alerts", "missions", "details", "model"]
    assert screens["buttons"]["columns"] == [["switches"]]
    assert screens["all"]["widths"] == [1.05, 0.9, 1.5]
    assert screens["model"]["foot"] == [["figure", "gear"], ["readouts", "body", "facts"]]
    assert not any("lamps" in col for s in screens.values() for col in s.get("foot", []))   # no lamps on foot
    assert screens["all"]["foot"][0][0] == "contract" and screens["all"]["foot_widths"] == [1.1, 1, 1.5]
    foot = next(v for v in layout["views"] if v["id"] == "foot")
    emotes = next(g for g in foot["groups"] if g["title"] == "Emotes")
    assert emotes["style"] == "keys" and len(emotes["buttons"]) >= 12
    assert all(b["action"].startswith("emote_") for b in emotes["buttons"])
    used = {b for s in screens.values() for col in s["columns"] + s.get("foot", []) for b in col}
    assert used == set(dash.BLOCKS)                                     # every block is on some screen
    assert screens["all"]["columns"][0] == ["readouts", "fuel", "systems"]   # the gauges fill this column
    assert screens["all"]["columns"][1][0] == "shields" and "lamps" not in screens["all"]["columns"][1]
    assert screens["all"]["columns"][2] == ["switches", "power"]            # the power pips under the buttons
    assert screens["ship"]["columns"] == [["pips", "systems", "fuel"], ["arms", "lamps"]]   # the power distribution
    page = (ROOT / "dash" / "index.html").read_text()
    for block in dash.BLOCKS:
        assert f'data-block="{block}"' in page, block


def test_a_block_can_have_options_on_a_screen():
    problems = []
    screens = dash.load_screens({"power": {"columns": [[{"block": "pips", "orient": "vertical"}, "systems"]],
                                           "foot": [[{"block": "gear", "orient": "vertical"}]],
                                           "vehicle": [[{"block": "pips", "orient": "sideways"}],
                                                       [{"block": "pips", "size": 3}, {"orient": "vertical"}]]}},
                                problems)
    s = screens[0]
    assert s["columns"] == [["pips", "systems"]] and s["options"] == {"pips": {"orient": "vertical"}}
    assert s["foot"] == [["gear"]] and s["vehicle"] == [["pips"], ["pips"]]
    assert any("gear has no option 'orient'" in p for p in problems)
    assert any("pips orient must be one of horizontal, vertical" in p for p in problems)
    assert any("pips has no option 'size'" in p for p in problems)
    assert any("unknown block 'None'" in p for p in problems)
    assert "options" not in dash.load_screens({"x": {"columns": [["pips"]]}}, [])[0]


def test_screens_are_checked(tmp_path, cfg):
    p = tmp_path / "dashboard.yaml"
    p.write_text("views: {}\nscreens:\n"
                 "  odd: {columns: [[readouts, radar], [switches]], widths: [1]}\n"
                 "  bad: {columns: nothing}\n"
                 "  mine: {title: Mine, columns: [[contract]], vehicle: [[model, nope]]}\n")
    layout = dash.load_layout(p, load_razer(cfg))
    screens = {s["id"]: s for s in layout["screens"]}
    assert set(screens) == {"odd", "mine"}
    assert screens["odd"]["columns"] == [["readouts"], ["switches"]] and "widths" not in screens["odd"]
    assert screens["mine"]["vehicle"] == [["model"]] and screens["mine"]["title"] == "Mine"
    assert len(layout["problems"]) == 4                                 # radar, widths, bad, nope
    p.write_text("views:\n  foot:\n    groups: [{title: G, style: round, buttons: [{action: gear}]}]\n"
                 "screens:\n  x: {columns: [[contract]], foot: {widths: [2, 1], columns: [[gear], [lamps]]}}\n"
                 "  y: {columns: [[contract]], foot: {widths: [1], columns: [[gear], [lamps]]}}\n")
    layout = dash.load_layout(p, load_razer(cfg))
    s = {x["id"]: x for x in layout["screens"]}
    assert s["x"]["foot"] == [["gear"], ["lamps"]] and s["x"]["foot_widths"] == [2.0, 1.0]
    assert "foot_widths" not in s["y"] and "style" not in layout["views"][0]["groups"][0]
    assert len(layout["problems"]) == 2                                  # style round, widths of y
    p.write_text("views: {}\n")
    assert [s["id"] for s in dash.load_layout(p, load_razer(cfg))["screens"]] == list(dash.DEFAULT_SCREENS)


def test_layout_rejects_unknown_only(tmp_path, cfg):
    p = tmp_path / "dashboard.yaml"
    p.write_text("views:\n  vehicle:\n    groups:\n      - title: X\n        only: boat\n"
                 "        buttons: [{action: gear, only: plane}]\n")
    layout = dash.load_layout(p, load_razer(cfg))
    g = layout["views"][0]["groups"][0]
    assert "only" not in g and "only" not in g["buttons"][0] and len(layout["problems"]) == 2


def test_layout_catches_yaml_on_key(tmp_path, cfg):
    p = tmp_path / "dashboard.yaml"
    p.write_text("views:\n  flight:\n    groups:\n      - buttons: [{action: gear, state: sc_gear, on: [1, 2]}]\n")
    layout = dash.load_layout(p, load_razer(cfg))
    b = layout["views"][0]["groups"][0]["buttons"][0]
    assert b["lit"] == [1, 2] and True not in b and layout["problems"]


def test_layout_reports_unknown_actions(tmp_path, cfg):
    p = tmp_path / "dashboard.yaml"
    p.write_text("views:\n  flight:\n    groups:\n      - title: X\n        buttons: [gear, doesnotexist, {label: without}]\n")
    layout = dash.load_layout(p, load_razer(cfg))
    assert [b["action"] for b in layout["views"][0]["groups"][0]["buttons"]] == ["gear"]
    assert len(layout["problems"]) == 2


# ---------------------------------------------------------------- via HTTP
@pytest.fixture
def api(cfg):
    """The core's endpoints with the core's panel."""
    from pluginhost import plugin_api

    runner, kb, joy = make_runner()
    a, made = plugin_api(cfg, runner=runner)
    panel = made.dashboard
    panel.layout = lambda: {"views": [], "problems": []}
    yield a, kb, panel.hub
    panel.close()
    a.stop()


def request(a, method, path, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", a.port, timeout=2)
    conn.request(method, path, headers=headers or {})
    r = conn.getresponse()
    body = r.read()
    conn.close()
    return r.status, dict(r.getheaders()), body


def test_dash_pages_and_headers(api):
    a, _, _ = api
    status, headers, _ = request(a, "GET", "/dash")
    assert status == 301 and headers["Location"] == "/dash/"
    status, headers, body = request(a, "GET", "/dash/")
    assert status == 200 and b"dash.js" in body
    assert headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert request(a, "GET", "/dash/layout")[0] == 200
    status, _, body = request(a, "GET", "/dash/whoami")              # this PC: buttons, nothing to pair
    assert status == 200 and json.loads(body) == {"name": "this PC", "kind": "local", "buttons": True}
    assert request(a, "GET", "/dash/..%2fconfig.yaml")[0] == 404


def test_only_own_page_may_press(api):
    a, kb, _ = api
    own = f"http://127.0.0.1:{a.port}"
    assert request(a, "POST", "/key/gear", {"Origin": own})[0] == 200
    assert request(a, "POST", "/key/gear", {"Origin": f"http://localhost:{a.port}"})[0] == 200
    assert request(a, "POST", "/key/gear", {"Origin": "http://127.0.0.1:9999"})[0] == 403   # other port
    assert request(a, "POST", "/key/gear", {"Origin": "https://127.0.0.1:%d" % a.port})[0] == 403
    assert request(a, "POST", "/key/gear", {"Origin": "http://evil.example"})[0] == 403
    assert request(a, "POST", "/key/gear", {"Origin": own, "Host": "evil.example"})[0] == 403


def test_panel_hide_and_show_route(cfg, monkeypatch):
    from bridge import panel
    from pluginhost import plugin_api
    a, _ = plugin_api(cfg, "panelwin")
    started = []
    monkeypatch.setattr(panel, "spawn", started.append)        # in a scope of its own (test_panel.py)
    try:
        own = {"Origin": f"http://127.0.0.1:{a.port}"}
        assert request(a, "POST", "/panel/toggle", own)[0] == 200
        assert request(a, "POST", "/panel/hide", own)[0] == 200
        assert request(a, "POST", "/panel/explode", own)[0] == 404
        assert request(a, "POST", "/panel/toggle", {"Origin": "http://evil.example"})[0] == 403
        assert started == ["--toggle", "--hide"]
    finally:
        a.stop()
    off, _ = plugin_api(cfg)                                    # the plugin is off: the tray runs the tool itself
    try:
        status, _, body = request(off, "POST", "/panel/toggle", {"Origin": f"http://127.0.0.1:{off.port}"})
        assert status == 404 and b"off" in body and started == ["--toggle", "--hide"]
    finally:
        off.stop()


def test_stream_over_http(api):
    a, _, hub = api
    hub.publish({"sc_speed": 42})
    conn = http.client.HTTPConnection("127.0.0.1", a.port, timeout=2)
    conn.request("GET", "/dash/stream")
    r = conn.getresponse()
    assert r.status == 200 and r.getheader("Content-Type").startswith("text/event-stream")
    first = b""
    while not first.endswith(b"\n\n"):
        first += r.read(1)
    assert b"event: full" in first and b'"sc_speed":42' in first
    hub.publish({"sc_speed": 43})
    second = b""
    while not second.endswith(b"\n\n"):
        second += r.read(1)
    assert b"event: diff" in second and b'"sc_speed":43' in second
    conn.close()


def test_the_panel_is_part_of_the_core(cfg):
    """Every plugin off: the panel is there all the same, and so are the keys."""
    from pluginhost import plugin_api

    a, made = plugin_api(cfg)
    try:
        assert made == [] and request(a, "GET", "/dash/")[0] == 200
        assert request(a, "GET", "/dash/layout")[0] == 200
        assert request(a, "POST", "/key/gear")[0] == 200
        assert request(a, "POST", "/dash/explode")[0] == 404
    finally:
        made.dashboard.close()
        a.stop()


def test_config_has_dash_defaults():
    d = config.DEFAULTS["dash"]
    assert "enabled" not in d and d["layout"] == "dashboard.yaml" and d["max_hz"] > 0


def test_scan_route(cfg, monkeypatch):
    from bridge import signatures

    asked = []
    monkeypatch.setattr(signatures, "reply", lambda sigs, q, last: (asked.append(q) or {"ready": True, "value": 17080}, {}))
    from pluginhost import plugin_api

    a, made = plugin_api(cfg, "scan")
    try:
        status, _, body = request(a, "GET", "/dash/scan?value=17080&loc=Stanton2b")
        assert status == 200 and b'"value": 17080' in body and asked == [{"value": ["17080"], "loc": ["Stanton2b"]}]
    finally:
        a.stop()
        made.dashboard.close()
    b, made = plugin_api(cfg, off=("scan",))                   # the plugin is off
    try:
        status, _, body = request(b, "GET", "/dash/scan?value=1")
        assert status == 404 and b"off" in body
        assert made.dashboard.layout()["blocks_off"] == ["scan", "scan_input", "scan_result"]    # on no screen
    finally:
        b.stop()
        made.dashboard.close()


def test_the_buttons_of_a_block_on_a_screen_may_be_pressed():
    """The power distribution draws its own -, +, MIN, MAX and RESET: a panel on another screen may press them
    where the block is on a screen (a phone got 403 'not a button on the panel' before, 18-12-2026)."""
    base = {"views": [{"id": "vehicle", "groups": [{"buttons": [{"action": "gear"}]}]}], "tablets": []}
    without = dict(base, screens=[{"id": "all", "columns": [["readouts"]], "foot": [["gear"]]}])
    assert dash.layout_actions(without) == {"gear"}
    on_foot_only = dict(base, screens=[{"id": "x", "columns": [["readouts"]], "foot": [["pips"]]}])
    with_pips = dict(base, screens=[{"id": "ship", "columns": [["pips", "systems"]], "foot": [["gear"]]}])
    for layout in (with_pips, on_foot_only):
        got = dash.layout_actions(layout)
        assert {"gear", "pwr_wpn_up", "pwr_shd_max", "pwr_eng_min", "pwr_reset"} <= got
