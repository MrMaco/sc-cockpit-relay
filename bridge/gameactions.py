"""Actions straight through the game (from 5.0): TriggerGameAction in the telemetry service.

Besides the telemetry stream, the 5.0 schema has two calls:

    ListTriggerableActions()                      -> list of {action_name, category, holdable}
    TriggerGameAction(action_name, hold_ms)       -> {status, message}

When that works, a button does not need to send a key or joystick button: the game runs the
action itself, even when another window (the cockpit panel) has the focus, and regardless of the bindings.
The bridge asks for the list as soon as the telemetry is connected. An action goes through the game
when it is in that list; if that fails (status not OK), the bridge falls back to the normal
route from razer_routes.yaml. On LIVE 4.10 this does not exist and nothing changes. Like the stream, every call carries the
passphrase from 5.0 (bridge/passphrase.py).
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("bridge.gameactions")

PACKAGE = "sc.game.telemetry.v1"
SERVICE = f"{PACKAGE}.GameTelemetryService"
OK = "TRIGGER_GAME_ACTION_STATUS_OK"


@dataclass(frozen=True)
class Triggerable:
    name: str
    category: str
    holdable: bool


def supported(schema) -> bool:
    """Does this schema have TriggerGameAction and ListTriggerableActions?"""
    if schema is None:
        return False
    try:
        svc = schema.pool.FindServiceByName(SERVICE)
    except KeyError:
        return False
    return "TriggerGameAction" in svc.methods_by_name and "ListTriggerableActions" in svc.methods_by_name


class GameActions:
    def __init__(self, schema, address: str, enabled: bool = True, timeout_s: float = 1.0,
                 channel_factory=None, passphrase=None, list_file=None):
        self.schema = schema
        self.address = address
        self.timeout_s = timeout_s
        self.passphrase = passphrase       # bridge/passphrase.py: sent with every call (5.0)
        self.enabled = enabled and supported(schema)
        self._factory = channel_factory
        self._lock = threading.Lock()
        self._channel = None
        self._list = None
        self._trigger = None
        self.actions: dict[str, Triggerable] = {}   # key: name and also category/name
        self.count = 0
        self._failed_logged: set[tuple[str, str]] = set()
        self.on_count = None   # main.py: pass the count on to the panel
        # where the list the game offers is written (cache/sc-<CHANNEL>/game-actions.tsv): game data, so the
        # buttons can be checked against it without the game running
        self.list_file = Path(list_file) if list_file else None
        if self.enabled:
            pool = schema.pool
            from google.protobuf import message_factory

            get = message_factory.GetMessageClass
            self._req_list = get(pool.FindMessageTypeByName(f"{PACKAGE}.ListTriggerableActionsRequest"))
            self._resp_list = get(pool.FindMessageTypeByName(f"{PACKAGE}.ListTriggerableActionsResponse"))
            self._req_trig = get(pool.FindMessageTypeByName(f"{PACKAGE}.TriggerGameActionRequest"))
            self._resp_trig = get(pool.FindMessageTypeByName(f"{PACKAGE}.TriggerGameActionResponse"))
            status = self._resp_trig.DESCRIPTOR.fields_by_name["status"].enum_type
            self._status_names = {v.number: v.name for v in status.values}

    # -------------------------------------------------- connection
    def _stubs(self):
        if self._channel is None:
            if self._factory is not None:
                self._channel = self._factory(self.address)
            else:
                import grpc

                self._channel = grpc.insecure_channel(self.address)
            self._list = self._channel.unary_unary(
                f"/{SERVICE}/ListTriggerableActions",
                request_serializer=lambda m: m.SerializeToString(),
                response_deserializer=self._resp_list.FromString)
            self._trigger = self._channel.unary_unary(
                f"/{SERVICE}/TriggerGameAction",
                request_serializer=lambda m: m.SerializeToString(),
                response_deserializer=self._resp_trig.FromString)
        return self._list, self._trigger

    def _metadata(self):
        return self.passphrase.metadata() if self.passphrase is not None else None

    def _refused(self, err) -> bool:
        """UNAUTHENTICATED: the passphrase is missing or old (bridge/passphrase.py reads it again)."""
        code = getattr(err, "code", lambda: None)()
        if code is not None and getattr(code, "name", "") == "UNAUTHENTICATED":
            if self.passphrase is not None:
                self.passphrase.refused()
            return True
        return False

    def on_link(self, up: bool) -> None:
        """Telemetry connected: fetch the list (in its own thread). Disconnected: forget everything."""
        if not self.enabled:
            return
        if up:
            threading.Thread(target=self.refresh, name="spelacties", daemon=True).start()
        else:
            with self._lock:
                self.actions, self.count = {}, 0
                self._notify()
                if self._channel is not None:
                    try:
                        self._channel.close()
                    except Exception:
                        pass
                self._channel = None

    def refresh(self, tries: int = 5, wait_s: float = 2.0) -> int:
        """ListTriggerableActions; try a few times (the game has just started)."""
        for attempt in range(tries):
            try:
                with self._lock:
                    lst, _ = self._stubs()
                resp = lst(self._req_list(), timeout=max(self.timeout_s, 3.0), metadata=self._metadata())
            except Exception as err:  # grpc.RpcError and connection errors
                code = getattr(err, "code", lambda: None)()
                self._refused(err)
                if code is not None and getattr(code, "name", "") == "UNIMPLEMENTED":
                    log.info("The game does not know ListTriggerableActions: actions stay on keyboard/js3")
                    return 0
                if attempt + 1 < tries:
                    time.sleep(wait_s)
                    continue
                log.warning("Could not fetch the list of game actions: %s", err)
                return 0
            found: dict[str, Triggerable] = {}
            for a in resp.actions:
                t = Triggerable(a.action_name, a.category, bool(a.holdable))
                found[a.action_name] = t
                if a.category:
                    found[f"{a.category}/{a.action_name}"] = t
            with self._lock:
                self.actions, self.count = found, len(resp.actions)
                self._notify()
            self._save([(a.category, a.action_name, bool(a.holdable)) for a in resp.actions])
            cats = sorted({a.category for a in resp.actions if a.category})
            log.info("Actions through the game: %d (%s)", self.count, ", ".join(cats[:12]) + (" …" if len(cats) > 12 else ""))
            return self.count
        return 0

    def _save(self, rows: list[tuple[str, str, bool]]) -> None:
        """The actions the game offers, as a table (category, action, holdable), when they changed."""
        if self.list_file is None:
            return
        text = "category\taction\tholdable\n" + "".join(
            f"{c}\t{n}\t{int(h)}\n" for c, n, h in sorted(rows))
        try:
            if self.list_file.exists() and self.list_file.read_text(encoding="utf-8") == text:
                return
            self.list_file.parent.mkdir(parents=True, exist_ok=True)
            self.list_file.write_text(text, encoding="utf-8")
            log.info("The game's actions: %d, listed in %s", len(rows), self.list_file)
        except OSError:
            log.debug("Could not write %s", self.list_file, exc_info=True)

    def _notify(self) -> None:
        if self.on_count:
            try:
                self.on_count(self.count)
            except Exception:
                log.exception("on_count")

    # -------------------------------------------------- uitvoeren
    def resolve(self, sc_action: str) -> Triggerable | None:
        """'actionmap/action' or 'action' -> the name the game knows (or None)."""
        if not sc_action:
            return None
        with self._lock:
            acts = self.actions
        return acts.get(sc_action) or acts.get(sc_action.rsplit("/", 1)[-1])

    def can(self, sc_action: str) -> bool:
        return self.enabled and self.resolve(sc_action) is not None

    def trigger(self, sc_action: str, hold_ms: int = 0) -> bool:
        """True if the game ran the action; False = use the normal route."""
        t = self.resolve(sc_action) if self.enabled else None
        if t is None:
            return False
        req = self._req_trig(action_name=t.name, hold_ms=max(0, int(hold_ms)) if t.holdable else 0)
        try:
            with self._lock:
                _, trig = self._stubs()
            resp = trig(req, timeout=self.timeout_s, metadata=self._metadata())
        except Exception as err:
            if not self._refused(err):
                log.warning("TriggerGameAction %s failed: %s", t.name, err)
            return False
        status = self._status_names.get(resp.status, str(resp.status))
        if status == OK:
            log.info("Through the game: %s%s", t.name, f" ({req.hold_ms} ms)" if req.hold_ms else "")
            return True
        key = (t.name, status)
        if key not in self._failed_logged:   # report each combination once
            self._failed_logged.add(key)
            log.info("The game refuses %s: %s %s; falling back to keyboard/js3", t.name,
                     status.replace("TRIGGER_GAME_ACTION_STATUS_", ""), resp.message)
        return False
