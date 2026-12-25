"""What differs between Linux and Windows, in one place: locks, processes, folders, the project's Python.

The rest of the bridge asks here instead of using fcntl, /proc or .venv/bin directly, so it runs on both.
Input to the game (keyboard, joystick, focus) is in keyboard.py, joystick.py and focus.py on Linux and in
windows.py on Windows.
"""
from __future__ import annotations

import contextlib
import os
import sys
import tempfile
from pathlib import Path
from typing import IO, Iterator

IS_WINDOWS = sys.platform == "win32"
PROJECT_DIR = Path(__file__).resolve().parent.parent

if IS_WINDOWS:                                   # pragma: no cover - only on Windows
    import msvcrt
else:
    import fcntl


# ------------------------------------------------------------------ locks
# Windows locks a byte range for every other process, reading included: lock a byte far beyond what the
# file holds, so another process can still read the pid written at the start.
WIN_LOCK_AT = 1 << 20


def try_lock(f: IO) -> bool:
    """An exclusive lock on an open file, without waiting. False when another process holds it."""
    try:
        if IS_WINDOWS:                           # pragma: no cover
            f.seek(WIN_LOCK_AT)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


@contextlib.contextmanager
def locked(path: Path) -> Iterator[None]:
    """Hold an exclusive lock on a lock file while the block runs (waits for another process)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+") as f:
        if IS_WINDOWS:                           # pragma: no cover
            f.seek(WIN_LOCK_AT)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)     # retries for about 10 seconds
        else:
            fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if IS_WINDOWS:                       # pragma: no cover
                f.seek(WIN_LOCK_AT)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(f, fcntl.LOCK_UN)


def session_env(env: dict | None = None, uid: int | None = None, run_root: Path = Path("/run/user")) -> dict:
    """The environment for systemctl --user and journalctl --user.

    A setup window or terminal that was not started from the desktop session (su, ssh without a
    login session, some launchers) misses XDG_RUNTIME_DIR and DBUS_SESSION_BUS_ADDRESS; systemctl
    --user then fails with "Failed to connect to user scope bus". The user's systemd may still run:
    its folder is /run/user/<uid>, with the session bus in it."""
    env = dict(os.environ if env is None else env)
    if IS_WINDOWS:                               # pragma: no cover
        return env
    uid = os.getuid() if uid is None else uid
    own = run_root / str(uid)
    if not env.get("XDG_RUNTIME_DIR") and own.is_dir():
        env["XDG_RUNTIME_DIR"] = str(own)
    bus = Path(env.get("XDG_RUNTIME_DIR") or own) / "bus"
    if not env.get("DBUS_SESSION_BUS_ADDRESS") and bus.exists():
        env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"
    return env


# What a program needs to open a window on the desktop. A systemd user service (the bridge) may have
# started before the desktop handed these to systemd; systemctl --user show-environment has them now.
DESKTOP_VARS = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE",
                "XDG_SESSION_DESKTOP", "DESKTOP_SESSION", "KDE_FULL_SESSION", "KDE_SESSION_VERSION",
                "HYPRLAND_INSTANCE_SIGNATURE", "SWAYSOCK", "I3SOCK")


def desktop_env(env: dict | None = None, run=None) -> dict:
    """The environment with the desktop's display variables filled in from the user's systemd."""
    env = session_env(env)
    if IS_WINDOWS or env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"):
        return env
    import subprocess

    try:
        res = (run or subprocess.run)(["systemctl", "--user", "show-environment"], capture_output=True,
                                      text=True, timeout=3, env=env)
    except (OSError, subprocess.SubprocessError):
        return env
    for line in (res.stdout or "").splitlines():
        key, _, value = line.partition("=")
        if key in DESKTOP_VARS and not env.get(key) and not value.startswith("$'"):
            env[key] = value
    return env


def session_problem(env: dict | None = None, uid: int | None = None, run_root: Path = Path("/run/user")
                    ) -> str | None:
    """Why the bridge service (systemctl --user) cannot work from here, in words; None when it can."""
    if IS_WINDOWS:                               # pragma: no cover
        return None
    uid = os.getuid() if uid is None else uid
    env = session_env(env, uid, run_root)
    if uid == 0:
        who = env.get("SUDO_USER")
        return ("This runs as root" + (f" (sudo, for {who})" if who else "") + ". The bridge service belongs to "
                "your own user: close this and start it again as yourself, without sudo.")
    rt = env.get("XDG_RUNTIME_DIR")
    if not rt or not Path(rt).is_dir():
        user = env.get("USER") or env.get("LOGNAME") or str(uid)
        return (f"No systemd user session for {user} here (no {run_root / str(uid)}), so the bridge service "
                "cannot be installed or started from this window. Start the setup from your desktop "
                f"(the application menu or a terminal there), or keep a session with: loginctl enable-linger {user}")
    return None


def runtime_dir() -> Path:
    """Where lock files go: $XDG_RUNTIME_DIR on Linux, %TEMP% on Windows."""
    return Path(session_env().get("XDG_RUNTIME_DIR") or tempfile.gettempdir())


# ------------------------------------------------------------------ processes
def processes(proc: Path = Path("/proc")) -> list[tuple[int, list[str]]]:
    """(pid, command line) of every process: from /proc on Linux, from psutil on Windows."""
    if IS_WINDOWS:                               # pragma: no cover
        return _windows_processes()
    found = []
    try:
        entries = list(proc.iterdir())
    except OSError:
        return found
    for d in entries:
        if not d.name.isdigit():
            continue
        try:
            raw = (d / "cmdline").read_bytes()
        except OSError:
            continue
        if raw:
            found.append((int(d.name), [a.decode("utf-8", "replace") for a in raw.split(b"\0") if a]))
    return found


def _windows_processes() -> list[tuple[int, list[str]]]:    # pragma: no cover - only on Windows
    try:
        import psutil
    except ImportError:
        return []
    out = []
    for p in psutil.process_iter(["pid", "cmdline", "exe", "name"]):
        info = p.info
        argv = info.get("cmdline") or ([info["exe"]] if info.get("exe") else [info.get("name") or ""])
        out.append((info["pid"], [a for a in argv if a]))
    return out


def memory_mb() -> float | None:
    """Resident memory of this process in MB (None when unknown)."""
    if IS_WINDOWS:                               # pragma: no cover
        try:
            import psutil
            return psutil.Process().memory_info().rss / 1048576
        except ImportError:
            return None
    try:
        with open("/proc/self/status", encoding="ascii") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024
    except OSError:
        pass
    return None


def bridge_pids(procs=None) -> list[int]:
    """Processes started as 'python -m bridge' (not bridge.setup, bridge.tray or bridge.panel)."""
    pids = []
    for pid, argv in processes() if procs is None else procs:
        for i, a in enumerate(argv[:-1]):
            if a == "-m" and argv[i + 1] == "bridge":
                pids.append(pid)
                break
    return pids


def pid_alive(pid: int) -> bool:
    """Does this process still run? (On Windows os.kill(pid, 0) would end it, so not that.)"""
    if IS_WINDOWS:                               # pragma: no cover
        try:
            import psutil
            return psutil.pid_exists(pid)
        except ImportError:
            return False
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def stop_process(pid: int) -> bool:
    """Ask a process to stop (SIGTERM on Linux, TerminateProcess on Windows)."""
    try:
        if IS_WINDOWS:                           # pragma: no cover
            import psutil
            psutil.Process(pid).terminate()
        else:
            import signal
            os.kill(pid, signal.SIGTERM)
        return True
    except Exception:                            # noqa: BLE001 - gone, not ours, no psutil
        return False


# ------------------------------------------------------------------ the project's Python
def venv_python(project: Path = PROJECT_DIR, windowless: bool = False) -> Path:
    """.venv/bin/python on Linux, .venv\\Scripts\\python(w).exe on Windows."""
    if IS_WINDOWS:
        return project / ".venv" / "Scripts" / ("pythonw.exe" if windowless else "python.exe")
    return project / ".venv" / "bin" / "python"


def python_for_project(project: Path = PROJECT_DIR, windowless: bool = False) -> str:
    """The project's own Python when it is there, else the one running now."""
    venv = venv_python(project, windowless)
    return str(venv) if venv.exists() else sys.executable


def detached(**extra) -> dict:
    """Popen arguments for a program that keeps running on its own (no console window on Windows)."""
    if IS_WINDOWS:                               # pragma: no cover
        import subprocess
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW
        return {"creationflags": flags, **extra}
    return {"start_new_session": True, **extra}


# ------------------------------------------------------------------ the game folder
def default_game_paths() -> tuple[str, str]:
    """(wine_prefix, game_root) to start from: a Wine prefix on Linux, the plain folder on Windows."""
    if IS_WINDOWS:
        return "", "C:/Program Files/Roberts Space Industries/StarCitizen"
    return "~/Games/star-citizen", "drive_c/Program Files/Roberts Space Industries/StarCitizen"


# ------------------------------------------------------------------ the home network
def home_network(addr: str) -> bool:
    """An address of this PC, the home network or a link-local one (not the internet)."""
    import ipaddress

    try:
        ip = ipaddress.ip_address(addr.split("%")[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_private or ip.is_link_local or ip.is_loopback
