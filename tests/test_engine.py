from bridge.engine import COMPANION_VARIABLES, ENGINE_VARIABLES

from conftest import A, foot_frame, run, ship_frame

NAV = {"ann": {"qdrv": A + "NOMINAL", "shld": A + "OFF", "wpn": A + "MINOR_ON"}, "shields_powered": False}


def test_master_mode_live(live_engine):
    out, _, _ = run(live_engine, [ship_frame()] * 3)
    assert out["sc_master_mode"] == "SCM" and out["sc_page"] == 2
    out, _, _ = run(live_engine, [ship_frame(**NAV)] * 3, start=200)
    assert out["sc_master_mode"] == "NAV" and out["sc_page"] == 3
    assert out["sc_sys_weapons"] == 0 and out["sc_weapons_low"] == 0   # wpn MINOR in NAV = weapons off
    out, _, _ = run(live_engine, [foot_frame()], start=300)
    assert out["sc_master_mode"] == "" and out["sc_page"] == 1 and out["sc_on_foot"] == 1


def test_master_mode_from_game_when_available(full_engine):
    f = ship_frame(master_mode={"mode": "VEHICLE_MASTER_MODE_STEALTH"})
    out, _, _ = run(full_engine, [f] * 2)
    assert out["sc_master_mode"] == "STEALTH" and out["sc_page"] == 2


def test_weapons_low_debounced(live_engine):
    low = ship_frame(ann={"wpn": A + "MINOR_ON"})
    out, _, t = run(live_engine, [ship_frame()] * 2 + [low] * 3, dt=0.1)   # 0.2 s: not yet
    assert out["sc_weapons_low"] == 0
    out, _, _ = run(live_engine, [low] * 5, start=t)
    assert out["sc_weapons_low"] == 1 and out["sc_sys_weapons"] == 1


def test_caution_rotation_count_and_ack_reset(live_engine):
    base = [ship_frame()] * 2
    run(live_engine, base, start=100)
    cool = ship_frame(ann={"cool": A + "MINOR_FLASHING"})
    out, once, t = run(live_engine, [cool] * 8, start=101)        # 0,8 s > ontdenderen
    assert out["sc_caution_text"] == "COOL" and out["sc_caution_level"] == 1
    assert out["sc_caution_flashing"] == 1 and once.get("sc_caution_ack") == 0
    both = ship_frame(ann={"cool": A + "MINOR_FLASHING", "prox": A + "MAJOR_ON"})
    out, once, t = run(live_engine, [both] * 8, start=t)
    assert out["sc_caution_count"] == 2 and out["sc_caution_level"] == 2
    assert out["sc_caution_flashing"] == 0          # PROX (red) does not flash
    assert once.get("sc_caution_ack") == 0          # new lamp: flashing again
    texts = {live_engine.tick(t + i).values["sc_caution_text"] for i in range(4)}
    assert texts == {"PROX", "COOL"}
    # same lamps: no new reset
    _, once, _ = run(live_engine, [both] * 3, start=t + 5)
    assert "sc_caution_ack" not in once


def test_short_lamp_flash_is_ignored(live_engine):
    run(live_engine, [ship_frame()] * 2, start=100)
    flash = ship_frame(ann={"thr": A + "MAJOR_ON"})
    out, _, t = run(live_engine, [flash, ship_frame()], start=101)   # 0.1 s fault (recording 4)
    assert out["sc_sys_engines"] == 0 and out["sc_caution_text"] == "OK"
    out, _, _ = run(live_engine, [flash] * 7, start=t)
    assert out["sc_sys_engines"] == 2 and out["sc_caution_text"] == "THR"


def test_boot_quiet_after_entering_seat(live_engine):
    run(live_engine, [foot_frame()], start=100)
    booting = ship_frame(ann={"shld": A + "MAJOR_ON", "wpn": A + "MAJOR_ON"})
    out, _, t = run(live_engine, [booting] * 20, start=101)
    assert out["sc_booting"] == 1 and out["sc_sys_shields"] == 0 and out["sc_caution_count"] == 0
    out, _, _ = run(live_engine, [ship_frame()] * 2, start=t)
    assert out["sc_booting"] == 0


def test_no_boot_quiet_when_shields_off_in_nav(live_engine):
    out, _, _ = run(live_engine, [ship_frame(**NAV)] * 2)
    assert out["sc_booting"] == 0


def test_op_mode_reset_on_master_switch(live_engine):
    run(live_engine, [ship_frame()] * 2)
    live_engine.set_input("sc_op_mode", "mining")
    out, once, _ = run(live_engine, [ship_frame()], start=150)
    assert out["sc_page"] == 6 and "sc_op_mode" not in once
    out, once, _ = run(live_engine, [ship_frame(**NAV)], start=151)
    assert once["sc_op_mode"] == "none" and out["sc_page"] == 3


def test_scan_mode_has_its_own_page(live_engine):
    run(live_engine, [ship_frame()] * 2)
    live_engine.set_input("sc_op_mode", "scan")
    out, once, _ = run(live_engine, [ship_frame()], start=150)
    assert out["sc_page"] == 10 and "sc_op_mode" not in once


def test_turret_page_and_ground_vehicle(live_engine):
    f = ship_frame()
    f["actor"]["state"]["crew_role"] = "ACTOR_CREW_ROLE_GUNNER"
    out, _, _ = run(live_engine, [f])
    assert out["sc_in_turret"] == 1 and out["sc_page"] == 4


def test_countermeasure_max_and_low(live_engine):
    out, _, t = run(live_engine, [ship_frame(decoy=48, noise=5)])
    assert out["sc_cm_decoy_max"] == 48 and out["sc_cm_decoy_low"] == 0
    out, _, t = run(live_engine, [ship_frame(decoy=10, noise=1)], start=t)
    assert out["sc_cm_decoy_low"] == 1 and out["sc_cm_noise_low"] == 1
    out, _, _ = run(live_engine, [ship_frame(decoy=0, noise=0)], start=t)
    assert out["sc_cm_decoy_low"] == 0 and out["sc_cm_decoy_max"] == 48   # 0 = grey, not "almost out"


def test_ship_profile(live_engine):
    out, _, _ = run(live_engine, [ship_frame()])
    assert (out["sc_can_mining"], out["sc_can_salvage"], out["sc_can_refuel"]) == (1, 1, 0)
    assert out["sc_ship_profile"] == "Hyūn"
    out, _, _ = run(live_engine, [ship_frame(class_name="XYZ_Unknown", name="XYZ_1")], start=200)
    assert (out["sc_can_mining"], out["sc_can_salvage"], out["sc_can_refuel"]) == (1, 1, 1)


def test_at_limit(live_engine):
    live_engine.set_input("sc_fader_left", 120)
    out, _, t = run(live_engine, [ship_frame(speed=150.0)] * 15)
    assert out["sc_at_limit"] == 1
    out, _, _ = run(live_engine, [ship_frame(speed=150.0 + i * 3) for i in range(15)], start=t)
    assert out["sc_at_limit"] == 0
    live_engine.set_input("sc_fader_left", 256)          # slider at max: never "at the limit"
    out, _, _ = run(live_engine, [ship_frame(speed=150.0)] * 15, start=t + 10)
    assert out["sc_at_limit"] == 0


def test_gear_warn(live_engine):
    f = ship_frame(speed=80.0)
    f["vehicle"]["state"]["flight"]["state"]["gear"] = "VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED"
    out, _, _ = run(live_engine, [f])
    assert out["sc_gear"] == 1 and out["sc_gear_warn"] == 1


def test_connected_times_out(live_engine):
    run(live_engine, [ship_frame()], start=100)
    assert live_engine.tick(101).values["sc_connected"] == 1
    assert live_engine.tick(104).values["sc_connected"] == 0
    live_engine.set_link(False, 105)
    run(live_engine, [ship_frame()], start=106)
    assert live_engine.tick(106).values["sc_connected"] == 0


def test_every_output_is_documented(live_engine, full_engine):
    names = set()
    for e in (live_engine, full_engine):
        out, once, _ = run(e, [ship_frame(), foot_frame()])
        names |= set(out) | set(once)
    documented = set(full_engine.variable_names()) | set(COMPANION_VARIABLES)
    assert names - documented == set()
    assert set(ENGINE_VARIABLES) <= names


def test_old_dutch_op_mode_from_companion_is_translated(full_engine):
    assert full_engine.set_input("sc_op_mode", "geen") == "none"
    assert full_engine.inputs["sc_op_mode"] == "none"
    assert full_engine.set_input("sc_op_mode", "raket") == "missile"
    assert full_engine.set_input("sc_op_mode", "salvage") == "salvage"


def test_flashlight_is_counted_by_the_bridge(full_engine):
    first = full_engine.on_action("flashlight")
    assert first["sc_flashlight"] in (0, 1)
    assert full_engine.on_action("flashlight")["sc_flashlight"] == 1 - first["sc_flashlight"]
    assert full_engine.on_action("gear") == {}


def test_ship_label_from_the_game_texts(tmp_path):
    from bridge.ships import Ships, load_vehicle_names, vehicle_label

    ini = tmp_path / "global.ini"
    ini.write_text("﻿vehicle_NameCNOU_Mustang_Alpha=C.O. Mustang Alpha\n"
                   "vehicle_NameCNOU_Mustang_Alpha_short=Mustang Alpha\n"
                   "vehicle_NameANVL_C8R_Pisces_Rescue=Anvil C8R Pisces Rescue\n"
                   "vehicle_NameANVL_C8R_Pisces_Rescue_short=C8R Pisces Rescue\n"
                   "vehicle_NameGAMA_Hyun=Gatac Hyun\nvehicle_NameGAMA_Hyun_Short=Hyun\n"
                   "vehicle_NameDRAK_Cutter=Drake Cutter\nitem_NameFoo=Not a ship\n", encoding="utf-8")
    names = load_vehicle_names(ini)
    assert vehicle_label("CNOU_Mustang_Alpha", names) == "Mustang Alpha"           # the short name
    assert vehicle_label("ANVL_C8R_Pisces", names) == "C8R Pisces Rescue"          # a key that starts with the class
    assert vehicle_label("GAMA_Hyun", names) == "Hyun"                             # _Short in any case
    assert vehicle_label("DRAK_Cutter", names) == "Drake Cutter"                   # no short name: the full one
    assert vehicle_label("AEGS_Vulture_Test", names) == "Vulture Test"             # not in global.ini: tidied up
    assert vehicle_label("", names) == ""
    assert load_vehicle_names(tmp_path / "missing.ini") == {}

    calls = []
    ships = Ships({}, names=lambda: calls.append(1) or names)
    assert ships.variables("CNOU_Mustang_Alpha", True)["sc_ship_label"] == "Mustang Alpha"
    assert ships.variables("GAMA_Hyun", True)["sc_ship_label"] == "Hyun"
    assert ships.variables("GAMA_Hyun", False)["sc_ship_label"] == ""
    assert calls == [1]                                                            # global.ini read once


def test_ground_vehicle_from_the_seat_name():
    from bridge.ships import GROUND_VEHICLES, Ships

    names = {"grin_roc": "Greycat ROC", "grin_roc_ds": "Greycat ROC-DS", "rsi_ursa_rover": "RSI Ursa",
             "orig_x1": "Origin X1"}
    ships = Ships({}, names=lambda: names)                     # no list in ships.yaml: the built-in one
    assert ships.ground_patterns and len(ships.ground_patterns) == sum(map(len, GROUND_VEHICLES.values()))
    assert ships.ground_type("GRIN_ROC_DS_Turret_Mining_930600597383") == "ground"
    assert ships.ground_type("grin_roc_ds") == "ground"                     # case does not matter
    assert ships.ground_type("ORIG_X1_Seat_Driver_12") == "gravlev"
    assert ships.ground_type("CNOU_Mustang_Seat_Pilot_5") == "" and ships.ground_type("") == ""
    assert ships.vehicle_from_seat("GRIN_ROC_DS_Turret_Mining_930600597383") == "GRIN_ROC_DS"
    assert ships.vehicle_from_seat("GRIN_ROC_Dashboard_Driver_1") == "GRIN_ROC"
    assert ships.vehicle_from_seat("RSI_Ursa_Rover_Seat_Driver") == "RSI_Ursa_Rover"
    assert ships.vehicle_from_seat("ORIG_X1_Velocity_Seat_77") == "ORIG_X1"   # only X1 is in global.ini
    assert ships.vehicle_from_seat("KRIG_Newbuggy_Seat_Driver_123") == "KRIG_Newbuggy"
    assert ships.vehicle_from_seat("GRIN_MDC_SCItem_SeatDashboard_Pilot_935425038141") == "GRIN_MDC"
    assert ships.vehicle_from_seat("DRAK_Dragonfly_SCItem_Seat_Pilot_Pink_969602882969") == "DRAK_Dragonfly"
    assert ships.label("GRIN_ROC_DS") == "Greycat ROC-DS"

    own = Ships({"ground_vehicles": {"ground": ["KRIG_*"], "boat": ["*_Boat*"]}})
    assert own.ground_type("KRIG_Newbuggy_Seat_Driver") == "ground"
    assert own.ground_type("MISC_Fishing_Boat_Seat") == "boat"
    assert own.ground_type("GRIN_ROC_DS_Turret") == ""                      # the list replaces the built-in one


def test_ground_vehicle_with_vehicle_data_but_no_type(full_engine):
    f = ship_frame(class_name="TMBL_Cyclone")
    f["vehicle"]["state"].pop("type", None)
    out, _, _ = run(full_engine, [f] * 2)
    assert out["sc_vehicle_type"] == "ground" and out["sc_ground"] == 1 and out["sc_no_vehicle_data"] == 0
    f = ship_frame(class_name="TMBL_Cyclone")                               # type SPACESHIP
    out, _, _ = run(full_engine, [f] * 2, start=50)
    assert out["sc_ground"] == 0                                             # what the game says counts


def test_ship_maker_from_the_full_name(tmp_path):
    from bridge.ships import Ships, load_vehicle_names, vehicle_maker

    ini = tmp_path / "global.ini"
    ini.write_text("vehicle_NameCNOU_Mustang_Alpha=C.O. Mustang Alpha\n"
                   "vehicle_NameMISC_Fury=Mirai Fury\n"
                   "vehicle_NameANVL_C8R_Pisces_Rescue=Anvil C8R Pisces Rescue\n"
                   "vehicle_NameGAMA_Hyun=Gatac Hyun\n"
                   "vehicle_NameRSI_Aurora_MR=RSI Aurora MR\n", encoding="utf-8")
    names = load_vehicle_names(ini)
    assert vehicle_maker("CNOU_Mustang_Alpha", names) == "cnou"
    assert vehicle_maker("MISC_Fury", names) == "mirai"          # the name wins over the class code
    assert vehicle_maker("ANVL_C8R_Pisces", names) == "anvil"
    assert vehicle_maker("GAMA_Hyun", names) == "gatac"
    assert vehicle_maker("RSI_Aurora_MR", names) == "rsi"
    assert vehicle_maker("DRAK_Vulture", names) == "drake"       # not in global.ini: the class code
    assert vehicle_maker("XNAA_SanTokYai", {}) == "aopoa"
    assert vehicle_maker("ABCD_Unknown", names) == "" and vehicle_maker("", names) == ""
    assert Ships({}, names=lambda: names).variables("MISC_Fury", True)["sc_ship_maker"] == "mirai"
    assert Ships({}, names=lambda: names).variables("MISC_Fury", False)["sc_ship_maker"] == ""


def test_ship_maker_from_the_game_files_first(tmp_path, caplog):
    """The game's own maker of the ship (cache/sc/makers.json) picks the theme: the Scythe is Esperia's in the
    game, the Stinger Vanduul's; a newer maker record goes by its code; without it, the ship's name. TH01 each
    time you board a ship."""
    import logging

    from bridge import makers
    from bridge.ships import MAKER_CODES, Ships

    caplog.set_level(logging.INFO, logger="bridge.ships")
    makers.write({"version": 1, "build": "5.0", "makers": {"VNCL_Scythe": "ESPR", "VNCL_Stinger": "VNCL",
                                                           "RSI_Galaxy": "RSI_2025", "GAMA_Hyun": "GAMA_2026",
                                                           "XYZ_Odd": "GREY"}}, tmp_path)
    names = {"vncl_scythe": "Vanduul Scythe", "vncl_stinger": "Esperia Stinger", "xyz_odd": "Aegis Odd"}
    ships = Ships({}, names=lambda: names, makers=lambda: makers.load(tmp_path / makers.FILE))
    assert ships.variables("VNCL_Scythe", True)["sc_ship_maker"] == "esperia"       # not "Vanduul" from its name
    assert ships.variables("VNCL_Stinger", True)["sc_ship_maker"] == "vanduul"      # not "Esperia" from its name
    assert ships.variables("RSI_Galaxy", True)["sc_ship_maker"] == "rsi"
    assert ships.variables("GAMA_Hyun", True)["sc_ship_maker"] == "gatac"
    assert ships.variables("XYZ_Odd", True)["sc_ship_maker"] == "aegis"             # GREY has no theme: its name
    assert ships.variables("DRAK_Cutter", True)["sc_ship_maker"] == "drake"         # not in makers.json: its code
    ships.variables("DRAK_Cutter", True)                                              # still aboard: no new TH01
    ships.variables("", False)
    ships.variables("DRAK_Cutter", True)                                              # boarded again: TH01 again
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("TH01")]
    assert lines == ["TH01 OK - panel theme for VNCL_Scythe: maker ESPR (game files) -> esperia",
                     "TH01 OK - panel theme for VNCL_Stinger: maker VNCL (game files) -> vanduul",
                     "TH01 OK - panel theme for RSI_Galaxy: maker RSI_2025 (game files) -> rsi",
                     "TH01 OK - panel theme for GAMA_Hyun: maker GAMA_2026 (game files) -> gatac",
                     "TH01 OK - panel theme for XYZ_Odd: the ship's name (the game's maker GREY has no theme) -> aegis",
                     "TH01 OK - panel theme for DRAK_Cutter: the ship's name (no maker from the game files) -> drake",
                     "TH01 OK - panel theme for DRAK_Cutter: the ship's name (no maker from the game files) -> drake"]
    assert Ships({}).variables("ABCD_Unknown", True)["sc_ship_maker"] == ""
    assert caplog.records[-1].getMessage() == ("TH01 FAIL - panel theme for ABCD_Unknown: the ship's name (no maker "
                                               "from the game files), no maker known -> the overhead panel")
    assert makers.theme_of("RSI_2026", MAKER_CODES) == "rsi" and makers.theme_of("", MAKER_CODES) == ""
    assert makers.load(tmp_path / "nothing.json") == {}
    (tmp_path / "old.json").write_text('{"version": 0, "makers": {"A": "B"}}')
    assert makers.load(tmp_path / "old.json") == {}


def test_the_other_maker_record_has_its_own_colours(tmp_path, caplog):
    """RSI's and Mirai's themes have the colours of their newer record, Origin's of its older one; the other record
    of each gets its own theme (rsi_classic, mirai_classic, origin_2026). GAMA and GAMA_2026 share one (gatac)."""
    import logging

    from bridge import makers
    from bridge.ships import MAKER_CODES, Ships

    codes = {"RSI": "rsi_classic", "RSI_2025": "rsi", "MRAI": "mirai_classic", "MRAI_2025": "mirai",
             "ORIG": "origin", "ORIG_2026": "origin_2026", "GAMA": "gatac", "GAMA_2026": "gatac"}
    assert {code: makers.theme_of(code, MAKER_CODES) for code in codes} == codes
    caplog.set_level(logging.INFO, logger="bridge.ships")
    data = {"version": 1, "build": "5.0", "makers": {"RSI_Aurora_Mk2": "RSI", "RSI_Galaxy": "RSI_2025",
                                                     "MISC_Fury": "MRAI", "MISC_Razor": "MRAI",
                                                     "MRAI_Guardian": "MRAI_2025", "ORIG_m60": "ORIG_2026",
                                                     "ORIG_100i": "ORIG"}}
    makers.write(data, tmp_path)
    ships = Ships({}, makers=lambda: makers.load(tmp_path / makers.FILE))
    seen = {cls: ships.variables(cls, True)["sc_ship_maker"] for cls in data["makers"]}
    assert seen == {"RSI_Aurora_Mk2": "rsi_classic", "RSI_Galaxy": "rsi", "MISC_Fury": "mirai_classic",
                    "MISC_Razor": "mirai_classic", "MRAI_Guardian": "mirai", "ORIG_m60": "origin_2026",
                    "ORIG_100i": "origin"}
    assert ("TH01 OK - panel theme for RSI_Aurora_Mk2: maker RSI (game files) -> rsi_classic"
            in [r.getMessage() for r in caplog.records])
    assert makers.summary(data) == ("the game's maker of 7 vehicles (own colours: RSI classic 1, Mirai classic 2, "
                                    "Origin 2026 1)")
    from bridge import dash

    assert set(makers.THEMES.values()) <= set(dash.THEMES) and set(makers.LABELS) == set(makers.THEMES.values())


def test_the_makers_come_from_the_ship_records():
    """bridge/makers.py extract: the vehicle's maker record (VehicleComponentParams), else the item's (AttachDef),
    else the first maker it points to (the game's own records, maker paths trial of 01-01-2027)."""
    from bridge import makers

    class DC:
        def __init__(self):
            self.recs = recs
            self.records = [(0, 0, 0, i, bytes.fromhex(f"{i:032x}"), 0, 0) for i in range(len(recs))]

        def record_name(self, i):
            return self.recs[i][0]

        def struct_name(self, sidx):
            return self.recs[sidx][1]

        def record(self, i, depth=6):
            import json

            text = json.dumps(self.recs[i][2]).replace('"id0"', f'"{0:032x}"').replace('"id1"', f'"{1:032x}"')
            return json.loads(text)

    recs = [("SCItemManufacturer.ESPR", "SCItemManufacturer", {}),
            ("SCItemManufacturer.VNCL", "SCItemManufacturer", {}),
            ("EntityClassDefinition.VNCL_Scythe", "EntityClassDefinition", {"Components": [
                {"_type": "VehicleComponentParams", "manufacturer": {"_ref": "id0"}},
                {"_type": "SSeatAccess", "maker": {"_ref": "id1"}},
                {"_type": "SAttachableComponentParams", "AttachDef": {"Manufacturer": {"_ref": "id1"}}}]}),
            ("EntityClassDefinition.VNCL_Stinger", "EntityClassDefinition", {"Components": [
                {"_type": "SAttachableComponentParams", "AttachDef": {"Manufacturer": {"_ref": "id0"}}},
                {"_type": "VehicleComponentParams", "manufacturer": {"_ref": "id1"}}]}),
            ("EntityClassDefinition.ANVL_Item", "EntityClassDefinition", {"Components": [
                {"_type": "SAttachableComponentParams", "AttachDef": {"Manufacturer": {"_ref": "id1"}}}]}),
            ("EntityClassDefinition.DRAK_Other", "EntityClassDefinition", {"x": [{"_ref": "00"}, {"_ref": "id0"}]}),
            ("EntityClassDefinition.DRAK_Nothing", "EntityClassDefinition", {"x": {"_ref": "00"}})]
    data = makers.extract(DC(), ["VNCL_Scythe", "VNCL_Stinger", "ANVL_Item", "DRAK_Other", "DRAK_Nothing",
                                 "NOT_There"], "5.0")
    assert data == {"version": 1, "build": "5.0", "makers": {"VNCL_Scythe": "ESPR", "VNCL_Stinger": "VNCL",
                                                             "ANVL_Item": "VNCL", "DRAK_Other": "ESPR"}}
    assert makers.summary(data) == ("the game's maker of 4 vehicles (own colours: RSI classic 0, Mirai classic 0, "
                                    "Origin 2026 0)")


def test_last_event_and_stream_gaps(full_engine):
    """header.sequence skips by design (the game's frame counter, the stream sends ~20 a second): a gap in the
    game time of more than a second counts as a pause instead."""
    f = ship_frame()
    hdr = lambda seq, ms: {"sequence": str(seq), "game_time_unix_ms": str(ms)}
    seat = dict(f, events={"events": [{"type": "GAME_EVENT_TYPE_ACTOR_ENTER_SEAT"}]}, header=hdr(10, 1000))
    out, once, t = run(full_engine, [seat])
    assert out["sc_last_event"] == "enter_seat" and once["sc_last_event"] == "enter_seat" and out["sc_stream_gaps"] == 0
    out, once, t = run(full_engine, [dict(f, header=hdr(13, 1050)), dict(f, header=hdr(15, 1100))], start=t)
    assert out["sc_last_event"] == "enter_seat" and "sc_last_event" not in once and out["sc_stream_gaps"] == 0
    leave = dict(foot_frame(), events={"events": [{"type": "GAME_EVENT_TYPE_ACTOR_LEAVE_SEAT"}]}, header=hdr(90, 3500))
    out, once, _ = run(full_engine, [leave], start=t)
    assert out["sc_last_event"] == "leave_seat" and once["sc_last_event"] == "leave_seat" and out["sc_stream_gaps"] == 1
    full_engine.set_link(False, t)
    full_engine.set_link(True, t + 1)
    out, _, _ = run(full_engine, [dict(f, header=hdr(3, 9000))], start=t + 2)
    assert out["sc_stream_gaps"] == 0                     # a new link counts again


def test_a_frame_sent_twice_is_skipped(full_engine):
    f = dict(ship_frame(), header={"sequence": "40810", "game_time_unix_ms": "1797593215126"})
    assert full_engine.repeated(f) is False
    assert full_engine.repeated(dict(f)) is True          # the same sequence again (5.0 does this, ~1 in 10)
    assert full_engine.repeated(dict(f, header={"sequence": "40811"})) is False
    assert full_engine.repeated(ship_frame()) is False    # no header (4.x): never skipped


def test_the_tracked_contract_stays_between_revisions(full_engine):
    """5.0 sends a contract's details only when they change; the frames in between carry the revision alone."""
    details = {"contract_id": "aa5a2f0c", "title": "NEW HIRE: Locate Missing Person", "giver_name": "Hockrow Agency",
               "current_objective": {"text": "Go To a wreck site in the Keeger Belt"}, "objectives_total": 1}
    def frame(tc):
        f = ship_frame()
        f["actor"]["state"]["tracked_contract"] = tc
        return f
    out, _, t = run(full_engine, [frame({"revision": 1, "details": dict(details)})])
    assert out["sc_contract_title"] == "NEW HIRE: Locate Missing Person"
    out, _, t = run(full_engine, [frame({"revision": 1}) for _ in range(5)], start=t)
    assert out["sc_contract_title"] == "NEW HIRE: Locate Missing Person" and out["sc_contract_giver"] == "Hockrow Agency"
    assert out["sc_contract_goal"] == "Go To a wreck site in the Keeger Belt" and out["sc_contract_total"] == 1
    out, _, t = run(full_engine, [ship_frame()], start=t)                    # nothing tracked any more
    assert out["sc_contract_title"] == ""
    out, _, _ = run(full_engine, [frame({"revision": 2})], start=t)          # a revision without details: unknown
    assert out["sc_contract_title"] == ""


def test_the_heading_only_near_a_planet(full_engine):
    """The heading is a planet's: in space (no ground in radar range, no air) the game keeps sending a
    number without meaning, so sc_heading is empty there and sc_heading_on 0."""
    def at(radar, air):
        f = ship_frame()
        ins = f["vehicle"]["state"]["flight"]["instruments"]
        ins.update(heading=254.4, radar_altitude=radar)
        if air is not None:
            ins["atmospheric_density"] = air
        return f
    out, _, _ = run(full_engine, [at(3.4e38, None)] * 2)
    assert (out["sc_heading"], out["sc_heading_dir"], out["sc_heading_on"]) == ("", "", 0)
    out, _, _ = run(full_engine, [at(3.4e38, 0.0)] * 2, start=100)
    assert out["sc_heading_on"] == 0
    out, _, _ = run(full_engine, [at(820.0, 1.2)] * 2, start=200)
    assert (out["sc_heading"], out["sc_heading_dir"], out["sc_heading_on"]) == (254, "W", 1)
    out, _, _ = run(full_engine, [at(3.4e38, 0.4)] * 2, start=300)       # high up, still in the air
    assert out["sc_heading"] == 254
