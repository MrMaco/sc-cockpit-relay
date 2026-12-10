"""Tests for bridge/scdata.py: reading Data.p4k (zip64 + zstd) and CryXmlB, listing actions."""
import struct
import xml.etree.ElementTree as ET
import zlib

import pytest

from bridge import scdata


# ---------------------------------------------------------------- helpers to make test files
def zstd_compress(data: bytes) -> bytes:
    try:
        from compression import zstd
        return zstd.compress(data)
    except ImportError:
        pass
    zstandard = pytest.importorskip("zstandard")
    return zstandard.ZstdCompressor().compress(data)


def to_cryxml(root: ET.Element) -> bytes:
    order = []

    def walk(el, parent):
        idx = len(order)
        order.append((el, parent))
        for child in el:
            walk(child, idx)

    walk(root, -1)
    index = {id(el): i for i, (el, _) in enumerate(order)}
    strings, cache = bytearray(b"\x00"), {"": 0}

    def s(t):
        if t not in cache:
            cache[t] = len(strings)
            strings.extend(t.encode() + b"\x00")
        return cache[t]

    attrs, children, nodes = [], [], []
    for el, parent in order:
        first_attr = len(attrs)
        attrs += [(s(k), s(v)) for k, v in el.attrib.items()]
        first_child = len(children)
        children += [index[id(c)] for c in el]
        nodes.append(struct.pack("<IIHHiiii", s(el.tag), s((el.text or "").strip()), len(el.attrib), len(el),
                                 parent, first_attr, first_child, 0))
    node_pos = 8 + 36
    attr_pos = node_pos + 28 * len(nodes)
    child_pos = attr_pos + 8 * len(attrs)
    str_pos = child_pos + 4 * len(children)
    body = (b"".join(nodes) + b"".join(struct.pack("<II", *a) for a in attrs)
            + b"".join(struct.pack("<I", c) for c in children) + bytes(strings))
    head = struct.pack("<9I", 44 + len(body), node_pos, len(nodes), attr_pos, len(attrs),
                       child_pos, len(children), str_pos, len(strings))
    return b"CryXmlB\x00" + head + body


def make_p4k(path, files, local_sig=b"PK\x03\x14"):
    """Small zip64 archive like Data.p4k: local header PK\\x03\\x14, ZIP64 fields, method 100 = zstd."""
    buf, cd = bytearray(), bytearray()
    for name, (data, method) in files.items():
        if method == 100:
            comp = zstd_compress(data)
        elif method == 8:
            c = zlib.compressobj(wbits=-15)
            comp = c.compress(data) + c.flush()
        else:
            comp = data
        nm, off = name.encode(), len(buf)
        xl = struct.pack("<HHQQ", 1, 16, len(data), len(comp))
        buf += local_sig + struct.pack("<HHHHHIIIHH", 45, 0, method, 0, 0, 0, 0xFFFFFFFF, 0xFFFFFFFF, len(nm), len(xl))
        buf += nm + xl + comp
        xc = struct.pack("<HHQQQ", 1, 24, len(data), len(comp), off) + struct.pack("<HH", 0x5002, 2) + b"\x00\x00"
        cd += b"PK\x01\x02" + struct.pack("<HHHHHHIIIHHHHHII", 45, 45, 0, method, 0, 0, 0, 0xFFFFFFFF, 0xFFFFFFFF,
                                          len(nm), len(xc), 0, 0, 0, 0, 0xFFFFFFFF) + nm + xc
    cd_off = len(buf)
    buf += cd
    z64 = len(buf)
    n = len(files)
    buf += b"PK\x06\x06" + struct.pack("<QHHIIQQQQ", 44, 45, 45, 0, 0, n, n, len(cd), cd_off)
    buf += b"PK\x06\x07" + struct.pack("<IQI", 0, z64, 1)
    buf += b"PK\x05\x06" + struct.pack("<HHHHIIH", 0, 0, 0xFFFF, 0xFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0)
    path.write_bytes(bytes(buf))


PROFILE = """<profile version="1" optionsVersion="2">
 <actionmap name="spaceship_mining" UILabel="@ui_CGMining" UICategory="@ui_CCSpaceFlight">
  <action name="v_toggle_mining_laser_fire" activationMode="press" keyboard=" " UILabel="@ui_CIMiningFire">
   <mouse input="mouse1"/>
  </action>
  <action name="v_toggle_mining_mode" keyboard="m" joystick=" " UILabel="@ui_CIMiningMode"/>
 </actionmap>
 <actionmap name="spaceship_targeting_advanced" UILabel="@ui_CGTargetingAdv">
  <action name="v_target_cycle_hostile_reset" UILabel="@ui_CIHostileReset">
   <keyboard><inputdata input="lalt+5"/><inputdata input="np_5"/></keyboard>
   <joystick input="button3"/>
  </action>
 </actionmap>
</profile>"""

INI = ("﻿ui_CCSpaceFlight=Flight\nui_CIMiningFire,P=Fire Mining Laser\nui_CIMiningMode=Mining Mode\n"
       "ui_CIHostileReset=Cycle Hostile Targets - Reset (nearest)\n; comment=no\n")


@pytest.fixture
def game(tmp_path):
    gdir = tmp_path / "LIVE"
    gdir.mkdir()
    make_p4k(gdir / "Data.p4k", {
        "Data/Objects/something.mtl": (b"x" * 50, 0),
        "Data\\Libs\\Config\\defaultProfile.xml": (to_cryxml(ET.fromstring(PROFILE)), 100),
        "Data/Localization/english/global.ini": (INI.encode("utf-8"), 8),
    })
    return gdir


# ---------------------------------------------------------------- tests
def test_cryxml_round_trip():
    root = scdata.cryxml_to_element(to_cryxml(ET.fromstring(PROFILE)))
    acts = [a.get("name") for a in root.iter("action")]
    assert acts == ["v_toggle_mining_laser_fire", "v_toggle_mining_mode", "v_target_cycle_hostile_reset"]
    hostile = root.find(".//action[@name='v_target_cycle_hostile_reset']")
    assert [d.get("input") for d in hostile.iter("inputdata")] == ["lalt+5", "np_5"]
    assert root.find("actionmap").get("UICategory") == "@ui_CCSpaceFlight"


def test_text_xml_also_accepted():
    root = scdata.cryxml_to_element(b"\xef\xbb\xbf" + PROFILE.encode())
    assert root.tag == "profile"


def test_p4k_find_and_read(game):
    with scdata.P4K(game / "Data.p4k") as pak:
        assert len(pak.entries) == 3
        entry = pak.find(scdata.PROFILE_SUFFIX)          # backslashes and capitals do not matter
        assert entry and entry.method == 100 and 0x5002 in entry.extra_ids
        assert scdata.cryxml_to_element(pak.read(entry)).tag == "profile"
        assert pak.read(pak.find("something.mtl")) == b"x" * 50
        assert pak.read(pak.find(scdata.INI_SUFFIX)).decode("utf-8-sig").startswith("ui_CCSpaceFlight")
        assert [e.name for e in pak.search(r"localization")] == ["Data/Localization/english/global.ini"]


def test_standard_local_header_also_works(tmp_path):
    make_p4k(tmp_path / "Data.p4k", {"a.txt": (b"hallo", 0)}, local_sig=b"PK\x03\x04")
    with scdata.P4K(tmp_path / "Data.p4k") as pak:
        assert pak.read(pak.entries[0]) == b"hallo"


def test_not_a_zip(tmp_path):
    (tmp_path / "Data.p4k").write_bytes(b"not a zip" * 10)
    with pytest.raises(scdata.ScDataError):
        scdata.P4K(tmp_path / "Data.p4k")


def test_ini_and_actions():
    labels = scdata.parse_ini(INI.lstrip("﻿"))
    assert labels["ui_ciminingfire"] == "Fire Mining Laser"
    assert "; commentaar" not in labels
    rows = {a.name: a for a in scdata.actions(ET.fromstring(PROFILE), labels)}
    fire = rows["v_toggle_mining_laser_fire"]
    assert (fire.actionmap, fire.label, fire.category) == ("spaceship_mining", "Fire Mining Laser", "Flight")
    assert fire.defaults == {"keyboard": [], "mouse": ["mouse1"], "joystick": [], "gamepad": []}
    assert rows["v_toggle_mining_mode"].defaults["keyboard"] == ["m"]
    hostile = rows["v_target_cycle_hostile_reset"]
    assert hostile.defaults["keyboard"] == ["lalt+5", "np_5"] and hostile.defaults["joystick"] == ["button3"]
    assert hostile.category == "@ui_CGTargetingAdv"      # unknown key stays visible


def test_main_writes_cache(game, tmp_path, capsys):
    out = tmp_path / "out"
    assert scdata.main(["--game-dir", str(game), "--out", str(out)]) == 0
    assert "3 actions in 2 actionmaps (2 with a default key)" in capsys.readouterr().out
    tsv = (out / "actions.tsv").read_text(encoding="utf-8").splitlines()
    assert tsv[0].startswith("actionmap\taction\tname")
    assert "spaceship_mining\tv_toggle_mining_laser_fire\tFire Mining Laser" in tsv[1]
    rows = scdata.load_actions(out)
    assert [r.name for r in rows][-1] == "v_target_cycle_hostile_reset"
    assert scdata.action_maps(out)["v_toggle_mining_mode"] == {"spaceship_mining"}
    assert scdata.action_maps(tmp_path / "empty") is None


def test_main_list_and_missing(game, tmp_path, capsys):
    assert scdata.main(["--game-dir", str(game), "--list", "config"]) == 0
    assert "defaultProfile.xml" in capsys.readouterr().out
    assert scdata.main(["--game-dir", str(tmp_path / "nowhere")]) == 2


def test_main_puts_a_ptu_folder_in_its_own_cache(game, tmp_path, monkeypatch, capsys):
    ptu = game.rename(tmp_path / "PTU")
    monkeypatch.setattr(scdata.config, "resolve", lambda rel: tmp_path / rel)    # config.yaml says LIVE
    assert scdata.main(["--game-dir", str(ptu)]) == 0
    assert (tmp_path / "cache" / "sc-PTU" / "actions.tsv").exists() and not (tmp_path / "cache" / "sc").exists()
    other = ptu.rename(tmp_path / "Games")                                         # not named after a channel
    assert scdata.main(["--game-dir", str(other)]) == 0
    assert (tmp_path / "cache" / "sc" / "actions.tsv").exists()


def test_an_action_on_hold_has_its_delay():
    profile = ET.fromstring('<profile><actionmap name="spaceship_power">'
                            '<action name="v_engineering_assignment_weapons_max" onHold="1" holdTriggerDelay="0.25" keyboard="f5"/>'
                            '<action name="v_engineering_assignment_weapons_increase" activationMode="tap" keyboard="f5"/>'
                            '</actionmap></profile>')
    held, tapped = scdata.actions(profile, {})
    assert held.press_threshold == 0.25 and tapped.press_threshold < 0.25
