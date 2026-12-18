"""Convert telemetry fields into Companion variables, as described in fields.yaml.

Proto3 does not send zero values: a missing field means 0 / off / empty.
The exception are fields that are 'optional' in the schema (gear, vtol, doors,
g-meter): there a missing field means "this ship does not have it", which gives an
empty value.
"""
from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("bridge.mapper")

MISSING = object()
SENTINEL_ABS = 1e38  # FLT_MAX (3.4·10³⁸) means "not applicable"

ANNUNCIATOR_LEVEL = {
    "ANNUNCIATOR_STATE_UNSPECIFIED": 0,
    "ANNUNCIATOR_STATE_NOMINAL": 0,
    "ANNUNCIATOR_STATE_OFF": 0,
    "ANNUNCIATOR_STATE_MINOR_FLASHING": 1,
    "ANNUNCIATOR_STATE_MINOR_ON": 1,
    "ANNUNCIATOR_STATE_MAJOR_FLASHING": 2,
    "ANNUNCIATOR_STATE_MAJOR_ON": 2,
}

COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
DEPLOY = {"RETRACTED": 0, "DEPLOYED": 1, "DEPLOYING": 2, "RETRACTING": 2}

WEAPON_SLOTS = 8

# Transforms that turn one value into one variable: they make no sense on a group of fields.
ONE_VALUE = ("bool", "number", "pct01", "pct_auto", "g_clamp", "text", "deploy", "annunciator")


def get_path(data: Any, path: str) -> Any:
    """Value at a dotted path, or MISSING if part of it is missing."""
    cur = data
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return MISSING
        cur = cur[part]
    return cur


def annunciator_level(raw: Any) -> int:
    if raw is MISSING or raw is None:
        return 0
    return ANNUNCIATOR_LEVEL.get(str(raw), 0)


def rounded(value: float, digits: int) -> float | int:
    if digits <= 0:
        return int(round(value))
    return round(value, digits)


def pct(value: float, scale: str = "01") -> int:
    """To 0-100. scale '01' = value runs 0-1; 'auto' = 0-1 or already 0-100."""
    v = float(value)
    if scale == "01" or (scale == "auto" and v <= 1.0):
        v *= 100.0
    return int(round(max(0.0, min(100.0, v))))


class FieldMap:
    """Reads fields.yaml and turns a frame into {variable: value}."""

    def __init__(self, spec: dict, schema=None, options: dict | None = None):
        self.options = options or {}
        self.enums: dict[str, dict] = spec.get("enums", {}) or {}
        self.entries: dict[str, dict] = {}
        self.unavailable: dict[str, str] = {}  # variable -> reason
        self.retyped: dict[str, str] = {}      # variable -> path that became a group of fields
        self.derived: list[str] = []
        self._seen: set[str] = set()
        for name, entry in (spec.get("variables") or {}).items():
            entry = dict(entry or {})
            if "derive" in entry:
                self.derived.append(name)
                continue
            path = entry.get("path")
            if not path:
                log.warning("fields.yaml: %s has no 'path'; skipped", name)
                continue
            if schema is not None and not schema.has_path(path):
                self.unavailable[name] = path
                if str(entry.get("status")) == "5.0":
                    log.info("%s: field %s is not in this schema (from 5.0)", name, path)
                else:
                    log.warning("%s: field %s does not exist in %s; check fields.yaml", name, path, schema.path)
                continue
            self.entries[name] = entry
            transform = str(entry.get("transform", "number"))
            kind = schema.field_type(path) if schema is not None and hasattr(schema, "field_type") else None
            if (kind and kind.endswith("message") and "select" not in entry
                    and (transform in ONE_VALUE or transform.startswith("enum:"))):
                # e.g. power.shield_generators: bool -> {on, allocated, ...} after a patch
                self.retyped[name] = path
                log.warning("%s: %s is a group of fields in %s now, not one value; check fields.yaml",
                            name, path, schema.path)

    def available(self, name: str) -> bool:
        return name in self.entries

    def reset_seen(self) -> None:
        """After a ship change: show fields with 'empty_until_seen' empty again until they arrive."""
        self._seen.clear()

    # ------------------------------------------------------------------
    def map(self, frame: dict) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for name, entry in self.entries.items():
            try:
                self._map_one(name, entry, frame, out)
            except Exception:  # one broken field must not stop the rest
                log.exception("Error while converting %s", name)
        return out

    def _map_one(self, name: str, entry: dict, frame: dict, out: dict) -> None:
        raw = get_path(frame, entry["path"])
        transform = str(entry.get("transform", "number"))

        if entry.get("empty_until_seen"):
            if raw is not MISSING:
                self._seen.add(name)
            elif name not in self._seen:
                out[name] = ""
                return

        if "select" in entry:
            out[name] = self._select(raw, entry)
            return
        if transform == "weapon_list":
            out.update(self._weapons(raw))
            return
        if transform == "shield_faces":
            out.update(self._faces(raw, entry))
            return
        out[name] = self._transform(transform, raw, entry, frame)

    def _transform(self, transform: str, raw: Any, entry: dict, frame: dict) -> Any:
        missing = raw is MISSING
        digits = int(entry.get("round", 1))
        if transform == "bool":
            return 1 if (not missing and raw) else 0
        if transform == "present":
            return 0 if missing else 1
        if transform == "text":
            return "" if missing or raw is None else str(raw)
        if transform == "number":
            if missing:
                return 0
            v = float(raw)
            if abs(v) >= SENTINEL_ABS:
                return ""
            return rounded(v, digits)
        if transform == "pct01":
            return 0 if missing else pct(raw, "01")
        if transform == "pct_auto":
            return 0 if missing else pct(raw, self.options.get("shield_scale", "auto"))
        if transform == "g_clamp":
            if missing:
                return 0
            v = float(raw)
            gmax = get_path(frame, entry["path"].rsplit(".", 1)[0] + ".max")
            factor = float(self.options.get("g_clamp_factor", 3.0))
            cap = float(self.options.get("g_clamp_max", 20.0))
            if v > cap or (gmax is not MISSING and float(gmax) > 0 and v > factor * float(gmax)):
                return "!!"
            return rounded(v, digits)
        if transform == "deploy":
            if missing:
                return ""
            return DEPLOY.get(str(raw).rsplit("_", 1)[-1], "")
        if transform == "annunciator":
            return annunciator_level(raw)
        if transform == "names":
            items = raw if isinstance(raw, list) else []
            return " › ".join(str(i.get("display_name") or i.get("id") or "") for i in items
                              if isinstance(i, dict) and (i.get("display_name") or i.get("id")))
        if transform == "ids":
            items = raw if isinstance(raw, list) else []
            return " › ".join(str(i["id"]) for i in items if isinstance(i, dict) and i.get("id"))
        if transform == "degrees":                  # a heading: 0..359, so 359.9 is 0 and not 360
            if missing:
                return 0
            v = float(raw)
            return 0 if abs(v) >= SENTINEL_ABS else int(round(v)) % 360
        if transform == "compass":
            if missing:
                return ""
            v = float(raw)
            if abs(v) >= SENTINEL_ABS:
                return ""
            return COMPASS[int((v % 360) / 45 + 0.5) % 8]
        if transform == "kbps":
            return 0 if missing else int(round(float(raw) / 1000))
        if transform.startswith("enum:"):
            table = self.enums.get(transform[5:], {})
            default = table.get("default", "")
            if missing:
                return default
            return table.get(str(raw), default)
        log.warning("Unknown transform '%s'", transform)
        return "" if missing else raw

    def _select(self, raw: Any, entry: dict) -> Any:
        if raw is MISSING or not isinstance(raw, list):
            return 0
        cond = entry["select"]
        for item in raw:
            if isinstance(item, dict) and all(item.get(k) == v for k, v in cond.items()):
                value = item.get(entry.get("field", "amount"), 0)
                try:
                    return int(value)
                except (TypeError, ValueError):
                    return value
        return 0

    def _weapons(self, raw: Any) -> dict[str, Any]:
        """Per weapon 0 = no power, 1 = powered but not ready, 2 = ready; -1 = no weapon."""
        weapons = raw if isinstance(raw, list) else []
        states = []
        for w in weapons:
            if not isinstance(w, dict) or not w.get("is_powered"):
                states.append(0)
            elif w.get("ready_to_fire"):
                states.append(2)
            else:
                states.append(1)
        out: dict[str, Any] = {
            "sc_weapons_total": len(states),
            "sc_weapons_ready": sum(1 for s in states if s == 2),
            "sc_weapons_powered": sum(1 for s in states if s > 0),
            "sc_weapons_in_preset": sum(1 for w in weapons if isinstance(w, dict) and w.get("contained_in_preset")),
        }
        for i in range(WEAPON_SLOTS):
            if i < WEAPON_SLOTS - 1 or len(states) <= WEAPON_SLOTS:
                out[f"sc_wpn{i + 1}"] = states[i] if i < len(states) else -1
            else:  # more than 8 weapons: the last block shows the worst of the rest
                out[f"sc_wpn{i + 1}"] = min(states[i:])
        return out

    def _faces(self, raw: Any, entry: dict) -> dict[str, Any]:
        names = self.options.get("shield_faces", ["front", "back", "left", "right"])
        faces = raw if isinstance(raw, list) else []
        if len(faces) == 1:                # one bubble around the ship (the Arrow, PTU 18-12-2026): every side
            faces = faces * len(names)
        out = {}
        for i, side in enumerate(names):
            out[f"sc_shield_{side}"] = pct(faces[i], self.options.get("shield_scale", "auto")) if i < len(faces) else ""
        return out
