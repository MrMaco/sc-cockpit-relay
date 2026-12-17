"""Plugin "webhook": chosen moments to an address of yours: your org's site or a Discord channel.

A moment (events:) is one of the game's events (dead, downed, respawn, spawn, enter_seat, leave_seat),
a contract you finished, or a quantum jump that ended. With it go the items you choose (share:, the same
as the Discord status; your handle never goes). A Discord webhook address gets a plain message; any other
address gets JSON: {"app", "event", "time", "text", and the items}.

The address is a secret, like a password: it is never written to the log, and the setup window does not
show it again. What cannot be sent waits in memory (at most 50) and is tried again after 5 s, 30 s and
2 minutes. Off by default: it sends to the internet.
"""
from __future__ import annotations

import collections
import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from ... import Plugin
from ... import share as share_mod

log = logging.getLogger("bridge.webhook")
EVENTS = {
    "dead": "You died", "downed": "You went down", "respawn": "You respawned", "spawn": "You spawned",
    "enter_seat": "You took a seat", "leave_seat": "You left your seat", "contract_done": "Contract done",
    "qt_arrived": "Quantum jump done",
}
DEFAULT_EVENTS = ["dead", "downed", "contract_done"]
BACKOFF = (5.0, 30.0, 120.0)
QUEUE = 50


def is_discord(url: str) -> bool:
    u = urllib.parse.urlsplit(url)
    return u.hostname in ("discord.com", "discordapp.com", "ptb.discord.com", "canary.discord.com") \
        and u.path.startswith("/api/webhooks/")


def body(url: str, event: str, items: dict, now: float | None = None) -> bytes:
    text = {**EVENTS, "test": "A test from SC Cockpit Relay"}.get(event, event)
    extra = share_mod.line(items)
    if is_discord(url):
        return json.dumps({"username": "SC Cockpit Relay", "content": f"**{text}**" + (f" · {extra}" if extra else ""),
                           "allowed_mentions": {"parse": []}}).encode("utf-8")
    return json.dumps({"app": "sc-cockpit-relay", "event": event, "text": text,
                       "time": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now or time.time())),
                       **items}).encode("utf-8")


def send(url: str, data: bytes, opener=urllib.request.urlopen, timeout: float = 5.0) -> int:
    """POST it; the status code. Raises on no answer. Never puts the address in an error."""
    if urllib.parse.urlsplit(url).scheme not in ("https", "http"):
        raise ValueError("the address must start with https://")
    from .... import __version__

    req = urllib.request.Request(url, data=data, method="POST", headers={
        "Content-Type": "application/json", "User-Agent": f"SC-Cockpit-Relay/{__version__}"})
    try:
        with opener(req, timeout=timeout) as r:
            return int(r.status)
    except urllib.error.HTTPError as err:
        return int(err.code)
    except (urllib.error.URLError, OSError) as err:
        raise ConnectionError(type(getattr(err, "reason", err)).__name__) from None


class Webhook(Plugin):
    name = "webhook"
    title = "Webhook"
    about = "Chosen moments (died, contract done …) to an address of yours: your org's site or a Discord channel."
    default = False
    outbound = True

    def __init__(self, host) -> None:
        super().__init__(host)
        cfg = host.cfg.get("webhook") or {}
        self.url = str(cfg.get("url") or "").strip()
        self.events = [e for e in (cfg.get("events") or DEFAULT_EVENTS) if e in EVENTS]
        self.share = share_mod.check_share(cfg.get("share", ["ship"]))
        self.queue: collections.deque = collections.deque(maxlen=QUEUE)
        self.v: dict = {}
        self.since: float | None = None
        self.sent = 0
        self.failed = 0
        self.last = ""
        self._wake = threading.Event()
        self._halt = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if not self.url:
            self.last = "no address yet"
            log.info("Webhook: no address in plugins.webhook.url, nothing to send")
            return
        if self.host.replay or self.host.demo or self.host.dry_run:
            self.last = "not with --replay, --demo or --dry-run"
            return
        self._thread = threading.Thread(target=self._run, name="webhook", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._halt.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=3)

    # -------------------------------------------------- moments
    def values(self, values: dict, once: bool) -> None:
        old = dict(self.v)
        if not once:
            self.v.update(values)
        if values.get("sc_connected") == 1 and self.since is None:
            self.since = time.time()
        moments = []
        ev = values.get("sc_last_event")
        if ev and once:                             # the engine sends a new event once (every frame has the last one)
            moments.append(str(ev))
        done, total = self.v.get("sc_contract_done"), self.v.get("sc_contract_total")
        if "sc_contract_done" in values and total and done == total and old.get("sc_contract_done") != done:
            moments.append("contract_done")
        if "sc_qt_state" in values and old.get("sc_qt_state") == "TRAVELING" and values["sc_qt_state"] != "TRAVELING":
            moments.append("qt_arrived")
        for m in moments:
            if m in self.events:
                self.add(m)

    def add(self, event: str) -> None:
        if not self._thread:
            return
        handle = (self.host.identity() or {}).get("handle")
        items = share_mod.what(self.v, self.share, self.since, handle)
        self.queue.append({"event": event, "items": items, "at": time.time(), "tries": 0, "next": 0.0})
        self._wake.set()

    # -------------------------------------------------- sending
    def _run(self) -> None:
        while not self._halt.is_set():
            self._wake.wait(1.0)
            self._wake.clear()
            self.flush(time.time())

    def flush(self, now: float, sender=send) -> None:
        for item in list(self.queue):
            if item["next"] > now:
                continue
            try:
                code = sender(self.url, body(self.url, item["event"], item["items"], item["at"]))
            except Exception as err:  # noqa: BLE001  (no network …)
                code, why = 0, str(err)
            else:
                why = f"answer {code}"
            if 200 <= code < 300:
                self.queue.remove(item)
                self.sent += 1
                self.last = f"sent: {item['event']}"
                log.info("Webhook: sent %s", item["event"])
                continue
            item["tries"] += 1
            if code in (400, 401, 403, 404, 410) or item["tries"] > len(BACKOFF):
                self.queue.remove(item)            # the address refuses it, or it was tried enough
                self.failed += 1
                self.last = f"not sent: {item['event']} ({why})"
                log.warning("Webhook: %s not sent (%s)", item["event"], why)
            else:
                item["next"] = now + BACKOFF[item["tries"] - 1]
                self.last = f"waiting: {item['event']} ({why}), again in {int(BACKOFF[item['tries'] - 1])} s"

    def status(self) -> dict:
        return {"webhook": {"address": bool(self.url), "waiting": len(self.queue), "sent": self.sent,
                            "failed": self.failed, "last": self.last}}


PLUGIN = Webhook
