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


def runtime_dir() -> Path:
    """Where lock files go: $XDG_RUNTIME_DIR on Linux, %TEMP% on Windows."""
    return Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir())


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
