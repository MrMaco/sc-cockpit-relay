"""For tests: the core's endpoints with some plugins on, wired as bridge/main.py does it."""
import threading

from bridge import plugins
from bridge.api import BridgeAPI
from bridge.main import build_engine

from test_input import make_runner


def make(cfg, *names, off=(), published=None, runner=None):
    """The plugins `names`, made with a host like the bridge's (dry run, replay: no files, no devices)."""
    known = plugins.known()
    runner = runner or make_runner()[0]
    made: list = []
    out = published if published is not None else []
    host = plugins.Host(
        cfg=cfg, engine=build_engine(cfg, None), lock=threading.RLock(),
        publish=lambda values, once=False: [p.values(values, once) for p in made] and out.append((values, once)),
        set_input=lambda n, v: v, dry_run=True, replay=True, runner=runner,
        to_panel=lambda values, once=False: [p.panel(values, once) for p in made],
        dash_routes=lambda: plugins.routes(made),
        blocks_off=lambda: sorted({b for n in off for b in known[n].blocks}),
        dash_off=lambda: {p for n in off for p in known[n].dash_paths})
    made.extend(plugins.create(host, {n: known[n] for n in names}))
    return made, runner


def plugin_api(cfg, *names, off=(), runner=None):
    """The local endpoints with those plugins on and the others known (their paths say they are off)."""
    cfg["api"]["port"] = 0
    made, runner = make(cfg, *names, off=off, runner=runner)
    prefixes = [x for cls in plugins.known().values() for x in plugins.prefixes_of(cls)]
    a = BridgeAPI(runner, lambda: {"ok": True}, cfg, plugins=made, plugin_names=prefixes)
    a.start()
    return a, made
