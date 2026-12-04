"""What the Companion module (companion-module/, connection label "scb") gets from the bridge.

Companion cannot create custom variables through its HTTP API, so every variable the bridge gained
later had to be imported by hand, and a Razer page that used one showed nothing until then. The module
asks the bridge instead:

  GET /companion/variables  every variable the bridge computes, with a description, and a version
  GET /companion/stream     Server-Sent Events: "full" with all values, then "diff" with the changes

Buttons refer to them as $(scb:sc_speed). A variable the bridge gains later appears in Companion by
itself as soon as the module connects again (it does on every bridge restart). The few variables that
Companion keeps itself (sc_op_mode, the faders ...: engine.COMPANION_VARIABLES) stay custom variables,
because buttons set them.
"""
from __future__ import annotations

import hashlib
import threading
from typing import Any

from .companion_vars import describe
from .engine import COMPANION_VARIABLES, Engine

LABEL = "scb"            # the connection label the Razer pages use: $(scb:sc_speed)
MODULE_ID = "sc-cockpit-relay"


def connection_state(connections: list[dict] | None) -> tuple[bool, str]:
    """From Companion's GET /api/connections: is the module there, under the right name?"""
    if connections is None:
        return False, "Companion does not list its connections (older than 4.x?)"
    mine = [x for x in connections if x.get("moduleId") == MODULE_ID]
    if not mine:
        return False, "the Companion module is not added yet: see companion-module/README.md"
    if not any(x.get("label") == LABEL for x in mine):
        names = ", ".join(repr(x.get("label")) for x in mine)
        return False, f"the module's connection is called {names}: rename it to '{LABEL}' (the pages use $({LABEL}:...))"
    if not any(x.get("enabled", True) for x in mine if x.get("label") == LABEL):
        return False, f"the connection '{LABEL}' is switched off in Companion"
    return True, f"Companion module connected as '{LABEL}'"


def variables(engine: Engine) -> list[dict[str, str]]:
    """The module's variable definitions: everything the bridge computes, not what Companion keeps."""
    return [{"id": name, "name": f"{name} · {describe(name, engine)}"}
            for name in engine.variable_names() if name not in COMPANION_VARIABLES]


def version(defs: list[dict[str, str]]) -> str:
    """Changes when a variable comes or goes, so the module knows to define them again."""
    return hashlib.sha1("\n".join(d["id"] for d in defs).encode()).hexdigest()[:12]


def plain(value: Any) -> Any:
    """A value Companion can hold: text, a number or true/false (None becomes empty text)."""
    if value is None:
        return ""
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


class ModuleClients:
    """How many module connections are listening (then a missing custom variable is no warning)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.count = 0
        self.ever = False

    def __enter__(self) -> "ModuleClients":
        with self._lock:
            self.count += 1
            self.ever = True
        return self

    def __exit__(self, *exc) -> None:
        with self._lock:
            self.count -= 1

    def active(self) -> bool:
        return self.count > 0
