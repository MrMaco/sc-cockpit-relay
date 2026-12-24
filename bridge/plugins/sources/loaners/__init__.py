"""Plugin "loaners": RSI's Loaner Ship Matrix, for the plugin fleet: which ship you get to fly while the one you
pledged for is not in the game yet.

Only when you press **Get the loaner list** on the fleet page it asks RSI's support site once for the article
"Loaner Ship Matrix" (through the help centre's own API, else the article's page): a plain GET, no account, no
cookies, nothing about you. Or you save that page in your browser and pick the file on the fleet page. It
hands over, per row of the table, only what the catalogue lists for fleet.loaner (bridge/plugins/catalogue.py):
  ship      the ship you own, as RSI writes it ("Carrack / Carrack Expedition", "Pulse (+ LX)")
  loaners   the ships you get to fly for it
  updated   the date the list says it was last updated ("December 16th, 2026")
  build     the game version it names ("4.10.3-live.13165946")
It keeps nothing itself: the fleet page keeps the list (cache/fleet-loaners.json). Off by default: it is a
part of the relay that asks a website something.
"""
from __future__ import annotations

import html as htmllib
import json
import logging
import re
import urllib.request

from ... import Plugin

log = logging.getLogger("bridge.loaners")
ARTICLE = "360003093114"
API = f"https://support.robertsspaceindustries.com/api/v2/help_center/en-us/articles/{ARTICLE}.json"
PAGE = f"https://support.robertsspaceindustries.com/hc/en-us/articles/{ARTICLE}-Loaner-Ship-Matrix"
MAX_ROWS = 400
MAX_LOANERS = 12
TEXT = 120
def _text(fragment: str) -> str:
    """A cell or a piece of the page as plain text: no tags, entities read, one line."""
    s = re.sub(r"<br\s*/?>", " ", fragment, flags=re.IGNORECASE)
    s = re.sub(r"<[^>]+>", " ", s)
    s = htmllib.unescape(s).replace("\xa0", " ")
    s = "".join(ch for ch in s if ch.isprintable() or ch.isspace())
    return " ".join(s.split())


def split_names(cell: str) -> list[str]:
    """The loaners in a cell: split at commas outside brackets ("Mole, Arrow"), footnote stars off."""
    out, depth, cur = [], 0, ""
    for ch in cell:
        depth += ch == "("
        depth -= ch == ")" and depth > 0
        if ch == "," and not depth:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    names = [" ".join(n.replace("*", " ").split()).strip(" .;") for n in out]
    return [n[:TEXT] for n in names if n][:MAX_LOANERS]


def last_updated(page: str) -> tuple[str, str]:
    """("December 16th, 2026", "4.10.3-live.13165946") from the line "Last Updated: … | …", or empty."""
    s = re.sub(r"<br\s*/?>|</(?:p|div|h\d|li|tr|td|th|table)>", "\n", page, flags=re.IGNORECASE)
    for line in re.sub(r"<[^>]+>", " ", s).split("\n"):
        line = " ".join(htmllib.unescape(line).replace("\xa0", " ").split())
        m = re.search(r"Last\s+Updated\s*:?\s*(.+)", line, re.IGNORECASE)
        if m:
            parts = [x.strip() for x in m.group(1).split("|")]
            return parts[0][:60], (parts[1][:40] if len(parts) > 1 else "")
    return "", ""


def parse(page: str) -> list[dict]:
    """The rows of the loaner table in an article (its HTML), with the date and version it says. [] when the
    page holds no such table."""
    updated, build = last_updated(page)
    rows = []
    for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", page, flags=re.IGNORECASE | re.DOTALL):
        cells = [_text(c) for c in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", tr, flags=re.IGNORECASE | re.DOTALL)]
        if len(cells) < 2 or not cells[0] or not cells[1]:
            continue
        if re.search(r"your\s+ship", cells[0], re.IGNORECASE) or re.search(r"our\s+loaner", cells[1], re.IGNORECASE):
            continue                                     # the header row
        loaners = split_names(cells[1])
        if loaners:
            rows.append({"ship": cells[0][:TEXT], "loaners": loaners, "updated": updated, "build": build})
        if len(rows) >= MAX_ROWS:
            break
    return rows


def fetch(opener=urllib.request.urlopen, timeout: float = 20.0) -> list[dict]:
    """Ask RSI's support site for the article: its help centre API first (JSON with the body), else the page.
    One line in the log either way: LN01 OK (how many ships, from where) or LN01 FAIL (why, per way)."""
    from .... import __version__

    headers = {"User-Agent": f"SC-Cockpit-Relay/{__version__} (loaner list)"}
    errors = []
    for url, kind in ((API, "json"), (PAGE, "html")):
        try:
            req = urllib.request.Request(url, headers={**headers, "Accept": "application/json" if kind == "json" else "text/html"})
            with opener(req, timeout=timeout) as r:
                raw = r.read(4 * 1024 * 1024 + 1)
            if len(raw) > 4 * 1024 * 1024:
                raise ValueError("the answer is too large")
            text = raw.decode("utf-8", "replace")
            body = ((json.loads(text).get("article") or {}).get("body") or "") if kind == "json" else text
            rows = parse(body)
            way = "help centre API" if kind == "json" else "help centre page"
            if rows:
                log.info("LN01 OK - loaner list fetched: %d ships (%s)", len(rows), way)
                return rows
            errors.append(f"{way}: no loaner table in it")
        except Exception as err:  # noqa: BLE001  (the next way, then one message for both)
            errors.append(f"{'help centre API' if kind == 'json' else 'help centre page'}: {err}")
    log.warning("LN01 FAIL - loaner list not fetched: %s", "; ".join(errors))
    raise ValueError("RSI's support site did not give the loaner list. Save the page "
                     f"{PAGE} in your browser and pick that file instead.")


class Loaners(Plugin):
    name = "loaners"
    title = "RSI loaner list"
    about = ("RSI's Loaner Ship Matrix for the fleet page: which ship you fly while the one you pledged for is not "
             "in the game yet. Asks RSI's support site only when you press the button there.")
    default = False
    outbound = True
    fetches = {"fleet.loaner": "the Loaner Ship Matrix on RSI's support site"}
    imports = {"fleet.loaner": "the Loaner Ship Matrix page, saved from your browser"}

    @classmethod
    def fetch(cls, kind: str) -> list[dict] | None:
        return fetch() if kind == "fleet.loaner" else None

    @classmethod
    def read_file(cls, kind: str, name: str, text: str) -> list[dict] | None:
        if kind != "fleet.loaner":
            return None
        rows = parse(text)
        return rows or None

    @classmethod
    def check(cls, cfg: dict, report) -> None:
        report.ok("asks RSI's support site only when you press Get the loaner list on the fleet page")


PLUGIN = Loaners
