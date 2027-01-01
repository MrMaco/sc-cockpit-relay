"""The maker of every ship as the game itself has it, for the panel's theme "Ship maker (automatic)".

A ship record points to two maker records (SCItemManufacturer): the vehicle's (VehicleComponentParams
.manufacturer) and the item's (SAttachableComponentParams .AttachDef.Manufacturer). The vehicle's is the one with
the HUD: only there are the newer records with their newer HUD style (RSI_2025 for the Galaxy, GAMA_2026 for the
Hyun, ORIG_2026 for the M60), and only there is the Scythe Esperia's (the red HUD seen in it), while its item
maker is Vanduul; the Esperia Stinger is the other way round (makers trial and maker paths trial, 01-01-2027).
A maker record points to the colours of its cockpit HUD (a BuildingBlocks style S_<CODE>_HUD).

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
# underscore. The themes rsi and mirai have the colours of the newer records (RSI_2025: S_RSI_HUD_2025, the
# Galaxy; MRAI_2025: S_MRAI_HUD, the Guardian) and origin those of the older one (ORIG: S_ORIG_HUD, the 100i), so
# the other record of each gets its own colours: RSI (S_RSI_HUD, the Aurora Mk II), MRAI (S_MIRAI_HUD, the Fury)
# and ORIG_2026 (S_ORIG_HUD_2026, the M60). GAMA and GAMA_2026 have the same colours: one theme, gatac
# (makers trial, 01-01-2027).
THEMES: dict[str, str] = {"RSI": "rsi_classic", "MRAI": "mirai_classic", "ORIG_2026": "origin_2026"}
LABELS = {"rsi_classic": "RSI classic", "mirai_classic": "Mirai classic", "origin_2026": "Origin 2026"}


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


def _maker_ref(rec: dict, makers: dict[str, str]) -> str:
    """The ship's maker record: the vehicle's (VehicleComponentParams), else the item's (AttachDef), else the first
    maker it points to; "" when none."""
    parts = [c for c in (rec.get("Components") or []) if isinstance(c, dict)]
    for part in parts:
        if part.get("_type") == "VehicleComponentParams":
            ref = (part.get("manufacturer") or {}).get("_ref") if isinstance(part.get("manufacturer"), dict) else None
            if ref in makers:
                return makers[ref]
    for part in parts:
        attach = part.get("AttachDef") if part.get("_type") == "SAttachableComponentParams" else None
        ref = ((attach or {}).get("Manufacturer") or {}).get("_ref") if isinstance(attach, dict) else None
        if ref in makers:
            return makers[ref]
    return next((makers[ref] for ref, _path in _refs(rec, "", []) if ref in makers), "")


def extract(dc, classes, build: str = "") -> dict:
    """The maker record of every ship class that is in the game database (_maker_ref)."""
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
        code = _maker_ref(dc.record(i, depth=8), makers)
        if code:
            out[cls] = code
    return {"version": VERSION, "build": build, "makers": out}


def summary(data: dict) -> str:
    """How many vehicles have a maker, and how many of them get a theme of their own record (THEMES)."""
    makers = data.get("makers") or {}
    own = ", ".join(f"{LABELS.get(theme, theme)} {sum(1 for code in makers.values() if code == rec)}"
                    for rec, theme in THEMES.items())
    return f"the game's maker of {len(makers)} vehicles" + (f" (own colours: {own})" if own else "")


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
