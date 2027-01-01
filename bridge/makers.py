"""The maker of every ship as the game itself has it, for the panel's theme "Ship maker (automatic)".

The game gives each ship a maker record (SCItemManufacturer), and the maker record points to the colours of its
cockpit HUD (a BuildingBlocks style S_<CODE>_HUD). That maker is not always the one in the ship's name: the
Vanduul Scythe is made by Esperia in the game (Esperia's red HUD), the Esperia Stinger by Vanduul (the violet
one). Some makers have a second record for their newer ships (RSI_2025, GAMA_2026, ORIG_2026, MRAI_2025).

When the game files are read (python -m bridge.scdata, the setup window's Read the game files) this writes
cache/sc/makers.json:

  {"version": 1, "build": "...", "makers": {"VNCL_Scythe": "ESPR", "RSI_Galaxy": "RSI_2025", ...}}

bridge/ships.py reads it to pick the theme (theme_of); without it the theme comes from the ship's name, as
before. Nothing in it comes from outside the game files.
"""
from __future__ import annotations

import json
from pathlib import Path

FILE = "makers.json"
VERSION = 1
KIND = "SCItemManufacturer"

# a maker record -> the panel theme with its colours, where that is not the theme of its code; every other
# record goes by its code (ships.MAKER_CODES), a newer record of a known maker (RSI_2025) by the code before the
# underscore. Empty for now: a maker has one theme (RSI's and Mirai's have the colours of their newer record,
# RSI_2025 and MRAI_2025; the others those of the record most of their ships use).
THEMES: dict[str, str] = {}


def theme_of(code: str, codes: dict[str, str]) -> str:
    """The panel theme for a maker record ("ESPR" -> esperia, "RSI_2025" -> rsi), "" when there is none."""
    code = (code or "").strip()
    if not code:
        return ""
    if code in THEMES:
        return THEMES[code]
    up = code.upper()
    return codes.get(up) or codes.get(up.split("_", 1)[0], "")


def _refs(node, path: str, out: list) -> list:
    if isinstance(node, dict):
        ref = node.get("_ref")
        if isinstance(ref, str):
            out.append((ref, path))
        for k, v in node.items():
            if k != "_ref":
                _refs(v, f"{path}.{k}" if path else str(k), out)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _refs(v, f"{path}[{i}]", out)
    return out


def extract(dc, classes, build: str = "") -> dict:
    """The maker record of every ship class that is in the game database: the reference under its AttachDef
    (Manufacturer), else the first maker it points to."""
    makers = {r[4].hex(): dc.record_name(i).split(".", 1)[-1] for i, r in enumerate(dc.records)
              if dc.struct_name(r[3]) == KIND}
    index = {}
    for i in range(len(dc.records)):
        name = dc.record_name(i)
        if name.startswith("EntityClassDefinition."):
            index[name.split(".", 1)[1]] = i
    out: dict[str, str] = {}
    for cls in sorted(set(classes)):
        i = index.get(cls)
        if i is None:
            continue
        found = [(makers[ref], path) for ref, path in _refs(dc.record(i, depth=8), "", []) if ref in makers]
        if not found:
            continue
        out[cls] = next((m for m, p in found if p.lower().endswith("manufacturer") and "attachdef" in p.lower()),
                        found[0][0])
    return {"version": VERSION, "build": build, "makers": out}


def summary(data: dict) -> str:
    return f"the game's maker of {len(data.get('makers') or {})} vehicles"


def write(data: dict, out_dir: Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / FILE
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
    tmp.replace(path)
    return path


def load(path: Path) -> dict[str, str]:
    """class -> maker record, or {} when the file is not there or not this version."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("version") != VERSION or not isinstance(data.get("makers"), dict):
        return {}
    return {str(k): str(v) for k, v in data["makers"].items() if isinstance(v, str)}
