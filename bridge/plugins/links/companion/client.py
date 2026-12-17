"""HTTP to Companion: set custom variables and read the faders.

- Set:   POST /api/custom-variable/<name>/value  (JSON body, so numbers stay numbers)
- Read:  GET  /api/custom-variable/<name>/value
- Only send when a value changes, at most max_rate_hz times per second per variable.
- Companion unreachable: log and carry on; as soon as it is back, send everything again.
- With the Companion module (bridge/plugins/links/companion/module.py) every value also goes to its hub; a custom
  variable that does not exist is then no reason for a warning: the module has it.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any, Callable, Iterable
from urllib.parse import quote

import httpx

log = logging.getLogger("bridge.companion")

MISSING_RETRY_S = 30.0
UNREACHABLE_BACKOFF_S = 2.0


def parse_value(text: str) -> Any:
    """Companion's answer as a Python value (a number if possible, otherwise text)."""
    t = (text or "").strip()
    if t.startswith('"') and t.endswith('"') and len(t) >= 2:
        try:
            return json.loads(t)
        except ValueError:
            return t[1:-1]
    try:
        f = float(t)
        return int(f) if f.is_integer() else f
    except ValueError:
        return t


class CompanionClient:
    """Sends changed variables from its own thread."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8000,
        max_rate_hz: float = 10,
        timeout_s: float = 0.5,
        dry_run: bool = False,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        hub: Any = None,
        module_active: Callable[[], bool] = lambda: False,
    ):
        self.base = f"http://{host}:{port}"
        self.min_interval = 1.0 / max_rate_hz if max_rate_hz else 0.0
        self.dry_run = dry_run
        self.clock = clock
        self._http = httpx.Client(base_url=self.base, timeout=timeout_s, transport=transport)
        self._http_read = httpx.Client(base_url=self.base, timeout=timeout_s, transport=transport)
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._halt = threading.Event()
        self.known: dict[str, Any] = {}      # last value from the bridge
        self.sent: dict[str, Any] = {}       # last value Companion has
        self.forced: set[str] = set()
        self.once: dict[str, Any] = {}       # one-off, not resent after Companion restarts
        self.last_sent_at: dict[str, float] = {}
        self.missing: dict[str, float] = {}  # does not exist in Companion -> time
        self.reachable: bool | None = None
        self._retry_at = 0.0
        self.sent_count = 0
        self._thread: threading.Thread | None = None
        self.hub = hub                       # dash.DashHub for the Companion module (/companion/stream)
        self.module_active = module_active

    # ------------------------------------------------------------------ set
    def update(self, values: dict[str, Any], force: Iterable[str] = ()) -> None:
        with self._lock:
            for name, value in values.items():
                self.known[name] = value
            for name in force:
                if name in self.known:
                    self.forced.add(name)
        if self.hub is not None:
            self.hub.publish(values)
        self._wake.set()

    def send_once(self, values: dict[str, Any]) -> None:
        """Set once (e.g. sc_caution_ack back to 0); not repeated on a resync."""
        if not values:
            return
        with self._lock:
            self.once.update(values)
        if self.hub is not None:
            self.hub.publish(values, once=True)
        self._wake.set()

    def pending(self) -> list[str]:
        with self._lock:
            return [n for n, v in self.known.items() if n in self.forced or self.sent.get(n, _UNSET) != v]

    def flush(self) -> int:
        """Send what may be sent now. Returns the number of variables sent."""
        now = self.clock()
        if now < self._retry_at:
            return 0
        count = 0
        with self._lock:
            once = list(self.once.items())
        for name, value in once:
            if not self._send(name, value):
                if self.reachable is False:
                    return count
                with self._lock:  # does not exist in Companion: do not keep trying
                    self.once.pop(name, None)
                continue
            with self._lock:
                if self.once.get(name) == value:
                    del self.once[name]
            count += 1
        for name in self.pending():
            if self._halt.is_set():
                break
            if name in self.missing and now - self.missing[name] < MISSING_RETRY_S:
                continue
            if now - self.last_sent_at.get(name, -1e9) < self.min_interval:
                continue
            with self._lock:
                value = self.known[name]
                self.forced.discard(name)
            if not self._send(name, value):
                if self.reachable is False:
                    break
                continue
            self.sent[name] = value
            self.last_sent_at[name] = now
            count += 1
        self.sent_count += count
        return count

    def _send(self, name: str, value: Any) -> bool:
        if self.dry_run:
            log.info("[dry run] %s = %r", name, value)
            return True
        body = json.dumps(value, ensure_ascii=False)
        try:
            r = self._http.post(
                f"/api/custom-variable/{quote(name)}/value",
                content=body.encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
        except httpx.HTTPError as e:
            self._set_reachable(False, str(e))
            return False
        self._set_reachable(True)
        if r.status_code == 404:
            if name not in self.missing:
                if self.module_active():
                    log.debug("Custom variable '%s' not in Companion: the module has it", name)
                else:
                    log.warning("Variable '%s' does not exist in Companion: install the Companion module "
                                "(companion-module/README.md) or create it under Variables → Custom Variables", name)
            self.missing[name] = self.clock()
            return False
        if r.status_code >= 400:
            log.warning("Companion refuses %s (%s): %s", name, r.status_code, r.text[:200])
            return False
        if name in self.missing:
            log.info("Variable '%s' is now received", name)
            del self.missing[name]
        return True

    def _set_reachable(self, ok: bool, detail: str = "") -> None:
        if ok and self.reachable is not True:
            if self.reachable is False:
                log.info("Companion is reachable again on %s; sending all values again", self.base)
            with self._lock:
                self.sent.clear()
        elif not ok:
            if self.reachable is not False:
                log.warning("Companion not reachable on %s (%s); will keep trying", self.base, detail)
            self._retry_at = self.clock() + UNREACHABLE_BACKOFF_S
        self.reachable = ok

    # ------------------------------------------------------------------ read
    def get(self, name: str) -> Any:
        """Read a custom variable. None if Companion or the variable is not there."""
        if self.dry_run:
            return None
        try:
            r = self._http_read.get(f"/api/custom-variable/{quote(name)}/value")
        except httpx.HTTPError:
            return None
        if r.status_code != 200:
            return None
        return parse_value(r.text)

    # ------------------------------------------------------------------ thread
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="companion", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._halt.is_set():
            self._wake.wait(0.05)
            self._wake.clear()
            try:
                self.flush()
            except Exception:
                log.exception("Error while sending to Companion")

    def stop(self) -> None:
        self._halt.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=2)
        self._http.close()
        self._http_read.close()


class _Unset:
    def __repr__(self) -> str:
        return "<not sent>"


_UNSET = _Unset()


class InputPoller(threading.Thread):
    """Reads the faders (~20x/s) and the mode variables (~2x/s) from Companion."""

    FAST = ("sc_fader_left", "sc_fader_right")
    SLOW = ("sc_op_mode", "sc_salvage_sub", "sc_mining_sub")

    def __init__(self, client: CompanionClient, on_input: Callable[[str, Any], None],
                 fast_hz: float = 20, slow_hz: float = 2):
        super().__init__(name="companion-input", daemon=True)
        self.client = client
        self.on_input = on_input
        self.fast_dt = 1.0 / fast_hz
        self.slow_every = max(1, round(fast_hz / slow_hz))
        self._halt = threading.Event()
        self.last: dict[str, Any] = {}

    def stop(self) -> None:
        self._halt.set()

    def poll_once(self, slow: bool) -> None:
        names = self.FAST + (self.SLOW if slow else ())
        for name in names:
            value = self.client.get(name)
            if value is None:
                continue
            if self.last.get(name, _UNSET) != value:
                self.last[name] = value
                self.on_input(name, value)

    def run(self) -> None:
        i = 0
        while not self._halt.is_set():
            if self.client.reachable is False and i % 20:
                i += 1
                self._halt.wait(self.fast_dt)
                continue
            try:
                self.poll_once(slow=(i % self.slow_every == 0))
            except Exception:
                log.exception("Error while reading from Companion")
            i += 1
            self._halt.wait(self.fast_dt)
