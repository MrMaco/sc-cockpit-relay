"""Plugin missions: what the contract you took can still give you in blueprints."""
import time

import pytest

from bridge.plugins.processors.missions import owned as blueprints
from bridge.plugins.processors.missions import Reward

DATA = {
    "contracts": [
        {"id": "c1", "title": "Claim #[Claim Number]: [Ship] Salvage Rights", "faction": "Adagio Holdings",
         "raw": "Claim #~mission(ClaimNumber): ~mission(Ship) Salvage Rights",
         "blueprints": [{"pool": "P1", "chance": 0.5}]},
        {"id": "c2", "title": "Intercept Vanduul Fleet", "raw": "Intercept Vanduul Fleet", "faction": "UEE Navy",
         "blueprints": [{"pool": "P2", "chance": 1.0}], "alt": ["Stop Vanduul Attack"]},
        {"id": "c3", "title": "Deliver Boxes", "raw": "Deliver Boxes", "faction": "Covalex", "blueprints": []},
    ],
    "pools": {"P1": [["BP_A", 1.0], ["BP_B", 1.0], ["BP_C", 2.0]], "P2": [["BP_D", 1.0]]},
    "blueprints": {"BP_A": {"name": "Corbel Helmet"}, "BP_B": {"name": "Corbel Core"}, "BP_C": {"name": "Arclight"},
                   "BP_D": {"name": "Skarnov “Raider Camo” Rifle"}, "BP_S": {"name": "Behring P4-AR"}},
    "defaults": ["BP_S"],
}


@pytest.fixture
def plugin(cfg, tmp_path):
    from pluginhost import make

    published = []
    made, _ = make(cfg, "missions", published=published)
    p = made[0]
    p._next_files = float("inf")                 # no files of the project: the test gives its own
    p.reward = Reward(DATA)
    p.store = blueprints.Store(tmp_path / "blueprints.json")
    p.store.data["got"]["Corbel Helmet"] = {"t": "2026-11-22T15:54:46Z", "from": ""}
    p.out = published
    return p


def last(p):
    out = {}
    for values, _ in p.out:
        out.update(values)
    return out


def step(p):
    p._next = 0
    p.tick(time.monotonic())
    return last(p)


def test_a_contract_you_accept_shows_what_it_can_still_give(plugin):
    v = step(plugin)
    assert v["sc_mission"] == "" and v["sc_bp_owned"] == 2 and v["sc_missions_open"] == 0   # Corbel Helmet + the start
    plugin.mission_note(1.0, "Contract Accepted", "Claim #15719: Origin 890 Jump Salvage Rights", "m1", 0.0)
    v = step(plugin)
    assert v["sc_mission"] == "Claim #15719: Origin 890 Jump Salvage Rights" and v["sc_mission_known"] == 1
    assert (v["sc_mission_giver"], v["sc_mission_bp_all"], v["sc_mission_bp_new"]) == ("Adagio Holdings", 3, 2)
    assert v["sc_mission_bp_chance"] == 38                  # 0.5 × (1 + 2) / 4: Corbel Helmet is yours
    assert v["sc_mission_bp_names"] == "Corbel Core, Arclight" and v["sc_missions_open"] == 1

    plugin.mission_note(2.0, "Contract Accepted", "Stop Vanduul Attack", "m2", 0.0)     # a step's own title
    v = step(plugin)
    assert v["sc_mission"] == "Stop Vanduul Attack" and v["sc_mission_bp_new"] == 1 and v["sc_mission_bp_chance"] == 100
    assert v["sc_missions_open"] == 2 and v["sc_missions_bp_new"] == 3

    plugin.mission_note(3.0, "Contract Complete", "Stop Vanduul Attack", "m2", 0.0)
    plugin.mission_note(3.5, "Received Blueprint", 'Skarnov "Raider Camo" Rifle', "", 0.0)
    v = step(plugin)
    assert v["sc_mission"].startswith("Claim #15719") and v["sc_bp_last"] == 'Skarnov "Raider Camo" Rifle'
    assert v["sc_bp_owned"] == 3 and v["sc_bp_session"] == 1 and v["sc_missions_bp_new"] == 2

    plugin.mission_note(4.0, "Mission Ended", "MISSION_STATE_ABANDONED", "m1", 0.0)
    v = step(plugin)
    assert v["sc_mission"] == "" and v["sc_missions_open"] == 0 and v["sc_mission_bp_all"] == 0


def test_unknown_titles_a_new_game_and_the_tracked_contract(plugin):
    plugin.mission_note(1.0, "Contract Accepted", "A Call to Arms", "m1", 0.0)
    v = step(plugin)
    assert v["sc_mission"] == "A Call to Arms" and v["sc_mission_known"] == 0 and v["sc_mission_bp_all"] == 0
    plugin.mission_note(2.0, "Log Start", "", "", 0.0)                # the game started again
    v = step(plugin)
    assert v["sc_mission"] == "" and v["sc_missions_open"] == 0
    with plugin.host.lock:
        plugin.host.engine.last["sc_contract_title"] = "Intercept Vanduul Fleet"     # 5.0: the tracked one
    v = step(plugin)
    assert v["sc_mission"] == "Intercept Vanduul Fleet" and v["sc_mission_bp_new"] == 1
    plugin.store.tick("BP_D", True)
    plugin.dirty = True
    assert step(plugin)["sc_mission_bp_new"] == 0
    assert plugin.status()["missions"]["open"] == 0


def test_only_changes_go_out(plugin):
    step(plugin)
    n = len(plugin.out)
    step(plugin)
    assert len(plugin.out) == n                                        # nothing new: nothing sent
    plugin.mission_note(1.0, "Contract Accepted", "Deliver Boxes", "m1", 0.0)
    step(plugin)
    sent = plugin.out[-1][0]
    assert sent["sc_mission"] == "Deliver Boxes" and "sc_bp_owned" not in sent


def test_the_panel_searches_blueprints_and_missions(plugin):
    """GET /dash/missions: blueprints you miss with your best chance first, missions with the most new ones."""
    import json as _json

    from bridge.plugins.processors.missions import search

    code, a = plugin.dash_get("missions", "")
    assert code == 200 and a["ready"] and a["show"] == "blueprints"
    assert [r["name"] for r in a["results"]] == ['Skarnov “Raider Camo” Rifle', "Arclight", "Corbel Core"]
    rifle = a["results"][0]
    assert rifle["best"] == 1.0 and rifle["missions"][0]["title"] == "Intercept Vanduul Fleet"
    assert a["results"][1]["best"] == 0.25                  # 0.5 × 2 / 4
    a = plugin.dash_get("missions", "q=corbel&list=all")[1]
    assert [(r["name"], r["owned"]) for r in a["results"]] == [("Corbel Core", False), ("Corbel Helmet", True)]
    a = plugin.dash_get("missions", "q=raider+camo")[1]        # quotes and case do not matter
    assert [r["name"] for r in a["results"]] == ['Skarnov “Raider Camo” Rifle']
    a = plugin.dash_get("missions", "show=missions")[1]
    assert [(r["title"], r["new"], r["all"]) for r in a["results"]] == [
        ("Claim #[Claim Number]: [Ship] Salvage Rights", 2, 3), ("Intercept Vanduul Fleet", 1, 1)]
    assert a["results"][0]["names"] == "Corbel Core, Arclight"
    a = plugin.dash_get("missions", "show=missions&q=arclight")[1]          # a mission by a blueprint it gives
    assert [r["title"] for r in a["results"]] == ["Claim #[Claim Number]: [Ship] Salvage Rights"]
    assert plugin.dash_get("missions", "rows=1")[1]["total"] == 3
    pages = [plugin.dash_get("missions", f"rows=1&page={n}")[1] for n in range(3)]     # one per page
    assert [(a["page"], a["pages"], a["rows"], a["results"][0]["name"]) for a in pages] == [
        (0, 3, 1, 'Skarnov “Raider Camo” Rifle'), (1, 3, 1, "Arclight"), (2, 3, 1, "Corbel Core")]
    assert plugin.dash_get("missions", "rows=1&page=9")[1]["page"] == 2              # past the last: the last
    assert plugin.dash_get("missions", "rows=2&page=x")[1]["page"] == 0
    assert plugin.dash_get("missions", "kind=armor")[1]["total"] == 0     # no kinds in this data
    assert search.fold("Hyūn “X”") == "hyun x"
    _json.dumps(plugin.dash_get("missions", "detail=full")[1])
    one = plugin.dash_get("missions", "bp=" + rifle["id"])[1]              # one blueprint: the block "blueprint"
    assert one["found"] and one["owned"] is False and one["missions"][0]["title"] == "Intercept Vanduul Fleet"
    assert plugin.dash_get("missions", "bp=BP_CRAFT_nothing")[1]["found"] is False
    plugin.reward = None
    assert plugin.dash_get("missions", "")[1]["ready"] is False


def test_the_panel_search_knows_your_reputation(plugin, tmp_path):
    """can=now: only missions your standing lets you take; every mission line says can / need and how much."""
    from bridge.plugins.processors.missions import rep

    key = "Fac|Scope"
    ladder = [["Neutral", 0], ["Contractor", 2200]]
    data = {**DATA, "reps": {key: {"faction": "UEE Navy", "scope": "Scope", "ladder": ladder}},
            "contracts": [dict(DATA["contracts"][0]),
                          {**DATA["contracts"][1], "need": key, "min": {"name": "Contractor", "rep": 2200}}]}
    plugin.reward = Reward(data)
    plugin._index = (None, None)
    a = plugin.dash_get("missions", "show=missions")[1]
    assert [(r["title"], r["state"]) for r in a["results"]] == [
        ("Claim #[Claim Number]: [Ship] Salvage Rights", "can"), ("Intercept Vanduul Fleet", "unknown")]
    plugin.reps = rep.RepStore(tmp_path / "reputation.json")
    plugin.reps.set(key, 1000, "2026-12-17T10:00:00Z")
    plugin.reps_t = 1.0
    a = plugin.dash_get("missions", "show=missions")[1]
    navy = a["results"][1]
    assert (navy["state"], navy["need"], navy["more"]) == ("need", "Contractor", 1200)
    a = plugin.dash_get("missions", "show=missions&can=now")[1]
    assert [r["title"] for r in a["results"]] == ["Claim #[Claim Number]: [Ship] Salvage Rights"]
    a = plugin.dash_get("missions", "can=now")[1]                 # the rifle only comes from the navy mission
    assert "Skarnov “Raider Camo” Rifle" not in [r["name"] for r in a["results"]]
    # a contract completed this session counts (the title pays 1200 with that faction)
    data["contracts"][1]["rep"] = [{"key": key, "amount": 1200}]
    plugin.reward = Reward(data)
    plugin._index = (None, None)
    plugin.mission_note(1797530000.0, "Contract Complete", "Intercept Vanduul Fleet", "", 0.0)
    a = plugin.dash_get("missions", "show=missions&can=now")[1]
    assert "Intercept Vanduul Fleet" in [r["title"] for r in a["results"]]


def test_what_you_search_goes_to_every_panel(plugin):
    """share=1: the search (its words and switches, not rows or detail) goes to every panel, not to
    Companion, so a search typed on the phone shows on another screen; the answer says it as sent."""
    from bridge.plugins.processors.missions import share_text

    panel = []
    plugin.host.to_panel = panel.append
    a = plugin.dash_get("missions", "q=++corbel+%20helmet&show=missions&list=all&rows=8&share=1")[1]
    assert panel == [{"sc_missions_search": "q=corbel+helmet&show=missions&list=all"}]
    assert a["shared"] == panel[-1]["sc_missions_search"] and a["show"] == "missions"
    plugin.dash_get("missions", "q=corbel")                                     # a screen that follows
    assert len(panel) == 1 and "shared" not in plugin.dash_get("missions", "")[1]
    assert share_text({"q": "", "show": "blueprints"}) == "show=blueprints" and share_text({}) == ""
    plugin.dash_get("missions", "q=corbel&rows=1&page=1&share=1")             # a page turned: it goes along
    assert panel[-1] == {"sc_missions_search": "q=corbel&page=1"}


def test_this_sessions_contracts_from_game_log(tmp_path):
    """The missions window's tab "This session": the contracts of the channel's Game.log, open or how they
    ended, with the contracts of the game data their title fits and the blueprints they gave."""
    import types

    from bridge.plugins.processors.missions.window import Window

    live = tmp_path / "LIVE"
    live.mkdir()
    note = '<{t}.100Z> [Notice] <SHUDEvent_OnNotification> Added notification "{k}: {x}: " [7] to queue. New queue size: 1, MissionId: [{m}], ObjectiveId: [] [Team_x]'
    ended = '<{t}.200Z> [Notice] <MissionEnded> Received MissionEnded push message for: mission_id {m} - mission_state {s} [Team_x]'
    lines = ["<2026-12-18T09:00:00.000Z> Log started on Fri Dec 18 09:00:00 2026",
             note.format(t="2026-12-18T09:01:00", k="Contract Accepted", x=" Claim #15719: Origin 890 Jump Salvage Rights", m="aaaa-1"),
             note.format(t="2026-12-18T09:02:00", k="Contract Accepted", x=" Intercept Vanduul Fleet", m="bbbb-2"),
             note.format(t="2026-12-18T09:02:30", k="Contract Accepted", x=" Intercept Vanduul Fleet", m="bbbb-2"),
             ended.format(t="2026-12-18T09:20:00", m="bbbb-2", s="MISSION_STATE_COMPLETED"),
             note.format(t="2026-12-18T09:20:01", k="Contract Complete", x="Intercept Vanduul Fleet", m="bbbb-2"),
             note.format(t="2026-12-18T09:20:03", k="Received Blueprint", x="Skarnov “Raider Camo” Rifle", m="0000"),
             note.format(t="2026-12-18T09:25:00", k="Contract Accepted", x=" Deliver Boxes", m="cccc-3"),
             ended.format(t="2026-12-18T09:40:00", m="cccc-3", s="MISSION_STATE_FAILED"),
             ended.format(t="2026-12-18T09:41:00", m="dddd-4", s="MISSION_STATE_COMPLETED"),     # not yours
             note.format(t="2026-12-18T09:45:00", k="Contract Abandoned", x="Unknown Thing", m="eeee-5")]
    (live / "Game.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    setup = types.SimpleNamespace(project=tmp_path, kb_channel=lambda c: "LIVE", cfg=lambda: {},
                                  channels=lambda cfg: [{"name": "LIVE", "dir": live}], language=lambda: "en")
    w = Window(setup)
    w.game_data = lambda ch: DATA
    s = w.session(None)
    assert s["log"] and s["started"] == "2026-12-18T09:00:00Z"
    got = [(c["title"], c["state"], c["ids"], c["got"]) for c in s["contracts"]]
    assert got == [("Unknown Thing", "abandoned", [], []),                        # the latest first
                   ("Deliver Boxes", "failed", ["c3"], []),
                   ("Intercept Vanduul Fleet", "completed", ["c2"], ["Skarnov “Raider Camo” Rifle"]),
                   ("Claim #15719: Origin 890 Jump Salvage Rights", "open", ["c1"], [])]
    assert s["blueprints"] == [["2026-12-18T09:20:03Z", "Skarnov “Raider Camo” Rifle"]]
    assert w.session(None) is s                                                  # read once until it changes
    assert Window(types.SimpleNamespace(project=tmp_path, kb_channel=lambda c: "LIVE", cfg=lambda: {},
                                        channels=lambda cfg: [{"name": "LIVE", "dir": tmp_path / "none"}],
                                        language=lambda: "en")).session(None)["log"] is False


ITEMS = {"contracts": [
    {"id": "s1", "title": "Ship In Distress", "raw": "Ship In Distress", "faction": "Recco Battaglia", "blueprints": [],
     "items": [{"name": "Falston Jumpsuit", "kind": "Clothing", "amount": 1},
               {"name": "Kruger Wolf", "kind": "NOITEM Vehicle", "amount": 1}]},
    {"id": "s2", "title": "Ship In Distress", "raw": "Ship In Distress", "faction": "Recco Battaglia", "blueprints": [],
     "items": []},
    {"id": "t1", "title": "Tricky Ambush", "raw": "Tricky Ambush", "blueprints": [],
     "items": [{"name": "MG Scrip", "kind": "Currency", "amount": 2}]},
    {"id": "y1", "title": "Yellow: Protect [objects]", "raw": "Yellow: Protect ~mission(objects) and Escort Them",
     "blueprints": [], "items": [{"name": "MG Scrip", "kind": "Currency", "amount": 3}]},
    {"id": "y2", "title": "Yellow: Protect [objects]", "raw": "Yellow: Protect ~mission(objects) and Escort Them",
     "blueprints": [], "items": [{"name": "MG Scrip", "kind": "Currency", "amount": 2}]},
    {"id": "w1", "title": "Snow Snipe", "raw": "Snow Snipe", "blueprints": [],
     "items": [{"name": "1× Zenith / 20× Zenith Battery", "kind": "one of", "amount": 1}]},
]}


def test_the_items_tab_says_what_your_contracts_gave(tmp_path, caplog):
    """The missions window's tab Items: per item what the contracts in your logs gave (the rules of the inventory
    page's From your contracts) and what is on your lots; MS01 in setup.log."""
    import logging
    import types

    from bridge.plugins.processors.missions import items
    from bridge.plugins.processors.missions.window import Window
    from bridge.plugins.processors.stock import store as stock

    assert items.rewards(ITEMS) == ({"Falston Jumpsuit": "Clothing", "MG Scrip": "Currency"}, 4)  # no ship, no group
    live = tmp_path / "LIVE"
    live.mkdir()
    note = ('<{t}.100Z> [Notice] <SHUDEvent_OnNotification> Added notification "Contract Complete: {x}: " [7] to '
            'queue. New queue size: 1, MissionId: [aaaa], ObjectiveId: [] [Team_x]')
    done = [("2026-12-18T09:00:00", "Ship In Distress"), ("2026-12-18T10:00:00", "Ship In Distress"),
            ("2026-12-18T11:00:00", "Tricky Ambush"), ("2026-12-18T12:00:00", "Tricky Ambush"),
            ("2026-12-18T13:00:00", "Yellow: Protect Data and Escort Them"), ("2026-12-18T14:00:00", "Snow Snipe")]
    (live / "Game.log").write_text("\n".join(note.format(t=t, x=x) for t, x in done) + "\n", encoding="utf-8")
    cfg = {"plugins": {}}
    setup = types.SimpleNamespace(project=tmp_path, kb_channel=lambda c: "LIVE", cfg=lambda: cfg,
                                  channels=lambda c: [{"name": "LIVE", "dir": live}], language=lambda: "en")
    w = Window(setup)
    w.game_data = lambda ch: ITEMS
    stock.StockStore(stock.store_path(tmp_path, "LIVE")).add({"kind": "item", "what": "MG Scrip", "amount": 10})
    caplog.set_level(logging.INFO, logger="bridge.missions")
    got = w.items(None)
    # Ship In Distress gives the jumpsuit the first time only; Yellow has two rewards (not counted); Snow Snipe a group
    assert got["got"] == {"Falston Jumpsuit": {"amount": 1, "times": 1}, "MG Scrip": {"amount": 4, "times": 2}}
    assert got["held"] == {"MG Scrip": 10.0} and got["completed"] == 6 and got["since"] == "2026-12-18T09:00:00Z"
    assert caplog.records[-1].getMessage() == (
        "MS01 OK - items tab (LIVE): 2 items from 4 contracts; your logs: 6 completed, 3 gave 2 of these items "
        "(+4 MG Scrip, +1 Falston Jumpsuit); on your lots: 1 of them")
    cfg["plugins"] = {"stock": {"enabled": False}}
    assert w.items(None)["held"] is None and caplog.records[-1].getMessage().endswith("inventory page off")
    w.game_data = lambda ch: None
    assert w.items(None) == {"channel": "LIVE", "exists": False}
    assert caplog.records[-1].getMessage() == "MS01 FAIL - items tab (LIVE): no missions.json; read the game files"
    assert w.get("items", {})["exists"] is False
