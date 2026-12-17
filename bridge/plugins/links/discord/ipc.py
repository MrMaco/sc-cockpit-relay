"""Discord's local RPC (Rich Presence): the socket the Discord app opens on this PC.

Each message is an opcode and a length (two little-endian 32-bit numbers) and then JSON. A client says
hello with its Application ID (op 0), Discord answers READY, and then SET_ACTIVITY (op 1) sets the status
or, with no activity, clears it. Discord also clears it when the connection closes.

Where the socket is: $XDG_RUNTIME_DIR/discord-ipc-0..9 for the usual app, under app/com.discordapp.Discord
for the Flatpak, snap.discord for the Snap (and TMPDIR or /tmp); on Windows the pipe \\\\.\\pipe\\discord-ipc-N.
Nothing here goes over the network: the Discord app does that itself.
"""
from __future__ import annotations

import json
import os
import socket
import struct
import sys
import uuid
from pathlib import Path

OP_HANDSHAKE, OP_FRAME, OP_CLOSE, OP_PING, OP_PONG = 0, 1, 2, 3, 4
SUBDIRS = ("", "app/com.discordapp.Discord", "app/com.discordapp.DiscordCanary", "app/dev.vencord.Vesktop",
           "snap.discord", "snap.discord-canary")


class DiscordError(Exception):
    pass


def candidates(env=None, windows: bool | None = None) -> list[str]:
    """Every place a Discord socket can be, the likely ones first; on Linux only those that exist."""
    env = os.environ if env is None else env
    if sys.platform == "win32" if windows is None else windows:
        return [rf"\\.\pipe\discord-ipc-{i}" for i in range(10)]
    bases = []
    for b in (env.get("XDG_RUNTIME_DIR"), env.get("TMPDIR"), env.get("TMP"), env.get("TEMP"), "/tmp"):
        if b and b not in bases:
            bases.append(b)
    out = []
    for i in range(10):
        for b in bases:
            for sub in SUBDIRS:
                p = Path(b, sub, f"discord-ipc-{i}") if sub else Path(b, f"discord-ipc-{i}")
                if p.exists() and str(p) not in out:
                    out.append(str(p))
    return out


def pack(op: int, payload: dict) -> bytes:
    data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return struct.pack("<II", op, len(data)) + data


class Client:
    """One connection to the Discord app for one Application ID."""

    def __init__(self, app_id: str, places=None, timeout: float = 3.0):
        self.app_id = str(app_id or "").strip()
        self.places = places
        self.timeout = timeout
        self.conn = None
        self.place = ""

    # -------------------------------------------------- the connection
    def connect(self) -> str:
        if not self.app_id.isdigit():
            raise DiscordError("no Application ID (the number of your Discord app)")
        places = self.places if self.places is not None else candidates()
        if not places:
            raise DiscordError("Discord is not running on this PC (no discord-ipc socket)")
        last = None
        for place in places:
            try:
                self._open(place)
                self.send(OP_HANDSHAKE, {"v": 1, "client_id": self.app_id})
                op, data = self.recv()
                if op == OP_CLOSE or data.get("evt") == "ERROR":
                    raise DiscordError(str(data.get("message") or data.get("data", {}).get("message") or "refused"))
                self.place = os.path.basename(place)
                return self.place
            except (OSError, DiscordError, ValueError) as err:
                last = err
                self.close()
        raise DiscordError(f"cannot talk to Discord: {last}")

    def _open(self, place: str) -> None:
        if place.startswith("\\\\.\\pipe\\"):
            self.conn = open(place, "r+b", buffering=0)       # noqa: SIM115 (kept open on purpose)
        else:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(self.timeout)
            s.connect(place)
            self.conn = s

    def close(self) -> None:
        conn, self.conn = self.conn, None
        if conn is None:
            return
        try:
            if isinstance(conn, socket.socket):
                try:
                    conn.sendall(pack(OP_CLOSE, {}))
                except OSError:
                    pass
            conn.close()
        except OSError:
            pass

    @property
    def connected(self) -> bool:
        return self.conn is not None

    # -------------------------------------------------- messages
    def send(self, op: int, payload: dict) -> None:
        if self.conn is None:
            raise DiscordError("not connected")
        data = pack(op, payload)
        if isinstance(self.conn, socket.socket):
            self.conn.sendall(data)
        else:
            self.conn.write(data)

    def _read(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            part = self.conn.recv(n - len(buf)) if isinstance(self.conn, socket.socket) else self.conn.read(n - len(buf))
            if not part:
                raise DiscordError("Discord closed the connection")
            buf += part
        return buf

    def recv(self) -> tuple[int, dict]:
        op, size = struct.unpack("<II", self._read(8))
        if size > 1_000_000:
            raise DiscordError("an answer too big to be Discord's")
        data = json.loads(self._read(size).decode("utf-8") or "{}")
        return op, data if isinstance(data, dict) else {}

    def set_activity(self, activity: dict | None) -> dict:
        """Set your status (None clears it). Returns Discord's answer."""
        self.send(OP_FRAME, {"cmd": "SET_ACTIVITY", "args": {"pid": os.getpid(), "activity": activity},
                             "nonce": str(uuid.uuid4())})
        while True:
            op, data = self.recv()
            if op == OP_PING:
                self.send(OP_PONG, data)
                continue
            if op == OP_CLOSE:
                raise DiscordError(str(data.get("message") or "Discord closed the connection"))
            if data.get("evt") == "ERROR":
                raise DiscordError(str((data.get("data") or {}).get("message") or "refused"))
            return data


def activity(items: dict, image: str = "") -> dict | None:
    """Your status from share.what(): the ship on the first line, what you do on the second, the time
    since you started. None when there is nothing to show."""
    details = items.get("ship") or ("On foot" if items.get("doing") == "On foot" else "")
    state = items.get("doing") if items.get("doing") != details else ""
    extra = " · ".join(x for x in (items.get("location"), f"[{items['org']}]" if items.get("org") else "") if x)
    if extra:
        state = f"{state} · {extra}" if state else extra
    if not (details or state or items.get("since")):
        return None
    act: dict = {}
    if details:
        act["details"] = details[:128]
    if state:
        act["state"] = state[:128]
    if items.get("since"):
        act["timestamps"] = {"start": int(items["since"])}
    act["assets"] = {"large_text": "Star Citizen", **({"large_image": image} if image else {})}
    return act
