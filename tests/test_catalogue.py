"""bridge/plugins/catalogue.py: the data kinds plugins hand each other (offers and wants)."""
import copy

from bridge import plugins
from bridge.plugins import catalogue
from bridge.plugins.catalogue import Bus, Kind

KINDS = {
    "org.main": Kind("org.main", 1, ("name", "sid", "rank"), "personal", "your main org"),
    "party.member": Kind("party.member", 1, ("handle",), "others", "someone in your party"),
    "log.mission": Kind("log.mission", 1, ("time", "kind", "text", "mission"), "game", "a contract"),
}


class P:
    """A plugin as the bus sees one."""
    def __init__(self, name, kind="processor", offers=None, wants=None):
        self.name, self.kind = name, kind
        self.offers, self.wants = offers or {}, wants or {}
        self.got = []

    def on_data(self, kind, records, source):
        self.got.append((kind, records, source))


def bus(cfg, *ps):
    b = Bus(cfg, KINDS)
    b.attach(ps)
    return b


def test_records_go_to_the_plugins_that_want_them_with_only_the_listed_fields():
    rsi = P("rsi", "source", offers={"org.main": 1})
    account = P("account", wants={"org.main": 1})
    other = P("other")
    b = bus({}, rsi, account, other)
    b.offer("rsi", "org.main", [{"name": "Test Org", "sid": "TEST", "rank": "Member", "balance": 12345}])
    assert account.got == [("org.main", [{"name": "Test Org", "sid": "TEST", "rank": "Member"}], "rsi")]
    assert other.got == [] and rsi.got == []
    assert b.ask("org.main") == [{"name": "Test Org", "sid": "TEST", "rank": "Member"}]
    b.offer("rsi", "org.main", {"sid": "ONE"})                 # one record, as a mapping
    assert account.got[-1][1] == [{"sid": "ONE"}]


def test_a_kind_not_in_the_catalogue_or_not_declared_goes_nowhere():
    rsi = P("rsi", "source", offers={"org.main": 1})
    account = P("account", wants={"org.main": 1, "fleet.ship": 1})
    b = bus({}, rsi, account)
    b.offer("rsi", "fleet.ship", [{"name": "Galaxy"}])         # not listed: not there
    b.offer("account", "org.main", [{"sid": "X"}])            # account does not offer it
    assert account.got == [] and b.ask("org.main") == [] and b.ask("fleet.ship") == []


def test_the_order_you_set_counts_and_an_empty_source_falls_through():
    rsi = P("rsi", "source", offers={"org.main": 1})
    scb = P("scbridge", "source", offers={"org.main": 1})
    account = P("account", wants={"org.main": 1})
    b = bus({"data_order": {"org.main": ["scbridge", "rsi"]}}, rsi, scb, account)
    assert b.order("org.main") == ["scbridge", "rsi"]
    b.offer("rsi", "org.main", [{"sid": "RSI"}])               # nothing from scbridge yet: rsi counts
    assert account.got[-1] == ("org.main", [{"sid": "RSI"}], "rsi")
    b.offer("scbridge", "org.main", [{"sid": "SCB"}])          # the first in the order has records now
    assert account.got[-1] == ("org.main", [{"sid": "SCB"}], "scbridge") and b.source_of("org.main") == "scbridge"
    n = len(account.got)
    b.offer("rsi", "org.main", [{"sid": "RSI2"}])              # rsi does not count while scbridge has some
    assert len(account.got) == n and b.ask("org.main") == [{"sid": "SCB"}]
    b.offer("scbridge", "org.main", [])                        # scbridge empty: the next one with records
    assert account.got[-1] == ("org.main", [{"sid": "RSI2"}], "rsi")
    b.offer("rsi", "org.main", [])
    assert account.got[-1] == ("org.main", [], "rsi") and b.ask("org.main") == []
    assert bus({}, rsi, scb).order("org.main") == ["rsi", "scbridge"]       # no data_order: the plugins' order


def test_a_link_gets_only_what_you_share_and_never_other_players():
    src = P("rsi", "source", offers={"org.main": 1, "party.member": 1})
    discord = P("discord", "link", wants={"org.main": 1, "party.member": 1})
    b = bus({}, src, discord)
    b.offer("rsi", "org.main", [{"sid": "X"}])
    assert discord.got == []                                   # not shared: off
    cfg = {"plugins": {"discord": {"share": ["org.main", "party.member"]}}}
    b = bus(cfg, src, discord)
    b.offer("rsi", "org.main", [{"sid": "X"}])
    b.offer("rsi", "party.member", [{"handle": "someone"}])
    assert discord.got == [("org.main", [{"sid": "X"}], "rsi")]          # others never go to a link
    assert catalogue.shared({"discord": {"share": ["org.main"]}}, "discord") == {"org.main"}


def test_a_want_of_another_version_does_not_link():
    rsi = P("rsi", "source", offers={"org.main": 1})
    old = P("account", wants={"org.main": 2})
    b = bus({}, rsi, old)
    b.offer("rsi", "org.main", [{"sid": "X"}])
    assert old.got == []


def test_what_was_offered_before_the_plugins_were_attached_arrives_after():
    b = Bus({}, KINDS)
    b.offer("rsi", "org.main", [{"sid": "EARLY"}])
    account = P("account", wants={"org.main": 1})
    b.attach([P("rsi", "source", offers={"org.main": 1}), account])
    assert account.got == [("org.main", [{"sid": "EARLY"}], "rsi")]


def test_an_error_in_a_plugin_stays_there():
    class Bad(P):
        def on_data(self, kind, records, source):
            raise RuntimeError("boom")
    rsi = P("rsi", "source", offers={"org.main": 1})
    good = P("good", wants={"org.main": 1})
    b = bus({}, rsi, Bad("bad", wants={"org.main": 1}), good)
    b.offer("rsi", "org.main", [{"sid": "X"}])
    assert good.got and good.got[0][1] == [{"sid": "X"}]


def test_the_plugins_declare_only_kinds_in_the_catalogue():
    """A typo in offers or wants would link nothing without a word; every name must be in the catalogue."""
    for name, cls in plugins.known().items():
        for kind, version in {**cls.offers, **cls.wants}.items():
            assert kind in catalogue.KINDS, f"{name}: {kind} is not in the catalogue"
            assert version == catalogue.KINDS[kind].version, f"{name}: {kind} version {version}"
    for k in catalogue.KINDS.values():
        assert k.cls in catalogue.CLASSES and k.fields and k.about


def test_missing_wants_say_what_to_switch_on(cfg):
    classes = plugins.known()
    cfg = copy.deepcopy(cfg)
    cfg["plugins"]["gamelog"] = False
    lost = catalogue.missing(classes, cfg, plugins.on)
    assert {"plugin": "missions", "kind": "log.mission", "could": ["gamelog"]} in lost
    assert {"plugin": "blackbox", "kind": "log.notification", "could": ["gamelog"]} in lost
    cfg["plugins"]["gamelog"] = True
    assert catalogue.missing(classes, cfg, plugins.on) == []
    row = catalogue.links(classes, cfg, plugins.on)["log.mission"]
    assert [o["plugin"] for o in row["offered"]] == ["gamelog"] and "missions" in [w["plugin"] for w in row["wanted"]]


def test_game_log_reaches_missions_and_the_recap_through_the_bus(cfg):
    """gamelog offers, missions and blackbox want: wired as the bridge does it (tests/pluginhost.py)."""
    from pluginhost import make

    made, _ = make(cfg, "gamelog", "missions", "blackbox")
    by = {p.name: p for p in made}
    seen = []
    by["missions"].mission_note = lambda when, kind, text, mission, now: seen.append((when, kind, text, mission))
    by["blackbox"].notification = lambda when, title, now: seen.append(("note", when, title))
    by["gamelog"].on_note(5.0, "Contract Accepted", "Deliver Boxes", "m1")
    by["gamelog"].on_notification(6.0, "Incapacitated")
    assert seen == [(5.0, "Contract Accepted", "Deliver Boxes", "m1"), ("note", 6.0, "Incapacitated")]
