"""Death recap: the cause from the last moments, going down / dying / respawning, Game.log notices."""
import datetime as dt
import json

from bridge.gamefiles import GameLog
from bridge.plugins.processors.blackbox.recap import DeathWatch, vital


def foot(health, **kw):
    v = {"sc_seated": 0, "sc_breathable": 1, "sc_helmet": 1, "sc_o2": 100, "sc_suit_temp": 36.6,
         "sc_rad_level": 0, "sc_drugs_level": 0, "sc_hunger": 80, "sc_thirst": 80, "sc_location": "Lorville"}
    v.update(kw)
    frame = {"actor": {"vitals": {"health": {"max": 100.0, **({"current": health} if health else {})}}}}
    return v, frame


def run(steps, dw=None, start=0.0, dt=0.5):
    """steps: list of (seconds, health, values); returns the DeathWatch and the recaps it gave."""
    dw = dw or DeathWatch()
    out = []
    t = start
    for secs, health, kw in steps:
        for _ in range(max(1, int(secs / dt))):
            v, f = foot(health, **kw)
            r = dw.feed(t, v, f)
            if r:
                out.append(json.loads(json.dumps(r)))
            t += dt
    return dw, out


def test_vital_reads_a_missing_zero():
    assert vital({"actor": {"vitals": {"health": {"max": 100.0}}}}, "health") == 0.0
    assert vital({"actor": {"vitals": {"health": {"current": 55.0, "max": 100.0}}}}, "health") == 55.0
    assert vital({"actor": {"vitals": {}}}, "health") is None


def test_suffocated_without_a_helmet():
    dw, out = run([(5, 100, {}), (3, 100, {"sc_helmet": 0}), (5, 100, {"sc_helmet": 0, "sc_breathable": 0}),
                   (8, 40, {"sc_helmet": 0, "sc_breathable": 0}), (1, 0, {"sc_helmet": 0, "sc_breathable": 0})])
    assert len(out) == 1
    r = out[0]
    assert r["kind"] == "down" and r["cause"] == "Suffocated" and "helmet" in r["detail"]
    texts = [e["text"] for e in r["timeline"]]
    assert "Helmet off" in texts and "No breathable air" in texts and "Health below 50" in texts
    assert r["where"] == "Lorville" and r["vehicle"] == ""


def test_suit_out_of_oxygen():
    _dw, out = run([(5, 100, {}), (5, 90, {"sc_breathable": 0, "sc_o2": 0}), (1, 0, {"sc_breathable": 0, "sc_o2": 0})])
    assert out[0]["cause"] == "Suffocated" and "oxygen" in out[0]["detail"]


def test_other_causes_on_foot():
    cases = [
        ({"sc_rad_level": 2, "sc_radiation": 0.8}, "Radiation poisoning"),
        ({"sc_drugs_level": 2, "sc_drugs": 160}, "Drug overdose"),
        ({"sc_suit_temp": 31.5}, "Hypothermia"),
        ({"sc_suit_temp": 42.5}, "Heatstroke"),
        ({"sc_thirst": 0}, "Dehydration"),
        ({"sc_hunger": 0}, "Starvation"),
    ]
    for kw, cause in cases:
        _dw, out = run([(5, 100, {}), (5, 60, kw), (1, 0, kw)])
        assert out and out[0]["cause"] == cause, (kw, out)


def test_sudden_and_slow_damage():
    _dw, out = run([(5, 100, {}), (1, 0, {})])
    assert out[0]["cause"] == "Sudden heavy damage"
    steps = [(2, h, {}) for h in (100, 80, 60, 40, 20, 10)] + [(1, 0, {})]
    _dw, out = run(steps)
    assert out[0]["cause"] == "Health ran out"


def test_ship_destroyed_and_crash():
    seat = {"sc_seated": 1, "sc_ship": "AEGS_Vulture", "sc_ship_name": "AEGS_Vulture"}
    dw = DeathWatch()
    t = 0.0
    for i in range(40):
        hit = 1 if i % 4 == 0 and i > 10 else 0
        v, f = foot(100, **seat, sc_hull_pct=max(0, 100 - i * 3), sc_hit=hit, sc_hit_hull=hit, sc_speed=120)
        dw.feed(t, v, f)
        t += 0.5
    v, f = foot(0, **seat, sc_hull_pct=0, sc_speed=120)
    r = dw.feed(t, v, f)
    assert r["cause"] == "Your ship was destroyed" and "under fire" in r["detail"] and r["vehicle"] == "AEGS_Vulture"
    assert any(k == "Hits" for k, _v in r["stats"])

    crash = [(5, 100, {**seat, "sc_speed": 180}), (1, 100, {**seat, "sc_speed": 2}), (0.5, 0, {**seat, "sc_speed": 0})]
    _dw, out = run(crash)
    assert out[0]["cause"] == "Crash" and "180 m/s" in out[0]["detail"]


def test_down_then_dead_then_respawn(tmp_path):
    deaths = tmp_path / "deaths.jsonl"
    dw = DeathWatch(deaths)
    _dw, out = run([(5, 100, {}), (1, 0, {})], dw=dw)
    assert out[-1]["kind"] == "down" and dw.state == "down"
    v, f = foot(0)
    f["events"] = {"events": [{"type": "GAME_EVENT_TYPE_ACTOR_DEAD"}]}
    r = dw.feed(20.0, v, f)
    assert r["kind"] == "dead" and any(e["text"].startswith("Died") for e in r["timeline"])
    assert dw.feed(20.5, v, f) is None                        # nothing new
    r = dw.respawned(40.0, "Orison General")
    assert r["after"] == "Respawned at Orison General" and dw.state == "alive"
    lines = [json.loads(x) for x in deaths.read_text().splitlines()]
    assert [x["kind"] for x in lines] == ["down", "dead", "dead"]


def test_revived():
    dw, out = run([(5, 100, {}), (2, 0, {}), (1, 30, {})])
    assert out[0]["kind"] == "down" and out[-1]["after"] == "Revived" and dw.state == "alive"
    assert dw.respawned(99.0) is None                         # alive: a spawn is no respawn


def test_incapacitated_notice_and_game_log(tmp_path):
    dw = DeathWatch()
    run([(5, 100, {})], dw=dw)
    assert dw.notice(5.0, "Medical Bed") is None
    r = dw.notice(5.5, "Incapacitated")
    assert r["kind"] == "down" and r["timeline"][-1]["text"] == "Incapacitated"
    assert r["cause"] == "Unknown cause"                      # health was still fine: no guessing
    seen = []
    path = tmp_path / "Game.log"
    path.write_text('<2026-11-17T21:55:44.136Z> [Notice] <SHUDEvent_OnNotification> Added notification '
                    '"Incapacitated: While incapacitated, ask others..." [108] to queue.\n', encoding="utf-8")
    GameLog(path, notify=lambda when, title: seen.append((round(when), title))).poll()
    stamp = dt.datetime(2026, 11, 17, 21, 55, 44, 136000, tzinfo=dt.timezone.utc).timestamp()
    assert seen == [(round(stamp), "Incapacitated")]


def test_shot_down_while_the_hit_lamp_stays_lit():
    # as on 03-12-2026: the last new hit 25 s before, the HIT lamp flashing ever since, the power plant out
    seat = {"sc_seated": 1, "sc_ship": "CNOU_Mustang_Alpha", "sc_ship_name": "CNOU_Mustang_Alpha", "sc_speed": 60}
    steps = [(10, 100, {**seat, "sc_hit_lamp": 0, "sc_pwr_main": 1}),
             (0.5, 100, {**seat, "sc_hit": 1, "sc_hit_lamp": 2, "sc_pwr_main": 1}),
             (18, 100, {**seat, "sc_hit": 0, "sc_hit_lamp": 2, "sc_pwr_main": 1}),
             (7, 100, {**seat, "sc_hit_lamp": 2, "sc_pwr_main": 0}),
             (0.5, 0, {**seat, "sc_hit_lamp": 2, "sc_pwr_main": 0})]
    _dw, out = run(steps)
    r = out[0]
    assert r["cause"] == "Killed in combat" and "power went out 7 s before" in r["detail"]
    assert ["HIT lamp", "lit at the end"] in r["stats"]
    assert any(e["text"] == "Power off" for e in r["timeline"])


def test_power_off_without_hits_is_mentioned():
    seat = {"sc_seated": 1, "sc_ship": "X", "sc_ship_name": "X", "sc_speed": 0}
    _dw, out = run([(5, 100, {**seat, "sc_pwr_main": 1}), (4, 100, {**seat, "sc_pwr_main": 0}),
                    (0.5, 0, {**seat, "sc_pwr_main": 0})])
    assert out[0]["cause"] == "Died in your ship" and "power went out 4 s before" in out[0]["detail"]


def test_the_menu_and_loading_are_no_death():
    """5.0 keeps sending frames in the menu and while loading (game.state FRONT_END / LOADING), at first still
    with the character, then without: no recap (24-12-2026, two false 'Suffocated' at start and back to menu)."""
    dw = DeathWatch()
    t = 0.0
    alive = {"sc_health": 95, "sc_o2": 100, "sc_breathable": 1, "sc_location": "Lorville"}
    in_game = {"actor": {"vitals": {"health": {"current": 95.0, "max": 95.0}}}, "game": {"state": "GAME_STATE_IN_GAME"}}
    menu_with_actor = {"actor": {"vitals": {"health": {"max": 95.0}}}, "game": {"state": "GAME_STATE_FRONT_END"}}
    out = []
    for frame, values, n in ((in_game, alive, 20), (menu_with_actor, {**alive, "sc_health": 0}, 3),
                             ({"game": {"state": "GAME_STATE_FRONT_END"}}, {"sc_health": 0, "sc_o2": 0}, 2),
                             ({"game": {"state": "GAME_STATE_LOADING"}}, {"sc_health": 0, "sc_o2": 0}, 20),
                             ({"game": {"state": "GAME_STATE_FRONT_END", "game_mode": "SC_Frontend"}}, {"sc_health": 0}, 40),
                             (in_game, alive, 10)):
        for _ in range(n):
            r = dw.feed(t, values, frame)
            if r:
                out.append(r)
            t += 0.25
    assert out == [] and dw.state == "alive"
    # 4.x has no game.state: a frame without the character is no death either
    dw3, out3 = run([(5, 100, {})])
    assert dw3.feed(10.0, {"sc_health": 0, "sc_o2": 0}, {"header": {"sequence": 1}}) is None and dw3.state == "alive"
    # in the game a real 0 still counts
    dw2, out2 = run([(5, 100, {}), (1, 0, {})])
    assert out2[-1]["kind"] == "down"
