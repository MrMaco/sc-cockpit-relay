"""Files of the game itself, read-only: the build of a channel, its user.cfg, and what Game.log
says about the local telemetry service.

Game.log tells at start-up whether the game started its telemetry service:

    <Register Service> Service 'sc.game.telemetry.v1.GameTelemetryService' registered   the service runs
    <GRPC Server> No services configured                                             this build starts none

and, after your character has spawned, that data is coming:

    <Initializing Game Telemetry> Initializing game telemetry component of local player

The game writes a new Game.log on every start (the old one goes to logbackups/).
"""
from __future__ import annotations

import datetime as dt

import json
import re
import time
from pathlib import Path

from . import config

BASE_KEYS = ("grpc.client.server.enabled", "server.game.telemetry.enabled")
ACTION_KEY = "server.game.telemetry.trigger.actions.enabled"     # 5.0: buttons through the game
DEBUG_KEY = "server.game.telemetry.debug.displayinfo"            # 5.0: ping, server frame rate, video memory

REGISTERED = "Service 'sc.game.telemetry.v1.GameTelemetryService' registered"
NO_SERVICES = "<GRPC Server> No services configured"
SPAWNED = "<Initializing Game Telemetry>"
CLOSED = ("<SystemQuit>", "System Fast Shutdown", "CCIGBroker::FastShutdown")
BUILD = re.compile(r"Build\((\d+)\)")


# ------------------------------------------------------------------ build and user.cfg
def build_info(channel_dir: Path) -> dict:
    """Branch, change number and major version from build_manifest.id ({} if unknown)."""
    f = config.find_ci(channel_dir, "build_manifest.id")
    if f is None:
        return {}
    try:
        data = json.loads(f.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return {}
    d = data.get("Data", data) if isinstance(data, dict) else {}
    branch = d.get("Branch") or d.get("Tag")
    m = re.search(r"(\d+)\.(\d+)", str(branch or d.get("Version") or ""))
    return {"branch": branch, "change": d.get("RequestedP4ChangeNum") or d.get("Version"),
            "major": int(m.group(1)) if m else None}


def build_version(channel_dir: Path) -> str | None:
    b = build_info(channel_dir)
    if b.get("branch") and b.get("change"):
        return f"{b['branch']}, build {b['change']}"
    return b.get("branch") or b.get("change")


def telemetry_keys(major: int | None) -> tuple[str, ...]:
    """The user.cfg lines the telemetry needs: from 5.0 also the one for buttons through the game."""
    return BASE_KEYS + ((ACTION_KEY,) if major is not None and major >= 5 else ())


def extra_keys(major: int | None) -> tuple[str, ...]:
    """user.cfg lines the setup window adds too, without them being needed: from 5.0 the performance and
    network figures (Game Telemetry Debug Info in the game's options), once per second."""
    return (DEBUG_KEY,) if major is not None and major >= 5 else ()


def user_cfg_state(channel_dir: Path, keys: tuple[str, ...] | None = None) -> dict:
    """Does user.cfg of this channel switch the telemetry on? Lists the keys that are missing."""
    keys = keys or telemetry_keys(build_info(channel_dir).get("major"))
    f = config.find_ci(channel_dir, "user.cfg")
    if f is None:
        return {"ok": False, "exists": False, "missing": list(keys)}
    settings = {}
    for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
        body = line.split(";", 1)[0].split("--", 1)[0].strip()
        if "=" in body:
            k, v = body.split("=", 1)
            settings[k.strip().lower()] = v.strip().lower()
    missing = [k for k in keys if settings.get(k) not in ("1", "true")]
    return {"ok": not missing, "exists": True, "missing": missing}


def user_cfg_warnings(cfg: dict) -> list[str]:
    """Warnings for the channel in the config (for --check and the bridge log)."""
    gdir = config.game_dir(cfg)
    if gdir is None:
        return [f"Game folder for channel {cfg['channel']} not found under {cfg['paths']['wine_prefix']}."]
    st = user_cfg_state(gdir)
    if not st["exists"]:
        return [f"No user.cfg in {gdir}: the game sends no telemetry (see the README or python -m bridge.setup)."]
    return [f"user.cfg: '{k} = 1' is missing." for k in st["missing"]]


# ------------------------------------------------------------------ Game.log
NOTIFICATION = re.compile(r'^<([^>]+)>.*?<SHUDEvent_OnNotification> Added notification "([^:"]{2,60}):')
# the whole notification of a contract or a blueprint: its kind, its text (a contract's title can have
# colons: "Claim #15719: Origin 890 Jump Salvage Rights") and the mission it belongs to
NOTE = re.compile(r'Added notification "([^:"]{2,60}): (.*?): " \[\d+\] to queue\..*?MissionId: \[([0-9a-fA-F-]*)\]')
NOTE_KINDS = ("Contract Accepted", "Contract Complete", "Contract Failed", "Contract Withdrawn", "Contract Abandoned",
              "Received Blueprint")
MISSION_ENDED = re.compile(r"<MissionEnded> Received MissionEnded push message for: mission_id ([0-9a-fA-F-]+)"
                           r" - mission_state (\w+)")
NO_MISSION = re.compile(r"^[0-]*$")
LOGIN = re.compile(r"<AccountLoginCharacterStatus_Character>.* - name (\S+) - state STATE_CURRENT")
# how many vehicles the game lists for you (at login and at a vehicle terminal); no names, and the account
# number in the line is not passed on. 5.0 puts the request between "completed" and the count:
#     … completed (vehicle info request [47d43691-…]). Retrieved 29 entitlements out of 29 vehicules.
VEHICLES = re.compile(r"<VehicleListQuery> Fetching vehicle list for player \d+ completed(?: \([^)]*\))?\. "
                      r"Retrieved (\d+) entitlements out of (\d+) vehicules")
# a notification with its time, for reading the old logs (history): time to the second, kind, text
HISTORY = re.compile(r'^<(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)[^>]*>.*<SHUDEvent_OnNotification> Added notification "'
                     r'([^:"]{2,60}): (.*?): "')
MAX_TEXT = 120

# The party. Its notifications take two lines: the title on the first, the text on the second, which ends
# like the others (': " [7] to queue.'):
#     <…> [Notice] <SHUDEvent_OnNotification> Added notification "New Member Joined
#     <…> Some_Pilot has joined the party.: " [12] to queue. New queue size: 1, …
# Most hold a player's name (an invite has it as its title), so party_note() turns them into a kind of
# event and nothing else. The party markers give the size: one per member the game has loaded for you,
# your own included; none at all outside a party. Their lines carry the member's player id
# (TrackedEntityId), which stays in GameLog.
# A ship you get from a terminal (ASOP): its vehicle entity id, and a later line that names it as <Class>_<id>. Your
# own ship keeps that id across sessions until it is claimed (a claim or a wipe gives a new one; Game.log of 12-11
# to 25-12-2026)
SPAWNING = re.compile(r"SetVehicleSpawningInformations - VehicleEntityId: \[(\d{6,})\]")
SPAWNING_KEEP_S = 600.0
PARTY_MARKER = re.compile(r"<CPartyMarkerComponent \w+> (Streamed in|Streaming out) party marker id (\d+)")
PARTY_KINDS = ("joined", "created", "left", "member_joined", "member_left", "member_online", "member_offline",
               "leader", "launch", "launch_ask", "invite", "invite_expired", "declined", "disbanded", "kicked")
TAIL = re.compile(r': " \[\d+\] to queue\.')


def party_note(title: str, text: str, me: str | None = None) -> tuple[str, int] | None:
    """A party notification as (kind, value), or None when it is not about the party. value is 1 for
    "leader" when you lead now, else 0. Names are only compared (with me, your handle), never returned."""
    title, text = " ".join(title.split()), " ".join(text.split())

    def mine(sentence: str, ending: str) -> bool:
        who = sentence[: -len(ending)].split()
        return bool(me and who and who[-1].lower() == me.lower())

    if title in ("You have joined", "You have created") and text.lower() == "party":
        return ("joined" if title == "You have joined" else "created"), 0
    if title == "New Member Joined" and text.endswith(" has joined the party."):
        return "member_joined", 0
    if title == "Member Left" and text.endswith(" has left the party."):
        return ("left" if mine(text, " has left the party.") else "member_left"), 0
    if title == "Party" and text.endswith(" disconnected."):
        return "member_offline", 0
    if title == "Party" and text.endswith(" connected."):
        return "member_online", 0
    if title == "New Party Leader" and text.endswith(" is now party leader."):
        return "leader", int(mine(text, " is now party leader."))
    if title == "Party Launch":
        return "launch", 0
    if text.startswith("Party Launching:"):
        return "launch_ask", 0
    if text.startswith("Party Invite Received"):
        return "invite", 0
    if title == "Invite Expired":
        return "invite_expired", 0
    if title == "Invitation Declined" and "invitation to group" in text:
        return "declined", 0
    if title == "Party Disbanded":
        return "disbanded", 0
    if title == "You have been kicked from the party.":
        return "kicked", 0
    return None


def old_logs(channel_dir: Path) -> list[Path]:
    """Game.log and the logs the game moved to logbackups/ of a channel's folder, the oldest first.

    This module is the one that reads the game's logs: the plugin gamelog the new lines of Game.log
    (GameLog), and old_logs() with notes_in() the history (the missions window: blueprints and contracts)."""
    found = []
    for sub in ("logbackups", "LogBackups"):
        d = Path(channel_dir) / sub
        if d.is_dir():
            found += [p for p in d.iterdir() if p.suffix.lower() == ".log" and p.is_file()]
            break
    found.sort(key=lambda p: p.stat().st_mtime)
    game = next((p for p in (Path(channel_dir) / "Game.log", Path(channel_dir) / "game.log") if p.is_file()), None)
    return found + ([game] if game else [])


def notes_in(path: Path, kinds: tuple[str, ...] = NOTE_KINDS) -> list[tuple[str, str, str]]:
    """One log's notifications of these kinds, in order: [(time "YYYY-MM-DDTHH:MM:SSZ", kind, text)]. Only
    the notification's own text (at most MAX_TEXT characters): nothing else of the line, so no handle and
    nothing of other players."""
    out = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if "Added notification" not in line:
                continue
            m = HISTORY.match(line)
            if m and m.group(2) in kinds:
                out.append((m.group(1) + "Z", m.group(2), m.group(3).strip()[:MAX_TEXT]))
    return out


def contracts_in(path: Path) -> list[tuple[str, str, str, str]]:
    """The contracts and blueprints of one log, in order: [(time, kind, text, mission id or "")] for the
    kinds of NOTE_KINDS, and ("Mission Ended", its state: MISSION_STATE_COMPLETED …) for a mission that ends
    without a notification of its own. As notes_in: only the notification's own text and the mission's id."""
    out = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if "<MissionEnded>" in line:
                e, t = MISSION_ENDED.search(line), re.match(r"<(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", line)
                if e and t:
                    out.append((t.group(1) + "Z", "Mission Ended", e.group(2), e.group(1).lower()))
                continue
            if "Added notification" not in line:
                continue
            m = HISTORY.match(line)
            if not m or m.group(2) not in NOTE_KINDS:
                continue
            n = NOTE.search(line)
            mission = n.group(3).lower() if n and not NO_MISSION.match(n.group(3)) else ""
            out.append((m.group(1) + "Z", m.group(2), m.group(3).strip()[:MAX_TEXT], mission))
    return out


def log_started(path: Path) -> str:
    """When a log began ("YYYY-MM-DDTHH:MM:SSZ"), from its first line; '' when not known."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            m = re.match(r"<(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", fh.readline())
    except OSError:
        return ""
    return m.group(1) + "Z" if m else ""


class GameLog:
    """Follows one Game.log and keeps what it says about the telemetry service. Reads only what is new."""

    def __init__(self, path: Path, loadout=None, notify=None, identity=None, notes=None, vehicles=None,
                 party=None, me=None, ships=None):
        self.path = Path(path)
        self.loadout = loadout            # bridge/loadout.py: gear from AttachmentReceived lines
        self.notify = notify              # notify(epoch, title): the game's HUD notifications (death recap)
        self.identity = identity          # identity(handle): the login line (kept in memory: bridge/privacy.py)
        # notes(epoch, kind, text, mission): contracts and blueprints (NOTE_KINDS), "Mission Ended" (text: its
        # state) and "Log Start" when a new Game.log begins; only these, so no other player's name passes
        self.notes = notes
        self.vehicles = vehicles          # vehicles(epoch, listed, total): how many vehicles the game lists
        # party(epoch, kind, value): the party (party_note's kinds, "markers" with how many party markers
        # are loaded, "log_start" when a new Game.log begins); no names, no player ids
        self.party = party
        self.me = me                      # me(): your handle or None, to tell whether a party note is about you
        # ships(epoch, class, entity id): a ship you got from a terminal (SPAWNING), once a line names its class
        self.ships = ships
        self._spawning: dict[str, float] = {}               # entity id -> when it was asked for
        self._markers: set[str] = set()
        self._pending: tuple[float, str] | None = None     # a two-line notification's first line: (epoch, title)
        self._head = None
        self._offset = 0
        self._rest = b""
        self._clear()

    def _clear(self) -> None:
        if getattr(self, "loadout", None) is not None:
            self.loadout.reset()
        self._markers = set()
        self._pending = None
        self._spawning = {}
        self.build = None
        self.registered = False
        self.no_services = False
        self.spawned = False
        self.closed = False

    @staticmethod
    def _when(line: str) -> float:
        try:
            return dt.datetime.fromisoformat(line[1:line.index(">")].replace("Z", "+00:00")).timestamp()
        except ValueError:
            return 0.0

    def _ship_line(self, line: str) -> None:
        """A ship from a terminal: its id now, its class from the first line that names <Class>_<id>."""
        m = SPAWNING.search(line)
        if m:
            when = self._when(line)
            self._spawning = {k: t for k, t in self._spawning.items() if when - t < SPAWNING_KEEP_S}
            self._spawning[m.group(1)] = when
            return
        for ent in [k for k in self._spawning if k in line]:
            c = re.search(r"\b([A-Z]{2,5}_[A-Za-z0-9_]+?)_" + ent + r"\b", line)
            if c:
                del self._spawning[ent]
                self.ships(self._when(line), c.group(1), ent)

    def _line(self, line: str) -> None:
        if self.ships is not None and (self._spawning or "SetVehicleSpawningInformations" in line):
            self._ship_line(line)
        if self._pending is not None:              # the second line of a two-line notification
            when, title = self._pending
            self._pending = None
            self._party_note(when, title, re.sub(r"^<[^>]*> ?", "", line))
        if self.loadout is not None and "<AttachmentReceived>" in line:
            self.loadout.feed(line)
            return
        if self.party is not None and "<CPartyMarkerComponent" in line:
            m = PARTY_MARKER.search(line)
            if m:
                before = len(self._markers)
                (self._markers.add if m.group(1) == "Streamed in" else self._markers.discard)(m.group(2))
                if len(self._markers) != before:
                    self.party(self._when(line), "markers", len(self._markers))
            return
        if (self.party is not None and "<SHUDEvent_OnNotification> Added notification \"" in line
                and '" [' not in line):            # a notification on two lines: the title now, the text next
            self._pending = (self._when(line), line.split('Added notification "', 1)[1].strip())
            return
        if "<SHUDEvent_OnNotification>" in line and (self.notify is not None or self.notes is not None):
            m = NOTIFICATION.search(line)
            if m and self.notify is not None:
                self.notify(self._when(line), m.group(2))
            if m and self.notes is not None and m.group(2) in NOTE_KINDS:
                n = NOTE.search(line)
                if n:
                    mission = "" if NO_MISSION.match(n.group(3)) else n.group(3).lower()
                    self.notes(self._when(line), n.group(1), n.group(2).strip(), mission)
            return
        if self.notes is not None and "<MissionEnded>" in line:
            m = MISSION_ENDED.search(line)
            if m:
                self.notes(self._when(line), "Mission Ended", m.group(2), m.group(1).lower())
            return
        if self.vehicles is not None and "<VehicleListQuery>" in line:
            m = VEHICLES.search(line)
            if m:
                self.vehicles(self._when(line), int(m.group(1)), int(m.group(2)))
            return
        if self.identity is not None and "<AccountLoginCharacterStatus_Character>" in line:
            m = LOGIN.search(line)
            if m:
                self.identity(m.group(1))
            return
        if self.build is None:
            m = BUILD.search(line)
            if m:
                self.build = m.group(1)
        if REGISTERED in line:
            self.registered = True
        elif NO_SERVICES in line:
            self.no_services = True
        elif SPAWNED in line:
            self.spawned = True
        elif any(c in line for c in CLOSED):
            self.closed = True

    def _party_note(self, when: float, title: str, rest: str) -> None:
        m = TAIL.search(rest)
        if not m:                                  # not the end of a notification after all
            return
        note = party_note(title, rest[:m.start()], self.me() if self.me is not None else None)
        if note is not None:
            self.party(when, note[0], note[1])

    def poll(self, max_bytes: int = 32 << 20) -> dict:
        try:
            size = self.path.stat().st_size
            with open(self.path, "rb") as f:
                head = f.read(160)
                if head != self._head or size < self._offset:      # a new game start: a new file
                    self._head, self._offset, self._rest = head, 0, b""
                    self._clear()
                    if self.notes is not None:
                        self.notes(time.time(), "Log Start", "", "")
                    if self.party is not None:
                        self.party(time.time(), "log_start", 0)
                f.seek(self._offset)
                chunk = f.read(max(0, min(size - self._offset, max_bytes)))
        except OSError:
            self._head, self._offset, self._rest = None, 0, b""
            self._clear()
            return {"state": "none", "build": None, "spawned": False, "closed": False}
        self._offset += len(chunk)
        data = self._rest + chunk
        lines = data.split(b"\n")
        self._rest = lines.pop()
        for raw in lines:
            self._line(raw.decode("utf-8", "replace"))
        return self.state()

    def state(self) -> dict:
        state = "running" if self.registered else "off" if self.no_services else "starting"
        return {"state": state, "build": self.build, "spawned": self.spawned, "closed": self.closed}


def game_log(cfg: dict) -> Path | None:
    """Game.log of the channel in the config (it may not exist yet)."""
    gdir = config.game_dir(cfg)
    return None if gdir is None else (config.find_ci(gdir, "Game.log") or gdir / "Game.log")


def explain(st: dict, channel: str) -> str | None:
    """One sentence for the log and the panel, or None when there is nothing to say."""
    if st["state"] == "none" or st["closed"]:
        return None
    build = f" (build {st['build']})" if st.get("build") else ""
    if st["state"] == "off":
        return (f"Star Citizen {channel}{build} runs, but this build does not start its telemetry service "
                "(Game.log: 'No services configured'). That is on the game's side, nothing to fix here; "
                "the bridge connects by itself once a build turns it on again.")
    if st["state"] == "running" and not st["spawned"]:
        return f"The telemetry service of Star Citizen {channel}{build} runs; data starts once your character has spawned."
    return None
