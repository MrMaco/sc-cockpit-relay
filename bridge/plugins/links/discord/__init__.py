"""Plugin "discord": your status in Discord (Rich Presence): your ship and what you do.

Only what you switch on under share: goes out, and your handle never does (bridge/plugins/share.py). It
talks to the Discord app on this PC (bridge/plugins/links/discord/ipc.py), not to the internet itself; the
name your friends see on top is the name of your own Discord app, whose Application ID goes in app_id.
At most one change every every_s seconds (15), only when something changed; when the game has been
gone a minute, the status is cleared. Off by default (it reaches outside this PC).
"""
from __future__ import annotations

import logging
import threading
import time

from ... import Plugin
from ... import share as share_mod

log = logging.getLogger("bridge.discord")
GONE_S = 60.0               # no telemetry this long: the game is gone, the status goes
RETRY_S = 30.0              # look for Discord again this often


class Discord(Plugin):
    name = "discord"
    title = "Discord status"
    about = "Your status in Discord: your ship and what you do, only what you choose, never your handle."
    default = False
    outbound = True

    def __init__(self, host) -> None:
        super().__init__(host)
        cfg = host.cfg.get("discord") or {}
        self.app_id = str(cfg.get("app_id") or "").strip()
        self.share = share_mod.check_share(cfg.get("share", share_mod.DEFAULT_SHARE))
        self.every = max(15.0, float(cfg.get("every_s") or 15))
        self.image = str(cfg.get("image") or "")
        self._v: dict = {}                       # the bridge's last values (only what share.what() reads counts)
        self.since: float | None = None          # when this play started (the link came after a quiet spell)
        self.down_at: float | None = None        # when the telemetry stopped
        self.sent: dict | None = None
        self.sent_at = 0.0
        self.error = ""
        self.client = None
        self._lock = threading.Lock()
        self._halt = threading.Event()
        self._thread: threading.Thread | None = None
        self._next_try = 0.0

    # -------------------------------------------------- the bridge
    def start(self) -> None:
        if self.host.replay or self.host.demo or self.host.dry_run:
            self.error = "not with --replay, --demo or --dry-run"
            return
        if not self.app_id:
            self.error = "no Application ID yet"
            log.info("Discord: no Application ID in plugins.discord.app_id, nothing to show")
            return
        self._thread = threading.Thread(target=self._run, name="discord", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._halt.set()
        if self._thread:
            self._thread.join(timeout=3)
        self._close(clear=True)

    def values(self, values: dict, once: bool) -> None:
        now = time.time()
        with self._lock:
            self._v.update(values)
            if values.get("sc_connected") == 1:
                if self.since is None:
                    self.since = now                # a new play: the clock on your status starts
                self.down_at = None
            elif values.get("sc_connected") == 0 and self.down_at is None:
                self.down_at = now

    def status(self) -> dict:
        return {"discord": {"connected": bool(self.client and self.client.connected), "place": getattr(self.client, "place", ""),
                            "showing": bool(self.sent), "error": self.error, "sent_at": self.sent_at or None}}

    # -------------------------------------------------- the worker
    def wanted(self, now: float) -> dict | None:
        from .ipc import activity

        with self._lock:
            v = dict(self._v)
            if v.get("sc_connected") != 1:
                if self.down_at is not None and now - self.down_at < GONE_S:
                    return self.sent                # a loading screen or a short drop: leave it
                self.since = None                   # the game is gone: the status goes, the clock starts anew
                return None
            since = self.since
        handle = (self.host.identity() or {}).get("handle")
        return activity(share_mod.what(v, self.share, since, handle), self.image)

    def _run(self) -> None:
        while not self._halt.wait(1.0):
            try:
                self.step(time.time())
            except Exception as err:            # a broken connection: try again later
                self.error = str(err)
                self._close(clear=False)
                self._next_try = time.time() + RETRY_S

    def step(self, now: float) -> None:
        want = self.wanted(now)
        if want == self.sent:
            return
        if want is not None and now - self.sent_at < self.every:
            return                                  # at most once every every_s seconds
        if self.client is None or not self.client.connected:
            if want is None or now < self._next_try:
                return
            from .ipc import Client

            self.client = Client(self.app_id)
            place = self.client.connect()
            self.error = ""
            log.info("Discord: connected (%s)", place)
        self.client.set_activity(want)
        self.sent, self.sent_at = want, now
        if want is None:
            self._close(clear=False)                # nothing to show: let go of Discord too

    def _close(self, clear: bool) -> None:
        c, self.client = self.client, None
        if c is None:
            return
        if clear and self.sent:
            try:
                c.set_activity(None)
            except Exception:  # noqa: BLE001  (closing anyway)
                pass
        c.close()
        self.sent = None if clear else self.sent

    @classmethod
    def check(cls, cfg: dict, report) -> None:
        from .ipc import candidates

        app = str((cfg.get("discord") or {}).get("app_id") or "")
        if not app:
            report.warn("no Application ID in plugins.discord.app_id: nothing to show")
        places = candidates()
        (report.ok if places else report.warn)(f"Discord on this PC: {', '.join(p.rsplit('/', 1)[-1] for p in places[:2])}"
                                               if places else "Discord is not running on this PC")


PLUGIN = Discord
