"""Your setup: the devices that belong to it, and the game's joystick numbers.

At the first setup (or under Core > Your setup) you choose which of the connected devices count:
only those give a notice when they are missing. A device that is new gets one question: does it
count? Nothing here is about one person's sticks: it is all what you chose, in config.yaml:

  devices:
    chosen: true                       # you made the choice (until then: one friendly question)
    count: [Thrustmaster T.16000M, Logitech Extreme 3D]
    ignore: [Xbox Wireless Controller]

Star Citizen numbers the joysticks js1, js2 … in the order Windows (or Wine) finds them, and keeps the
bindings by number (actionmaps.xml: <options type="joystick" instance="2" Product="…"/>). So when a
device that came before the bridge's virtual joystick is missing, the game gives the virtual one a
lower number, and buttons through it land on another action. The guard below says so beforehand.

Linux reads /proc/bus/input/devices (readable without rights); on Windows the list stays unknown.
"""
from __future__ import annotations

import re
from pathlib import Path

INPUT_DEVICES = Path("/proc/bus/input/devices")
KINDS = (("pedals", r"pedal|rudder"), ("throttle", r"throttle|tws|quadrant"),
         ("gamepad", r"xbox|x-box|gamepad|game ?pad|controller|dualsense|dualshock|wireless pad|8bitdo|switch pro"),
         ("wheel", r"wheel|racing"))


def norm(text: str) -> str:
    return " ".join((text or "").split()).lower()


def tidy(name: str) -> str:
    """'Logitech Logitech Extreme 3D' -> 'Logitech Extreme 3D' (the kernel repeats the maker)."""
    words = " ".join((name or "").split()).split(" ")
    if len(words) > 1 and words[0].lower() == words[1].lower():
        words = words[1:]
    return re.sub(r"\s*\{[0-9A-Fa-f-]+\}\s*$", "", " ".join(words))


def same(a: str, b: str) -> bool:
    """One device under two names: the game's Product, the kernel's name or what you chose."""
    x, y = norm(tidy(a)), norm(tidy(b))
    return bool(x and y) and (x == y or x in y or y in x)


def kind_of(name: str) -> str:
    low = norm(name)
    return next((k for k, pat in KINDS if re.search(pat, low)), "joystick")


def connected(path: Path = INPUT_DEVICES) -> list[dict] | None:
    """Joysticks, throttles, pedals and gamepads connected now: [{name, kind, js}], in the kernel's order.
    None when this PC cannot say (Windows, no /proc)."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    out: list[dict] = []
    for block in text.split("\n\n"):
        name, js = "", None
        for line in block.splitlines():
            if line.startswith("N: Name="):
                name = line[8:].strip().strip('"')
            elif line.startswith("H: Handlers="):
                js = next((h for h in line[12:].split() if re.fullmatch(r"js\d+", h)), None)
        if name and js and not any(same(name, d["name"]) for d in out):
            out.append({"name": tidy(name), "kind": kind_of(name), "js": js})
    return out


def game_numbers(profile_devices: dict[str, str]) -> dict[int, str]:
    """{1: 'Thrustmaster T.16000M', 2: …} from actionmaps.xml (keybinds.read_profile().devices)."""
    out = {}
    for code, name in (profile_devices or {}).items():
        m = re.fullmatch(r"js(\d+)", code)
        if m:
            out[int(m.group(1))] = tidy(name)
    return dict(sorted(out.items()))


def state(cfg: dict, now: list[dict] | None, game: dict[int, str], bridge: str = "SC Bridge",
          bridge_on: bool = True) -> dict:
    """Your setup for the window and the notices.

    rows: every device known from your choice, from what is connected and from the game's numbers, each
    with whether it counts (True, False, or None = not decided), whether it is connected, and its jsN in
    the game. missing: counted devices that are not connected. new: connected ones not decided yet.
    shift: when a missing device comes before the bridge's joystick in the game, the number it will get."""
    dev = cfg.get("devices") or {}
    count = [str(n) for n in dev.get("count") or []]
    ignore = [str(n) for n in dev.get("ignore") or []]
    chosen = bool(dev.get("chosen"))
    rows: list[dict] = []

    def row(name: str) -> dict:
        for r in rows:
            if same(r["name"], name):
                return r
        r = {"name": tidy(name), "kind": kind_of(name), "counts": None, "connected": None, "game_js": None,
             "bridge": same(name, bridge)}
        rows.append(r)
        return r

    for n in count:
        row(n)["counts"] = True
    for n in ignore:
        r = row(n)
        if r["counts"] is None:
            r["counts"] = False
    for js, name in game.items():
        row(name)["game_js"] = js
    for d in now or []:
        r = row(d["name"])
        r["connected"], r["kind"] = True, d["kind"]
    if now is not None:
        for r in rows:
            if r["connected"] is None:
                r["connected"] = False
    for r in rows:
        if r["bridge"]:
            r["counts"] = True                      # the bridge's own joystick always belongs
            r["kind"] = "from the bridge"
            if not bridge_on:
                r["connected"] = None               # not made while the bridge's joystick is off
    known = now is not None
    missing = [r for r in rows if known and r["counts"] and r["connected"] is False and not r["bridge"]]
    new = [r for r in rows if known and r["connected"] and r["counts"] is None and not r["bridge"]]
    bridge_js = next((r["game_js"] for r in rows if r["bridge"] and r["game_js"]), None)
    shift = None
    if bridge_js:
        before = [r for r in rows if r["game_js"] and r["game_js"] < bridge_js and not r["bridge"]]
        gone = [r for r in before if r["connected"] is False]
        if gone and known:
            shift = {"now": bridge_js, "next": bridge_js - len(gone), "because": [r["name"] for r in gone]}
    rows.sort(key=lambda r: (r["game_js"] or 99, not r["connected"], r["name"].lower()))
    return {"chosen": chosen, "known": known, "rows": rows, "missing": missing, "new": new,
            "bridge": bridge, "bridge_js": bridge_js, "shift": shift}


def choose(cfg: dict, op: str, name: str) -> tuple[list[str], list[str]]:
    """count / ignore / forget one device: the new devices.count and devices.ignore lists."""
    dev = cfg.get("devices") or {}
    count = [n for n in (dev.get("count") or []) if not same(n, name)]
    ignore = [n for n in (dev.get("ignore") or []) if not same(n, name)]
    name = tidy(name)
    if op == "count":
        count.append(name)
    elif op == "ignore":
        ignore.append(name)
    elif op != "forget":
        raise ValueError(f"unknown choice: {op}")
    return count, ignore
