"""The monitors of this PC, and which of them are touchscreens.

    python -m bridge.displays          list them (the same as in the setup window)

Monitors come from the desktop: kscreen-doctor (KDE), hyprctl (Hyprland), swaymsg (Sway) or the
Windows API. Elsewhere (GNOME, X11) only the connected monitors from /sys/class/drm are known,
without their position. Make and model come from the monitor's EDID.

Touchscreens are input devices that point straight at the screen (INPUT_PROP_DIRECT), read from
/proc/bus/input/devices. Which monitor a touchscreen belongs to is the desktop's choice:

- KDE: KWin knows per device (org.kde.KWin.InputDevice outputName; System Settings > Touchscreen);
- Hyprland: input:touchdevice:output in hyprland.conf (or [[Auto]]);
- Sway: map_to_output in the sway config, which swaymsg does not report;
- Windows: every touch and pen device belongs to one monitor (GetPointerDevices).

When the desktop does not say, a touchscreen whose name contains the monitor's model name is
shown as "probably" that monitor. Nothing is changed here: this only looks.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable

from . import system

DRM = Path("/sys/class/drm")
INPUT_DEVICES = Path("/proc/bus/input/devices")

INPUT_PROP_DIRECT = 0x01
ABS_X = 0x00
ABS_MT_POSITION_X = 0x35
BTN_TOOL_PEN = 0x140
BTN_TOUCH = 0x14A


# ------------------------------------------------------------------ EDID
# The usual EDID maker codes (PNP ids); others are shown as they are.
MAKERS = {"ACR": "Acer", "AOC": "AOC", "AUS": "ASUS", "BNQ": "BenQ", "DEL": "Dell", "GBT": "Gigabyte",
          "GSM": "LG", "HWP": "HP", "IVM": "iiyama", "LEN": "Lenovo", "MSI": "MSI", "PHL": "Philips",
          "SAM": "Samsung", "SNY": "Sony", "VSC": "ViewSonic", "XMI": "Xiaomi", "HKC": "HKC", "AOU": "AOU"}


def label(make: str, model: str) -> str:
    """'Dell P2419H' from DEL + 'DELL P2419H', without saying the maker twice."""
    make = MAKERS.get(make, make or "")
    if model and make and make.lower() in model.lower():
        return model
    return " ".join(p for p in (make, model) if p)


def edid_info(data: bytes) -> dict:
    """Make (PNP id), model name, serial and size in cm from an EDID block; {} when it is not one."""
    if len(data) < 128 or data[:8] != b"\x00\xff\xff\xff\xff\xff\xff\x00":
        return {}
    word = (data[8] << 8) | data[9]
    make = "".join(chr(((word >> s) & 0x1F) + 64) for s in (10, 5, 0))
    out = {"make": make, "model": "", "serial": "", "cm": (data[21], data[22])}
    for i in (54, 72, 90, 108):
        d = data[i:i + 18]
        if d[:3] == b"\x00\x00\x00" and d[3] in (0xFC, 0xFF):
            text = d[5:18].split(b"\x0a")[0].decode("cp437", "replace").strip()
            out["model" if d[3] == 0xFC else "serial"] = text
    return out


def edid_for(name: str, drm: Path = DRM) -> dict:
    """EDID of a connector by its name (DP-2, HDMI-A-1), as the Wayland desktops call it."""
    for path in sorted(drm.glob(f"card*-{name}/edid")):
        try:
            info = edid_info(path.read_bytes())
        except OSError:
            continue
        if info:
            return info
    return {}


def drm_connected(drm: Path = DRM) -> list[str]:
    """Connector names with a monitor on them (for desktops that cannot list their monitors)."""
    names = []
    for status in sorted(drm.glob("card*-*/status")):
        try:
            if status.read_text().strip() == "connected":
                names.append(status.parent.name.split("-", 1)[1])
        except OSError:
            continue
    return names


# ------------------------------------------------------------------ monitors per desktop
def _json(run, cmd: list[str]):
    try:
        res = run(cmd, capture_output=True, text=True, timeout=5)
        return json.loads(res.stdout) if res.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _monitor(name, x, y, w, h, primary=False, make="", model="") -> dict:
    return {"name": str(name), "x": int(x), "y": int(y), "w": int(w), "h": int(h), "primary": bool(primary),
            "make": make or "", "model": model or ""}


def monitors_kde(run=subprocess.run) -> list[dict]:
    from .panel import outputs                      # kscreen-doctor -j; the panel uses the same list

    return [_monitor(o["name"], o["x"], o["y"], o["w"], o["h"], o["primary"]) for o in outputs(run)]


def monitors_hyprland(run=subprocess.run) -> list[dict]:
    out = []
    for m in _json(run, ["hyprctl", "monitors", "-j"]) or []:
        if m.get("disabled"):
            continue
        scale = float(m.get("scale") or 1.0)
        w, h = m.get("width", 0), m.get("height", 0)
        if int(m.get("transform") or 0) % 2:         # 1, 3, 5, 7: turned a quarter
            w, h = h, w
        out.append(_monitor(m.get("name", "?"), m.get("x", 0), m.get("y", 0), round(w / scale), round(h / scale),
                            make=m.get("make"), model=m.get("model")))
        out[-1]["workspace"] = (m.get("activeWorkspace") or {}).get("id")
    return out


def monitors_sway(run=subprocess.run) -> list[dict]:
    out = []
    for o in _json(run, ["swaymsg", "-t", "get_outputs", "-r"]) or []:
        if not o.get("active", True):
            continue
        r = o.get("rect") or {}
        out.append(_monitor(o.get("name", "?"), r.get("x", 0), r.get("y", 0), r.get("width", 0), r.get("height", 0),
                            o.get("primary"), o.get("make"), o.get("model")))
    return out


def monitors_windows() -> list[dict]:                 # pragma: no cover - only on Windows
    from . import windows as win

    return [_monitor(m["name"].lstrip("\\.").upper(), m["x"], m["y"], m["width"], m["height"], m["primary"])
            for m in win.monitors()]


def monitors_drm(drm: Path = DRM) -> list[dict]:
    """Only names (GNOME, X11 and others): no position, so the panel cannot be placed on them."""
    return [dict(_monitor(n, 0, 0, 0, 0), placed=False) for n in drm_connected(drm)]


def monitors(desktop: str | None = None, run=subprocess.run, drm: Path = DRM) -> list[dict]:
    """The monitors with make and model; 'primary' = the main one (or the one at 0,0)."""
    if system.IS_WINDOWS:                            # pragma: no cover
        found = monitors_windows()
    else:
        d = desktop or _desktop()
        found = {"kde": monitors_kde, "hyprland": monitors_hyprland, "sway": monitors_sway}.get(d, lambda run: [])(run)
        if not found:
            found = monitors_drm(drm)
        for m in found:
            info = edid_for(m["name"], drm)
            m["make"] = m["make"] or info.get("make", "")
            m["model"] = m["model"] or info.get("model", "")
            if info.get("cm") and any(info["cm"]):
                m["cm"] = list(info["cm"])
    if found and not any(m["primary"] for m in found):
        main = next((m for m in found if m["x"] == 0 and m["y"] == 0), found[0])
        main["primary"] = True
    for m in found:
        m.setdefault("placed", True)
        m["label"] = label(m.get("make", ""), m.get("model", ""))
    return found


def _desktop() -> str:
    from .focus import desktop

    return desktop()


# ------------------------------------------------------------------ touchscreens
def _bits(words: str) -> int:
    """A bitmask from /proc/bus/input/devices: hex words, most significant first, 64 bits each."""
    value = 0
    for w in words.split():
        value = (value << 64) | int(w, 16)
    return value


def touchscreens(path: Path = INPUT_DEVICES) -> list[dict]:
    """Input devices that point straight at a screen: touch (and pen displays)."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    found = []
    for block in text.split("\n\n"):
        name, event, props, keys, abs_, ids = "", None, 0, 0, 0, {}
        for line in block.splitlines():
            if line.startswith("N: Name="):
                name = line[8:].strip().strip('"')
            elif line.startswith("I: "):
                ids = dict(p.split("=", 1) for p in line[3:].split() if "=" in p)
            elif line.startswith("H: Handlers="):
                event = next((h for h in line[12:].split() if h.startswith("event")), None)
            elif line.startswith("B: PROP="):
                props = _bits(line[8:])
            elif line.startswith("B: KEY="):
                keys = _bits(line[7:])
            elif line.startswith("B: ABS="):
                abs_ = _bits(line[7:])
        if not event or not props & (1 << INPUT_PROP_DIRECT):
            continue
        if not abs_ & ((1 << ABS_MT_POSITION_X) | (1 << ABS_X)):
            continue
        pen = bool(keys & (1 << BTN_TOOL_PEN)) and not abs_ & (1 << ABS_MT_POSITION_X)
        found.append({"name": name, "event": event, "kind": "pen" if pen else "touch",
                      "id": f"{ids.get('Vendor', '0000')}:{ids.get('Product', '0000')}"})
    return found


def links_kde(touch: list[dict], run=subprocess.run) -> dict[str, str]:
    """event -> monitor name, from KWin (empty = KWin decides by itself)."""
    if not shutil.which("busctl"):
        return {}
    out = {}
    for t in touch:
        res = _json(run, ["busctl", "--user", "--json=short", "get-property", "org.kde.KWin",
                          f"/org/kde/KWin/InputDevice/{t['event']}", "org.kde.KWin.InputDevice", "outputName"])
        if isinstance(res, dict) and res.get("data"):
            out[t["event"]] = str(res["data"])
    return out


def links_hyprland(touch: list[dict], run=subprocess.run) -> dict[str, str]:
    """Hyprland maps every touchscreen to one monitor (input:touchdevice:output), or chooses itself."""
    res = _json(run, ["hyprctl", "getoption", "input:touchdevice:output", "-j"])
    value = str((res or {}).get("str") or "").strip()
    if not value or value.startswith("[["):         # [[Auto]] / [[Empty]]
        return {}
    return {t["event"]: value for t in touch}


def guess(t: dict, mons: list[dict]) -> str | None:
    """The monitor whose model name is in the touchscreen's name, when exactly one fits."""
    name = t["name"].lower()
    hits = [m["name"] for m in mons if len(m.get("model") or "") >= 4 and m["model"].lower() in name]
    return hits[0] if len(hits) == 1 else None


LINK_HINT = {
    "kde": "System Settings > Touchscreen: choose the monitor for it.",
    "hyprland": "hyprland.conf: input { touchdevice { output = <monitor> } }",
    "sway": "sway config: input <id> map_to_output <monitor>",
    "gnome": "GNOME links a touchscreen to the monitor it comes with by itself.",
    "windows": "Control Panel > Tablet PC Settings > Setup.",
}


def survey(desktop: str | None = None, run=subprocess.run, drm: Path = DRM, devices: Path = INPUT_DEVICES) -> dict:
    """Monitors with their touchscreens, and touchscreens that belong to no known monitor."""
    if system.IS_WINDOWS:                            # pragma: no cover
        return survey_windows()
    d = desktop or _desktop()
    mons = monitors(d, run, drm)
    touch = touchscreens(devices)
    links = {"kde": links_kde, "hyprland": links_hyprland}.get(d, lambda t, run: {})(touch, run) if touch else {}
    names = {m["name"] for m in mons}
    loose = []
    for m in mons:
        m["touch"] = []
    for t in touch:
        target, sure = links.get(t["event"]), True
        if target not in names:
            target, sure = guess(t, mons), False
        if target in names:
            mon = next(m for m in mons if m["name"] == target)
            mon["touch"].append({"name": t["name"], "kind": t["kind"], "sure": sure})
        else:
            loose.append({"name": t["name"], "kind": t["kind"]})
    return {"desktop": d, "monitors": mons, "loose": loose, "hint": LINK_HINT.get(d, "")}


def survey_windows() -> dict:                         # pragma: no cover - only on Windows
    from . import windows as win

    mons = monitors()
    by_name = {m["name"]: m for m in mons}
    for m in mons:
        m["touch"] = []
    loose = []
    for p in win.pointer_devices():
        mon = by_name.get(p["monitor"].lstrip("\\.").upper())
        entry = {"name": p["name"] or ("Pen" if p["kind"] == "pen" else "Touchscreen"), "kind": p["kind"], "sure": True}
        (mon["touch"] if mon else loose).append(entry)
    return {"desktop": "windows", "monitors": mons, "loose": loose, "hint": LINK_HINT["windows"]}


def describe(s: dict) -> list[str]:
    lines = []
    for m in s["monitors"]:
        size = f"{m['w']}x{m['h']} at {m['x']},{m['y']}" if m.get("placed", True) else "(position unknown)"
        what = m.get("label") or label(m.get("make", ""), m.get("model", ""))
        touch = ", ".join(f"{t['name']}{'' if t['sure'] else ' (probably)'}" for t in m["touch"]) or "no"
        lines.append(f"{m['name']:10} {size:24} {what:24} touch: {touch}" + ("  (main)" if m["primary"] else ""))
    for t in s["loose"]:
        lines.append(f"Touchscreen not linked to a monitor: {t['name']}")
    if s["loose"] and s["hint"]:
        lines.append("  " + s["hint"])
    return lines


def main(argv: list[str] | None = None, out: Callable[[str], None] = print) -> int:
    s = survey()
    if not s["monitors"]:
        out("No monitors found.")
    for line in describe(s):
        out(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
