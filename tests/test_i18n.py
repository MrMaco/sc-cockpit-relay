"""Languages: the text files (dash/lang-*.json), the keys the panel and the bridge use, and the messages."""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from bridge import config, dash
from bridge.i18n import LANGS, catalog, keys_used_in, msg, plural, render, text
from bridge.keyboard import load_razer
from bridge.plugins.processors.blackbox.recap import NOTICES, DeathWatch

ROOT = Path(__file__).resolve().parent.parent
DASH = ROOT / "dash"
PLACEHOLDER = re.compile(r"\{(\w+)(?::\d s?)?\}")


def placeholders(s: str) -> set[str]:
    return set(re.findall(r"\{(\w+)(?::\d)?s?\}", s))


def test_every_language_has_every_key_with_the_same_placeholders():
    en = catalog("en")
    assert len(en) > 300
    for lang in LANGS:
        data = json.loads((DASH / f"lang-{lang}.json").read_text(encoding="utf-8"))
        assert list(data) == list(en), lang                                   # same keys, same order
        for key, value in data.items():
            assert isinstance(value, str) and value.strip(), (lang, key)
            assert placeholders(value) == placeholders(en[key]), (lang, key)
        assert data["lang.name"] and data["text"] == "{text}"


def test_files_are_served_and_loaded_first():
    page = (DASH / "index.html").read_text(encoding="utf-8")
    assert page.index('src="i18n.js"') < page.index('src="model.js"') < page.index('src="dash.js"')
    assert dash.static_file("i18n.js") is not None
    for lang in LANGS:
        body, ctype = dash.static_file(f"lang-{lang}.json")
        assert ctype.startswith("application/json") and json.loads(body)
    js = (DASH / "i18n.js").read_text(encoding="utf-8")
    assert set(re.findall(r"\b(\w\w): \"[^\"]+\"", js.split("LOCALE")[0])) >= set(LANGS)   # LANGS in i18n.js


def test_the_page_uses_known_keys():
    en = catalog("en")
    # the page and the markup the modules bring
    page = "".join(f.read_text(encoding="utf-8") for f in [DASH / "index.html", DASH / "edit.js",
                                                            *sorted(DASH.glob("mod-*.js"))])
    keys = re.findall(r'data-i18n="([^"]+)"', page)
    keys += [k.split(":")[1] for attr in re.findall(r'data-i18n-attr="([^"]+)"', page) for k in attr.split(";")]
    assert len(keys) > 60
    assert [k for k in keys if k not in en] == []

    js = "".join(f.read_text(encoding="utf-8") for f in [DASH / "dash.js", DASH / "model.js", DASH / "panel.js",
                                                          DASH / "edit.js", *sorted(DASH.glob("mod-*.js"))])
    used = set(re.findall(r'\bt\("([a-z0-9_.]+)"', js)) | set(re.findall(r'k: "([a-z0-9_.]+)"', js))
    used |= set(re.findall(r'"((?:block|helmet|theme|recap|veh|sys|wpn|link|top|gear|foot|pips|edit)\.[a-z0-9_.]+)"', js))
    missing = [k for k in used if k not in en and f"{k}.one" not in en]
    assert missing == []
    # keys made from a name: every name that can come must have its text
    for name in dash.BLOCKS:
        assert f"block.{name}" in en or (f"block.{name}_foot" in en and f"block.{name}_vehicle" in en), name
    for sid in dash.DEFAULT_SCREENS:
        assert en[f"screen.{sid}"] == dash.DEFAULT_SCREENS[sid]["title"], sid       # translated while unchanged
    for i in range(5):
        assert f"qt.{i}" in en
    for i in range(1, 5):
        assert f"sys.qt.{i}" in en
    for role in ("pilot", "gunner", "crew"):
        assert f"role.{role}" in en
    for mode in ("missile", "salvage", "mining", "refuel", "scan"):
        assert f"opmode.{mode}" in en
    # the edit mode: where you are, and every option a block can have on a screen
    for vid in ("foot", "vehicle"):
        assert f"edit.where_{vid}" in en
    for block, opts in dash.BLOCK_OPTIONS.items():
        for key, values in opts.items():
            assert f"edit.option.{key}" in en and all(f"edit.option.{key}.{v}" in en for v in values), block


def test_nothing_hides_the_translation_function():
    js = (DASH / "dash.js").read_text(encoding="utf-8")
    assert js.count("const t = ") == 1
    assert not re.search(r"\b(let|const|var)\s+t\b\s*=|\(\s*t\s*[,)]\s*=>|\bt\s*=>", js.replace("const t = (key, p)", ""))


def test_buttons_and_groups_from_dashboard_yaml_have_their_translation():
    en = catalog("en")
    layout = dash.load_layout(ROOT / "dashboard.yaml", load_razer(copy.deepcopy(config.DEFAULTS)))
    groups = {v for k, v in en.items() if k.startswith("group.")}
    labels = {v for k, v in en.items() if k.startswith("label.")}
    for view in layout["views"]:
        for g in view["groups"]:
            assert g["title"] in groups, g["title"]
            for b in g["buttons"]:
                assert en.get(f"label.{b['action']}") == b["label"] or b["label"] in labels, (b["action"], b["label"])
    assert layout["language"] == "en"                                    # English unless you pick another


def test_language_in_dashboard_yaml_is_checked(tmp_path):
    p = tmp_path / "dashboard.yaml"
    p.write_text("language: nl\n")
    assert dash.load_layout(p, {})["language"] == "nl"
    p.write_text("language: klingon\n")
    layout = dash.load_layout(p, {})
    assert layout["language"] == "en" and any("klingon" in x for x in layout["problems"])
    p.write_text("theme: glass\n")
    assert dash.load_layout(p, {})["language"] == "en"
    p.write_text("language: auto\n")
    assert dash.load_layout(p, {})["language"] == "auto"


def test_bridge_messages_use_known_keys():
    en = catalog("en")
    used = set()
    for f in (ROOT / "bridge").rglob("*.py"):                 # the plugins too (the recap, collisions)
        used |= keys_used_in(f.read_text(encoding="utf-8"))
    used |= {f"recap.notice.{k}" for k in NOTICES.values()}
    used |= {f"recap.note.{w}_{s}" for w in ("rad", "drugs") for s in ("rising", "danger")}
    used |= {f"recap.{p}.{w}" for p in ("cause", "detail") for w in ("thirst", "hunger")}
    used |= {f"collision.kind.{k}" for k in ("bump", "collision", "crash")}
    used |= {f"recap.stat.{k}" for k in ("health", "hits", "hit_lamp", "power", "hull", "speed", "air", "helmet",
                                         "oxygen", "radiation", "drugs", "body")}
    assert len(used) > 60
    assert sorted(k for k in used if k not in en) == []


def test_render_in_each_language():
    m = msg("recap.val.hits", shield=2, hull=1, s=30)
    assert render(m) == "2 on the shields, 1 on the hull in the last 30 s"
    assert render(m, "nl") == "2 op de schilden, 1 op de romp in de laatste 30 s"
    assert render(msg("recap.detail.cold", temp=32.44)) == "Your body temperature dropped to 32.4 °C."
    assert render(msg("recap.val.rem", rem=0.01234)) == "0.0123 REM/s"
    assert text("veh.g_limit", g=6.7) == "limit 6.7 G"
    nested = msg("recap.detail.crash_hit", ship="Hyun", what=msg("collision.line", before=120, after=0))
    assert render(nested) == "Hyun hit something: 120 → 0 m/s."
    assert render(nested, "de") == "Hyun hat etwas getroffen: 120 → 0 m/s."
    assert render(msg("gear.medpen", n=1)) == "1 med pen" and render(msg("gear.medpen", n=3)) == "3 med pens"
    assert render(msg("gear.grenade", n=0), "fr") == "0 grenade"                     # French: 0 is singular
    assert (plural("fr", 0), plural("nl", 0), plural("en", 1)) == ("one", "other", "one")
    assert render(msg("no.such.key")) == "no.such.key"                                # unknown: the key itself
    assert render("plain") == "plain" and render(None) == ""


def test_recap_carries_messages_for_the_panel():
    dw = DeathWatch()
    seat = {"sc_seated": 1, "sc_ship": "GAMA_Hyun", "sc_ship_label": "Hyun", "sc_speed": 0, "sc_pwr_main": 1}
    hp = {"actor": {"vitals": {"health": {"current": 100.0, "max": 100.0}}}}
    for i in range(10):
        dw.feed(i * 0.5, seat, hp)
    dw.feed(5.0, {**seat, "sc_pwr_main": 0}, hp)
    r = dw.feed(6.0, {**seat, "sc_pwr_main": 0}, {"actor": {"vitals": {"health": {"max": 100.0}}}})
    assert r["msg"]["cause"] == {"k": "recap.cause.in_ship"}
    assert r["cause"] == "Died in your ship" and r["detail"] == render(r["msg"]["detail"])
    assert render(r["msg"]["detail"], "nl").startswith("In Hyun; de stroom viel 1 s eerder uit")
    row = next(e for e in r["timeline"] if e["m"]["k"] == "recap.note.power_off")
    assert row["text"] == "Power off"
    assert [render(k) for k, _v in r["msg"]["stats"]] == [k for k, _v in r["stats"]]
    json.dumps(r)                                                                     # goes to the panel as JSON
