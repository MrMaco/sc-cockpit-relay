"""Replay of real recordings and of the demo through the whole engine."""
from bridge.demo import PERIOD, frame_at

from conftest import load_capture


def replay(engine, frames):
    seen = {}
    once_all = []
    for f in frames:
        f = dict(f)
        t = f.pop("_t")
        up = engine.process(f, t)
        once_all.append(up.once)
        for k, v in up.values.items():
            seen.setdefault(k, []).append(v)
    return seen, once_all


def changes(values):
    out = [values[0]]
    for v in values[1:]:
        if v != out[-1]:
            out.append(v)
    return out


def test_capture4_quick_test(live_engine):
    """Recording 4 (27-11-2026, Hyūn, LIVE 4.10.3): gear, lights, decoy, noise, decoy burst."""
    frames = load_capture("recording_hyun.jsonl.gz")
    seen, _ = replay(live_engine, frames)
    assert live_engine.hits.hits == 0, live_engine.hits.events       # not shot at
    assert set(seen["sc_ship"]) == {"GAMA_Hyun"}
    assert changes(seen["sc_gear"]) == [0, 2, 1, 2, 0]                # out and back in
    assert changes(seen["sc_lights"]) == [0, 1, 0, 1, 0]
    assert seen["sc_cm_decoy"][0] == 48 and seen["sc_cm_decoy"][-1] == 23
    assert changes(seen["sc_cm_noise"]) == [5, 4, 3]
    assert changes(seen["sc_master_mode"]) == ["NAV", "SCM"]          # started landed in NAV
    assert changes(seen["sc_page"]) == [3, 2]
    assert set(seen["sc_missile_warn"]) == {0}
    assert set(seen["sc_booting"]) == {0}                             # shields off in NAV = no power-up alarm
    assert set(seen["sc_caution_count"]) == {0}                       # only short flashes while spinning up
    assert set(seen["sc_connected"]) == {1}
    assert max(seen["sc_cm_decoy_max"]) == 48
    assert 0 in seen["sc_qt_phase"] and 2 in seen["sc_qt_phase"]


def test_roc_ds_mining_seat_without_vehicle_data(live_engine, caplog):
    """Recording of 04-12-2026 (ROC-DS, LIVE 4.x): in the mining seat the game sends no vehicle block,
    only the seat (GRIN_ROC_DS_Turret_Mining_...) and the gunner role. The seat name tells the vehicle."""
    caplog.set_level("INFO", logger="bridge.engine")
    frames = load_capture("recording_roc_ds_mining.jsonl.gz")
    assert not any(f.get("vehicle") for f in frames)                  # what the game really sends
    seen, _ = replay(live_engine, frames)
    seated = [i for i, s in enumerate(seen["sc_seated"]) if s == 1]
    assert seated and seated[0] == 0
    for name, want in (("sc_ground", 1), ("sc_vehicle_type", "ground"), ("sc_ship", "GRIN_ROC_DS"),
                       ("sc_vehicle_data", 0), ("sc_can_mining", 1), ("sc_ship_profile", "ROC")):
        assert {seen[name][i] for i in seated} == {want}, name
    assert seen["sc_page"][seated[0]] == live_engine.pages["mining"]
    assert seen["sc_ground"][-1] == 0 and seen["sc_on_foot"][-1] == 1   # got out
    assert seen["sc_page"][-1] == live_engine.pages["on_foot"]
    assert "Ship: GRIN_ROC_DS (vehicle type: ground; from the seat name" in caplog.text


def test_unknown_seat_without_vehicle_data_is_logged_once(live_engine, caplog):
    caplog.set_level("INFO", logger="bridge.engine")
    frame = {"actor": {"state": {"locomotion": "ACTOR_LOCOMOTION_STATE_SEATED",
                                 "seat_name": "KRIG_Newbuggy_Seat_Driver_123"}}}
    seen, _ = replay(live_engine, [dict(frame, _t=100.0 + i) for i in range(10)])
    assert set(seen["sc_ground"]) == {0}
    assert caplog.text.count("Seated in KRIG_Newbuggy, but the game sends no vehicle data") == 1


def test_demo_round_trip(full_engine):
    """One demo loop: everything the Companion pages must show appears at least once."""
    seen = {}
    once = {}
    t = 0.0
    while t < PERIOD:
        up = full_engine.process(frame_at(t), 1000.0 + t)
        for k, v in up.values.items():
            seen.setdefault(k, set()).add(v)
        once.update(up.once)
        t += 1 / 15
    assert seen["sc_page"] >= {1, 2, 3}
    assert seen["sc_qt_phase"] >= {0, 1, 2, 3, 4}
    assert full_engine.hits.hits >= 4 and 1 in seen["sc_hit_hull"]
    assert seen["sc_hull_state"] >= {0, 1, 2}
    assert 1 in seen["sc_missile_warn"] and min(seen["sc_cm_decoy"]) < 48
    assert {"COOL", "PROX"} <= seen["sc_caution_text"]
    assert seen["sc_gear"] >= {0, 1, 2}
    assert 1 in seen["sc_boost_engaged"] and 1 in seen["sc_boost_critical"]
    assert 1 in seen["sc_weapons_low"] and 1 in seen["sc_at_limit"]
    assert 1 in seen["sc_doors_open"] and 1 in seen["sc_doors_locked"] and 1 in seen["sc_lights"]
    assert 1 in seen["sc_booting"]
    assert "!!" in seen["sc_g"]          # only the demo's collision at 115 s (ground vehicle) spikes the G meter
    assert seen["sc_shield_front"] and max(v for v in seen["sc_shield_pct"]) == 100
