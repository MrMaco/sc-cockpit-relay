"""The in-game ship prices of UEX (uexcorp.space): where you can buy a ship for aUEC and for how much.

UEX is a community site: players keep the prices up ("errors may happen", its API page says; it is not CIG's).
Its API 2.0 lets anyone use it ("You're welcome to use the UEX API in any project"). Three public lists, no
account and no token (trial of 01-01-2027: HTTP 200 for all three):

  vehicles                       every vehicle: id, name, name_full, company_name (the maker)
  vehicles_purchases_prices_all  every price: id_vehicle, id_terminal, price_buy (aUEC), date_modified (unix)
  terminals?type=vehicle_buy     the shops that sell vehicles: name, and where (star_system_name, planet_name,
                                 moon_name, space_station_name, city_name, outpost_name)

fetch() asks for the three once (a plain GET, nothing about you) and compose() makes one list per ship, which
the plugin keeps in cache/shipprices.json:

  {"version": 1, "source": "UEX", "fetched": "2027-01-01T01:40:00Z",
   "ships": [{"name": "Drake Cutter", "maker": "Drake Interplanetary",
              "shops": [{"shop": "New Deal - Lorville", "place": "Stanton › Hurston › Lorville",
                         "price": 603288, "date": "2026-12-28"}]}]}
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.uexcorp.uk/2.0/"
LISTS = ("vehicles", "vehicles_purchases_prices_all", "terminals?type=vehicle_buy")
AGENT = "sc-cockpit-relay (github.com/MrMaco/sc-cockpit-relay)"
FILE = "shipprices.json"
VERSION = 1
MAX_PRICES = 5000
MAX_PRICE = 10_000_000_000
TEXT = 80
PLACE_PARTS = ("star_system_name", "planet_name", "moon_name", "space_station_name", "city_name", "outpost_name")


class UexError(Exception):
    """UEX did not give a list: why (no connection, an HTTP status, an answer that is not a list)."""


def get(resource: str, timeout: float = 40) -> list[dict]:
    """One list of UEX's API (its rows), else UexError."""
    req = urllib.request.Request(API + resource, headers={"User-Agent": AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.loads(r.read(20_000_000).decode("utf-8"))
    except urllib.error.HTTPError as err:
        raise UexError(f"{resource.split('?')[0]}: HTTP {err.code}" + (" (UEX asks for a token now)"
                                                                       if err.code in (401, 403) else "")) from err
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        raise UexError(f"{resource.split('?')[0]}: no connection ({getattr(err, 'reason', err)})") from err
    except ValueError as err:
        raise UexError(f"{resource.split('?')[0]}: the answer is not JSON") from err
    rows = body.get("data") if isinstance(body, dict) else body
    if not isinstance(rows, list):
        raise UexError(f"{resource.split('?')[0]}: the answer has no list")
    return [r for r in rows if isinstance(r, dict)]


def _text(v) -> str:
    s = " ".join(str(v or "").split())
    return "".join(ch for ch in s if ch.isprintable())[:TEXT]


def _day(unix) -> str:
    try:
        t = int(unix)
    except (TypeError, ValueError):
        return ""
    return time.strftime("%Y-%m-%d", time.gmtime(t)) if t > 0 else ""


def compose(vehicles: list[dict], prices: list[dict], terminals: list[dict], fetched: str) -> dict:
    """One entry per ship with a price: its shops, cheapest first (a shop once: its newest price)."""
    veh = {v.get("id"): v for v in vehicles}
    term = {t.get("id"): t for t in terminals}
    ships: dict[str, dict] = {}
    for p in prices[:MAX_PRICES]:
        try:
            price = float(p.get("price_buy") or 0)
        except (TypeError, ValueError):
            continue
        if not 0 < price <= MAX_PRICE:
            continue
        v = veh.get(p.get("id_vehicle"), {})
        name = _text(v.get("name_full") or p.get("vehicle_name"))
        if not name:
            continue
        t = term.get(p.get("id_terminal"), {})
        shop = _text(t.get("name") or p.get("terminal_name")) or "?"
        place = " \u203a ".join(x for x in (_text(t.get(k)) for k in PLACE_PARTS) if x)
        ship = ships.setdefault(name, {"name": name, "maker": _text(v.get("company_name")), "shops": {}})
        date = _day(p.get("date_modified") or p.get("date_added"))
        old = ship["shops"].get(shop)
        if old is None or date > old["date"]:
            ship["shops"][shop] = {"shop": shop, "place": place, "price": round(price), "date": date}
    out = []
    for ship in sorted(ships.values(), key=lambda s: s["name"].lower()):
        shops = sorted(ship["shops"].values(), key=lambda s: (s["price"], s["shop"]))
        out.append({"name": ship["name"], "maker": ship["maker"], "shops": shops})
    return {"version": VERSION, "source": "UEX", "fetched": fetched, "ships": out}


def summary(data: dict) -> str:
    ships = data.get("ships") or []
    prices = sum(len(s["shops"]) for s in ships)
    shops = len({x["shop"] for s in ships for x in s["shops"]})
    dates = sorted(x["date"] for s in ships for x in s["shops"] if x["date"])
    return (f"{prices} prices for {len(ships)} ships at {shops} shops"
            + (f", newest {dates[-1]}, oldest {dates[0]}" if dates else ""))


def fetch() -> dict:
    """Ask UEX for the three lists (UexError when one does not come) and compose them."""
    rows = [get(name) for name in LISTS]
    return compose(*rows, fetched=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))


def store_path(project: Path) -> Path:
    return Path(project) / "cache" / FILE


def write(data: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def load(path: Path) -> dict | None:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("version") != VERSION or not isinstance(data.get("ships"), list):
        return None
    return data
