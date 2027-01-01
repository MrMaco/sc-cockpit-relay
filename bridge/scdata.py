"""Extract Star Citizen's default key profile and English texts from Data.p4k (read-only).

  python -m bridge.scdata                 # game folder from config.yaml, writes to cache/sc/
  python -m bridge.scdata --game-dir DIR  # another LIVE/PTU folder (…/PTU writes to cache/sc-PTU/)
  python -m bridge.scdata --list config   # shows which files in Data.p4k look like 'config'

What it makes (in cache/sc/, not in git):
  defaultProfile.xml   all actions with their default bindings (converted from binary CryXmlB)
  global.ini           English texts (labels of the actions)
  actions.tsv          per action: actionmap, name, English name, keyboard, joystick, mouse
  signatures.json      scan signatures of rocks and salvage, and where they spawn
                       (from the game database Data/Game2.dcb: bridge/datacore.py, bridge/signatures.py)
  vehicles.json        every vehicle's name, where its 3D model is in Data.p4k and the parts on it
                       (thrusters, guns, landing gear); the panel draws the ship you sit in from that
                       (bridge/scgeom.py, bridge/models.py)
  power.json           every vehicle's power: segments of the power plant, and per system (weapons,
                       engines, shields, coolers ...) how many it takes (bridge/shippower.py)
  and what the plugins that are on make of the game files (Plugin.game_data): the plugin missions
  missions.json, every contract with what it pays and every blueprint (bridge/plugins/processors/missions/),
  the plugin crafting crafting.json, every recipe with its slots, costs and what quality does in each
  (bridge/plugins/processors/crafting/), the plugin fleet loadouts.json, every vehicle's factory
  loadout with sizes and grades, and parts.json, every vehicle's component slots and the components that fit
  them (bridge/plugins/processors/fleet/), the plugin figure figure.json,
  where the body's parts and every armour item's models are (bridge/plugins/processors/figure/), and the
  plugin gamelog gear.json, which cores carry a backpack and what every pocket item is
  (bridge/plugins/sources/gamelog/)

Data.p4k is a zip archive (ZIP64) in which most files are compressed with zstd.
Nothing is written to the game folder. Run this again after every patch.
"""
from __future__ import annotations

import argparse
import io
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass
from pathlib import Path

from . import config

PROFILE_SUFFIX = "libs/config/defaultprofile.xml"
INI_SUFFIX = "localization/english/global.ini"
DATACORE_SUFFIX = "data/game2.dcb"
DEVICES = ("keyboard", "mouse", "joystick", "gamepad")


class ScDataError(Exception):
    pass


# ---------------------------------------------------------------- reading Data.p4k (zip)
@dataclass
class Entry:
    name: str
    method: int
    csize: int
    usize: int
    offset: int          # start of the local file header
    flags: int
    extra_ids: tuple[int, ...]


def _zstd(data: bytes) -> bytes:
    try:
        from compression import zstd  # Python 3.14 and newer
        return zstd.decompress(data)
    except ImportError:
        pass
    try:
        import zstandard
    except ImportError as err:
        raise ScDataError("No zstd available: use Python 3.14 or install 'zstandard' (pip install zstandard).") from err
    reader = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(data), read_across_frames=True)
    return reader.read()


class P4K:
    """Minimal reader for Data.p4k: only the directory and single files."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.fh = open(self.path, "rb")
        self.entries = self._read_directory()

    def close(self):
        self.fh.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _read_at(self, offset: int, size: int) -> bytes:
        self.fh.seek(offset)
        data = self.fh.read(size)
        if len(data) != size:
            raise ScDataError(f"Unexpected end of {self.path.name} at position {offset}.")
        return data

    def _locate_directory(self) -> tuple[int, int, int]:
        size = self.path.stat().st_size
        tail_len = min(size, 65536 + 22)
        tail = self._read_at(size - tail_len, tail_len)
        pos = tail.rfind(b"PK\x05\x06")
        if pos < 0:
            raise ScDataError(f"{self.path.name} does not look like a zip archive (no end of central directory found).")
        eocd = size - tail_len + pos
        _, _, _, _, count, cd_size, cd_offset, _ = struct.unpack_from("<4sHHHHIIH", tail, pos)
        if count == 0xFFFF or cd_size == 0xFFFFFFFF or cd_offset == 0xFFFFFFFF:
            loc = self._read_at(eocd - 20, 20)
            if loc[:4] != b"PK\x06\x07":
                raise ScDataError("ZIP64 locator is missing.")
            (z64_offset,) = struct.unpack_from("<Q", loc, 8)
            rec = self._read_at(z64_offset, 56)
            if rec[:4] != b"PK\x06\x06":
                raise ScDataError("ZIP64 end of central directory is missing.")
            count, cd_size, cd_offset = struct.unpack_from("<QQQ", rec, 32)
        return count, cd_size, cd_offset

    def _read_directory(self) -> list[Entry]:
        count, cd_size, cd_offset = self._locate_directory()
        cd = self._read_at(cd_offset, cd_size)
        entries: list[Entry] = []
        pos = 0
        while pos + 46 <= len(cd) and cd[pos:pos + 4] == b"PK\x01\x02":
            flags, method = struct.unpack_from("<HH", cd, pos + 8)
            csize, usize, nlen, xlen, clen = struct.unpack_from("<IIHHH", cd, pos + 20)
            (lho,) = struct.unpack_from("<I", cd, pos + 42)
            name = cd[pos + 46:pos + 46 + nlen].decode("utf-8", "replace")
            extra = cd[pos + 46 + nlen:pos + 46 + nlen + xlen]
            ids = []
            x = 0
            while x + 4 <= len(extra):
                tag, ln = struct.unpack_from("<HH", extra, x)
                ids.append(tag)
                if tag == 0x0001:   # ZIP64: only the fields that are 'full' in the header
                    body, y = extra[x + 4:x + 4 + ln], 0
                    if usize == 0xFFFFFFFF and y + 8 <= len(body):
                        (usize,) = struct.unpack_from("<Q", body, y); y += 8
                    if csize == 0xFFFFFFFF and y + 8 <= len(body):
                        (csize,) = struct.unpack_from("<Q", body, y); y += 8
                    if lho == 0xFFFFFFFF and y + 8 <= len(body):
                        (lho,) = struct.unpack_from("<Q", body, y); y += 8
                x += 4 + ln
            entries.append(Entry(name, method, csize, usize, lho, flags, tuple(ids)))
            pos += 46 + nlen + xlen + clen
        if count and len(entries) != count:
            raise ScDataError(f"Directory incomplete: read {len(entries)} of {count} files.")
        return entries

    def find(self, suffix: str) -> Entry | None:
        """File whose path (case-insensitive, / or \\) ends in suffix."""
        want = suffix.lower().replace("\\", "/")
        hits = [e for e in self.entries if e.name.lower().replace("\\", "/").endswith(want)]
        return min(hits, key=lambda e: len(e.name)) if hits else None

    def search(self, pattern: str) -> list[Entry]:
        rx = re.compile(pattern, re.I)
        return [e for e in self.entries if rx.search(e.name)]

    def read(self, entry: Entry) -> bytes:
        return _read_entry(self.fh, entry)


def _read_entry(fh, entry: Entry, expect_name: bool = False) -> bytes:
    """One file from an open Data.p4k; expect_name: check that the file at that place is still that file."""
    fh.seek(entry.offset)
    head = fh.read(30)
    if len(head) < 30 or head[:4] not in (b"PK\x03\x04", b"PK\x03\x14"):
        raise ScDataError(f"No file header for {entry.name}.")
    nlen, xlen = struct.unpack_from("<HH", head, 26)
    if expect_name:
        name = fh.read(nlen).decode("utf-8", "replace")
        if name.lower().replace("\\", "/") != entry.name.lower().replace("\\", "/"):
            raise ScDataError(f"Data.p4k has changed: {name} where {entry.name} was.")
    fh.seek(entry.offset + 30 + nlen + xlen)
    raw = fh.read(entry.csize)
    if len(raw) != entry.csize:
        raise ScDataError(f"Unexpected end of Data.p4k in {entry.name}.")
    try:
        if entry.method == 0:
            data = raw
        elif entry.method == 8:
            data = zlib.decompress(raw, -15)
        elif entry.method == 100:
            data = _zstd(raw)
        else:
            raise ScDataError(f"Unknown compression method {entry.method} for {entry.name}.")
    except ScDataError:
        raise
    except Exception as err:
        raise ScDataError(f"Unpacking {entry.name} failed ({err}); possibly encrypted "
                          f"(extra fields {[hex(i) for i in entry.extra_ids]}).") from err
    if entry.usize and len(data) != entry.usize:
        raise ScDataError(f"{entry.name}: {len(data)} bytes unpacked, {entry.usize} expected.")
    return data


def read_entries(p4k_path: str | Path, entries: list[Entry]) -> list[bytes]:
    """Files from Data.p4k by their place (as an earlier run noted it), without reading its directory.
    Each place is checked: after a patch the files move, and then this says so."""
    with open(p4k_path, "rb") as fh:
        return [_read_entry(fh, e, expect_name=True) for e in entries]


# ---------------------------------------------------------------- CryXmlB → XML
def cryxml_to_element(data: bytes) -> ET.Element:
    """Convert a CryEngine binary XML file (CryXmlB). Plain text XML works too."""
    stripped = data.lstrip(b"\xef\xbb\xbf \t\r\n")
    if stripped.startswith(b"<"):
        return ET.fromstring(stripped)
    if not data.startswith(b"CryXmlB\x00"):
        raise ScDataError("Unknown XML format (neither CryXmlB nor text).")
    (_, node_pos, node_count, attr_pos, attr_count,
     child_pos, child_count, str_pos, str_size) = struct.unpack_from("<9I", data, 8)
    strings = data[str_pos:str_pos + str_size]

    def text(offset: int) -> str:
        end = strings.find(b"\x00", offset)
        return strings[offset:end if end >= 0 else len(strings)].decode("utf-8", "replace")

    attrs = [struct.unpack_from("<II", data, attr_pos + 8 * i) for i in range(attr_count)]
    children = [struct.unpack_from("<I", data, child_pos + 4 * i)[0] for i in range(child_count)]
    nodes = [struct.unpack_from("<IIHHiiii", data, node_pos + 28 * i) for i in range(node_count)]
    if not nodes:
        raise ScDataError("CryXmlB without nodes.")

    elements: list[ET.Element | None] = [None] * len(nodes)

    def build(i: int) -> ET.Element:
        tag, content, n_attr, _n_child, _parent, first_attr, _first_child, _ = nodes[i]
        el = ET.Element(text(tag))
        for k, v in attrs[first_attr:first_attr + n_attr]:
            el.set(text(k), text(v))
        if content:
            body = text(content)
            if body:
                el.text = body
        elements[i] = el
        return el

    root = build(0)
    stack = [0]
    while stack:
        i = stack.pop()
        _, _, _, n_child, _, _, first_child, _ = nodes[i]
        kids = children[first_child:first_child + n_child] if n_child else []
        for k in kids:
            elements[i].append(build(k))
        stack.extend(reversed(kids))
    return root


# ---------------------------------------------------------------- texts and actions
def parse_ini(text: str) -> dict[str, str]:
    """global.ini: lines 'key=text'. Keys sometimes end in ',P'; that is dropped."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        if "=" not in line or line.lstrip().startswith(("#", ";")):
            continue
        key, value = line.split("=", 1)
        out[key.strip().split(",", 1)[0].lower()] = value.strip()
    return out


def label(key: str | None, labels: dict[str, str]) -> str:
    if not key:
        return ""
    return labels.get(key.lstrip("@").lower(), key)


def device_inputs(action: ET.Element, device: str) -> list[str]:
    """Default input of an action for one device (attribute, <device input=…> or <inputdata>)."""
    found = []
    value = action.get(device)
    if value is not None and value.strip():
        found.append(value.strip())
    for child in action.findall(device):
        if (child.get("input") or "").strip():
            found.append(child.get("input").strip())
        found += [d.get("input").strip() for d in child.iter("inputdata") if (d.get("input") or "").strip()]
    return list(dict.fromkeys(found))


@dataclass
class ActionInfo:
    actionmap: str
    name: str
    label: str
    category: str
    activation: str
    defaults: dict[str, list[str]]
    press_threshold: float = -1.0   # how long (s) to hold before the action fires (delayed_press etc.)
    option_group: str = ""          # options group of an axis (e.g. mining_throttle: invert, curve)


def activation_modes(profile: ET.Element) -> dict[str, float]:
    """name -> pressTriggerThreshold (s; -1 = immediately) from <ActivationModes>."""
    out = {}
    for mode in profile.iter("ActivationMode"):
        try:
            out[mode.get("name", "")] = float(mode.get("pressTriggerThreshold", "-1"))
        except ValueError:
            out[mode.get("name", "")] = -1.0
    return out


def actions(profile: ET.Element, labels: dict[str, str]) -> list[ActionInfo]:
    out = []
    modes = activation_modes(profile)
    for amap in profile.iter("actionmap"):
        cat = label(amap.get("UICategory") or amap.get("UILabel"), labels)
        for act in amap.findall("action"):
            out.append(ActionInfo(
                actionmap=amap.get("name", ""),
                name=act.get("name", ""),
                label=label(act.get("UILabel"), labels),
                category=cat,
                activation=act.get("activationMode", ""),
                defaults={d: device_inputs(act, d) for d in DEVICES},
                press_threshold=_hold_delay(act) or modes.get(act.get("activationMode", ""), -1.0),
                option_group=act.get("optionGroup", ""),
            ))
    return out


def _hold_delay(act: ET.Element) -> float:
    """An action that fires on holding (onHold="1" holdTriggerDelay="0.25": the Power Triangle's max/min)."""
    if act.get("onHold") != "1":
        return 0.0
    try:
        return max(0.0, float(act.get("holdTriggerDelay", "0") or 0))
    except ValueError:
        return 0.0


def write_tsv(rows: list[ActionInfo], path: Path) -> None:
    head = ["actionmap", "action", "name", "category", "activation", *DEVICES]
    lines = ["\t".join(head)]
    for r in rows:
        lines.append("\t".join([r.actionmap, r.name, r.label, r.category, r.activation,
                                *(" | ".join(r.defaults[d]) for d in DEVICES)]))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def action_maps(out_dir: Path) -> dict[str, set[str]] | None:
    """action -> actionmaps according to the extracted default profile, or None if it is not there (yet)."""
    path = Path(out_dir) / "defaultProfile.xml"
    if not path.exists():
        return None
    out: dict[str, set[str]] = {}
    for amap in ET.parse(path).getroot().iter("actionmap"):
        for act in amap.findall("action"):
            out.setdefault(act.get("name", ""), set()).add(amap.get("name", ""))
    return out


def defaults_index(out_dir: Path) -> dict[tuple[str, str], ActionInfo] | None:
    """(actionmap, action) -> ActionInfo from the extracted default profile, or None if it is not there."""
    if not (Path(out_dir) / "defaultProfile.xml").exists():
        return None
    return {(a.actionmap, a.name): a for a in load_actions(Path(out_dir))}


def load_actions(out_dir: Path) -> list[ActionInfo]:
    """Read the previously extracted files again (for bindings.py)."""
    profile = ET.parse(out_dir / "defaultProfile.xml").getroot()
    ini = out_dir / "global.ini"
    labels = parse_ini(ini.read_text(encoding="utf-8-sig", errors="replace")) if ini.exists() else {}
    return actions(profile, labels)


# ---------------------------------------------------------------- opdrachtregel
def peak_memory_mb() -> int | None:
    """The most memory this process used so far, in MB (None where the system does not tell: Windows)."""
    try:
        import resource
    except ImportError:
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(peak // (1 << 20) if sys.platform == "darwin" else peak // 1024)   # macOS: bytes; Linux: KB


def gd01(started: float, loaded: float, times: list[tuple[str, float, bool]]) -> str:
    """The run's log line (docs/log-codes.md): how long it took, each part, which failed, the peak memory."""
    import time

    failed = [name for name, _s, ok in times if not ok]
    parts = ", ".join(f"{name} {s:.1f} s" + ("" if ok else " FAILED") for name, s, ok in times)
    peak = peak_memory_mb()
    head = (f"GD01 OK - game data read in {time.monotonic() - started:.1f} s" if not failed else
            f"GD01 FAIL - game data read in {time.monotonic() - started:.1f} s, {len(failed)} of {len(times)} parts "
            f"failed ({', '.join(failed)})")
    return f"{head}: the database {loaded:.1f} s; {parts}" + (f"; peak memory {peak} MB" if peak else "")


def extract_game_data(pak: P4K, labels: dict[str, str], out_dir: Path, build: str = "",
                      plugins_on: tuple = ()) -> list[str]:
    """From the game database: signatures.json and vehicles.json, and what the plugins in plugins_on make of it
    (Plugin.game_data); a line per file for the summary. A part that fails says so and never stops the rest.
    Every part reads the database through one reader (bridge/gamedb.py: GameDB), so what more than one of them
    needs is read once; the last line is GD01: how long each part took."""
    import time

    from . import datacore, scanim, scgeom, shippower, signatures
    from .gamedb import GameDB

    started = time.monotonic()
    entry = pak.find(DATACORE_SUFFIX)
    if entry is None:
        return ["signatures, vehicle shapes: Data/Game2.dcb not found"]
    try:
        dc = datacore.DataCore(pak.read(entry))
    except (datacore.DataCoreError, ScDataError) as err:
        return [f"signatures, vehicle shapes: the game database could not be read ({err})"]
    db = GameDB(dc, labels)
    loaded = time.monotonic() - started
    times: list[tuple[str, float, bool]] = []
    notes = []

    def timed(name: str, t0: float, before: int) -> None:
        ok = not any(": the game database could not be read" in n or ": the game files could not be read" in n
                     for n in notes[before:])
        times.append((name, time.monotonic() - t0, ok))

    t0, before = time.monotonic(), len(notes)
    try:
        data = signatures.extract(dc, labels, build, db)
        signatures.write(data, out_dir)
        notes.append(f"{len(data['deposits'])} scan signatures at {len(data['locations'])} places "
                     f"→ {out_dir / signatures.FILE}")
    except (datacore.DataCoreError, KeyError, ValueError, IndexError, TypeError) as err:
        notes.append(f"signatures: the game database could not be read ({err})")
    timed("signatures", t0, before)
    t0, before = time.monotonic(), len(notes)
    ship_classes: list[str] = []
    try:
        by_name = {e.name.lower().replace("\\", "/"): e for e in pak.entries}

        def read(path: str) -> bytes | None:
            e = by_name.get("data/" + path.lower().replace("\\", "/"))
            return pak.read(e) if e else None

        found = scgeom.vehicles(dc, labels, read, db)
        ship_classes = list(found)
        moving = scanim.add_poses(found, read)
        index = scgeom.index(pak.entries, found, pak.path.stat().st_size, build)
        scgeom.write(index, out_dir)
        parts = sum(1 for v in index["vehicles"].values() for p in v["parts"] if p[3])
        notes.append(f"{len(index['vehicles'])} vehicle shapes ({len(index['files'])} models, {parts} parts "
                     f"on them, {moving} with parts that move for landing or VTOL) → {out_dir / scgeom.FILE}")
    except (datacore.DataCoreError, KeyError, ValueError, IndexError, TypeError) as err:
        notes.append(f"vehicle shapes: the game database could not be read ({err})")
    timed("vehicle shapes", t0, before)
    t0, before = time.monotonic(), len(notes)
    try:
        from . import makers

        if ship_classes:
            who = makers.extract(dc, ship_classes, build)
            written = str(makers.write(who, out_dir))
            home = str(Path.home())
            if len(home) > 1 and written.startswith(home):
                written = "~" + written[len(home):]
            notes.append(f"TH02 OK - makers from the game files: {makers.summary(who)}, for the panel's theme "
                         f"→ {written}")
        else:
            notes.append("TH02 FAIL - makers: no vehicles found, so the panel's theme goes by the ship's name")
    except (datacore.DataCoreError, KeyError, ValueError, IndexError, TypeError, OSError) as err:
        notes.append(f"TH02 FAIL - makers: the game database could not be read ({err})")
    timed("makers", t0, before)
    t0, before = time.monotonic(), len(notes)
    try:
        power = shippower.extract(dc, build, db)
        shippower.write(power, out_dir)
        notes.append(f"power of {len(power['vehicles'])} vehicles (pips) → {out_dir / shippower.FILE}")
    except (datacore.DataCoreError, KeyError, ValueError, IndexError, TypeError) as err:
        notes.append(f"power pips: the game database could not be read ({err})")
    timed("power", t0, before)
    if plugins_on:
        from .plugins import GameData

        files = {e.name.lower().replace("\\", "/"): e for e in pak.entries}

        def read_file(path: str) -> bytes | None:
            e = files.get("data/" + path.lower().replace("\\", "/"))
            return pak.read(e) if e else None

        game = GameData(dc=dc, labels=labels, read=read_file, out_dir=out_dir, build=build,
                        entry=lambda path: files.get("data/" + path.lower().replace("\\", "/")),
                        p4k_size=pak.path.stat().st_size, db=db)
        for cls in plugins_on:
            t0, before = time.monotonic(), len(notes)
            try:
                notes += cls.game_data(game)
            except Exception as err:  # noqa: BLE001  (a plugin's part must not stop the rest)
                notes.append(f"{cls.name}: the game files could not be read ({type(err).__name__}: {err})")
            timed(cls.name, t0, before)
    notes.append(gd01(started, loaded, times))
    return notes


def extract(p4k_path: Path, out_dir: Path, notes: list[str] | None = None,
            plugins_on: tuple = ()) -> list[ActionInfo]:
    out_dir.mkdir(parents=True, exist_ok=True)
    with P4K(p4k_path) as pak:
        prof_entry = pak.find(PROFILE_SUFFIX)
        if prof_entry is None:
            raise ScDataError(f"{PROFILE_SUFFIX} not found in {p4k_path.name}. "
                              "Try: python -m bridge.scdata --list profile")
        profile = cryxml_to_element(pak.read(prof_entry))
        ini_entry = pak.find(INI_SUFFIX)
        ini_text = pak.read(ini_entry).decode("utf-8-sig", "replace") if ini_entry else ""
        if notes is not None:
            from .gamefiles import build_version

            notes.extend(extract_game_data(pak, parse_ini(ini_text), out_dir,
                                           build_version(p4k_path.parent) or "", plugins_on))
    tree = ET.ElementTree(profile)
    ET.indent(tree, space=" ")
    tree.write(out_dir / "defaultProfile.xml", encoding="utf-8", xml_declaration=True)
    if ini_text:
        (out_dir / "global.ini").write_text(ini_text, encoding="utf-8")
    rows = actions(profile, parse_ini(ini_text))
    write_tsv(rows, out_dir / "actions.tsv")
    return rows


CHANNELS = ("LIVE", "PTU", "EPTU", "TECH-PREVIEW", "HOTFIX")


def plugin_parts(cfg: dict) -> tuple:
    """The plugins that are on and make something of the game files (Plugin.game_data)."""
    from .plugins import Plugin, known, on

    return tuple(cls for _, cls in sorted(known().items())
                 if on(cfg, cls) and cls.game_data.__func__ is not Plugin.game_data.__func__)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bridge.scdata",
                                 description="Extract the default profile and texts from Data.p4k (read-only)")
    ap.add_argument("--game-dir", help="LIVE or PTU folder (default: the one from config.yaml)")
    ap.add_argument("--out", help="output folder (default cache/sc, or cache/sc-PTU for PTU: the channel of "
                                  "--game-dir when it is named after one, else the one from config.yaml)")
    ap.add_argument("--list", metavar="PATTERN", help="only list files in Data.p4k that match PATTERN")
    ap.add_argument("--config", help="other config file")
    args = ap.parse_args(argv)

    cfg = config.load(args.config)
    gdir = Path(args.game_dir) if args.game_dir else config.game_dir(cfg)
    p4k = config.find_ci(gdir, "Data.p4k") if gdir else None
    if not p4k:
        print(f"Data.p4k not found in {gdir or 'the game folder (unknown)'}.")
        return 2
    try:
        if args.list:
            with P4K(p4k) as pak:
                hits = pak.search(args.list)
                for e in hits[:200]:
                    print(f"{e.usize:>12}  {e.name}")
                print(f"{len(hits)} matches (of {len(pak.entries)} files).")
            return 0
        # a game folder of its own (…/PTU) goes in that channel's folder, not in the one of config.yaml
        named = Path(args.game_dir).name.upper() if args.game_dir else ""
        channel = named if named in CHANNELS else cfg["channel"]
        out = config.resolve(args.out or config.per_channel("cache/sc", channel))
        notes: list[str] = []
        rows = extract(p4k, out, notes, plugin_parts(cfg))
    except ScDataError as err:
        print(f"Error: {err}")
        return 2
    maps = len({r.actionmap for r in rows})
    kb = sum(1 for r in rows if r.defaults["keyboard"])
    print(f"{len(rows)} actions in {maps} actionmaps ({kb} with a default key) → {out}")
    for note in notes:
        print(note)
    return 0


if __name__ == "__main__":
    sys.exit(main())
