"""Gear on foot from Game.log: lines in the format of a real LIVE log (player name and ids made up)."""
from bridge import demo
from bridge.gamefiles import GameLog
from bridge.loadout import Loadout, load_names, pretty
from bridge.simulate import Simulation, foot_frame


def line(cls, port, item, t="2026-12-02T22:52:07.977Z"):
    return (f"<{t}> [Notice] <AttachmentReceived> Player[Someone] Attachment[{cls}_{item}, {cls}, {item}] "
            f"Status[persistent] Port[{port}] Elapsed[56.489761] [Team_CoreGameplayFeatures][Inventory]")


SPAWN = [
    ("body_01_noMagicPocket", "Body_ItemPort", 100),
    ("hdtc_undersuit_01_01_03", "Armor_Undersuit", 101),
    ("rrs_specialist_heavy_arms_04_03_01", "Armor_Arms", 102),
    ("rrs_specialist_heavy_helmet_04_04_01", "Armor_Helmet", 103),
    ("FP_Visor", "helmet_visor", 104),
    ("rrs_specialist_heavy_legs_04_03_01", "Armor_Legs", 105),
    ("crlf_consumable_healing_01", "medPen_attach_1", 106),
    ("crlf_consumable_healing_01", "medPen_attach_2", 107),
    ("crlf_consumable_adrenaline_01", "oxyPen_attach_1", 108),
    ("grin_multitool_01_white01", "utility_attach_2", 109),
    ("grin_multitool_energy_01_mag", "magazine_attach", 110),
    ("crlf_medgun_01_grey01", "wep_sidearm", 111),
    ("rrs_specialist_heavy_core_04_03_01", "Armor_Torso", 112),
    ("rrs_combat_heavy_backpack_01_03_01", "backpack", 113),
    ("lbco_rifle_energy_01_mr01", "wep_stocked_2", 114),
    ("lbco_rifle_energy_01_mag", "magazine_attach", 115),
    ("lbco_rifle_energy_01_mag", "magazine_attach_1", 116),
    ("lbco_rifle_energy_01_mag", "magazine_attach_2", 117),
    ("ksar_gren_frag_01", "grenade_attach_1", 118),
    ("PU_Protos_Head", "Head_ItemPort", 119),
    ("MobiGlas", "mobiglas_attach", 120),
]
NAMES = {"rrs_specialist_heavy_helmet_04_04_01": "Specialist Helmet Test", "hdtc_undersuit_01_01_03": "Lamont Corvus Undersuit",
         "lbco_rifle_energy_01_mr01": "Test Rifle"}


def spawned(clock=None):
    lo = Loadout(names=lambda: NAMES, clock=clock or (lambda: 1796252000.0))
    for cls, port, item in SPAWN:
        assert lo.feed(line(cls, port, item))
    return lo


def test_spawn_gives_the_whole_loadout():
    v = spawned().values()
    assert v["gear_known"] == 1 and v["gear_helmet_state"] == "on"
    assert v["gear_helmet"] == "Specialist Helmet Test"
    assert v["gear_undersuit"] == "Lamont Corvus Undersuit"
    assert v["gear_core"] == "Specialist Heavy Core"          # not in global.ini: made readable
    assert v["gear_backpack"] == "Combat Heavy Backpack"
    assert v["gear_sidearm"] == "Medgun Grey01" and v["gear_back"] == "Test Rifle"
    assert v["gear_hands"] == "" and v["gear_tools"] == "Multitool White01"
    assert (v["gear_medpens"], v["gear_oxypens"], v["gear_grenades"], v["gear_mags"]) == (2, 1, 1, 2)   # by the slot
    assert v["gear_pockets"] == {"pens": [["", 3]], "throwables": [["", 1]], "ammo": [["", 2]]}       # no names known


def test_helmet_off_into_the_hand_and_back_on():
    lo = spawned()
    lo.feed(line("rrs_specialist_heavy_helmet_04_04_01", "weapon_attach_hand_left", 103, "2026-12-02T22:52:46.310Z"))
    lo.feed(line("FP_Visor", "helmet_visor", 104, "2026-12-02T22:52:46.310Z"))
    v = lo.values()
    assert v["gear_helmet_state"] == "hand" and v["gear_helmet"] == "Specialist Helmet Test"
    assert v["gear_hands"] == ""                                # the helmet is listed as the helmet
    lo.feed(line("rrs_specialist_heavy_helmet_04_04_01", "Armor_Helmet", 103, "2026-12-02T22:52:50.836Z"))
    assert lo.values()["gear_helmet_state"] == "on"
    # something else in that hand: the helmet was put away
    lo.feed(line("rrs_specialist_heavy_helmet_04_04_01", "weapon_attach_hand_left", 103))
    lo.feed(line("grin_tractor_01_IASI", "weapon_attach_hand_left", 130))
    v = lo.values()
    assert v["gear_helmet_state"] == "off" and v["gear_helmet"] == "Specialist Helmet Test"
    assert v["gear_hands"] == "Tractor Iasi"


def test_drawing_and_stowing_a_rifle_and_reloading():
    lo = spawned()
    lo.feed(line("lbco_rifle_energy_01_mr01", "weapon_attach_hand_right", 114))
    v = lo.values()
    assert v["gear_hands"] == "Test Rifle" and v["gear_back"] == ""
    lo.feed(line("lbco_rifle_energy_01_mag", "magazine_attach", 116))        # a spare magazine went into the rifle
    assert lo.values()["gear_mags"] == 1
    lo.feed(line("lbco_rifle_energy_01_mr01", "wep_stocked_2", 114))
    v = lo.values()
    assert v["gear_hands"] == "" and v["gear_back"] == "Test Rifle"


def test_a_used_med_pen_leaves_the_hand():
    now = [1796252000.0]
    lo = spawned(clock=lambda: now[0])
    lo.feed(line("crlf_consumable_healing_01", "weapon_attach_hand_right", 106, "2026-12-02T23:33:20.000Z"))
    now[0] = 1796254400.0 + 5          # 5 s after that line
    v = lo.values()
    assert v["gear_hands"] == "Consumable Healing" and v["gear_medpens"] == 1
    now[0] += 30
    assert lo.values()["gear_hands"] == ""


def test_new_spawn_starts_over_and_unknown_lines_are_ignored():
    lo = spawned()
    assert not lo.feed("<2026-12-02T22:52:07.977Z> [Notice] <Query Inventory> Request[10]")
    assert not lo.feed("<2026-12-02T22:52:07.977Z> [Notice] <AttachmentReceived> broken")
    lo.feed(line("body_01_noMagicPocket", "Body_ItemPort", 200))
    lo.feed(line("rsi_odyssey_undersuit_01_01_01", "Armor_Undersuit", 201))
    v = lo.values()
    assert v["gear_core"] == "" and v["gear_helmet_state"] == "none" and v["gear_medpens"] == 0
    assert v["gear_undersuit"] == "Odyssey Undersuit"


def test_names_from_global_ini(tmp_path):
    ini = tmp_path / "global.ini"
    ini.write_text("﻿item_Name_hdtc_undersuit_01_01_03=Lamont Corvus Undersuit\n"
                   "item_Nameklwe_pistol_energy_01=Arclight Pistol\n"
                   "item_Desc_hdtc_undersuit_01_01_03=Not a name\nui_whatever=x\n", encoding="utf-8")
    names = load_names(ini)
    assert names == {"hdtc_undersuit_01_01_03": "Lamont Corvus Undersuit", "klwe_pistol_energy_01": "Arclight Pistol"}
    assert load_names(tmp_path / "missing.ini") == {}
    assert pretty("rrs_specialist_heavy_core_04_03_01") == "Specialist Heavy Core"


def test_game_log_feeds_the_loadout(tmp_path):
    path = tmp_path / "Game.log"
    path.write_text("<2026-12-02T22:50:00.000Z> Log started on Wed Dec 02 Build(13220821)\n"
                    + "\n".join(line(*s) for s in SPAWN) + "\n", encoding="utf-8")
    lo = Loadout(names=lambda: {})
    glog = GameLog(path, lo)
    glog.poll()
    assert lo.values()["gear_helmet_state"] == "on"
    with open(path, "a", encoding="utf-8") as f:
        f.write(line("rrs_specialist_heavy_helmet_04_04_01", "weapon_attach_hand_left", 103) + "\n")
    glog.poll()
    assert lo.values()["gear_helmet_state"] == "hand"
    path.write_text("<2026-12-03T07:00:00.000Z> Log started again Build(13220821)\n", encoding="utf-8")
    glog.poll()                                                   # a new game start: a new file
    assert lo.values()["gear_known"] == 0


def test_helmet_from_the_log_counts_for_the_engine():
    e = Simulation().engine
    assert e.helmet_from_log(True) == {"sc_helmet": 1}
    assert e.process(foot_frame(), 1.0).values["sc_helmet"] == 1   # inside: the log's word stands
    assert e.on_action("helmet") == {"sc_helmet": 0}               # the key still toggles in between
    assert e.helmet_from_log(True) == {"sc_helmet": 1}


def test_demo_writes_gear_lines():
    lo = Loadout(names=lambda: {})
    for ln in demo.gear_lines(-1.0, 4.0):
        lo.feed(ln)
    v = lo.values()
    assert v["gear_helmet_state"] == "hand" and v["gear_core"] == "Heavy Core"
    for ln in demo.gear_lines(4.0, 8.0):
        lo.feed(ln)
    assert lo.values()["gear_helmet_state"] == "on" and lo.values()["gear_back"] == "Rifle Energy"
    assert len(demo.gear_lines(119.0, 1.0)) > 10                  # the loop starts again: a new spawn


# ---------------------------------------------------------------- 5.0: empty slots and pockets (24-12-2026)
def test_a_slot_emptied_in_5_0_is_empty():
    """Star Citizen 5.0 puts the class Default on a slot you emptied."""
    lo = spawned()
    assert lo.feed(line("Default", "Armor_Arms", 900, t="2026-12-02T22:55:00.000Z"))
    assert lo.values()["gear_arms"] == "" and lo.classes()["arms"] == ""
    assert lo.feed(line("Default", "weapon_attach_hand_right", 901, t="2026-12-02T22:55:01.000Z"))
    assert lo.values()["gear_hands"] == ""


def test_a_new_piece_counts_its_pockets_again():
    """Game.log does not say what is in armour you put on, nor when you use a pen: a new core drops the grenades
    and magazines counted before (not those that came with it in the same go), new legs the pens; GL01's note."""
    lo = spawned()                                                    # spawn: 2 med pens, 1 oxy, 1 grenade, 2 mags
    assert lo.pockets_note is None                                   # a spawn names them all: no note
    later = "2026-12-02T23:10:00.000Z"
    lo.feed(line("lbco_rifle_energy_01_mag", "magazine_attach_1", 300, t=later))     # same go as the new core
    lo.feed(line("kap_combat_light_core_02_02_01", "Armor_Torso", 301, t=later))
    v = lo.values()
    assert (v["gear_grenades"], v["gear_mags"], v["gear_medpens"], v["gear_oxypens"]) == (0, 1, 2, 1)
    assert lo.pockets_note == ("Armor_Torso", "new", 2)
    lo.pockets_note = None
    lo.feed(line("kap_combat_light_legs_02_02_01", "Armor_Legs", 302, t="2026-12-02T23:11:00.000Z"))
    v = lo.values()                                                  # the pens and the multitool were in the legs' pockets
    assert (v["gear_medpens"], v["gear_oxypens"], v["gear_tools"]) == (0, 0, "") and lo.pockets_note == ("Armor_Legs", "new", 4)
    lo.pockets_note = None
    lo.feed(line("kap_combat_light_legs_02_02_01", "Armor_Legs", 302, t="2026-12-02T23:12:00.000Z"))  # the same again
    assert lo.pockets_note is None
    lo.feed(line("Default", "Armor_Torso", 303, t="2026-12-02T23:13:00.000Z"))
    assert lo.values()["gear_core"] == "" and lo.values()["gear_mags"] == 0 and lo.pockets_note == ("Armor_Torso", "off", 1)


# ---------------------------------------------------------------- 5.0: what Game.log does not say you took off
def test_another_undersuit_takes_off_everything_else():
    """Another undersuit or flight suit, or none: the game takes off all else you wear, without a line in Game.log
    (seen in the game, 25-12-2026). The hands stay; GL02's note says what went."""
    lo = spawned()
    lo.feed(line("lbco_rifle_energy_01_mr01", "weapon_attach_hand_right", 114, t="2026-12-02T23:00:00.000Z"))
    lo.feed(line("rsi_explorer_undersuit_01_01_concierge", "Armor_Undersuit", 400, t="2026-12-02T23:00:05.000Z"))
    v = lo.values()
    assert (v["gear_core"], v["gear_arms"], v["gear_legs"], v["gear_backpack"], v["gear_sidearm"]) == ("", "", "", "", "")
    assert v["gear_undersuit"] == "Explorer Undersuit Concierge" and v["gear_hands"] == "Test Rifle"
    assert v["gear_helmet_state"] == "off" and v["gear_helmet"] == "Specialist Helmet Test"
    assert v["gear_pockets"] == {"pens": [], "throwables": [], "ammo": []} and v["gear_tools"] == ""
    assert lo.dropped_note == ("undersuit changed", ["helmet", "core", "arms", "legs", "backpack", "sidearm",
                                                     "7 pocket items"])
    lo.dropped_note = None
    lo.feed(line("Default", "Armor_Undersuit", 401, t="2026-12-02T23:01:00.000Z"))
    assert lo.values()["gear_undersuit"] == "" and lo.dropped_note == ("undersuit taken off", [])
    lo.dropped_note = None
    lo.feed(line("rsi_explorer_undersuit_01_01_concierge", "Armor_Undersuit", 400, t="2026-12-02T23:01:00.000Z"))
    assert lo.dropped_note == ("undersuit changed", [])


def test_a_whole_loadout_at_once_stays():
    """A loadout put on in one go (all in the same second) keeps what came with the undersuit; a spawn too."""
    lo = spawned()
    assert lo.dropped_note is None                                   # the spawn's undersuit drops nothing
    t = "2026-12-02T23:05:00.000Z"
    for cls, port, item in [("kap_combat_light_core_02_02_01", "Armor_Torso", 600),
                            ("crlf_consumable_healing_01", "medPen_attach_1", 601),
                            ("vgl_undersuit_01_02_01", "Armor_Undersuit", 602)]:
        lo.feed(line(cls, port, item, t=t))
    v = lo.values()
    assert v["gear_core"] == "Combat Light Core" and v["gear_medpens"] == 1 and v["gear_arms"] == ""
    assert lo.dropped_note == ("undersuit changed", ["helmet", "arms", "legs", "backpack", "sidearm",
                                                     "weapon on the back", "3 pocket items"])


def test_pockets_say_what_is_in_them():
    """Tonight's log (25-12-2026): med pens in oxy pen slots, glow sticks in grenade slots, canisters in magazine
    slots. Named by the item (gear.json's name key when it is not the class), counted by what it is."""
    items = {"crlf_consumable_healing_01": ("FPS_Consumable/MedPack", "crlf_consumable_healing_01"),
             "crlf_consumable_oxygen_01": ("FPS_Consumable/OxygenCap", "crlf_consumable_oxygen_01"),
             "carryable_1h_cu_glowstick_blue": ("WeaponPersonal/Grenade", "un_portable_light_1_a_cyan"),
             "carryable_1h_cu_glowstick_green": ("WeaponPersonal/Grenade", "un_portable_light_1_a_green"),
             "grin_tool_resource_salvage_repair_01_filled": ("WeaponAttachment/Magazine", "grin_tool_01_salvage_mag")}
    names = {"crlf_consumable_healing_01": "MedPen (Hemozal)", "crlf_consumable_oxygen_01": "OxyPen",
             "un_portable_light_1_a_cyan": "Cyan QuikFlarePro", "un_portable_light_1_a_green": "Green QuikFlarePro",
             "grin_tool_01_salvage_mag": "Cambio SRT Canister"}
    lo = Loadout(names=lambda: names, clock=lambda: 1796252000.0, item_of=lambda c: items.get(c.lower()))
    t = "2026-12-24T23:26:35.000Z"
    for i, (cls, port) in enumerate([("crlf_consumable_healing_01", "medPen_attach_1"),
                                     ("crlf_consumable_healing_01", "oxyPen_attach_1"),
                                     ("crlf_consumable_healing_01", "oxyPen_attach_2"),
                                     ("crlf_consumable_oxygen_01", "medPen_attach_2"),
                                     ("Carryable_1H_CU_Glowstick_Blue", "grenade_attach_1"),
                                     ("Carryable_1H_CU_Glowstick_Green", "grenade_attach_2"),
                                     ("Carryable_1H_CU_Glowstick_Green", "grenade_attach_3"),
                                     ("grin_tool_resource_salvage_repair_01_filled", "magazine_attach_1"),
                                     ("some_new_mag", "magazine_attach_2")]):
        lo.feed(line(cls, port, 700 + i, t=t))
    v = lo.values()
    assert v["gear_pockets"] == {"pens": [["MedPen (Hemozal)", 3], ["OxyPen", 1]],
                                 "throwables": [["Cyan QuikFlarePro", 1], ["Green QuikFlarePro", 2]],
                                 "ammo": [["Cambio SRT Canister", 1], ["", 1]]}
    assert (v["gear_medpens"], v["gear_oxypens"], v["gear_grenades"], v["gear_mags"]) == (3, 1, 3, 2)
    lo.feed(line("Carryable_1H_CU_Glowstick_Blue", "weapon_attach_hand_left", 704, t="2026-12-24T23:27:00.000Z"))
    assert lo.values()["gear_hands"] == "Cyan QuikFlarePro"           # the name key names it in a hand too


def test_a_core_taken_off_takes_its_backpack_and_a_hip_helmet_empties_the_head():
    ports = {"rrs_specialist_heavy_core_04_03_01": {"backpack"}}
    lo = Loadout(names=lambda: NAMES, clock=lambda: 1796252000.0, ports_of=lambda c: ports.get(c.lower()))
    for cls, port, item in SPAWN:
        lo.feed(line(cls, port, item))
    lo.feed(line("Default", "Armor_Torso", 500, t="2026-12-02T23:00:00.000Z"))
    assert lo.values()["gear_backpack"] == "" and lo.dropped_note == ("core taken off", ["backpack"])
    lo.feed(line("mrai_flightsuit_helmet_01_05_01", "helmethook_attach", 501, t="2026-12-02T23:01:00.000Z"))
    v = lo.values()
    assert v["gear_helmet_state"] == "off" and lo.classes()["helmet"] == "" and v["gear_helmet"] == "Flightsuit Helmet"
    lo.feed(line("rrs_specialist_heavy_helmet_04_04_01", "Armor_Helmet", 502, t="2026-12-02T23:02:00.000Z"))
    assert lo.values()["gear_helmet_state"] == "on"
