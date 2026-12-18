"""Build a Companion import file with all custom variables of the bridge.

Format: a 'full' export of Companion 5.1.3 (file version 12) with only
custom_variables and customVariablesCollections. In Companion: Import/Export →
Import → choose the file → tick only "Custom Variables" →
**Import Preserving Unselected**. Buttons, triggers, connections and surfaces stay
untouched. Note: the custom variables themselves are replaced; with --merge you
keep existing variables from a full export.
"""
from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

from ....engine import BRIDGE_VARIABLES, COMPANION_VARIABLES, ENGINE_VARIABLES, Engine

FILE_VERSION = 12
DEFAULT_BUILD = "5.1.3+10036-stable-93ea3fa61c"  # Companion version this was built against

# (collection id, label, rules). A rule is an exact name (also name_*), or ends in * (prefix).
GROUPS = [
    ("scb-status", "SC · status and page", [
        "sc_connected", "sc_page", "sc_booting", "sc_seated", "sc_on_foot", "sc_in_turret", "sc_role",
        "sc_seat_name", "sc_ship", "sc_vehicle_type", "sc_no_vehicle_data", "sc_can_*", "sc_module*", "sc_master_mode",
        "sc_manufacturer", "sc_last_event", "sc_game_state", "sc_game_mode"]),
    ("scb-systems", "SC · systems and warnings", [
        "sc_pwr_*", "sc_sys_*", "sc_caution_*", "sc_hit", "sc_hull_state", "sc_missile_warn", "sc_lamp_*",
        "sc_qdrv_lamp"]),
    ("scb-power", "SC · power pips (estimate)", ["sc_pip_*"]),
    ("scb-shield", "SC · shields and hull (from 5.0)", ["sc_has_shields", "sc_shield_*", "sc_has_hull", "sc_hull_pct"]),
    ("scb-flight", "SC · flight", [
        "sc_speed", "sc_speed_kmh", "sc_ground", "sc_vspeed", "sc_radar_alt", "sc_altitude", "sc_atmo", "sc_g", "sc_h2_pct", "sc_boost_*",
        "sc_landed", "sc_gear", "sc_vtol", "sc_lights", "sc_doors_*", "sc_has_doors", "sc_coupled", "sc_gsafe",
        "sc_esp", "sc_cruise", "sc_prox", "sc_at_limit", "sc_strip_*", "sc_heading", "sc_transform", "sc_speed_limiter",
        "sc_ifcs_*", "sc_stability", "sc_grav_comp", "sc_wind_comp", "sc_command", "sc_brake_boost", "sc_g_max"]),
    ("scb-hud", "SC · HUD settings (from 5.0)", ["sc_hud_*", "sc_course_pred", "sc_light_amp", "sc_turret_light_amp",
                                                 "sc_pips_*", "sc_precision_lines", "sc_staggered_fire",
                                                 "sc_magnified_ui", "sc_convergence_fallback"]),
    ("scb-quantum", "SC · quantum", ["sc_qt_*", "sc_spooled"]),
    ("scb-scan", "SC · scan signatures (panel)", ["sc_scan_*"]),
    ("scb-missions", "SC · missions and blueprints", ["sc_mission*", "sc_bp_*"]),
    ("scb-weapons", "SC · weapons and countermeasures", ["sc_weapons_*", "sc_weapon_preset", "sc_wpn*",
                                                      "sc_gimbal_lock", "sc_cm_*"]),
    ("scb-foot", "SC · on foot", [
        "sc_health", "sc_o2", "sc_suit_temp", "sc_heart_rate", "sc_hunger", "sc_thirst", "sc_breathable",
        "sc_helmet", "sc_flashlight", "sc_radiation", "sc_drugs", "sc_rad_level", "sc_drugs_level", "sc_gravity",
        "sc_pressure", "sc_ext_temp"]),
    ("scb-location", "SC · location, contract and performance (from 5.0)", [
        "sc_location", "sc_jurisdiction", "sc_armistice", "sc_crime_stat", "sc_contract_*", "sc_menu_open",
        "sc_uec", "sc_fps", "sc_ping", "sc_server_*", "sc_vram_*", "sc_shard", "sc_universe_time", "sc_frame_ms",
        "sc_gpu_ms", "sc_main_thread_ms", "sc_render_thread_ms", "sc_packet_loss", "sc_net_*", "sc_stream_gaps"]),
    ("scb-companion", "SC · kept by Companion", list(COMPANION_VARIABLES)),
]
OTHER = ("scb-other", "SC · other")

COMPANION_DEFAULTS = {
    "sc_op_mode": "none",
    "sc_auto_page": 1,
    "sc_salvage_sub": 1,
    "sc_mining_sub": 1,
    "sc_caution_ack": 0,
    "sc_eject_armed": 0,
    "sc_fader_left": 0,
    "sc_fader_right": 0,
}

KIND = {
    "bool": "0/1", "present": "0/1 (present)", "text": "text", "number": "number",
    "pct01": "0-100", "pct_auto": "0-100", "g_clamp": "G (or !! on a collision)",
    "deploy": "0 in · 1 out · 2 moving · empty = none", "annunciator": "0 normal · 1 MINOR · 2 MAJOR",
    "compass": "N/NE/E/SE/S/SW/W/NW", "degrees": "0..359 degrees", "kbps": "kbit/s", "ids": "ids", "names": "names",
}


def group_of(name: str) -> tuple[str, str]:
    if name in COMPANION_VARIABLES:
        return GROUPS[-1][0], GROUPS[-1][1]
    for gid, label, rules in GROUPS:
        for rule in rules:
            if rule.endswith("*"):
                if name.startswith(rule[:-1]):
                    return gid, label
            elif name == rule or name.startswith(rule + "_"):
                return gid, label
    return OTHER


def describe(name: str, engine: Engine) -> str:
    if name in ENGINE_VARIABLES:
        return ENGINE_VARIABLES[name]
    if name in BRIDGE_VARIABLES:
        return BRIDGE_VARIABLES[name]
    if name in COMPANION_VARIABLES:
        return COMPANION_VARIABLES[name]
    if name in getattr(engine, "plugin_variables", {}):
        return engine.plugin_variables[name]
    entry = engine.fm.entries.get(name)
    if entry:
        t = str(entry.get("transform", "number"))
        kind = KIND.get(t, "text" if t.startswith("enum:") else t)
        status = entry.get("status", "")
        extra = " (from 5.0)" if str(status) == "5.0" else ""
        return f"{kind} · {entry['path']}{extra}"
    if name.startswith("sc_wpn"):
        return f"-1 none · 0 no power · 1 not ready · 2 ready · weapon {name[6:]}"
    if name in ("sc_weapons_total", "sc_weapons_ready"):
        return "count · weapons " + ("total" if name.endswith("total") else "ready")
    if name.startswith("sc_shield_"):
        return f"0-100 · shield {name[10:]} (from 5.0)"
    return "fields.yaml"


def defaults(engine: Engine) -> dict[str, Any]:
    """Start values: what the bridge shows without the game (nothing connected, no ship)."""
    values = dict(engine.process({}, 0.0).values)
    values.update(engine.tick(0.0).values)
    values["sc_connected"] = 0
    values.setdefault("sc_page", 1)
    return values


def build_export(engine: Engine, build: str | None = None, merge: dict | None = None,
                 kept_only: bool = False) -> dict:
    """kept_only: only the variables Companion keeps itself (COMPANION_VARIABLES); the rest comes from
    the Companion module (bridge/plugins/links/companion/module.py), and old custom variables of the bridge are left out."""
    bridge_names = engine.variable_names()
    names = [] if kept_only else bridge_names
    start = defaults(engine)
    variables: dict[str, dict] = {}
    collections: list[dict] = []
    order = 0

    if merge:  # keep the user's existing variables and collections
        for name, info in sorted((merge.get("custom_variables") or {}).items(),
                                 key=lambda kv: kv[1].get("sortOrder", 0)):
            if name in bridge_names or name in COMPANION_VARIABLES:
                continue
            info = dict(info)
            info["sortOrder"] = order
            variables[name] = info
            order += 1
        own_ids = {g[0] for g in GROUPS} | {OTHER[0]}
        for c in merge.get("customVariablesCollections") or []:
            if c.get("id") not in own_ids:
                collections.append(c)

    used: dict[str, str] = {}
    for name in names + [n for n in COMPANION_VARIABLES if n not in names]:
        gid, label = group_of(name)
        used[gid] = label
        default = COMPANION_DEFAULTS.get(name, start.get(name, ""))
        variables[name] = {
            "description": describe(name, engine),
            "defaultValue": default,
            "persistCurrentValue": False,
            "sortOrder": order,
            "collectionId": gid,
        }
        order += 1

    base = len(collections)
    for i, (gid, label, _rules) in enumerate(GROUPS + [(*OTHER, [])]):
        if gid in used:
            collections.append({"id": gid, "label": label, "sortOrder": base + i, "children": [], "metaData": None})

    # Order within a collection: as in GROUPS
    def key(item):
        name, info = item
        cid = info.get("collectionId")
        gi = next((i for i, g in enumerate(GROUPS) if g[0] == cid), len(GROUPS))
        return (0 if cid not in used else 1, gi, info["sortOrder"])

    ordered = dict(sorted(variables.items(), key=key))
    for i, info in enumerate(ordered.values()):
        info["sortOrder"] = i

    return {
        "version": FILE_VERSION,
        "type": "full",
        "companionBuild": build or DEFAULT_BUILD,
        "custom_variables": ordered,
        "customVariablesCollections": collections,
        "instances": {},
        "connectionCollections": [],
    }


def read_companion_file(path: str | Path) -> dict:
    raw = Path(path).read_bytes()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return json.loads(raw.decode("utf-8"))


def write_companion_file(data: dict, path: str | Path) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(gzip.compress(text) if str(path).endswith(".companionconfig") else text)
