"""For tests: the core's endpoints and panel with some plugins on, wired as bridge/main.py does it."""
import threading

from bridge import plugins
from bridge.api import BridgeAPI
from bridge.plugins.catalogue import Bus
from bridge.dash import Dashboard
from bridge.main import build_engine

from test_input import make_runner


def make(cfg, *names, off=(), published=None, runner=None):
    """The plugins `names`, made with a host like the bridge's (dry run, replay: no files, no devices).
    The core's panel is made.dashboard."""
    known = plugins.known()
    runner = runner or make_runner()[0]
    made = Made()
    out = published if published is not None else []

    def routes():
        return plugins.routes(made)

    def dash_off():
        return {p for n in off for p in known[n].dash_paths}

    dashboard = Dashboard(cfg, runner, routes=routes, off=dash_off,
                          blocks_off=lambda: sorted({b for n in off for b in known[n].blocks}))

    def publish(values, once=False):
        dashboard.publish(values, once)
        for p in made:
            p.values(values, once)
        out.append((values, once))

    def to_panel(values, once=False):
        dashboard.publish(values, once)
        for p in made:
            p.panel(values, once)

    bus = Bus(cfg)
    host = plugins.Host(
        cfg=cfg, engine=build_engine(cfg, None), lock=threading.RLock(), publish=publish,
        set_input=lambda n, v: v, dry_run=True, replay=True, runner=runner, to_panel=to_panel,
        dashboard=dashboard, dash_routes=routes, dash_off=dash_off, offer=bus.offer, ask=bus.ask)
    made.extend(plugins.create(host, {n: known[n] for n in names}))
    bus.attach(made)
    made.dashboard = dashboard
    made.bus = bus
    return made, runner


class Made(list):
    """The plugins that were made, and the core's panel they were made with (.dashboard)."""
    dashboard = None


def plugin_api(cfg, *names, off=(), runner=None):
    """The local endpoints with the panel, those plugins on and the others known (their paths say they
    are off)."""
    cfg["api"]["port"] = 0
    made, runner = make(cfg, *names, off=off, runner=runner)
    prefixes = [x for cls in plugins.known().values() for x in plugins.prefixes_of(cls)]
    a = BridgeAPI(runner, lambda: {"ok": True}, cfg, plugins=made, plugin_names=prefixes, dashboard=made.dashboard)
    a.start()
    return a, made
