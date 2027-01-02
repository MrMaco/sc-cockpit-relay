"""Log lines with a code and the plugin checks (docs/log-codes.md): the setup window's log, the loaner list
(LN01, LN02), ground vehicles and turrets (GV01, TU01 in the engine; GV02, GV03, TU02, TU03 and the panel
messages in the plugin checks)."""
import logging
from types import SimpleNamespace

import pytest

from bridge import setup as setup_mod


@pytest.fixture
def clean_root():
    """setup_logging adds handlers to the root logger: take them off again after the test."""
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    yield root
    for h in list(root.handlers):
        if h not in before:
            root.removeHandler(h)
            h.close()
    root.setLevel(level)


# ---------------------------------------------------------------- the setup window's log (logs/setup.log)
def test_setup_log_keeps_code_lines_and_warnings_only(tmp_path, clean_root):
    fake = SimpleNamespace(path=lambda rel: tmp_path / rel, cfg=lambda: {"log": {"file": "logs/bridge.log"}})
    path = setup_mod.setup_logging(fake)
    assert path == tmp_path / "logs" / "setup.log"
    assert setup_mod.setup_logging(fake) is None                 # twice: no second set of handlers
    log = logging.getLogger("bridge.loaners")
    log.info("LN01 OK - loaner list fetched: 312 ships")
    log.info("Loaner list: some chatter that is not a code line")
    log.warning("Something went wrong")
    log.info("LN1 OK - not a code (one digit)")
    for h in clean_root.handlers:
        h.flush()
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert lines[0].endswith("INFO    bridge.loaners: LN01 OK - loaner list fetched: 312 ships")
    assert lines[1].endswith("WARNING bridge.loaners: Something went wrong")
    assert lines[0][:4].isdigit() and lines[0][10] == " "      # date and time first, as in bridge.log
    assert setup_mod.LOG_CODE.match("GV01 FAIL - x") and not setup_mod.LOG_CODE.match("GV01 ok - x")


def test_a_code_line_in_a_jobs_output_goes_to_setup_log_too(caplog):
    """Read the game files runs as a job (python -m bridge.scdata): its GD01 line is in its output on the page and,
    as every line with a code, in logs/setup.log (27-12-2026)."""
    jobs = setup_mod.Jobs()
    job = jobs._new("Read the game files (LIVE)")
    caplog.set_level(logging.INFO, logger="bridge.setup.jobs")
    for line in ("76 Wikelo contracts … → cache/sc/wikelo.json\n", "GD01 OK - game data read in 31.8 s: …\n",
                 "GD01 FAIL - game data read in 9.0 s, 1 of 9 parts failed (fleet): …\n"):
        jobs._line(job, line)
    assert job["output"][1] == "GD01 OK - game data read in 31.8 s: …"
    got = [(r.levelname, r.getMessage()) for r in caplog.records if r.name == "bridge.setup.jobs"]
    assert got == [("INFO", "GD01 OK - game data read in 31.8 s: …"),
                   ("WARNING", "GD01 FAIL - game data read in 9.0 s, 1 of 9 parts failed (fleet): …")]


# ---------------------------------------------------------------- the loaner list (LN01 everyone, LN02 with checks)
def _opener(answers):
    import io

    def open_(req, timeout):
        got = answers.pop(0)
        if isinstance(got, Exception):
            raise got
        return io.BytesIO(got.encode())
    return open_


def test_ln01_says_whether_the_loaner_list_came(caplog):
    import json
    import urllib.error

    from bridge.plugins.sources import loaners
    from test_fleet import MATRIX

    caplog.set_level(logging.INFO, logger="bridge.loaners")
    loaners.fetch(_opener([json.dumps({"article": {"body": MATRIX}})]))
    loaners.fetch(_opener([urllib.error.HTTPError(loaners.API, 403, "Forbidden", {}, None), MATRIX]))
    with pytest.raises(ValueError):
        loaners.fetch(_opener([json.dumps({"article": {}}), urllib.error.URLError("timed out")]))
    lines = [r.getMessage() for r in caplog.records if r.name == "bridge.loaners"]
    assert lines == [
        "LN01 OK - loaner list fetched: 6 ships (help centre API)",
        "LN01 OK - loaner list fetched: 6 ships (help centre page)",
        "LN01 FAIL - loaner list not fetched: help centre API: no loaner table in it; "
        "help centre page: <urlopen error timed out>"]
    assert caplog.records[-1].levelno == logging.WARNING
    assert all(setup_mod.LOG_CODE.match(x) for x in lines)


# ---------------------------------------------------------------- GV01 and TU01: in the engine, for everyone
def _seat_only(seat):
    """Seated with only the seat name: what 4.x sent for a wheeled ground vehicle."""
    return {"actor": {"state": {"locomotion": "ACTOR_LOCOMOTION_STATE_SEATED", "seat_name": seat,
                                "crew_role": "ACTOR_CREW_ROLE_PILOT"}}}


def _codes(caplog, prefix):
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith(prefix)]


def test_gv01_ground_vehicle_with_and_without_data(full_engine, caplog):
    from conftest import foot_frame, run, ship_frame

    caplog.set_level(logging.INFO, logger="bridge.engine")
    f = ship_frame(class_name="GRIN_ROC", name="GRIN_ROC_7")
    f["vehicle"]["state"]["type"] = "VEHICLE_TYPE_GROUND"
    out, _, t = run(full_engine, [f] * 20)                               # 2 s: one line, not one per frame
    assert out["sc_ground"] == 1
    assert _codes(caplog, "GV01") == ["GV01 OK - ground vehicle GRIN_ROC: vehicle data received (vehicle type: ground)"]
    _, _, t = run(full_engine, [foot_frame()], start=t)                  # out and in again: a new line
    run(full_engine, [f] * 3, start=t + 1)
    assert len(_codes(caplog, "GV01 OK")) == 2
    caplog.clear()
    # only the seat name: nothing in the first 3 s, then one FAIL
    seat = _seat_only("GRIN_ROC_Dashboard_Driver_1")
    run(full_engine, [foot_frame()], start=200)
    run(full_engine, [seat] * 25, start=201)                             # 2.5 s
    assert _codes(caplog, "GV01") == []
    run(full_engine, [seat] * 20, start=203.6)
    assert _codes(caplog, "GV01") == ["GV01 FAIL - ground vehicle GRIN_ROC: no vehicle data from the game (seat name only)"]
    assert caplog.records[-1].levelno == logging.WARNING
    # a ship is no ground vehicle: no GV01
    caplog.clear()
    run(full_engine, [foot_frame()], start=300)
    run(full_engine, [ship_frame()] * 5, start=301)
    assert _codes(caplog, "GV01") == []


def test_tu01_turret_block_or_only_the_gunner_role(full_engine, caplog):
    from conftest import foot_frame, run, ship_frame

    caplog.set_level(logging.INFO, logger="bridge.engine")
    f = ship_frame()
    f["turret"] = {"light_amplification": False}
    run(full_engine, [f] * 10)
    assert _codes(caplog, "TU01") == ["TU01 OK - turret: turret block received"]
    run(full_engine, [foot_frame()], start=150)
    caplog.clear()
    g = ship_frame()
    g["actor"]["state"]["crew_role"] = "ACTOR_CREW_ROLE_GUNNER"         # the role, no block
    run(full_engine, [g] * 25, start=160)                               # 2.5 s: not yet
    assert _codes(caplog, "TU01") == []
    run(full_engine, [g] * 10, start=162.6)
    assert _codes(caplog, "TU01") == ["TU01 FAIL - turret: no turret block from the game (gunner role only)"]
    run(full_engine, [f] * 3, start=164)                                # the block comes after all
    assert _codes(caplog, "TU01")[-1] == "TU01 OK - turret: turret block received"


# ---------------------------------------------------------------- the plugin checks: GV02, GV03, TU02, TU03 and the panel
class _Host:
    def __init__(self):
        from bridge.ships import Ships

        self.engine = SimpleNamespace(last={}, ships=Ships({}))
        self.sent = []

    def to_panel(self, values, once=False):
        self.sent.append(values["bridge_check"])


def _checks():
    from bridge.plugins.processors.checks import Checks

    host = _Host()
    return Checks(host), host


def _ground_frame(speed=None, **parts):
    inst = {} if speed is None else {"speed": speed}
    inst.update({k: v for k, v in parts.items() if k in ("heading", "hydrogen_fuel")})
    state = {"class_name": "GRIN_ROC", "name": "Manuel's own rover name", "type": "VEHICLE_TYPE_GROUND",
             "flight": {"instruments": inst}}
    if parts.get("power"):
        state["power"] = {"engines": True}
    return {"vehicle": {"state": state}}


def test_a_ground_ride_is_watched_from_boarding_to_leaving(caplog):
    caplog.set_level(logging.INFO, logger="bridge.checks")
    p, host = _checks()
    host.engine.last = {"sc_seated": 1, "sc_ground": 1, "sc_ship": "GRIN_ROC", "sc_no_vehicle_data": 0}
    p.frame(_ground_frame(heading=12.0, power=True), 100.0)        # standing still: speed 0 is not sent
    p.frame(_ground_frame(heading=12.0, power=True), 101.0)
    assert [r.getMessage() for r in caplog.records] == []
    p.frame(_ground_frame(speed=3.4, heading=13.0, hydrogen_fuel=0.8, power=True), 102.0)
    p.frame(_ground_frame(speed=6.0), 103.0)                         # once, not every frame
    host.engine.last = {"sc_seated": 0, "sc_ground": 0}
    p.frame({}, 104.0)
    assert [r.getMessage() for r in caplog.records] == [
        "GV02 OK - ground vehicle GRIN_ROC: speed received (12 km/h)",
        "GV03 OK - left the ground vehicle GRIN_ROC: seen speed, heading, power, fuel; not seen doors, lights"]
    assert [(m["code"], m["ok"], m["m"]["k"]) for m in host.sent] == [
        ("GV01", True, "chk.gv_data"), ("GV02", True, "chk.gv_speed"), ("GV03", True, "chk.gv_left")]
    assert host.sent[1]["m"]["p"] == {"name": "GRIN_ROC", "kmh": 12}
    assert host.sent[2]["seen"] == ["speed", "heading", "power", "fuel"] and host.sent[2]["missing"] == ["doors", "lights"]
    everything = repr(host.sent) + " ".join(r.getMessage() for r in caplog.records)
    assert "own rover name" not in everything                     # never the ship's own name


def test_a_ground_ride_without_data_or_speed_fails(caplog):
    caplog.set_level(logging.INFO, logger="bridge.checks")
    p, host = _checks()
    seat = {"actor": {"state": {"locomotion": "ACTOR_LOCOMOTION_STATE_SEATED", "seat_name": "GRIN_ROC_Dashboard_Driver_1"}}}
    host.engine.last = {"sc_seated": 1, "sc_ground": 1, "sc_ship": "GRIN_ROC", "sc_no_vehicle_data": 0}
    p.frame(seat, 100.0)
    host.engine.last["sc_no_vehicle_data"] = 1                       # the engine: 3 s with only the seat
    p.frame(seat, 103.0)
    host.engine.last = {"sc_seated": 0}
    p.frame({}, 110.0)
    assert [r.getMessage() for r in caplog.records] == [
        "GV02 FAIL - ground vehicle GRIN_ROC: no speed received while seated",
        "GV03 OK - left the ground vehicle GRIN_ROC: seen nothing; not seen speed, heading, power, fuel, doors, lights"]
    assert caplog.records[0].levelno == logging.WARNING
    assert [(m["code"], m["ok"]) for m in host.sent] == [("GV01", False), ("GV02", False), ("GV03", True)]


def test_a_turret_light_amplification_only_shows_when_on(caplog):
    caplog.set_level(logging.INFO, logger="bridge.checks")
    p, host = _checks()
    host.engine.last = {"sc_in_turret": 1}
    p.frame({"turret": {}}, 100.0)                                   # off: the game leaves the false out
    p.frame({"turret": {"light_amplification": True}}, 101.0)
    p.frame({"turret": {"light_amplification": True}}, 102.0)
    p.frame({"turret": {}}, 103.0)
    host.engine.last = {"sc_in_turret": 0}
    p.frame({}, 104.0)
    assert [r.getMessage() for r in caplog.records] == [
        "TU02 OK - turret light amplification on (sent by the game)",
        "TU02 OK - turret light amplification off",
        "TU03 OK - left the turret; light amplification seen on: yes"]
    assert [(m["code"], m["m"]["k"]) for m in host.sent] == [
        ("TU01", "chk.tu_block"), ("TU02", "chk.tu_amp_on"), ("TU02", "chk.tu_amp_off"), ("TU03", "chk.tu_left_yes")]
    # only the gunner role: FAIL after 3 s; never on
    caplog.clear()
    host.sent.clear()
    host.engine.last = {"sc_in_turret": 1}
    p.frame({}, 200.0)
    p.frame({}, 202.0)
    p.frame({}, 203.5)
    host.engine.last = {"sc_in_turret": 0}
    p.frame({}, 205.0)
    assert [(m["code"], m["ok"]) for m in host.sent] == [("TU01", False), ("TU03", True)]
    assert [r.getMessage() for r in caplog.records] == ["TU03 OK - left the turret; light amplification seen on: no"]


def test_checks_is_off_by_default_and_then_nothing_runs():
    from bridge import config, plugins

    known = plugins.known()
    assert "checks" in known and not plugins.on(config.DEFAULTS, known["checks"])
    assert not plugins.on({"plugins": {}}, known["checks"])
    assert plugins.on({"plugins": {"checks": True}}, known["checks"])


def test_ln02_and_the_longer_message_only_with_checks_on(tmp_path, monkeypatch, caplog):
    from bridge.plugins.processors.fleet import store
    from bridge.plugins.processors.fleet.window import Window
    from bridge.plugins.sources import loaners
    from test_fleet import MATRIX

    caplog.set_level(logging.INFO, logger="bridge.fleet")
    cfg = {"plugins": {"fleet": True, "loaners": True}}
    setup = SimpleNamespace(project=tmp_path, cfg=lambda: cfg, language=lambda: "en")
    store.FleetStore(store.fleet_path(tmp_path)).replace("hangarxplor", [
        {"name": "Pioneer", "code": "CNOU_Pioneer", "kind": "pledged"},
        {"name": "Galaxy", "code": "RSI_Galaxy", "kind": "pledged"}])
    monkeypatch.setattr(loaners, "fetch", lambda: loaners.parse(MATRIX))
    w = Window(setup)
    d = w.post("loaners", {})
    assert "check" not in d and caplog.records == []                 # checks off: as before
    cfg["plugins"]["checks"] = True
    d = w.post("loaners", {})
    assert d["check"] == {"pledges": 1, "of": 2, "ships": 2}
    assert [r.getMessage() for r in caplog.records] == [
        "LN02 OK - loaner list saved: 1 of your 2 pledges have loaners (2 ships)"]
    other = tmp_path / "other"                                       # a fleet with no pledge on the list
    store.FleetStore(store.fleet_path(other)).replace("hangarxplor", [
        {"name": "Galaxy", "code": "RSI_Galaxy", "kind": "pledged"}])
    caplog.clear()
    d = Window(SimpleNamespace(project=other, cfg=lambda: cfg, language=lambda: "en")).post("loaners", {})
    assert d["check"]["pledges"] == 0
    assert [r.getMessage() for r in caplog.records] == ["LN02 FAIL - loaner list saved, but none of your 1 pledges is on it"]


# ---------------------------------------------------------------- the power pips: PW01 and PW02 as messages
def test_pip_messages_come_once_and_from_the_notes():
    """The core writes PW01 and PW02 (bridge/shippower.py); the plugin tells each note once, by frame or clock."""
    import json
    from pathlib import Path

    from bridge.plugins.processors.checks import PIP_TEXTS
    from bridge.shippower import Pips

    p, host = _checks()
    p.tick(1.0)                                                         # an engine without pips: nothing
    pips = host.engine.pips = Pips(None)
    pips._note("PW02", True, "left", name="GAMA_Hyun", total=21)
    p.frame({}, 2.0)
    pips._note("PW01", True, "moved", pip="SHD UP", before=2, after=3, used=19, total=21)
    pips._note("PW01", False, "most", pip="SHD UP", used=19, total=21)
    p.tick(3.0)
    p.tick(4.0)
    p.frame({}, 5.0)
    assert [(m["code"], m["ok"], m["m"]["k"]) for m in host.sent] == [
        ("PW02", True, "chk.pw_left"), ("PW01", True, "chk.pw_moved"), ("PW01", False, "chk.pw_most")]
    assert host.sent[1]["m"]["p"] == {"pip": "SHD UP", "before": 2, "after": 3, "used": 19, "total": 21}
    assert host.sent[1]["text"] == "Pips SHD UP: 2 -> 3, in use 19/21 (estimate)"
    dash = Path(__file__).resolve().parent.parent / "dash"
    for lang in ("en", "nl", "de", "fr"):                               # every kind of note has its text
        texts = json.loads((dash / f"lang-{lang}.json").read_text(encoding="utf-8"))
        assert all(f"chk.pw_{kind}" in texts for kind in PIP_TEXTS)


# ---------------------------------------------------------------- docs/log-codes.md and the code agree
def test_every_log_code_is_in_docs_log_codes():
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    in_code = set()
    for f in (root / "bridge").rglob("*.py"):
        in_code |= set(re.findall(r'"([A-Z]{2}\d{2}) (?:OK|FAIL) - ', f.read_text(encoding="utf-8")))
    table = set(re.findall(r"^\| ([A-Z]{2}\d{2}) \|", (root / "docs" / "log-codes.md").read_text(encoding="utf-8"),
                           flags=re.MULTILINE))
    assert in_code == table == {"LN01", "LN02", "GS01", "GS02", "GV01", "GV02", "GV03", "SE01", "TU01", "TU02", "TU03",
                                "FL01", "FL02", "FL03", "FL04", "FG01", "FG02", "FG03", "FG04", "GL01", "GL02", "PW01", "PW02",
                                "WK01", "WK02", "GD01", "ST01", "ST02", "MS01", "ST03", "ST04", "OR01", "KB01", "KB02", "KB03", "CF01",
                                "UC01", "JB01", "RM01", "PN01", "BB01", "TR01",
                                "ST05", "CR01", "CR02", "CR03", "ST06", "RM02", "RM03", "SC01", "ST07", "ST08", "TH01", "TH02", "SH01", "SH02",
                                "KY01", "MD01"}


# ---------------------------------------------------------------- the MTC (seat GRIN_MXC) and SE01
def test_the_mtc_seat_is_a_ground_vehicle_and_gives_gv01(full_engine, caplog):
    """5.0 (13486822): the MTC's driver seat is GRIN_MXC_... and the game sends no vehicle data for it."""
    from bridge.ships import GROUND_VEHICLES
    from conftest import foot_frame, run

    assert "GRIN_MXC*" in GROUND_VEHICLES["ground"]
    caplog.set_level(logging.INFO, logger="bridge.engine")
    seat = _seat_only("GRIN_MXC_Seat_Driver_1234567890")
    run(full_engine, [foot_frame()], start=100)
    out, _, _ = run(full_engine, [seat] * 40, start=101)                 # 4 s
    assert out["sc_ground"] == 1 and out["sc_no_vehicle_data"] == 1
    assert _codes(caplog, "GV01") == ["GV01 FAIL - ground vehicle GRIN_MXC: no vehicle data from the game (seat name only)"]
    assert _codes(caplog, "SE01") == []                                  # a known ground vehicle: no SE01


def test_se01_unknown_seat_once_after_20_s(full_engine, caplog):
    from conftest import foot_frame, run

    caplog.set_level(logging.INFO, logger="bridge.engine")
    seat = _seat_only("ARGO_ATLS_Seat_1022062822198")
    run(full_engine, [foot_frame()], start=100)
    run(full_engine, [seat] * 195, start=101)                            # 19.5 s: not yet
    assert _codes(caplog, "SE01") == []
    run(full_engine, [seat] * 20, start=120.6)
    assert _codes(caplog, "SE01") == [
        "SE01 FAIL - seated in ARGO_ATLS: no vehicle data from the game, not a known ground vehicle "
        "(if it is one, add ARGO_ATLS* to ground_vehicles in ships.yaml)"]
    run(full_engine, [foot_frame()], start=130)                         # again: once per vehicle while it runs
    run(full_engine, [seat] * 25, start=131, dt=1.0)
    assert len(_codes(caplog, "SE01")) == 1


def test_se01_message_at_the_same_moment(full_engine):
    """The plugin's message for SE01: after 20 s, once per vehicle, not for a known ground vehicle."""
    p, host = _checks()
    host.engine = SimpleNamespace(last={"sc_seated": 1, "sc_ground": 0}, ships=full_engine.ships)
    seat = _seat_only("ARGO_ATLS_Seat_1022062822198")
    for i in range(20):
        p.frame(seat, 100.0 + i)                                         # 19 s
    assert host.sent == []
    p.frame(seat, 120.0)
    p.frame(seat, 121.0)
    assert [(m["code"], m["ok"], m["m"]) for m in host.sent] == [
        ("SE01", False, {"k": "chk.se_no_data", "p": {"name": "ARGO_ATLS"}})]
    host.sent.clear()
    host.engine.last = {"sc_seated": 1, "sc_ground": 1}
    mtc = _seat_only("GRIN_MXC_Seat_Driver_1234567890")
    for i in range(25):
        p.frame(mtc, 200.0 + i)
    assert all(m["code"] != "SE01" for m in host.sent)                   # a known ground vehicle: no SE01


# ---------------------------------------------------------------- GS01: the game state
def test_gs01_one_line_per_game_state_change(full_engine, caplog):
    from conftest import run

    caplog.set_level(logging.INFO, logger="bridge.engine")
    frames = ([{"header": {"sequence": 1}}] * 3                                   # 4.x: no game.state, no line
              + [{"game": {"state": "GAME_STATE_FRONT_END"}}] * 5
              + [{"game": {"state": "GAME_STATE_LOADING"}}] * 5
              + [{"game": {"state": "GAME_STATE_IN_GAME"}}] * 5
              + [{"game": {"state": "GAME_STATE_FRONT_END"}}] * 5)
    run(full_engine, frames)
    assert _codes(caplog, "GS01") == ["GS01 OK - game state: menu", "GS01 OK - game state: loading",
                                      "GS01 OK - game state: in game", "GS01 OK - game state: menu"]


def test_gs01_message_at_the_same_moment():
    p, host = _checks()
    for state in ("", "menu", "menu", "loading", "in_game", "in_game", "menu"):
        host.engine.last = {"sc_game_state": state}
        p.frame({}, 1.0)
    assert [(m["code"], m["ok"], m["m"]["k"]) for m in host.sent] == [
        ("GS01", True, "chk.gs_menu"), ("GS01", True, "chk.gs_loading"), ("GS01", True, "chk.gs_in_game"),
        ("GS01", True, "chk.gs_menu")]


# ---------------------------------------------------------------- GS02: out of the game (menu, loading, telemetry stopped)
def _ground_in_game():
    from conftest import ship_frame

    f = ship_frame(class_name="GRIN_ROC", name="GRIN_ROC_7")
    f["vehicle"]["state"]["type"] = "VEHICLE_TYPE_GROUND"
    f["game"] = {"state": "GAME_STATE_IN_GAME"}
    return f


def test_gs02_the_menu_ends_the_ride_and_the_razer_goes_on_foot(full_engine, caplog):
    from conftest import run

    caplog.set_level(logging.INFO, logger="bridge.engine")
    pages = full_engine.pages
    out, _, t = run(full_engine, [_ground_in_game()] * 20)
    assert out["sc_page"] == pages["ground"] and _codes(caplog, "GV01")
    out, _, t = run(full_engine, [{"game": {"state": "GAME_STATE_FRONT_END"}}] * 5, start=t)
    assert out["sc_page"] == pages["on_foot"]
    assert _codes(caplog, "GS02") == ["GS02 OK - out of the game (menu): ground vehicle GRIN_ROC ended; Razer page on foot"]
    assert full_engine.left_game == (1, "menu")
    run(full_engine, [{"game": {"state": "GAME_STATE_LOADING"}}] * 5, start=t)      # still out: no second line
    assert len(_codes(caplog, "GS02")) == 1
    caplog.clear()
    out, _, t = run(full_engine, [_ground_in_game()] * 40, start=t + 1)             # back in it: GV01 again
    assert out["sc_page"] == pages["ground"]
    assert _codes(caplog, "GV01") == ["GV01 OK - ground vehicle GRIN_ROC: vehicle data received (vehicle type: ground)"]


def test_gs02_the_telemetry_stops_the_game_closed_in_a_seat(full_engine, caplog):
    from conftest import run

    caplog.set_level(logging.INFO, logger="bridge.engine")
    pages = full_engine.pages
    _, _, t = run(full_engine, [_ground_in_game()] * 20)
    no_data = full_engine.no_data_s
    assert full_engine.tick(t + no_data - 0.5).values["sc_page"] == pages["ground"]   # not yet
    assert _codes(caplog, "GS02") == []
    assert full_engine.tick(t + no_data + 0.5).values["sc_page"] == pages["on_foot"]
    full_engine.tick(t + no_data + 5)
    assert _codes(caplog, "GS02") == [
        "GS02 OK - out of the game (the telemetry stopped): ground vehicle GRIN_ROC ended; Razer page on foot"]
    assert full_engine.left_game == (1, "the telemetry stopped")


def test_gs02_not_when_you_were_never_in_the_game(full_engine, caplog):
    from conftest import run

    caplog.set_level(logging.INFO, logger="bridge.engine")
    full_engine.tick(50.0)                                                           # the bridge waits for the game
    _, _, t = run(full_engine, [{"game": {"state": "GAME_STATE_FRONT_END"}}] * 5)    # the game starts in the menu
    full_engine.tick(t + 10)                                                         # and closes from there
    assert _codes(caplog, "GS02") == [] and full_engine.left_game == (0, "")


def test_gs02_the_checks_end_a_ride_or_turret_at_once_with_the_reason(caplog):
    caplog.set_level(logging.INFO, logger="bridge.checks")
    p, host = _checks()
    host.engine.left_game = (0, "")
    host.engine.last = {"sc_seated": 1, "sc_ground": 1, "sc_ship": "GRIN_ROC", "sc_no_vehicle_data": 0}
    p.frame(_ground_frame(speed=3.0, heading=12.0), 100.0)
    host.engine.left_game = (1, "the telemetry stopped")                            # no frames any more
    p.tick(200.0)
    p.tick(200.1)                                                                    # once
    assert [r.getMessage() for r in caplog.records] == [
        "GV02 OK - ground vehicle GRIN_ROC: speed received (11 km/h)",
        "GV03 OK - left the ground vehicle GRIN_ROC (the telemetry stopped): seen speed, heading; "
        "not seen power, fuel, doors, lights"]
    assert [(m["code"], m["m"]["k"]) for m in host.sent][-2:] == [("GV03", "chk.gv_left"), ("GS02", "chk.gs_out_stopped")]
    caplog.clear()
    host.engine.last = {"sc_in_turret": 1}
    p.frame({"turret": {}}, 300.0)
    host.engine.left_game = (2, "menu")
    host.engine.last = {"sc_in_turret": 0}
    p.frame({}, 301.0)
    assert [r.getMessage() for r in caplog.records] == ["TU03 OK - left the turret (menu); light amplification seen on: no"]
    assert host.sent[-1]["code"] == "GS02" and host.sent[-1]["m"]["k"] == "chk.gs_out_menu"


def test_gs02_the_first_menu_frame_still_has_the_turret_block(full_engine, caplog):
    """24-12-2026 20:12: the first frame of the menu still carried the turret block, so TU01 came again and
    the checks opened a second turret (a second TU03 without reason)."""
    from conftest import run, ship_frame

    caplog.set_level(logging.INFO, logger="bridge.engine")
    f = ship_frame(class_name="DRAK_Cutlass_Red", name="DRAK_Cutlass_Red_1")
    f["turret"] = {"light_amplification": False}
    f["game"] = {"state": "GAME_STATE_IN_GAME"}
    _, _, t = run(full_engine, [f] * 10)
    menu = {"game": {"state": "GAME_STATE_FRONT_END"}, "turret": {"light_amplification": False}}
    out, _, _ = run(full_engine, [menu] + [{"game": {"state": "GAME_STATE_FRONT_END"}}] * 5, start=t)
    assert _codes(caplog, "TU01") == ["TU01 OK - turret: turret block received"]          # once, not again
    assert _codes(caplog, "GS02") == ["GS02 OK - out of the game (menu): turret ended; Razer page on foot"]
    assert out["sc_page"] == full_engine.pages["on_foot"] and full_engine.out_reason == "menu"


def test_gs02_the_checks_open_no_turret_out_of_the_game(caplog):
    caplog.set_level(logging.INFO, logger="bridge.checks")
    p, host = _checks()
    host.engine.left_game, host.engine.out_reason = (0, ""), ""
    host.engine.last = {"sc_in_turret": 1, "sc_game_state": "in_game"}
    p.frame({"turret": {}}, 100.0)
    host.engine.left_game, host.engine.out_reason = (1, "menu"), "menu"       # the first menu frame: turret block still there
    host.engine.last = {"sc_in_turret": 1, "sc_game_state": "menu"}
    p.frame({"turret": {}}, 101.0)
    host.engine.last = {"sc_in_turret": 0, "sc_game_state": "menu"}
    p.frame({}, 101.4)
    assert [r.getMessage() for r in caplog.records] == ["TU03 OK - left the turret (menu); light amplification seen on: no"]
    assert [m["code"] for m in host.sent] == ["GS01", "TU01", "TU03", "GS02", "GS01"]
