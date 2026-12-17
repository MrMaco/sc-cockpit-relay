"""Plugin "scan": scan signatures for the panel's scan block.

You type the number your scanner shows; the block (dash/mod-scan.js) asks GET /dash/scan, here and on
the panel for the home network, and shows which rock or wreck it is and how many, for the place you
chose. Your answer (OK) goes to everyone as sc_scan_* (Companion shows it on the Razer).

The signatures come from your own game files: python -m bridge.scdata writes cache/sc/signatures.json
(that stays in the core, bridge/signatures.py: it reads the game database anyway). Off: the scan block
is not on any screen and /dash/scan says the plugin is off.
"""
from __future__ import annotations

import logging

from ... import Plugin

log = logging.getLogger("bridge.scan")


def signatures_file(cfg: dict):
    from .... import config
    from ....signatures import FILE

    return config.resolve(config.per_channel("cache/sc", cfg["channel"])) / FILE


class Scan(Plugin):
    name = "scan"
    title = "Scan signatures"
    about = ("The panel's scan block: type the number your scanner shows and see which rock or wreck it is, "
             "from your own game files.")
    blocks = ("scan", "scan_input", "scan_result")      # both, only the input, only what it is
    dash_paths = ("scan",)

    def __init__(self, host) -> None:
        super().__init__(host)
        from ....signatures import Signatures

        self.signatures = Signatures(signatures_file(host.cfg))

    def dash_get(self, name: str, query: str):
        """GET /dash/scan: what a scan signature is; with set=1 the answer also goes to everyone."""
        from urllib.parse import parse_qs

        from ....signatures import reply

        with self.host.lock:
            last = dict(self.host.engine.last)
            last.setdefault("sc_op_mode", self.host.engine.inputs.get("sc_op_mode"))
        answer, values = reply(self.signatures, parse_qs(query), last)
        if values:
            log.info("Scan %s: %s", values["sc_scan_value"], values["sc_scan_text"])
            self.host.publish(values)
        return 200, answer

    @classmethod
    def check(cls, cfg: dict, report) -> None:
        from ....signatures import Signatures

        path = signatures_file(cfg)
        data = Signatures(path).load()
        if data.get("deposits"):
            report.ok(f"{len(data['deposits'])} signatures at {len(data.get('locations') or {})} places ({path.name})")
        else:
            report.warn(f"no signatures yet ({path}): run python -m bridge.scdata once after every patch")


PLUGIN = Scan
