"""Plugin "audio": the volume from Companion's buttons.

  POST /audio/up | /audio/down | /audio/mute

On Linux through wpctl (PipeWire: audio.target, audio.step, audio.max_volume in config.yaml), on Windows
with the volume media keys. Off: those endpoints say so.
"""
from __future__ import annotations

import logging
import subprocess
import sys

from .. import Plugin

log = logging.getLogger("bridge.audio")

KINDS = ("up", "down", "mute")


def audio_command(kind: str, target: str, step: str, max_volume: float) -> list[str]:
    if kind == "up":
        return ["wpctl", "set-volume", "-l", str(max_volume), target, f"{step}+"]
    if kind == "down":
        return ["wpctl", "set-volume", target, f"{step}-"]
    if kind == "mute":
        return ["wpctl", "set-mute", target, "toggle"]
    raise ValueError(kind)


class Audio(Plugin):
    name = "audio"
    title = "Volume"
    about = "Volume up, down and mute for Companion's buttons (POST /audio/up, /audio/down, /audio/mute)."

    def __init__(self, host) -> None:
        super().__init__(host)
        self.settings = host.cfg["audio"]
        self.run_cmd = lambda cmd: subprocess.run(cmd, check=False, timeout=2, capture_output=True)

    def get(self, path: str, request) -> bool:
        request.reply(405, "use POST")
        return True

    def post(self, path: str, request) -> bool:
        parts = [p for p in path.split("/") if p]
        kind = parts[1] if len(parts) == 2 else ""
        if kind not in KINDS:
            request.reply(404, "use /audio/up, /audio/down or /audio/mute")
            return True
        if sys.platform == "win32":                    # pragma: no cover - Windows: media keys
            from ...windows import volume

            volume(kind)
            request.reply(200, "ok")
            return True
        cmd = audio_command(kind, self.settings["target"], self.settings["step"], self.settings["max_volume"])
        try:
            self.run_cmd(cmd)
        except (OSError, subprocess.SubprocessError) as err:
            log.warning("wpctl failed: %s", err)
            request.reply(500, f"wpctl failed: {err}")
            return True
        request.reply(200, "ok")
        return True

    @classmethod
    def check(cls, cfg: dict, report) -> None:
        import shutil

        if sys.platform == "win32":
            report.ok("the volume media keys (Windows)")
        elif shutil.which("wpctl"):
            report.ok("wpctl found (volume endpoints)")
        else:
            report.warn("wpctl not found: /audio/... does not work")


PLUGIN = Audio
