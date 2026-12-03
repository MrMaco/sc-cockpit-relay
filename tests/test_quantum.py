from bridge.quantum import LiveTravelDetector, QuantumPhase


def test_phases_live():
    q = QuantumPhase(spool_estimate_s=6)
    assert q.update(0, "SCM", 0) == 0
    assert q.update(1, "NAV", 0) == 1          # just in NAV: estimated spooling
    assert q.update(6.9, "NAV", 0) == 1
    assert q.update(7.1, "NAV", 0) == 2        # ready
    assert q.update(8, "NAV", 1) == 3          # qdrv lamp = problem
    assert q.update(9, "NAV", 0, live_travel=True) == 4
    assert q.update(10, "SCM", 0) == 0
    assert q.update(11, "NAV", 0) == 1         # NAV again: spooling again


def test_phases_50():
    q = QuantumPhase()
    assert q.update(0, "NAV", 0, spooled=False) == 1
    assert q.update(0.5, "NAV", 0, spooled=True) == 2
    assert q.update(1, "NAV", 0, spooled=True, qt_state="TRAVELING") == 4
    assert q.update(2, "NAV", 0, spooled=True, qt_state="COOLDOWN") == 1
    assert q.update(3, "STEALTH", 0, spooled=True) == 0


def test_speed_threshold_optional():
    q = QuantumPhase(travel_speed=10000)
    assert q.update(0, "NAV", 0, speed=50000, spooled=True) == 4


def test_live_travel_detector():
    d = LiveTravelDetector(still_s=0.5)
    assert not d.update(0.0, True, True, 485.5)        # g-meter still present
    assert not d.update(0.1, True, False, 485.5)
    assert not d.update(0.4, True, False, 485.5)
    assert d.update(0.7, True, False, 485.5)           # 0.6 s frozen without g-meter
    assert not d.update(0.8, True, False, 300.0)       # speed changes
    assert not d.update(0.9, False, False, 300.0)      # not NAV
    assert not d.update(1.0, True, False, 0.0)         # standing still does not count
