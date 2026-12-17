"""Plugin "rsi": your org and rank, from your public citizen page on robertsspaceindustries.com.

Once per session, after the bridge knows who you are (bridge/privacy.py: the telemetry, Game.log or
identity.handle), it reads https://robertsspaceindustries.com/citizens/<your handle> and takes your main
org from it: its SID, its name and your rank. Kept in memory only, never in a file or the log, and given
to the panel, Companion and the other links as sc_org, sc_org_name and sc_org_rank (the Discord status
shows the SID when you add "org" to its share:). An org you keep hidden on your page stays hidden.
Off by default: it is the one part of the bridge that asks a website something.
"""
from __future__ import annotations

import html as htmllib
import logging
import re
import threading
import time
import urllib.parse
import urllib.request

from ... import Plugin

log = logging.getLogger("bridge.rsi")
PAGE = "https://robertsspaceindustries.com/citizens/{}"
HANDLE_OK = re.compile(r"^[A-Za-z0-9_-]{3,30}$")
RETRY_S = 600.0


def parse(page: str) -> dict:
    """Your main org from the citizen page: {'sid', 'name', 'rank'}, or {} when there is none (or it is hidden)."""
    m = re.search(r'class="[^"]*\bmain-org\b[^"]*"', page)
    if not m:
        return {}
    block = page[m.start():m.start() + 12000]
    if re.search(r'class="[^"]*\bmain-org\b[^"]*\bvisibility-[RH]\b', page[m.start():m.start() + 200]):
        return {}                                   # redacted or hidden on purpose

    def label(text):
        r = re.search(re.escape(text) + r'\s*</span>\s*<(?:strong|a)[^>]*>\s*([^<]+?)\s*<', block, re.IGNORECASE)
        return htmllib.unescape(r.group(1)).strip() if r else ""

    sid = label("Spectrum Identification (SID)")
    link = re.search(r'href="/orgs/([A-Za-z0-9_]+)"[^>]*>\s*([^<]+?)\s*</a>', block)
    if not sid and link:
        sid = link.group(1)
    name = htmllib.unescape(link.group(2)).strip() if link else ""
    rank = label("Organization rank")
    return {"sid": sid, "name": name, "rank": rank} if sid or name else {}


def fetch(handle: str, opener=urllib.request.urlopen, timeout: float = 10.0) -> str:
    if not HANDLE_OK.match(handle or ""):
        raise ValueError("not a handle")
    from .... import __version__

    req = urllib.request.Request(PAGE.format(urllib.parse.quote(handle)),
                                 headers={"User-Agent": f"SC-Cockpit-Relay/{__version__}", "Accept": "text/html"})
    with opener(req, timeout=timeout) as r:
        return r.read(1_500_000).decode("utf-8", errors="replace")


class Rsi(Plugin):
    name = "rsi"
    title = "RSI org"
    about = "Your org and rank from your public RSI page, once per session, for the panel and the other links."
    default = False
    outbound = True
    offers = {"org.main": 1}                    # in memory only (catalogue.py: personal)

    def __init__(self, host) -> None:
        super().__init__(host)
        self.org: dict = {}
        self.state = "waiting for your handle"
        self.for_handle = ""                    # whose page was read (in memory only)
        self.next_try = 0.0
        self.busy = False

    def tick(self, now: float) -> None:
        if self.busy or self.host.replay or self.host.demo or self.host.dry_run:
            return
        handle = (self.host.identity() or {}).get("handle") or ""
        if not handle or (handle == self.for_handle and self.state != "failed") or time.time() < self.next_try:
            return
        self.busy = True
        threading.Thread(target=self._read, args=(handle,), name="rsi", daemon=True).start()

    def _read(self, handle: str) -> None:
        try:
            org = parse(fetch(handle))
            self.org, self.for_handle = org, handle
            self.state = "read" if org else "no org shown on your page"
            self.host.publish({"sc_org": org.get("sid", ""), "sc_org_name": org.get("name", ""),
                               "sc_org_rank": org.get("rank", "")})
            self.offer("org.main", [org] if org else [])
            log.info("RSI: your page was read%s", "" if org else "; it shows no org")
        except Exception as err:  # noqa: BLE001  (no network, the site changed …: try again later)
            self.state = "failed"
            self.for_handle = handle
            self.next_try = time.time() + RETRY_S
            log.info("RSI: your page could not be read (%s); trying again in %d minutes",
                     type(err).__name__, RETRY_S // 60)
        finally:
            self.busy = False

    def status(self) -> dict:
        return {"rsi": {"state": self.state, "org": bool(self.org)}}


PLUGIN = Rsi
