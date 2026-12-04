"""bridge/displays.py: monitors per desktop, EDID, touchscreens and the monitor they belong to."""
import json
import subprocess

from bridge import displays


def edid(make="DEL", model="DELL P2419H", serial="ABC123", cm=(53, 30)) -> bytes:
    word = sum((ord(c) - 64) << s for c, s in zip(make, (10, 5, 0)))
    data = bytearray(128)
    data[:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
    data[8], data[9] = word >> 8, word & 0xFF
    data[21], data[22] = cm
    for at, tag, text in ((54, 0xFC, model), (72, 0xFF, serial)):
        data[at:at + 5] = bytes([0, 0, 0, tag, 0])
        data[at + 5:at + 18] = (text.encode() + b"\n").ljust(13, b" ")[:13]
    return bytes(data)


def bits(*numbers) -> str:
    value = sum(1 << n for n in numbers)
    words = []
    while value:
        words.append(value & (2**64 - 1))
        value >>= 64
    return " ".join(f"{w:x}" for w in reversed(words)) or "0"


def device(name, event, prop=(), key=(), abs_=(), vendor="222a", product="0001"):
    return (f"I: Bus=0003 Vendor={vendor} Product={product} Version=0110\nN: Name=\"{name}\"\n"
            f"P: Phys=usb-0000:00:14.0-3/input0\nH: Handlers=mouse1 {event} \nB: PROP={bits(*prop)}\n"
            f"B: EV=1b\nB: KEY={bits(*key)}\nB: ABS={bits(*abs_)}\n")


DEVICES = "\n".join([
    device("ILITEK ILITEK-TP", "event7", prop=(1,), key=(330,), abs_=(0, 1, 0x2F, 0x35, 0x36, 0x39)),
    device("Wacom One Pen Display Pen", "event9", prop=(1,), key=(0x140, 330), abs_=(0, 1, 0x18),
           vendor="056a", product="03a6"),
    device("Logitech G502", "event3", key=(0x110, 0x111), abs_=()),
    device("ELAN Touchpad", "event5", prop=(0, 2), key=(330,), abs_=(0, 1, 0x35)),   # not direct: a touchpad
    device("ASUS MB16AMT Touch", "event11", prop=(1,), key=(330,), abs_=(0, 1, 0x35, 0x36)),
])


def run_with(answers: dict):
    """A fake subprocess.run: the answer is chosen by a word in the command."""
    def run(cmd, **kw):
        joined = " ".join(cmd)
        for word, out in answers.items():
            if word in joined:
                return subprocess.CompletedProcess(cmd, 0, stdout=out if isinstance(out, str) else json.dumps(out),
                                                   stderr="")
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="unknown")
    return run


def drm(tmp_path, monitors: dict):
    for name, (status, data) in monitors.items():
        d = tmp_path / "drm" / f"card1-{name}"
        d.mkdir(parents=True)
        (d / "status").write_text(status + "\n")
        (d / "edid").write_bytes(data)
    return tmp_path / "drm"


def test_edid_make_model_serial_size():
    info = displays.edid_info(edid())
    assert info == {"make": "DEL", "model": "DELL P2419H", "serial": "ABC123", "cm": (53, 30)}
    assert displays.edid_info(b"not an edid") == {}


def test_touchscreens_from_proc(tmp_path):
    f = tmp_path / "devices"
    f.write_text(DEVICES)
    found = displays.touchscreens(f)
    assert [(t["name"], t["event"], t["kind"]) for t in found] == [
        ("ILITEK ILITEK-TP", "event7", "touch"),
        ("Wacom One Pen Display Pen", "event9", "pen"),
        ("ASUS MB16AMT Touch", "event11", "touch")]
    assert found[0]["id"] == "222a:0001"
    assert displays.touchscreens(tmp_path / "missing") == []


def test_monitors_hyprland_and_sway():
    hypr = [{"name": "DP-1", "make": "Dell", "model": "P2419H", "width": 2560, "height": 1440, "x": 0, "y": 0,
             "scale": 1.0, "transform": 0, "activeWorkspace": {"id": 1}},
            {"name": "HDMI-A-1", "make": "", "model": "", "width": 1280, "height": 800, "x": 2560, "y": 0,
             "scale": 2.0, "transform": 1, "activeWorkspace": {"id": 5}},
            {"name": "DP-3", "disabled": True}]
    mons = displays.monitors_hyprland(run_with({"hyprctl monitors": hypr}))
    assert [(m["name"], m["w"], m["h"], m["workspace"]) for m in mons] == [("DP-1", 2560, 1440, 1), ("HDMI-A-1", 400, 640, 5)]
    sway = [{"name": "eDP-1", "active": True, "primary": False, "make": "BOE", "model": "0x0BCA",
             "rect": {"x": 0, "y": 0, "width": 1920, "height": 1200}},
            {"name": "DP-2", "active": False, "rect": {}}]
    assert [m["name"] for m in displays.monitors_sway(run_with({"get_outputs": sway}))] == ["eDP-1"]


def test_survey_kde_links_from_kwin(tmp_path, monkeypatch):
    monkeypatch.setattr(displays.shutil, "which", lambda n: "/usr/bin/" + n)
    monkeypatch.setattr(displays, "monitors_kde", lambda run: [
        displays._monitor("DP-1", 0, 0, 2560, 1440, True), displays._monitor("HDMI-A-1", 2560, 0, 1024, 600)])
    (tmp_path / "devices").write_text(DEVICES)
    d = drm(tmp_path, {"DP-1": ("connected", edid()), "HDMI-A-1": ("connected", edid("AUS", "MB16AMT"))})
    run = run_with({"InputDevice/event7": {"type": "s", "data": "HDMI-A-1"},
                    "InputDevice/event9": {"type": "s", "data": ""},
                    "InputDevice/event11": {"type": "s", "data": ""}})
    s = displays.survey("kde", run, d, tmp_path / "devices")
    by = {m["name"]: m for m in s["monitors"]}
    assert by["DP-1"]["model"] == "DELL P2419H" and by["DP-1"]["cm"] == [53, 30] and by["DP-1"]["primary"]
    assert by["DP-1"]["label"] == "DELL P2419H" and by["HDMI-A-1"]["label"] == "ASUS MB16AMT"
    assert displays.label("XYZ", "") == "XYZ" and displays.label("", "") == ""
    touch = by["HDMI-A-1"]["touch"]
    assert {"name": "ILITEK ILITEK-TP", "kind": "touch", "sure": True} in touch       # KWin says so
    assert {"name": "ASUS MB16AMT Touch", "kind": "touch", "sure": False} in touch    # same model name
    assert s["loose"] == [{"name": "Wacom One Pen Display Pen", "kind": "pen"}]
    assert "Touchscreen" in s["hint"]
    lines = displays.describe(s)
    assert any("HDMI-A-1" in line and "ILITEK" in line and "(probably)" in line for line in lines)
    assert any("not linked" in line and "Wacom" in line for line in lines)


def test_survey_hyprland_global_output_and_auto(tmp_path):
    (tmp_path / "devices").write_text(device("ILITEK ILITEK-TP", "event7", prop=(1,), key=(330,), abs_=(0, 1, 0x35)))
    d = drm(tmp_path, {})
    hypr = [{"name": "DP-1", "width": 1920, "height": 1080, "x": 0, "y": 0, "scale": 1, "transform": 0},
            {"name": "DP-2", "width": 800, "height": 480, "x": 1920, "y": 0, "scale": 1, "transform": 0}]
    s = displays.survey("hyprland", run_with({"hyprctl monitors": hypr, "touchdevice:output": {"str": "DP-2"}}),
                        d, tmp_path / "devices")
    assert [len(m["touch"]) for m in s["monitors"]] == [0, 1] and s["monitors"][0]["primary"]
    s = displays.survey("hyprland", run_with({"hyprctl monitors": hypr, "touchdevice:output": {"str": "[[Auto]]"}}),
                        d, tmp_path / "devices")
    assert s["loose"] == [{"name": "ILITEK ILITEK-TP", "kind": "touch"}]


def test_other_desktops_know_only_the_connected_monitors(tmp_path):
    (tmp_path / "devices").write_text("")
    d = drm(tmp_path, {"DP-1": ("connected", edid()), "HDMI-A-2": ("disconnected", b"")})
    s = displays.survey("gnome", run_with({}), d, tmp_path / "devices")
    assert [(m["name"], m["placed"], m["model"]) for m in s["monitors"]] == [("DP-1", False, "DELL P2419H")]
    assert "position unknown" in displays.describe(s)[0]
