"""What the links to the outside may send (the plugins discord, webhook and later party): one list per
link, share: in its settings, of the items below. Only what you switch on goes out, and your handle
never does: not as an item, and not inside another item's text (scrub()).

This module is not a plugin (bridge/plugins/ loads packages only); the links import it.
"""
from __future__ import annotations

import re
import time

# id -> (label, example, on when a link starts)
ITEMS: dict[str, tuple[str, str, bool]] = {
    "ship": ("Your ship", "Gatac Hyūn", True),
    "doing": ("What you do", "SCM · quantum to Daymar · landed", True),
    "playtime": ("Play time", "since 13:02", True),
    "location": ("Location", "Area18 › Stanton (5.0)", False),
    "org": ("Your org", "its SID, from the plugin RSI org", False),
}
DEFAULT_SHARE = [k for k, (_, _, on) in ITEMS.items() if on]

OP_WORDS = {"missile": "missiles", "mining": "mining", "salvage": "salvage", "scan": "scanning",
            "refuel": "refuelling", "quantum": "quantum navigation"}
MAX_TEXT = 120                                   # Discord cuts a status line at 128


def scrub(text: str, handle: str | None) -> str:
    """Your handle out of a text that goes outside (a ship's own name could hold it)."""
    text = " ".join(str(text or "").split())
    if handle and len(handle) >= 2:
        text = re.sub(re.escape(handle), "…", text, flags=re.IGNORECASE)
    return text[:MAX_TEXT]


def doing(v: dict) -> str:
    """What you do, in a few words: 'SCM · mining · landed', 'Quantum to Daymar', 'On foot'."""
    if str(v.get("sc_on_foot")) == "1":
        return "On foot"
    if str(v.get("sc_seated")) != "1":
        return ""
    parts = []
    if str(v.get("sc_qt_state")) == "TRAVELING" or str(v.get("sc_qt_travel")) == "1":
        dest = str(v.get("sc_qt_dest") or "")
        return f"Quantum to {dest}" if dest else "In quantum"
    mode = str(v.get("sc_master_mode") or "")
    if mode:
        parts.append(mode)
    op = OP_WORDS.get(str(v.get("sc_op_mode") or ""))
    if op:
        parts.append(op)
    if str(v.get("sc_landed")) == "1":
        parts.append("landed")
    return " · ".join(parts)


def what(v: dict, share, since: float | None = None, handle: str | None = None) -> dict:
    """The items of share that have something to say now: {'ship': …, 'doing': …, 'since': epoch s, …}."""
    share = set(share or ())
    out: dict = {}
    if "ship" in share and str(v.get("sc_seated")) == "1":
        ship = v.get("sc_ship_label") or v.get("sc_ship") or ""
        if ship:
            out["ship"] = scrub(ship, handle)
    if "doing" in share:
        text = doing(v)
        if text:
            out["doing"] = scrub(text, handle)
    if "playtime" in share and since:
        out["since"] = int(since)
    if "location" in share and v.get("sc_location"):
        out["location"] = scrub(v["sc_location"], handle)
    if "org" in share and v.get("sc_org"):
        out["org"] = scrub(v["sc_org"], handle)
    return out


def line(items: dict) -> str:
    """The items in one line, for a webhook message or a test."""
    bits = [items.get("ship"), items.get("doing"), items.get("location"),
            f"[{items['org']}]" if items.get("org") else None]
    if items.get("since"):
        bits.append("playing since " + time.strftime("%H:%M", time.localtime(items["since"])))
    return " · ".join(b for b in bits if b)


def check_share(raw, known=ITEMS) -> list[str]:
    """A share: list from config.yaml, without the items this version does not know."""
    return [str(k) for k in (raw or []) if str(k) in known]
