"""The Windows parts (bridge/windows.py, system.py), tested here with a fake user32 and a fake vJoy DLL."""
import ctypes

import pytest

from bridge import joystick, keyboard, panel, system, windows


class FakeUser32:
    def __init__(self, windows_=None, foreground=1):
        self.windows = windows_ or {}           # hwnd -> title
        self.foreground = foreground
        self.sent = []

    def SendInput(self, n, ptr, size):          # noqa: N802
        rec = ctypes.cast(ptr, ctypes.POINTER(windows.INPUT)).contents
        self.sent.append((rec.u.ki.wVk, rec.u.ki.wScan, rec.u.ki.dwFlags))
        return n

    def EnumWindows(self, cb, _):               # noqa: N802
        for hwnd in list(self.windows):
            if not cb(hwnd, 0):
                break
        return True

    def GetWindowTextLengthW(self, hwnd):       # noqa: N802
        return len(self.windows.get(hwnd, ""))

    def GetWindowTextW(self, hwnd, buf, n):     # noqa: N802
        buf.value = self.windows.get(hwnd, "")[: n - 1]
        return len(buf.value)

    def IsWindowVisible(self, hwnd):            # noqa: N802
        return hwnd in self.windows

    def GetForegroundWindow(self):              # noqa: N802
        return self.foreground

    def SetForegroundWindow(self, hwnd):        # noqa: N802
        self.foreground = hwnd
        return 1


def test_every_key_of_the_bridge_has_a_scan_code():
    missing = [k for k in keyboard._NAMED if k not in windows.SCANCODES and k not in windows.VK_ONLY]
    assert missing == []
    assert windows.SCANCODES["a"] == (0x1E, False) and windows.SCANCODES["np_8"] == (0x48, False)
    assert windows.SCANCODES["rctrl"] == (0x1D, True) and windows.SCANCODES["np_enter"] == (0x1C, True)
    assert windows.SCANCODES["f12"] == (0x58, False) and windows.SCANCODES["0"] == (0x0B, False)


def test_keys_go_out_as_scan_codes():
    u = FakeUser32()
    kb = windows.SendInputKeyboard(user32=u)
    kb.key("rctrl", True)
    kb.key("np_1", True)
    kb.key("np_1", False)
    kb.key("rctrl", False)
    kb.key("pause", True)
    S, E, UP = windows.KEYEVENTF_SCANCODE, windows.KEYEVENTF_EXTENDEDKEY, windows.KEYEVENTF_KEYUP
    assert u.sent == [(0, 0x1D, S | E), (0, 0x4F, S), (0, 0x4F, S | UP), (0, 0x1D, S | E | UP), (0x13, 0, 0)]
    u.SendInput = lambda *a: 0
    with pytest.raises(OSError):
        kb.key("a", True)


def test_volume_keys():
    u = FakeUser32()
    assert windows.volume("up", user32=u) and windows.volume("mute", user32=u)
    assert [vk for vk, _, _ in u.sent] == [0xAF, 0xAF, 0xAD, 0xAD]
    assert not windows.volume("louder", user32=u)


class FakeVJoy:
    def __init__(self, status=windows.VJD_STAT_FREE, enabled=True):
        self.status, self.enabled = status, enabled
        self.axes, self.buttons, self.acquired = {}, {}, False

    def vJoyEnabled(self):                      # noqa: N802
        return self.enabled

    def GetVJDStatus(self, i):                  # noqa: N802
        return self.status

    def AcquireVJD(self, i):                    # noqa: N802
        self.acquired = True
        return True

    def GetVJDButtonNumber(self, i):            # noqa: N802
        return 32

    def SetAxis(self, v, i, a):                 # noqa: N802
        self.axes[a] = v
        return True

    def SetBtn(self, on, i, b):                 # noqa: N802
        self.buttons[b] = on
        return True

    def RelinquishVJD(self, i):                 # noqa: N802
        self.acquired = False


def test_vjoy_axes_and_buttons():
    dll = FakeVJoy()
    j = windows.VJoyJoystick(1, axis_max=1023, dll=dll)
    assert dll.acquired and j.button_count == 32
    j.axis("x", 0)
    j.axis("rx", 1023)
    j.axis("y", 5000)                            # clipped
    assert dll.axes == {0x30: 1, 0x33: 0x8000, 0x31: 0x8000}
    j.button(3, True)
    j.button(99, True)                           # no such button: nothing
    assert dll.buttons == {3: True}
    j.close()
    assert not dll.acquired
    with pytest.raises(OSError):
        windows.VJoyJoystick(1, dll=FakeVJoy(enabled=False))
    with pytest.raises(OSError):
        windows.VJoyJoystick(1, dll=FakeVJoy(status=2))           # used by another program
    # without vJoy the bridge goes on with a fake joystick
    assert isinstance(joystick.create_vjoy({"vjoy_device": 1, "axis_max": 1023}, dll=FakeVJoy(enabled=False)),
                      joystick.FakeJoystick)
    assert isinstance(joystick.create_vjoy({"vjoy_device": 1, "axis_max": 1023}, dll=FakeVJoy()), windows.VJoyJoystick)


def test_focus_back_to_the_game():
    u = FakeUser32({11: "SC Cockpit Relay", 22: "Star Citizen", 33: "Discord"}, foreground=11)
    f = windows.WindowsFocus(user32=u, settle_s=0)
    assert f() is True and u.foreground == 22
    assert [vk for vk, _, _ in u.sent] == [windows.VK_MENU, windows.VK_MENU]     # the Alt tap
    u.sent.clear()
    assert f() is True and u.sent == []                                         # already active
    assert windows.WindowsFocus(user32=FakeUser32({1: "Discord"}), settle_s=0)() is False
    assert windows.find_window("Cockpit", user32=u) == 11


def test_windows_panel_picks_a_monitor():
    mons = [{"name": "\\\\.\\DISPLAY1", "primary": True}, {"name": "\\\\.\\DISPLAY2", "primary": False}]
    assert panel.win_pick(mons, None)["name"].endswith("DISPLAY2")
    assert panel.win_pick(mons, "display1")["name"].endswith("DISPLAY1")
    assert panel.win_pick(mons, "DISPLAY9") is None
    assert panel.win_pick([], None) is None
    assert panel.win_browser(expand=lambda p: p.replace("%ProgramFiles(x86)%", "C:/PF86"),
                             exists=lambda p: p.startswith("C:/PF86")).endswith("msedge.exe")


def test_system_helpers(tmp_path):
    lock = tmp_path / "x.lock"
    with open(lock, "a+") as a, open(lock, "a+") as b:
        assert system.try_lock(a) and not system.try_lock(b)
    with system.locked(tmp_path / "y.lock"):
        pass
    procs = [(10, ["/venv/bin/python", "-m", "bridge"]), (11, ["python", "-m", "bridge.setup"]),
             (12, ["C:\\venv\\Scripts\\pythonw.exe", "-m", "bridge"])]
    assert system.bridge_pids(procs) == [10, 12]
    assert system.venv_python(tmp_path).parts[-2:] == (("Scripts", "python.exe") if system.IS_WINDOWS else ("bin", "python"))
    assert system.python_for_project(tmp_path)                         # no .venv: this Python
    assert system.pid_alive(__import__("os").getpid()) and not system.pid_alive(2 ** 22 + 12345)
    assert system.default_game_paths()[1].endswith("Roberts Space Industries/StarCitizen")


def test_game_running_from_the_process_list():
    from bridge import bindings

    procs = [(5, ["/home/u/Games/wine", "C:\\Program Files\\Roberts Space Industries\\StarCitizen\\LIVE\\Bin64\\StarCitizen.exe"]),
             (6, ["bash"])]
    assert bindings.game_running(procs) == [f"5 {' '.join(procs[0][1])}"]
    assert bindings.game_running([(7, ["RSI Launcher.exe"])])
    assert bindings.game_running([(8, ["firefox"])]) == []
