"""Windows: keys, the virtual joystick, the game's focus, volume and the panel window, through the Win32 API.

The Linux versions are keyboard.py / joystick.py (uinput), focus.py (KWin and others) and panel.py; this
file gives the same objects on Windows, with ctypes only (nothing to install):

  SendInputKeyboard  keys as hardware scan codes (SendInput), which Star Citizen reads like a keyboard
  VJoyJoystick       axes and buttons of a vJoy device (the vJoy driver, installed separately)
  WindowsFocus       makes the Star Citizen window active before a key goes out
  volume()           the media keys volume up / down / mute (the default output, Windows' own steps)
  monitors(), place_panel()   the panel window on a monitor, never taking the focus (WS_EX_NOACTIVATE)

Untested on a real Windows PC so far: see TESTING-WINDOWS.md.
"""
from __future__ import annotations

import ctypes
import logging
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any

log = logging.getLogger("bridge.windows")
_WINFUNCTYPE = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)     # CFUNCTYPE: tests on Linux with a fake user32

# ------------------------------------------------------------------ scan codes (set 1); True = extended (E0)
SCANCODES: dict[str, tuple[int, bool]] = {
    "escape": (0x01, False), "minus": (0x0C, False), "equals": (0x0D, False), "backspace": (0x0E, False),
    "tab": (0x0F, False), "lbracket": (0x1A, False), "rbracket": (0x1B, False), "enter": (0x1C, False),
    "lctrl": (0x1D, False), "rctrl": (0x1D, True), "semicolon": (0x27, False), "apostrophe": (0x28, False),
    "grave": (0x29, False), "lshift": (0x2A, False), "backslash": (0x2B, False), "comma": (0x33, False),
    "period": (0x34, False), "slash": (0x35, False), "rshift": (0x36, False), "np_multiply": (0x37, False),
    "lalt": (0x38, False), "ralt": (0x38, True), "space": (0x39, False), "capslock": (0x3A, False),
    "scrolllock": (0x46, False), "np_subtract": (0x4A, False), "np_add": (0x4E, False),
    "np_period": (0x53, False), "np_enter": (0x1C, True), "np_divide": (0x35, True),
    "insert": (0x52, True), "delete": (0x53, True), "home": (0x47, True), "end": (0x4F, True),
    "pgup": (0x49, True), "pgdn": (0x51, True), "up": (0x48, True), "down": (0x50, True),
    "left": (0x4B, True), "right": (0x4D, True),
}
for _i, _c in enumerate("1234567890"):
    SCANCODES[_c] = (0x02 + _i, False)
for _row, _start in (("qwertyuiop", 0x10), ("asdfghjkl", 0x1E), ("zxcvbnm", 0x2C)):
    for _i, _c in enumerate(_row):
        SCANCODES[_c] = (_start + _i, False)
for _d, _sc in zip("7894561230", (0x47, 0x48, 0x49, 0x4B, 0x4C, 0x4D, 0x4F, 0x50, 0x51, 0x52)):
    SCANCODES[f"np_{_d}"] = (_sc, False)
for _n in range(1, 11):
    SCANCODES[f"f{_n}"] = (0x3A + _n, False)
SCANCODES["f11"], SCANCODES["f12"] = (0x57, False), (0x58, False)
for _n, _sc in zip(range(13, 25), (0x64, 0x65, 0x66, 0x67, 0x68, 0x69, 0x6A, 0x6B, 0x6C, 0x6D, 0x6E, 0x76)):
    SCANCODES[f"f{_n}"] = (_sc, False)
VK_ONLY = {"pause": 0x13}                    # Pause has no plain scan code: send it as a virtual key

INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_SCANCODE = 0x0001, 0x0002, 0x0008
VK_VOLUME = {"mute": 0xAD, "down": 0xAE, "up": 0xAF}
VK_MENU = 0x12


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):          # only so that INPUT has its real size
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def key_input(name: str, down: bool) -> INPUT:
    """The INPUT record for one key of SC's names ('rctrl', 'np_8', 'f5' …)."""
    if name in VK_ONLY:
        ki = KEYBDINPUT(VK_ONLY[name], 0, 0 if down else KEYEVENTF_KEYUP, 0, 0)
    else:
        scan, ext = SCANCODES[name]
        flags = KEYEVENTF_SCANCODE | (KEYEVENTF_EXTENDEDKEY if ext else 0) | (0 if down else KEYEVENTF_KEYUP)
        ki = KEYBDINPUT(0, scan, flags, 0, 0)
    return INPUT(INPUT_KEYBOARD, _U(ki=ki))


def _user32():                               # pragma: no cover - only on Windows
    return ctypes.WinDLL("user32", use_last_error=True)


class SendInputKeyboard:
    """Keys as scan codes. They go to the active window, like on Linux: see WindowsFocus."""

    def __init__(self, user32=None):
        self.user32 = user32 or _user32()

    def key(self, name: str, down: bool) -> None:
        rec = key_input(name, down)
        sent = self.user32.SendInput(1, ctypes.byref(rec), ctypes.sizeof(INPUT))
        if sent != 1:
            raise OSError(f"SendInput refused '{name}' (a window of an administrator may have the focus)")

    def close(self) -> None:
        pass


def volume(what: str, user32=None) -> bool:
    """Volume up, down or mute through the media keys (Windows' own step of 2 %)."""
    vk = VK_VOLUME.get(what)
    if vk is None:
        return False
    u = user32 or _user32()
    for flags in (0, KEYEVENTF_KEYUP):
        rec = INPUT(INPUT_KEYBOARD, _U(ki=KEYBDINPUT(vk, 0, flags, 0, 0)))
        u.SendInput(1, ctypes.byref(rec), ctypes.sizeof(INPUT))
    return True


# ------------------------------------------------------------------ vJoy
VJOY_DLL = (Path(r"C:\Program Files\vJoy\x64\vJoyInterface.dll"),
            Path(r"C:\Program Files\vJoy\vJoyInterface.dll"))
HID_AXES = {"x": 0x30, "y": 0x31, "z": 0x32, "rx": 0x33}
VJD_STAT_OWN, VJD_STAT_FREE = 0, 1
VJOY_MAX = 0x8000


class VJoyJoystick:
    """A vJoy device as the bridge's joystick: axes X/Y/Z/RX and its buttons. Device 1 unless set otherwise.
    vJoy must be installed (signed driver for Windows 10/11) and the device configured with those axes."""

    def __init__(self, device: int = 1, axis_max: int = 1023, dll=None):
        self.dll = dll or self._load()
        self.id = int(device)
        self.axis_max = max(1, int(axis_max))
        if not self.dll.vJoyEnabled():
            raise OSError("the vJoy driver is not enabled")
        status = self.dll.GetVJDStatus(self.id)
        if status not in (VJD_STAT_OWN, VJD_STAT_FREE):
            raise OSError(f"vJoy device {self.id} is missing or used by another program")
        if status == VJD_STAT_FREE and not self.dll.AcquireVJD(self.id):
            raise OSError(f"vJoy device {self.id} could not be taken")
        self.buttons = int(self.dll.GetVJDButtonNumber(self.id))
        self.lock = threading.Lock()

    @staticmethod
    def _load():                             # pragma: no cover - only on Windows
        for path in VJOY_DLL:
            if path.exists():
                return ctypes.WinDLL(str(path))
        raise ImportError("vJoy is not installed (vJoyInterface.dll not found)")

    @property
    def button_count(self) -> int:
        return self.buttons

    def axis(self, axis: str, value: int) -> None:
        scaled = 1 + round(max(0, min(self.axis_max, int(value))) * (VJOY_MAX - 1) / self.axis_max)
        with self.lock:
            self.dll.SetAxis(scaled, self.id, HID_AXES[axis])

    def button(self, index: int, down: bool) -> None:
        if 1 <= index <= self.buttons:
            with self.lock:
                self.dll.SetBtn(bool(down), self.id, int(index))

    def close(self) -> None:
        self.dll.RelinquishVJD(self.id)


# ------------------------------------------------------------------ the game's window
GAME_TITLES = ("star citizen",)


class WindowsFocus:
    """Make the Star Citizen window active before a key goes out (only when another window is)."""

    def __init__(self, user32=None, settle_s: float = 0.05):
        self.user32 = user32
        self.settle_s = settle_s
        self.failed = False

    def _u(self):
        if self.user32 is None:
            self.user32 = _user32()
        return self.user32

    def title(self, hwnd) -> str:
        u = self._u()
        n = u.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        u.GetWindowTextW(hwnd, buf, n + 1)
        return buf.value

    def game_window(self):
        u = self._u()
        found = []

        @_WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(hwnd, _):
            if u.IsWindowVisible(hwnd) and self.title(hwnd).strip().lower() in GAME_TITLES:
                found.append(hwnd)
                return False
            return True

        u.EnumWindows(each, 0)
        return found[0] if found else None

    def __call__(self) -> bool:
        if self.failed:
            return False
        try:
            u = self._u()
            game = self.game_window()
            if not game:
                return False
            if u.GetForegroundWindow() == game:
                return True
            # Windows only lets the program that has the last input take the foreground: a tap of Alt
            # counts as that input (the usual way around the foreground lock)
            for flags in (0, KEYEVENTF_KEYUP):
                rec = INPUT(INPUT_KEYBOARD, _U(ki=KEYBDINPUT(VK_MENU, 0, flags, 0, 0)))
                u.SendInput(1, ctypes.byref(rec), ctypes.sizeof(INPUT))
            ok = bool(u.SetForegroundWindow(game))
            time.sleep(self.settle_s)
            return ok
        except (OSError, AttributeError) as err:
            self.failed = True
            log.warning("Could not make Star Citizen the active window (%s); keys then go to the active window", err)
            return False


# ------------------------------------------------------------------ the panel window
GWL_EXSTYLE = -20
WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = 0x08000000, 0x00000080, 0x00040000
SWP_NOZORDER, SWP_FRAMECHANGED, SWP_SHOWWINDOW = 0x0004, 0x0020, 0x0040
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4


class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG), ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", wintypes.DWORD),
                ("szDevice", wintypes.WCHAR * 32)]


def monitors(user32=None) -> list[dict]:
    """The monitors: name (\\\\.\\DISPLAY2), position and size, primary or not."""
    u = user32 or _user32()
    out: list[dict] = []

    @_WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(RECT), wintypes.LPARAM)
    def each(hmon, _hdc, _rect, _):
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if u.GetMonitorInfoW(hmon, ctypes.byref(info)):
            r = info.rcMonitor
            out.append({"name": info.szDevice, "x": r.left, "y": r.top, "width": r.right - r.left,
                        "height": r.bottom - r.top, "primary": bool(info.dwFlags & 1)})
        return True

    u.EnumDisplayMonitors(None, None, each, 0)
    return out


class POINTER_DEVICE_INFO(ctypes.Structure):
    _fields_ = [("displayOrientation", wintypes.DWORD), ("device", wintypes.HANDLE),
                ("pointerDeviceType", wintypes.DWORD), ("monitor", wintypes.HMONITOR),
                ("startingCursorId", wintypes.ULONG), ("maxActiveContacts", wintypes.USHORT),
                ("productString", wintypes.WCHAR * 520)]


POINTER_KIND = {1: "pen", 2: "pen", 3: "touch"}       # 4 = touchpad: not a screen


def pointer_devices(user32=None) -> list[dict]:
    """Touch and pen devices with the monitor each belongs to (Windows links them itself)."""
    u = user32 or _user32()
    count = wintypes.UINT(0)
    if not u.GetPointerDevices(ctypes.byref(count), None) or not count.value:
        return []
    devs = (POINTER_DEVICE_INFO * count.value)()
    if not u.GetPointerDevices(ctypes.byref(count), devs):
        return []
    out = []
    for d in devs[:count.value]:
        kind = POINTER_KIND.get(d.pointerDeviceType)
        if kind is None:
            continue
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        mon = info.szDevice if d.monitor and u.GetMonitorInfoW(d.monitor, ctypes.byref(info)) else ""
        out.append({"monitor": mon, "kind": kind, "name": d.productString.strip(), "contacts": d.maxActiveContacts})
    return out


def find_window(title_part: str, user32=None):
    """The first visible top-level window whose title contains this text."""
    u = user32 or _user32()
    found = []

    @_WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        n = u.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        u.GetWindowTextW(hwnd, buf, n + 1)
        if u.IsWindowVisible(hwnd) and title_part in buf.value:
            found.append(hwnd)
            return False
        return True

    u.EnumWindows(each, 0)
    return found[0] if found else None


def place_panel(hwnd, monitor: dict, user32=None) -> None:
    """The panel fills the monitor, stays out of the task bar and never takes the focus when clicked."""
    u = user32 or _user32()
    style = u.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    u.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, (style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW)
    u.SetWindowPos(hwnd, None, monitor["x"], monitor["y"], monitor["width"], monitor["height"],
                   SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW)


def show_panel(hwnd, show: bool, user32=None) -> None:
    (user32 or _user32()).ShowWindow(hwnd, SW_SHOWNOACTIVATE if show else SW_HIDE)


def is_visible(hwnd, user32=None) -> bool:
    return bool((user32 or _user32()).IsWindowVisible(hwnd))


def describe() -> dict[str, Any]:
    """What the setup window shows about this PC's Windows parts."""
    return {"vjoy": any(p.exists() for p in VJOY_DLL)}
