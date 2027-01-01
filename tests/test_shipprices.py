"""The plugin shipprices: where you can buy a ship in the game and for how much, from UEX's public lists, asked
only when you press Get the prices (SH01), and the Buy ships page (SH02). No network here: UEX is stood in for."""
from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest

from bridge import plugins
from bridge.plugins.sources.shipprices import uex
from bridge.plugins.sources.shipprices.window import Window

VEHICLES = [{"id": 1, "name": "Cutter", "name_full": "Drake Cutter", "company_name": "Drake Interplanetary"},
            {"id": 2, "name": "100i", "name_full": "Origin 100i", "company_name": "Origin Jumpworks"},
            {"id": 3, "name": "Nothing", "name_full": "No Price Ship", "company_name": "X"}]
TERMINALS = [{"id": 10, "name": "New Deal - Lorville", "star_system_name": "Stanton", "planet_name": "Hurston",
              "city_name": "Lorville", "moon_name": None},
             {"id": 11, "name": "Teach's Ship Shop - Levski", "star_system_name": "Nyx", "city_name": "Levski"},
             {"id": 12, "name": "Astro Armada - Area 18", "star_system_name": "Stanton", "planet_name": "ArcCorp",
              "city_name": "Area 18"}]
DAY = 86400
PRICES = [{"id_vehicle": 1, "id_terminal": 11, "price_buy": 635040, "date_modified": 1798000000},
          {"id_vehicle": 1, "id_terminal": 10, "price_buy": 603288, "date_modified": 1798000000 + 9 * DAY},
          {"id_vehicle": 1, "id_terminal": 10, "price_buy": 600000, "date_modified": 1798000000},      # older: out
          {"id_vehicle": 2, "id_terminal": 12, "price_buy": 1146600, "date_modified": 1798000000},
          {"id_vehicle": 2, "id_terminal": 99, "price_buy": 1089270, "terminal_name": "Somewhere"},
          {"id_vehicle": 2, "id_terminal": 10, "price_buy": 0},                                        # no price
          {"id_vehicle": 9, "id_terminal": 10, "price_buy": 5, "vehicle_name": "Odd\x07  one  "}]


def test_one_list_per_ship_cheapest_shop_first():
    data = uex.compose(VEHICLES, PRICES, TERMINALS, "2027-01-01T00:40:00Z")
    assert [s["name"] for s in data["ships"]] == ["Drake Cutter", "Odd one", "Origin 100i"]
    cutter = data["ships"][0]
    assert cutter["maker"] == "Drake Interplanetary"
    assert cutter["shops"] == [
        {"shop": "New Deal - Lorville", "place": "Stanton \u203a Hurston \u203a Lorville", "price": 603288,
         "date": "2027-01-01"},                                                        # the newest price of a shop
        {"shop": "Teach's Ship Shop - Levski", "place": "Nyx \u203a Levski", "price": 635040, "date": "2026-12-23"}]
    hundred = data["ships"][2]["shops"]
    assert [(x["shop"], x["price"], x["place"], x["date"]) for x in hundred] == [
        ("Somewhere", 1089270, "", ""), ("Astro Armada - Area 18", 1146600, "Stanton \u203a ArcCorp \u203a Area 18",
                                         "2026-12-23")]
    assert uex.summary(data) == "5 prices for 3 ships at 4 shops, newest 2027-01-01, oldest 2026-12-23"
    assert data["version"] == 1 and data["source"] == "UEX" and data["fetched"] == "2027-01-01T00:40:00Z"


def test_uex_answers_and_failures(monkeypatch):
    class Answer:
        def __init__(self, body):
            self.body = body

        def read(self, n=-1):
            return self.body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    seen = []

    def urlopen(req, timeout=0):
        seen.append((req.full_url, req.get_header("User-agent")))
        return Answer(b'{"status": "ok", "data": [{"id": 1}, "x"]}')

    monkeypatch.setattr(uex.urllib.request, "urlopen", urlopen)
    assert uex.get("vehicles") == [{"id": 1}]
    assert seen == [("https://api.uexcorp.uk/2.0/vehicles", uex.AGENT)]                 # no token, nothing about you
    import urllib.error

    def refused(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 401, "no", {}, None)

    monkeypatch.setattr(uex.urllib.request, "urlopen", refused)
    with pytest.raises(uex.UexError, match="HTTP 401 \\(UEX asks for a token now\\)"):
        uex.get("terminals?type=vehicle_buy")
    monkeypatch.setattr(uex.urllib.request, "urlopen", lambda req, timeout=0: Answer(b'{"status": "ok"}'))
    with pytest.raises(uex.UexError, match="vehicles: the answer has no list"):
        uex.get("vehicles")
    monkeypatch.setattr(uex.urllib.request, "urlopen", lambda req, timeout=0: Answer(b"<html>"))
    with pytest.raises(uex.UexError, match="not JSON"):
        uex.get("vehicles")


def test_the_page_fetches_only_on_the_button_and_keeps_the_prices(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="bridge.shipprices")
    w = Window(SimpleNamespace(project=tmp_path, language=lambda: "nl"))
    calls = []
    monkeypatch.setattr(uex, "get", lambda name: calls.append(name) or {"vehicles": VEHICLES, "terminals?type=vehicle_buy":
                                                                         TERMINALS}.get(name, PRICES))
    d = w.get("state", {"opened": "1"})
    assert d == {"language": "nl", "fetched": "", "ships": []} and calls == []         # opening asks nothing
    assert caplog.records[-1].getMessage() == "SH02 OK - ship prices page opened: no prices yet (press Get the prices)"
    d = w.post("fetch", {})
    assert calls == list(uex.LISTS) and len(d["ships"]) == 3 and d["done"].startswith("5 prices for 3 ships")
    assert caplog.records[-1].getMessage().startswith("SH01 OK - ship prices fetched from UEX: 5 prices for 3 ships at "
                                                       "4 shops, newest 2027-01-01, oldest 2026-12-23")
    assert uex.load(tmp_path / "cache" / "shipprices.json")["ships"] == d["ships"]
    d = w.get("state", {"opened": "1"})
    assert len(d["ships"]) == 3 and "SH02 OK - ship prices page opened: 5 prices" in caplog.records[-1].getMessage()

    def down(name):
        raise uex.UexError("vehicles: no connection (timed out)")

    monkeypatch.setattr(uex, "get", down)
    with pytest.raises(ValueError, match="UEX did not answer: vehicles: no connection"):
        w.post("fetch", {})
    assert caplog.records[-1].getMessage() == ("SH01 FAIL - ship prices from UEX: vehicles: no connection (timed out); "
                                               "the prices kept stay as they were")
    assert len(w.get("state", {})["ships"]) == 3                                          # kept
    monkeypatch.setattr(uex, "get", lambda name: [])
    with pytest.raises(ValueError, match="UEX gave no prices"):
        w.post("fetch", {})
    with pytest.raises(LookupError):
        w.get("nothing", {})


def test_the_plugin_is_off_by_default_and_asks_a_website():
    cls = plugins.known()["shipprices"]
    assert cls.kind == "source" and cls.default is False and cls.outbound is True
    assert cls.pages == {"shipprices": "Buy ships"} and cls.page_files == ("shipprices.js", "shipprices.css")
    assert uex.load(__import__("pathlib").Path("/nonexistent/x.json")) is None
