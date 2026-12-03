from bridge.hitdetect import HitDetector, HitInput


def inp(now, **kw):
    base = dict(now=now, in_vehicle=True, ship="S1", quiet=False, since_connect=10.0,
                has_shields=True, shield_pct=100.0, pwr_shields=True)
    base.update(kw)
    return HitInput(**base)


def test_shield_drop_is_hit_and_pulses():
    h = HitDetector()
    h.update(inp(0.0))
    out = h.update(inp(0.1, shield_pct=95.0))
    assert out["sc_hit"] == 1 and h.hits == 1
    assert h.state(0.1 + 0.59)["sc_hit"] == 1
    assert h.state(0.1 + 0.61)["sc_hit"] == 0


def test_shields_off_is_no_hit():
    h = HitDetector()
    h.update(inp(0.0))
    h.update(inp(0.1, shield_pct=50.0, pwr_shields=False))
    h.update(inp(0.2, shield_pct=0.0, pwr_shields=False))
    assert h.hits == 0


def test_small_drop_below_threshold():
    h = HitDetector(hit_threshold=0.5)
    h.update(inp(0.0))
    h.update(inp(0.1, shield_pct=99.7))
    assert h.hits == 0


def test_new_hit_extends_pulse():
    h = HitDetector(pulse_ms=600)
    h.update(inp(0.0))
    h.update(inp(0.1, shield_pct=90.0))
    h.update(inp(0.5, shield_pct=80.0))
    assert h.hits == 2
    assert h.state(1.0)["sc_hit"] == 1      # 0,5 + 0,6 = 1,1
    assert h.state(1.2)["sc_hit"] == 0


def test_not_counted_when_leaving_seat_ship_change_or_after_connect():
    h = HitDetector()
    h.update(inp(0.0))
    h.update(inp(0.1, in_vehicle=False, shield_pct=0.0))
    h.update(inp(0.2, shield_pct=50.0))
    assert h.hits == 0
    h.update(inp(0.3, ship="S2", shield_pct=10.0))
    assert h.hits == 0
    h2 = HitDetector()
    h2.update(inp(0.0, since_connect=0.5))
    h2.update(inp(0.1, since_connect=0.6, shield_pct=50.0))
    assert h2.hits == 0


def test_hull_drop_sets_hull_hit_and_state():
    h = HitDetector()
    h.update(inp(0.0, has_hull=True, hull_pct=100.0))
    out = h.update(inp(0.1, has_hull=True, hull_pct=70.0))
    assert out["sc_hit"] == 1 and out["sc_hit_hull"] == 1 and out["sc_hull_state"] == 1
    out = h.update(inp(0.2, has_hull=True, hull_pct=20.0))
    assert out["sc_hull_state"] == 2 and h.hull_hits == 2


def test_hit_lamp_rising_edge_and_hold():
    h = HitDetector(pulse_ms=600)
    h.update(inp(0.0, has_shields=False))
    h.update(inp(0.1, has_shields=False, hit_lamp=2))
    h.update(inp(1.0, has_shields=False, hit_lamp=2))   # lamp stays on: border stays, no new hit
    assert h.hits == 1
    assert h.state(1.5)["sc_hit"] == 1
    assert h.state(1.61)["sc_hit"] == 0        # 0.6 s after the last frame with the lamp on
    h.update(inp(2.0, has_shields=False, hit_lamp=0))
    h.update(inp(2.1, has_shields=False, hit_lamp=1))  # on again = new hit
    assert h.hits == 2


def test_quiet_blocks():
    h = HitDetector()
    h.update(inp(0.0, quiet=True))
    h.update(inp(0.1, quiet=True, shield_pct=10.0, hit_lamp=2))
    assert h.hits == 0
