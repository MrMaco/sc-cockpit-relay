"""The passphrase of Star Citizen 5.0's telemetry.

From 5.0 the game only lets an app read its telemetry (and trigger actions) when the app sends the
passphrase with every call, as gRPC metadata:

    authorization: Bearer <passphrase>

The game's own description (StarCitizen.exe 5.0.204, cvar server.game.telemetry.passphrase): "Up to 128
characters. When empty while Game Telemetry is on, the game generates one and saves it in the profile."
The profile is the same folder as actionmaps.xml:

    <game>/<CHANNEL>/user/client/0/Profiles/default/attributes.xml
        <Attr name="GameTelemetryPassphrase" value="…"/>      (cvar server.game.telemetry.passphrase)

In the game's options: Game Telemetry Passphrase (select it to copy it) and New Game Telemetry Passphrase
(Regenerate: connected apps are cut off and need the new one). So the bridge reads it from the profile
itself, and reads it again when the game refuses it. Where to look, first that has one:

    1. telemetry.passphrase in config.yaml   by hand, e.g. for a bridge on another computer (Local Services
                                             Access: External)
    2. the game's profile                    what the game generated, or what you typed in its options
    3. user.cfg of the channel               server.game.telemetry.passphrase = …, if you set one there

4.x has no passphrase: without one the bridge sends nothing extra. The passphrase never goes into a log.
"""
from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Callable

from . import config

ATTRIBUTE = "GameTelemetryPassphrase"
CVAR = "server.game.telemetry.passphrase"
ATTRIBUTES = ("user", "client", "0", "Profiles", "default", "attributes.xml")
MAX_LENGTH = 128

log = logging.getLogger("bridge.passphrase")


def usable(text: str) -> bool:
    """What gRPC can send in a header: 1 to 128 visible ASCII characters."""
    return 0 < len(text) <= MAX_LENGTH and all(" " <= c <= "~" for c in text)


def profile_attribute(path: Path, name: str) -> str | None:
    """An option from a profile's attributes.xml (None when the file or the option is not there)."""
    try:
        root = ET.fromstring(Path(path).read_bytes())
    except (OSError, ET.ParseError):
        return None
    for attr in root.iter("Attr"):
        if attr.get("name") == name:
            return (attr.get("value") or "").strip()
    return None


def from_attributes(path: Path) -> str:
    """GameTelemetryPassphrase from a profile's attributes.xml ('' when it is not there)."""
    return profile_attribute(path, ATTRIBUTE) or ""


def profile_file(channel_dir: Path | None) -> Path | None:
    """The attributes.xml of the channel's default profile, if it is there."""
    return config.find_ci(channel_dir, *ATTRIBUTES) if channel_dir else None


def from_user_cfg(path: Path) -> str:
    """server.game.telemetry.passphrase = … from a user.cfg ('' when it is not there)."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    found = ""
    for line in text.splitlines():
        body = line.split(";", 1)[0].split("--", 1)[0]
        if "=" in body:
            key, value = body.split("=", 1)
            if key.strip().lower() == CVAR:
                found = value.strip().strip('"')
    return found


class Passphrase:
    """Where the bridge gets the passphrase: fixed (config.yaml), else the game's files of a channel.
    channel_dir: a function, because the game folder can appear after the bridge started."""

    def __init__(self, fixed: str = "", channel_dir: Callable[[], Path | None] | None = None):
        self.fixed = (fixed or "").strip()
        self.channel_dir = channel_dir
        self._value = ""
        self._source = ""
        self._stamp = None
        self._said: set[str] = set()
        if self.fixed and not usable(self.fixed):
            log.warning("telemetry.passphrase in config.yaml cannot be sent (1 to 128 visible ASCII characters): "
                        "ignored")
            self.fixed = ""

    def _files(self) -> tuple[Path | None, Path | None]:
        gdir = self.channel_dir() if self.channel_dir else None
        if not gdir:
            return None, None
        return profile_file(gdir), config.find_ci(gdir, "user.cfg")

    @staticmethod
    def _mtime(path: Path | None):
        try:
            return path.stat().st_mtime_ns if path else None
        except OSError:
            return None

    def get(self) -> str:
        """The passphrase now ('' when there is none); reads the game's files again when they changed."""
        if self.fixed:
            self._source = "config.yaml"
            return self.fixed
        profile, ucfg = self._files()
        stamp = (str(profile), self._mtime(profile), str(ucfg), self._mtime(ucfg))
        if stamp != self._stamp:
            self._stamp = stamp
            value, source = "", ""
            if profile is not None:
                value, source = from_attributes(profile), "the game's profile (attributes.xml)"
            if not value and ucfg is not None:
                value, source = from_user_cfg(ucfg), "user.cfg"
            if value and not usable(value):
                self._say(f"The passphrase in {source} cannot be sent (more than {MAX_LENGTH} characters, or "
                          "characters other than visible ASCII): ignored")
                value = ""
            if value != self._value:
                self._value, self._source = value, source if value else ""
                if value:
                    log.info("Telemetry passphrase: from %s (%d characters)", source, len(value))
        return self._value

    def reread(self) -> str:
        """The game refused it (Regenerate in its options?): read its files again, even if they look the same."""
        self._stamp = None
        return self.get()

    def metadata(self) -> list[tuple[str, str]] | None:
        """For a gRPC call: [('authorization', 'Bearer …')], or None without a passphrase (4.x)."""
        value = self.get()
        return [("authorization", f"Bearer {value}")] if value else None

    @property
    def source(self) -> str:
        """Where the passphrase came from ('' without one): for the logs and --check, never the value."""
        self.get()
        return self._source

    def refused(self) -> None:
        """The game answered UNAUTHENTICATED: say what to do (once per situation) and read the files again."""
        before = self._value
        self.reread()
        if not self._value:
            self._say("Star Citizen asks for the telemetry passphrase (5.0) and the bridge has none: switch Game "
                      "Telemetry on in the game's options (the game then makes one and saves it in its profile), "
                      "or put it in config.yaml as telemetry.passphrase")
        elif self._value == before:
            self._say(f"Star Citizen refuses the telemetry passphrase from {self._source}: was it regenerated in "
                      "the game's options? The bridge reads it again when the game saves it")
        else:
            log.info("Telemetry passphrase changed in %s: connecting with the new one", self._source)

    def _say(self, text: str) -> None:
        if text not in self._said:
            self._said.add(text)
            log.warning("%s", text)

    def __repr__(self) -> str:                      # never the passphrase itself
        return f"Passphrase(source={self._source or 'none'!r})"
