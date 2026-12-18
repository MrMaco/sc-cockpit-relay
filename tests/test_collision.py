"""Collisions from the telemetry, and the black box that keeps the minute around them."""
import gzip
import json
from pathlib import Path

from bridge.plugins.processors.blackbox.blackbox import BlackBox
from bridge.plugins.processors.blackbox.collision import CollisionDetector, describe, message
from bridge.plugins.processors.blackbox.recap import DeathWatch

ROOT = Path(__file__).resolve().parent.parent


def frame(speed, g=1.0, g_max=6.7, name="AEGS_Vulture_1", qt=None, hit=False, health=None, shield=None):
    st = {"name": name, "annunciators": {"hit": "ANNUNCIATOR_STATE_MAJOR_ON" if hit else "ANNUNCIATOR_STATE_NOMINAL"},
          "flight": {"instruments": {"speed": speed, "g_meter": {"current": g, "max": g_max}}}}
    if qt:
        st["quantum_travel"] = {"state": "QUANTUM_TRAVEL_STATE_" + qt}
    if health is not None:
        st["health"] = health
    if shield is not None:
        st["shields"] = {"level": shield}
    return {"vehicle": {"state": st}}


def fly(frames, dt=0.075, start=0.0, det=None):
    det = det or CollisionDetector()
    out = []
    t = start
    for f in frames:
        ev = det.feed(f, t)
        if ev:
            out.append(ev)
        t += dt
    return out, det


def steady(speed, n=40, **kw):
    return [frame(speed, **kw) for _ in range(n)]


def test_g_spike_is_a_collision_sized_by_the_speed_lost():
    out, _ = fly(steady(120) + [frame(35, g=184)] + steady(35, 10))
    assert len(out) == 1 and out[0]["kind"] == "crash" and out[0]["g"] == 184
    assert describe(out[0]) == "Crash: 120 → 35 m/s (184 G)"
    out, _ = fly(steady(20) + [frame(6, g=42, g_max=4)] + steady(6, 5))
    assert out[0]["kind"] == "collision"
    out, _ = fly(steady(3) + [frame(1, g=30)] + steady(1, 5))
    assert out[0]["kind"] == "bump"


def test_sudden_speed_loss_counts_only_when_it_holds():
    out, _ = fly(steady(150) + [frame(120)] + steady(120, 10))
    assert len(out) == 1 and out[0]["kind"] == "collision" and out[0]["speed_before"] == 150
    assert out[0]["g"] is None and describe(out[0]) == "Collision: 150 → 120 m/s"
    out, _ = fly(steady(150) + [frame(110), frame(150)] + steady(150, 10))
    assert [e for e in out if e["kind"] != "candidate"] == []  # a glitch that bounces back (kept as a candidate)
    out, _ = fly(steady(60) + [frame(150)] + steady(150, 10))
    assert [e for e in out if e["kind"] != "candidate"] == []  # speed gained: no collision


def test_normal_flying_and_braking_is_quiet():
    frames = [frame(max(0.0, 300 - i * 4.0), g=0.5 + (6.2 if i == 30 else 0)) for i in range(90)]
    assert fly(frames)[0] == []


def test_quantum_seat_change_and_gaps_are_left_out():
    out, _ = fly(steady(1000, qt="TRAVELING") + [frame(100, g=60, qt="COOLDOWN")] + steady(100, 5))
    assert out == []
    out, _ = fly(steady(100, name="A") + [frame(0, g=50, name="B")] + steady(0, 5, name="B"))
    assert out == []                                           # another vehicle: a fresh start
    det = CollisionDetector()
    fly(steady(100), det=det)
    assert det.feed(frame(10, g=80), 50.0) is None             # 45 s gap: not comparable


def test_damage_without_being_shot():
    # 80 → 71 m/s in one frame is not hard enough by itself, but with hull damage and no HIT lamp it is
    out, _ = fly(steady(80, health=0.9) + [frame(71, health=0.84)] + steady(71, 5, health=0.84))
    assert len(out) == 1 and out[0]["damage"] is True and out[0]["kind"] == "bump"
    out, _ = fly(steady(80, health=0.9) + [frame(71, health=0.84, hit=True)] + steady(71, 5, health=0.84, hit=True))
    assert [e for e in out if e["kind"] != "candidate"] == []  # shot at: that is a hit, not a collision


def test_candidates_for_the_black_box():
    out, _ = fly(steady(100) + [frame(100, g=12)] + steady(100, 5))
    assert out == [{"kind": "candidate", "speed_before": 100, "speed_after": 100, "accel": 0, "g": 12.0, "g_max": 6.7}]


def test_recorded_flight_has_no_collisions():
    det = CollisionDetector()
    events = []
    with gzip.open(ROOT / "tests" / "data" / "recording_hyun.jsonl.gz", "rt") as f:
        for line in f:
            rec = json.loads(line)
            ev = det.feed(rec, float(rec.pop("_t", 0)))
            if ev:
                events.append(ev)
    assert events == []


# ---------------------------------------------------------------- real crashes (03-12-2026, LIVE)
def recorded(name):
    with gzip.open(ROOT / "tests" / "data" / "crashes_2026-12-03.json.gz", "rt") as f:
        frames = json.load(f)[name]
    det = CollisionDetector()
    return [ev for f in frames if (ev := det.feed(f, f["_t"]))]


def real(events):
    return [e for e in events if e["kind"] != "candidate"]


def test_recorded_crashes_are_caught():
    out = real(recorded("hangar_wall"))            # boost to 133 m/s inside the hangar, into the wall
    assert len(out) == 1 and out[0]["kind"] == "crash"
    assert out[0]["speed_before"] == 133 and out[0]["speed_after"] <= 19
    out = real(recorded("space_object"))           # 990 m/s into something in space
    assert len(out) == 1 and out[0]["kind"] == "crash" and out[0]["g"] > 2000 and out[0]["speed_before"] == 990


def test_recorded_braking_boost_and_fire_are_not_collisions():
    nav = recorded("nav_to_scm")                   # IFCS brakes 794 -> 340 m/s at up to 552 m/s² and 58 G
    assert real(nav) == [] and len(nav) == 1       # kept once for the black box
    assert recorded("boost_and_brake") == []       # boost at 90-200 m/s², spacebrake, hits: nothing at all
    assert real(recorded("shot_down")) == []       # power plant out, drifting, killed by fire


def test_braking_hard_to_a_standstill_is_not_a_crash():
    frames = steady(100) + [frame(max(0.0, 100 - 12 * i)) for i in range(1, 10)] + steady(0, 10)  # 160 m/s²
    assert real(fly(frames)[0]) == []


def test_a_spike_right_before_the_ship_is_gone_counts():
    out, _ = fly(steady(150) + [frame(40), {}] + [{}] * 5)
    assert len(out) == 1 and out[0]["kind"] == "crash" and out[0]["speed_before"] == 150


def test_a_huge_g_reading_always_counts():
    out, _ = fly(steady(300) + [frame(290, g=250), frame(285, g=240)] + steady(285, 10))
    assert len(real(out)) == 1 and out[0]["g"] == 250


def test_crash_in_the_death_recap():
    dw = DeathWatch()
    seat = {"sc_seated": 1, "sc_ship": "AEGS_Vulture", "sc_ship_name": "AEGS_Vulture", "sc_speed": 120}
    hp = {"actor": {"vitals": {"health": {"current": 100.0, "max": 100.0}}}}
    for i in range(20):
        dw.feed(i * 0.5, seat, hp)
    dw.note(10.0, message({"kind": "crash", "speed_before": 120, "speed_after": 0, "g": 184}), "warning")
    r = dw.feed(10.2, {**seat, "sc_speed": 0}, {"actor": {"vitals": {"health": {"max": 100.0}}}})
    assert r["cause"] == "Crash" and r["detail"] == "AEGS Vulture hit something: 120 → 0 m/s (184 G)."


# ---------------------------------------------------------------- black box
def test_black_box_saves_around_a_mark_and_replays(tmp_path):
    bb = BlackBox(tmp_path, keep_s=60, after_s=2)
    for i in range(200):                                       # 20 s at 10 Hz
        t = 1000.0 + i * 0.1
        bb.add(t, {"n": i, "vehicle": {"state": {"name": "X"}}})
        if i == 150:
            bb.mark(t, "collision")
            bb.mark(t + 0.5, "crash")                          # close together: one file
    files = list(tmp_path.glob("*.jsonl.gz"))
    assert len(files) == 1 and files[0].name.endswith(" collision.jsonl.gz")
    rows = [json.loads(x) for x in gzip.open(files[0], "rt")]
    assert rows[0]["_t"] == 1000.0 and rows[-1]["n"] == 170 and rows[0]["vehicle"]["state"]["name"] == "X"
    assert all(b["_t"] > a["_t"] for a, b in zip(rows, rows[1:]))


def test_black_box_by_hand_and_empty(tmp_path):
    bb = BlackBox(tmp_path)
    assert bb.save_now() is None                               # nothing yet
    bb.add(5.0, {})
    bb.add(5.1, {"a": 1})
    path = bb.save_now("manual")
    rows = [json.loads(x) for x in gzip.open(path, "rt")]
    assert path.name.endswith(" manual.jsonl.gz") and rows == [{"_t": 5.0}, {"_t": 5.1, "a": 1}]
    bb.mark(5.1, "down")
    bb.flush()                                                 # stopping: still written
    assert len(list(tmp_path.glob("*down.jsonl.gz"))) == 1


def test_5_0_uses_the_game_clock_not_the_time_frames_arrive():
    """PTU 18-12-2026: an Arrow braking smoothly, but the frames came unevenly, so by arrival time it looked like
    45-215 m/s² and was saved as a candidate three times. The same frames without the game's clock do that."""
    det = CollisionDetector()
    events, speed, game_ms, arrive = [], 300.0, 1_797_593_000_000, 100.0
    for i in range(80):
        f = frame(speed, g=9.0, g_max=15.3, name="ANVL_Arrow")
        f["header"] = {"sequence": str(i), "game_time_unix_ms": str(game_ms)}
        ev = det.feed(f, arrive)
        if ev:
            events.append(ev)
        speed -= 7.0                                # 140 m/s² over 50 ms of game time: hard, but smooth
        game_ms += 50
        arrive += 0.02 if i % 3 else 0.11           # bursts: by arrival the same 7 m/s is lost in 20 or 110 ms
    assert events == []
    by_arrival, speed, arrive = [], 300.0, 100.0
    det = CollisionDetector()
    for i in range(80):                             # 4.x frames have no game clock: the arrival time it is
        ev = det.feed(frame(speed, g=9.0, g_max=15.3, name="ANVL_Arrow"), arrive)
        if ev:
            by_arrival.append(ev["kind"])
        speed -= 7.0
        arrive += 0.02 if i % 3 else 0.11
    assert "candidate" in by_arrival
