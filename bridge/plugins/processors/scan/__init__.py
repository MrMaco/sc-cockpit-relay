"""Plugin "scan": scan signatures for the panel's scan block.

You type the number your scanner shows; the block (dash/mod-scan.js) asks GET /dash/scan, here and on
the panel for the home network, and shows which rock or wreck it is and how many, for the place you
chose. Your answer (OK) goes to everyone as sc_scan_* (Companion shows it on the Razer). What you type
also goes to every panel while you type (share=1: sc_scan_typing, sc_scan_place, sc_scan_done; not to
Companion), so you can type on the phone and read the answer on another screen.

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
        asked = parse_qs(query)
        answer, values = reply(self.signatures, asked, last)
        if values:
            log.info("Scan %s: %s", values["sc_scan_value"], values["sc_scan_text"])
            self.host.publish(values)
        if (asked.get("share") or [""])[0] == "1":
            self.host.to_panel(shared(asked, answer, bool(values)))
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


def shared(asked: dict, answer: dict, done: bool) -> dict:
    """What every panel gets of a number being typed: the digits (as typed, "" when cleared), the place the
    one typing chose (a key of signatures.json, "" for anywhere) and whether it was OK'd."""
    from ....signatures import digits

    value = digits((asked.get("value") or [""])[0])
    place = str(answer.get("location") or "") if not answer.get("location_from_game") else ""
    return {"sc_scan_typing": "" if value is None else str(value), "sc_scan_place": place, "sc_scan_done": int(done)}


PLUGIN = Scan
