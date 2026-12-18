"""Plugin "companion": Bitfocus Companion and the Razer Stream Controller it drives.

What it does while it is on:
- every value of the bridge goes to Companion: to its module (companion-module/, connection "scb")
  through GET /companion/stream, and the few custom variables Companion keeps itself
  (engine.COMPANION_VARIABLES) through its HTTP API (client.py);
- what Companion's buttons set (the work mode, the touch strips, the page choice) comes back as an
  input of the bridge (the strips drive the virtual joystick's axes);
- python -m bridge --check says whether Companion and its module are there;
- the import files for Companion: --companion-vars, --companion-page, --companion-all (pages.py,
  variables.py), also while the plugin is off.

Off (plugins: {companion: false}): no connection to Companion at all; the panel, the keys and the
endpoints (/key/<action> that Companion presses) work as before.

Files: client.py (HTTP to Companion), module.py (what the module gets), variables.py (custom variables
and the import file), pages.py (the Razer pages). Settings: companion: in config.yaml.
"""
from __future__ import annotations

import logging
import time

from ... import Plugin

log = logging.getLogger("bridge.companion")


class Companion(Plugin):
    name = "companion"
    title = "Bitfocus Companion"
    about = ("The values to Companion and its module, the touch strips and the work mode back, and the "
             "import files for the pages of your button board.")

    def __init__(self, host) -> None:
        super().__init__(host)
        from ....dash import DashHub
        from .client import CompanionClient, InputPoller
        from .module import ModuleClients, variables

        c = host.cfg["companion"]
        self.hub = DashHub()                       # what the module streams (/companion/stream)
        self.clients = ModuleClients()
        self.defs = variables(host.engine)
        self.client = CompanionClient(c["host"], int(c["port"]), float(c["max_rate_hz"]), float(c["timeout_s"]),
                                      dry_run=host.dry_run, hub=self.hub, module_active=self.clients.active,
                                      kept=self._kept())
        self.poller = None if host.dry_run else InputPoller(self.client, self.on_input,
                                                            float(c["fader_hz"]), float(c["input_hz"]))
        self.max_hz = float((host.cfg.get("dash") or {}).get("max_hz", 10))
        self._page = None                          # the last sc_page, for the log
        self._auto = None                          # Companion's sc_auto_page (MODE / AUTO), for the log

    @staticmethod
    def _kept() -> tuple[str, ...]:
        from ....engine import COMPANION_VARIABLES

        return tuple(COMPANION_VARIABLES)

    # -------------------------------------------------- running
    def start(self) -> None:
        self.client.start()
        if self.poller:
            self.poller.start()

    def stop(self) -> None:
        with self.host.lock:
            self.client.update({"sc_connected": 0})
        time.sleep(0.15)                           # let it go out
        if self.poller:
            self.poller.stop()
        self.hub.close()                           # ends the module's stream: it connects again to the new bridge
        self.client.stop()

    def on_input(self, name: str, value) -> None:
        """A custom variable Companion keeps changed (a strip, the work mode, the Razer's automatic)."""
        if name == "sc_auto_page":
            self._log_auto(value)
            return
        used = self.host.set_input(name, value)
        if name == "sc_op_mode" and used != value:
            log.info("Companion still had %s = %r (old name); set to %r", name, value, used)
            self.client.send_once({name: used})

    def values(self, values: dict, once: bool) -> None:
        if "sc_page" in values:
            self._log_page(values["sc_page"])
        if once:
            self.client.send_once(values)
        else:
            self.client.update(values)

    # -------------------------------------------------- the log: does the Razer follow?
    # Companion switches the Razer's page itself (the trigger "SC: switch pages automatically"), so the
    # bridge cannot see the page. It logs what it asks for and whether the automatic is on: when the Razer
    # stays put, the log says whether the bridge asked (18-12-2026: NAV <-> SCM did not follow for a while).
    def _page_name(self, page) -> str:
        names = {v: k for k, v in (getattr(self.host.engine, "pages", None) or {}).items()}
        return f"{names[page]} ({page})" if page in names else str(page)

    def _log_page(self, page) -> None:
        if page in (None, "") or page == self._page:
            return
        old, self._page = self._page, page
        if old is None:
            return
        manual = " (the automatic is off: the Razer stays where it is until AUTO)" if self._auto is False else ""
        log.info("Razer page: %s, was %s%s", self._page_name(page), self._page_name(old), manual)

    def _log_auto(self, value) -> None:
        on = str(value).strip() not in ("0", "", "false", "False")
        if on == self._auto:
            return
        self._auto = on
        if on:
            log.info("Razer: automatic on, it follows the game%s",
                     f" (page {self._page_name(self._page)})" if self._page is not None else "")
        else:
            log.info("Razer: automatic off (the MODE button): it stays on its page until you press AUTO or BACK")

    def status(self) -> dict:
        return {"companion_reachable": self.client.reachable,
                "companion_missing": [] if self.clients.active() else sorted(self.client.missing),
                "companion_module": self.clients.count}

    def get(self, path: str, request) -> bool:
        """GET /companion/variables and /companion/stream: what the module gets."""
        from ....dash import stream
        from .module import LABEL, plain, version

        if path == "/companion/variables":
            request.reply(200, {"version": version(self.defs), "label": LABEL, "variables": self.defs})
            return True
        if path != "/companion/stream":
            return False
        request.send_response(200)
        request.send_header("Content-Type", "text/event-stream; charset=utf-8")
        request.send_header("Cache-Control", "no-cache")
        request.end_headers()

        def write(data: bytes) -> None:
            request.wfile.write(data)
            request.wfile.flush()

        with self.clients:
            log.info("Companion module connected (%d)", self.clients.count)
            try:
                stream(self.hub, write, self.max_hz, build=version(self.defs), convert=plain)
            except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
                pass  # module gone
        log.info("Companion module disconnected")
        return True

    # -------------------------------------------------- without a running bridge
    @classmethod
    def check(cls, cfg: dict, report) -> None:
        import httpx

        from ....engine import COMPANION_VARIABLES
        from .client import CompanionClient
        from .module import connection_state

        c = cfg["companion"]
        client = CompanionClient(c["host"], int(c["port"]), timeout_s=1.0)
        try:
            httpx.get(f"http://{c['host']}:{c['port']}/", timeout=1.0)
            report.ok(f"reachable on {c['host']}:{c['port']}")
            try:
                r = httpx.get(f"http://{c['host']}:{c['port']}/api/connections", timeout=1.0)
                conns = r.json() if r.status_code == 200 else None
            except (httpx.HTTPError, ValueError):
                conns = None
            good, text = connection_state(conns)
            (report.ok if good else report.warn)(text)
            # only what Companion keeps itself is a custom variable now; the module has the rest
            names = list(COMPANION_VARIABLES)
            missing = [n for n in names if client.get(n) is None]
            if missing:
                report.warn(f"{len(missing)} of {len(names)} custom variables do not exist in Companion yet: "
                            + "  ".join(missing))
                print("         make them with --companion-all (Custom Variables on when importing)")
            else:
                report.ok(f"the {len(names)} custom variables Companion keeps exist")
        except httpx.HTTPError:
            report.warn(f"not reachable on {c['host']}:{c['port']} (is Companion running?)")
        client.stop()

    @classmethod
    def add_arguments(cls, ap) -> None:
        ap.add_argument("--companion-vars", metavar="OUT",
                        help="make an import file (.companionconfig) with all custom variables and stop")
        ap.add_argument("--companion-page", nargs=2, metavar=("PAGE", "OUT"),
                        help="make an import file for one Razer page (on_foot, scm, nav, turret, salvage, mining, "
                             "missile, refuel, work) and stop")
        ap.add_argument("--companion-all", metavar="OUT",
                        help="make a full export with all pages, the page trigger and the variables, and stop")
        ap.add_argument("--merge", metavar="EXPORT",
                        help="with --companion-vars: keep existing custom variables from a full Companion export")

    @classmethod
    def command(cls, args, cfg: dict) -> int | None:
        if getattr(args, "companion_page", None):
            return page_file(*args.companion_page)
        if getattr(args, "companion_all", None):
            return full_file(cfg, args.companion_all, args.merge)
        if getattr(args, "companion_vars", None):
            logging.basicConfig(level=logging.ERROR)
            return variables_file(cfg, args.companion_vars, args.merge)
        return None


PLUGIN = Companion


# ------------------------------------------------------------------ the import files
def _engine(cfg: dict):
    from ....main import build_engine

    return build_engine(cfg, None)          # without a schema: the 5.0 variables are made already


def variables_file(cfg: dict, out: str, merge_path: str | None) -> int:
    from . import variables as cv

    merge = None
    build = None
    if merge_path:
        merge = cv.read_companion_file(merge_path)
        if merge.get("type") != "full":
            print(f"{merge_path} is not a full export (type {merge.get('type')!r}); export 'Full' in Companion")
            return 2
        build = merge.get("companionBuild")
    data = cv.build_export(_engine(cfg), build=build, merge=merge)
    cv.write_companion_file(data, out)
    own = sum(1 for v in data["custom_variables"].values() if str(v.get("collectionId", "")).startswith("scb-"))
    kept = len(data["custom_variables"]) - own
    print(f"{out}: {own} variables of the bridge" + (f", {kept} own variables kept" if kept else ""))
    print("Companion: Import/Export → Import → this file → only 'Custom Variables' on → "
          "'Import Preserving Unselected'. NOT 'Full Reset & Import'.")
    return 0


def page_file(name: str, out: str) -> int:
    from . import pages as cp

    if name not in cp.PAGES:
        print(f"Unknown page '{name}'. Available: {', '.join(cp.PAGES)}")
        return 2
    data = cp.build_page_export(name)
    cp.write(data, out)
    n = sum(len(r) for r in data["page"]["controls"].values())
    print(f"{out}: page '{data['page']['name']}' with {n} buttons")
    print("Companion: Import/Export → Import → this file → choose the target page (or 'new page') → "
          "link 'scbridge' to your Generic HTTP connection (or create a new one) → import.")
    return 0


def full_file(cfg: dict, out: str, merge_path: str | None) -> int:
    from . import pages as cp
    from . import variables as cv

    surface = cfg["companion"].get("surface") or ""
    if not surface:
        print("Set companion.surface in config.yaml (the id of your Razer, see Surfaces in Companion)")
        return 2
    merge = cv.read_companion_file(merge_path) if merge_path else None
    data = cp.build_full_export(surface, cv.build_export(_engine(cfg), merge=merge, kept_only=True))
    cp.write(data, out)
    print(f"{out}: {len(data['pages'])} pages, page trigger, "
          f"{len(data['custom_variables'])} custom variables (the rest comes from the Companion module)")
    print("First: the Companion module (companion-module/README.md), connection named 'scb'.")
    print("Companion: Import/Export → Import → this file → switch on Buttons and Triggers → "
          "'Import Preserving Unselected'. NOT 'Full Reset & Import'. Custom Variables only when "
          "--check says some are missing: it replaces all your custom variables.")
    return 0
