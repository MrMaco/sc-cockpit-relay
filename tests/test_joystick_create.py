"""joystick.create: without /dev/uinput the bridge goes on without a virtual joystick."""
import sys

import pytest

from bridge import joystick

CFG = {"joystick": {"enabled": True, "name": "SC Cockpit Relay", "vendor": 1, "product": 2, "axis_max": 32767}}


class UInputError(Exception):                     # as evdev names it
    pass


@pytest.mark.skipif(sys.platform == "win32", reason="Windows uses vJoy")
def test_no_uinput_device_gives_a_fake_joystick(monkeypatch):
    def broken(*_args):
        raise UInputError('"/dev/uinput" does not exist or is not a character device file')
    monkeypatch.setattr(joystick, "UInputJoystick", broken)
    assert isinstance(joystick.create(CFG), joystick.FakeJoystick)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows uses vJoy")
def test_other_errors_are_not_hidden(monkeypatch):
    def broken(*_args):
        raise ValueError("a bug")
    monkeypatch.setattr(joystick, "UInputJoystick", broken)
    with pytest.raises(ValueError):
        joystick.create(CFG)
