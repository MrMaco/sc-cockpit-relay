"""The settings the setup window shows and changes: bridge/settings.py."""
from bridge import config, settings


def test_every_setting_of_the_window_is_a_real_setting_with_help():
    for path in settings.editable():
        node = config.DEFAULTS
        for part in path:
            assert isinstance(node, dict) and part in node, path
            node = node[part]
        one = settings.one(config.DEFAULTS, path)
        assert one["help"] or path[0] == "pages", path     # every line explains itself; a page is only a number
        assert one["label"] and not one["changed"]


def test_the_window_never_offers_secrets_or_your_handle():
    paths = {".".join(p) for p in settings.editable()}
    assert not {"telemetry.passphrase", "identity.handle", "channel"} & paths


def test_describe_puts_the_core_advanced_and_plugins_apart():
    d = settings.describe(config.DEFAULTS)
    assert set(d["core"]) == {"telemetry", "keys", "dash"}
    assert [g["id"] for g in d["advanced"]] == list(config.ADVANCED)
    assert {"companion", "remote", "sticks", "models"} <= set(d["plugins"])
    assert any(it["path"].startswith("pages.") for it in d["plugins"]["companion"])
    # each setting says where it is in config.yaml, in the new layout
    files = {it["path"]: it["file"] for g in d["advanced"] for it in g["settings"]}
    assert files["thresholds.landing_speed"] == "advanced.warnings.landing_speed"
    assert {it["path"]: it["file"] for it in d["plugins"]["companion"]}["companion.host"] == "plugins.companion.host"


def test_coerce_checks_each_kind():
    assert settings.coerce("keys.tap_ms", "45") == 45
    assert settings.coerce("thresholds.pulse_ms", "600") == 600
    assert settings.coerce("thresholds.landing_speed", "12,5") == 12.5
    assert settings.coerce("thresholds.qt_travel_speed", "") is None
    assert settings.coerce("joystick.enabled", False) is False
    assert settings.coerce("shields.faces", " front , back ") == ["front", "back"]
    assert settings.coerce("log.level", "DEBUG") == "DEBUG"
    for path, raw in (("keys.tap_ms", "4.5"), ("keys.tap_ms", "x"), ("joystick.enabled", "yes"),
                      ("log.level", "LOUD"), ("shields.faces", ""), ("telemetry.address", "here")):
        try:
            settings.coerce(path, raw)
        except ValueError:
            continue
        raise AssertionError((path, raw))
