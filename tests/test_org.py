"""The plugin org: your org and rank as you fill them in (it replaced the plugin rsi on 28-12-2026)."""
import logging

from bridge import config, plugins, settings


def test_your_org_goes_to_the_panel_and_companion_as_you_filled_it_in(cfg, caplog):
    from pluginhost import make

    caplog.set_level(logging.INFO, logger="bridge.org")
    cfg["plugins"]["org"] = True
    cfg["org"] = {"sid": " ABC ", "org_name": "Acme Hauling", "rank": "Pilot"}
    published = []
    made, _ = make(cfg, "org", published=published)
    org = made[0]
    org.start()
    assert caplog.records[-1].getMessage() == ("OR01 OK - your org: SID, name and rank filled in, given to the panel "
                                               "and Companion")
    assert "ABC" not in caplog.text and "Acme" not in caplog.text and "Pilot" not in caplog.text   # never the values
    org.tick(1.0)
    org.tick(2.0)                                                   # once
    assert [v for v, _ in published] == [{"sc_org": "ABC", "sc_org_name": "Acme Hauling", "sc_org_rank": "Pilot"}]
    assert org.status() == {"org": {"filled": ["SID", "name", "rank"], "empty": []}}


def test_an_empty_field_is_a_fail_with_its_name(cfg, caplog):
    from pluginhost import make

    caplog.set_level(logging.INFO, logger="bridge.org")
    cfg["plugins"]["org"] = True
    cfg["org"] = {"sid": "ABC", "org_name": "", "rank": ""}
    made, _ = make(cfg, "org", published=[])
    made[0].start()
    assert caplog.records[-1].getMessage() == ("OR01 FAIL - your org: SID filled in, name and rank empty (setup window, "
                                               "Your org)")
    cfg["org"] = {}
    made, _ = make(cfg, "org", published=[])
    made[0].start()
    assert caplog.records[-1].getMessage().startswith("OR01 FAIL - your org: nothing filled in")


def test_it_is_off_by_default_and_its_settings_are_on_its_card():
    assert plugins.on(config.DEFAULTS, plugins.known()["org"]) is False
    assert "rsi" not in plugins.known() and not plugins.known()["org"].outbound
    assert settings.plugin_settings()["org"] == [("org", "sid"), ("org", "org_name"), ("org", "rank")]
    internal, _ = config.to_internal({"plugins": {"org": {"enabled": True, "sid": "ABC", "rank": "Pilot"}}})
    assert internal["plugins"]["org"] is True and internal["org"] == {"sid": "ABC", "rank": "Pilot"}
    # a config.yaml that still has the plugin rsi: its switch stays in the file, the bridge goes on without it
    merged = config.deep_merge(config.DEFAULTS, config.to_internal({"plugins": {"rsi": {"enabled": True}}})[0])
    assert merged["plugins"]["rsi"] is True and "rsi" not in plugins.known()
