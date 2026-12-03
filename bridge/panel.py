"""The cockpit panel in its own window on a second monitor, without taking the focus away from the game.

    python -m bridge.panel                  open it (on the monitor from panel.screen, otherwise the second one)
    python -m bridge.panel --screen DP-2    on this monitor (names: --list)
    python -m bridge.panel --list           list the monitors
    python -m bridge.panel --stop           close the window
    python -m bridge.panel --off            close the window and remove the KWin rule
    python -m bridge.panel --toggle         hide the window, or show it again (opens it when it is not running)
    python -m bridge.panel --hide           hide it (minimised; it keeps running and stays up to date)
    python -m bridge.panel --show           show it again (opens it when it is not running)

Hiding and showing go through a tiny KWin script, because the window is kept out of the task bar
and Alt+Tab on purpose. The same is in the setup window, in the menu ("SC Cockpit Relay: show or hide
panel", which you can give a keyboard shortcut in the system settings) and on the bridge:
POST http://127.0.0.1:8766/panel/toggle (or /show, /hide), for a Companion button.

Why like this: the buttons send keys through the virtual keyboard, and those go to the window
that has the focus. A normal browser window takes the focus as soon as you click it, and then
the key does not reach Star Citizen. So:

- a separate Firefox (or Chromium) with its own profile, in kiosk mode, as an X11 window
  (XWayland) with the window class "sc-panel";
- a KWin rule for that class: never accept focus, not in the task bar or Alt+Tab, and
  fixed on the chosen monitor. Clicking works as usual, but Star Citizen keeps the focus.

From 5.0 most buttons go straight through the game (bridge/gameactions.py) and the focus
no longer matters for them; the rule still keeps the window out of the way.

The KWin rule lives in ~/.config/kwinrulesrc (group "sc-panel") and goes away with --off.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from . import config, system

APP_ID = "sc-panel"
RULE = "sc-panel"
LEGACY_RULES = ("sc-paneel",)   # older name of the same rule; removed when the rule is installed
PREFS = """// Profile for the SC Cockpit Relay panel (made by bridge/panel.py)
user_pref("browser.shell.checkDefaultBrowser", false);
user_pref("browser.startup.homepage_override.mstone", "ignore");
user_pref("browser.aboutwelcome.enabled", false);
user_pref("browser.sessionstore.resume_from_crash", false);
user_pref("browser.tabs.warnOnClose", false);
user_pref("datareporting.policy.dataSubmissionEnabled", false);
user_pref("toolkit.telemetry.reportingpolicy.firstRun", false);
user_pref("app.update.auto", false);
user_pref("extensions.pocket.enabled", false);
user_pref("browser.translations.automaticallyPopup", false);
"""


# ------------------------------------------------------------------ monitors
def outputs(run=subprocess.run) -> list[dict]:
    """Monitors from kscreen-doctor: name, position and logical size (after scaling)."""
    try:
        res = run(["kscreen-doctor", "-j"], capture_output=True, text=True, timeout=5)
        data = json.loads(res.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    found = []
    for o in data.get("outputs", []):
        if not o.get("enabled") or not o.get("connected", True):
            continue
        mode = next((m for m in o.get("modes", []) if m.get("id") == o.get("currentModeId")), None)
        if not mode:
            continue
        w, h = mode["size"]["width"], mode["size"]["height"]
        if o.get("rotation") in (2, 8):           # portrait
            w, h = h, w
        scale = float(o.get("scale") or 1.0)
        found.append({
            "name": o.get("name", "?"),
            "x": int(o["pos"]["x"]), "y": int(o["pos"]["y"]),
            "w": round(w / scale), "h": round(h / scale),
            "primary": o.get("priority") == 1,
        })
    return found


def pick_output(outs: list[dict], wanted: str | None) -> dict | None:
    if wanted:
        return next((o for o in outs if o["name"] == wanted), None)
    others = [o for o in outs if not o["primary"]]
    return others[0] if others else (outs[0] if outs else None)


# ------------------------------------------------------------------ KWin rule
def rule_entries(out: dict | None) -> dict[str, str]:
    """The keys of the KWin rule (2 = force, wmclassmatch 2 = contains)."""
    e = {
        "Description": "SC Cockpit Relay panel: no focus (keys stay with Star Citizen)",
        "wmclass": APP_ID, "wmclassmatch": "2", "wmclasscomplete": "true",
        "types": "1",
        "acceptfocus": "false", "acceptfocusrule": "2",
        "skiptaskbar": "true", "skiptaskbarrule": "2",
        "skippager": "true", "skippagerrule": "2",
        "skipswitcher": "true", "skipswitcherrule": "2",
        "noborder": "true", "noborderrule": "2",
    }
    if out:
        e.update({"position": f"{out['x']},{out['y']}", "positionrule": "2",
                  "size": f"{out['w']},{out['h']}", "sizerule": "2"})
    return e


def _kconf(tool: str) -> str | None:
    for name in (tool + "6", tool + "5", tool):
        if shutil.which(name):
            return name
    return None


def _set_rules(rules: list[str], write: str, run) -> None:
    run([write, "--file", "kwinrulesrc", "--group", "General", "--key", "rules", ",".join(rules)], check=True)
    run([write, "--file", "kwinrulesrc", "--group", "General", "--key", "count", str(len(rules))], check=True)


def _drop_group(group: str, write: str, run) -> None:
    for key in rule_entries({"x": 0, "y": 0, "w": 1, "h": 1}):
        run([write, "--file", "kwinrulesrc", "--group", group, "--key", key, "--delete"], check=False)


def install_rule(out: dict | None, run=subprocess.run) -> bool:
    write, read = _kconf("kwriteconfig"), _kconf("kreadconfig")
    if not write or not read:
        print("kwriteconfig6/kreadconfig6 not found: without a KWin rule the panel does take the focus.",
              file=sys.stderr)
        return False
    for key, value in rule_entries(out).items():
        run([write, "--file", "kwinrulesrc", "--group", RULE, "--key", key, value], check=True)
    if not out:
        for key in ("position", "positionrule", "size", "sizerule"):
            run([write, "--file", "kwinrulesrc", "--group", RULE, "--key", key, "--delete"], check=False)
    cur = run([read, "--file", "kwinrulesrc", "--group", "General", "--key", "rules"],
              capture_output=True, text=True).stdout.strip()
    rules = [r for r in cur.split(",") if r and r not in LEGACY_RULES]
    for old in LEGACY_RULES:
        if old in cur.split(","):
            _drop_group(old, write, run)
    if RULE not in rules:
        rules.append(RULE)
    _set_rules(rules, write, run)
    reconfigure(run)
    return True


def remove_rule(run=subprocess.run) -> None:
    write, read = _kconf("kwriteconfig"), _kconf("kreadconfig")
    if not write or not read:
        return
    cur = run([read, "--file", "kwinrulesrc", "--group", "General", "--key", "rules"],
              capture_output=True, text=True).stdout.strip()
    gone = (RULE, *LEGACY_RULES)
    _set_rules([r for r in cur.split(",") if r and r not in gone], write, run)
    for group in gone:
        _drop_group(group, write, run)
    reconfigure(run)


def reconfigure(run=subprocess.run) -> None:
    run(["dbus-send", "--session", "--type=method_call", "--dest=org.kde.KWin", "/KWin",
         "org.kde.KWin.reconfigure"], check=False)


# ------------------------------------------------------------------ browser
def browser_command(url: str, profile: Path, which=shutil.which) -> list[str] | None:
    """Kiosk window with window class sc-panel. Firefox first (it is usually installed already)."""
    ff = which("firefox")
    if ff:
        return [ff, "--new-instance", "--no-remote", "--profile", str(profile),
                "--class", APP_ID, "--name", APP_ID, "--kiosk", url]
    for name in ("chromium", "google-chrome-stable", "google-chrome", "brave"):
        exe = which(name)
        if exe:
            return [exe, f"--user-data-dir={profile}", f"--class={APP_ID}", "--ozone-platform=x11",
                    "--no-first-run", "--no-default-browser-check", "--kiosk", f"--app={url}"]
    return None


def browser_env(env: dict | None = None) -> dict:
    """As an X11 window (XWayland): there the window class always works and KWin honours 'no focus'."""
    env = dict(os.environ if env is None else env)
    env["MOZ_ENABLE_WAYLAND"] = "0"
    env["GDK_BACKEND"] = "x11"
    return env


def bridge_up(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def pid_file() -> Path:
    return config.resolve("cache/panel.pid")


def running() -> bool:
    """Is the panel's browser still running (from the pid file)?"""
    try:
        return system.pid_alive(int(pid_file().read_text().strip()))
    except (OSError, ValueError):
        return False


# ------------------------------------------------------------------ hide and show (KWin)
WINDOW_SCRIPT = """// Made by SC Cockpit Relay (bridge/panel.py): hide or show the cockpit panel window.
const ACTION = "@ACTION@";
const six = workspace.windowList !== undefined;
const list = six ? workspace.windowList() : workspace.clientList();
for (let i = 0; i < list.length; i++) {
    const w = list[i];
    if (String(w.resourceClass).toLowerCase().indexOf("@APP@") < 0) continue;
    w.minimized = ACTION === "hide" || (ACTION === "toggle" && !w.minimized);
}
"""


def window(action: str, run=subprocess.run, which=shutil.which) -> bool:
    """Minimise ('hide'), restore ('show') or flip ('toggle') the panel window through a KWin script."""
    dbus = which("dbus-send")
    if not dbus or action not in ("hide", "show", "toggle"):
        return False
    name = "sc-cockpit-relay-panel"
    path = config.resolve("cache/panel-window.js")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(WINDOW_SCRIPT.replace("@ACTION@", action).replace("@APP@", APP_ID), encoding="utf-8")

    def call(*args: str) -> bool:
        res = run([dbus, "--session", "--print-reply", "--dest=org.kde.KWin", "/Scripting", *args],
                  capture_output=True, text=True, timeout=3)
        return res.returncode == 0

    try:
        call("org.kde.kwin.Scripting.unloadScript", f"string:{name}")
        ok = call("org.kde.kwin.Scripting.loadScript", f"string:{path}", f"string:{name}")
        ok = ok and call("org.kde.kwin.Scripting.start")
        time.sleep(0.1)
        call("org.kde.kwin.Scripting.unloadScript", f"string:{name}")
        return ok
    except (OSError, subprocess.SubprocessError):
        return False


def stop() -> bool:
    p = pid_file()
    try:
        pid = int(p.read_text().strip())
    except (OSError, ValueError):
        return False
    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    except PermissionError:
        os.kill(pid, signal.SIGTERM)
    p.unlink(missing_ok=True)
    return True


# ------------------------------------------------------------------ Windows
WIN_BROWSERS = (r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
                r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
                r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
                r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe",
                r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe")
WIN_TITLE = "SC Cockpit Relay"


def win_browser(expand=os.path.expandvars, exists=os.path.exists) -> str | None:
    return next((expand(b) for b in WIN_BROWSERS if exists(expand(b))), None)


def win_pick(mons: list[dict], wanted: str | None) -> dict | None:
    """The monitor by name (\\\\.\\DISPLAY2, or DISPLAY2), else the first that is not the primary one."""
    if wanted:
        w = wanted.upper().lstrip("\\.")
        return next((m for m in mons if m["name"].upper().lstrip("\\.") == w), None)
    return next((m for m in mons if not m["primary"]), mons[0] if mons else None)


def hwnd_file() -> Path:
    return config.resolve("cache/panel.hwnd")


def main_windows(args, cfg) -> int:                      # pragma: no cover - only on Windows
    from . import windows as win

    def hwnd():
        try:
            return int(hwnd_file().read_text().strip())
        except (OSError, ValueError):
            return None

    if args.list:
        for m in win.monitors():
            print(f"{m['name']:14} {m['width']}x{m['height']} at {m['x']},{m['y']}" + ("  (primary)" if m["primary"] else ""))
        return 0
    if args.stop or args.off:
        try:
            pid = int(pid_file().read_text().strip())
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
            print("Panel closed.")
        except (OSError, ValueError):
            print("No panel was running.")
        pid_file().unlink(missing_ok=True)
        hwnd_file().unlink(missing_ok=True)
        return 0
    if (args.hide or args.toggle or args.show) and running() and hwnd():
        show = args.show or (args.toggle and not win.is_visible(hwnd()))
        win.show_panel(hwnd(), show)
        print("Panel shown." if show else "Panel hidden.")
        return 0
    if args.hide:
        print("No panel is running.")
        return 0

    url = f"http://127.0.0.1:{cfg['api']['port']}/dash/"
    mon = win_pick(win.monitors(), args.screen or (cfg.get("panel") or {}).get("screen"))
    exe = win_browser()
    if exe is None:
        print("No Edge, Chrome or Brave found.", file=sys.stderr)
        return 2
    profile = config.resolve("cache/panel-browser-win")
    profile.mkdir(parents=True, exist_ok=True)
    cmd = [exe, f"--app={url}", f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
           "--disable-features=Translate"]
    if mon:
        cmd += [f"--window-position={mon['x']},{mon['y']}", f"--window-size={mon['width']},{mon['height']}"]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **system.detached())
    pid_file().parent.mkdir(parents=True, exist_ok=True)
    pid_file().write_text(str(proc.pid))
    for _ in range(40):                                  # the window appears after a moment
        found = win.find_window(WIN_TITLE)
        if found:
            if mon and not args.no_rule:
                win.place_panel(found, mon)
            hwnd_file().write_text(str(found))
            where = f" on {mon['name']}" if mon else ""
            print(f"Panel opened{where}; it does not take the focus when you click it." if not args.no_rule
                  else f"Panel opened{where}.")
            return 0
        time.sleep(0.25)
    print("The panel window did not appear within 10 seconds.", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bridge.panel", description="SC Cockpit Relay panel on a second monitor")
    ap.add_argument("--config", help="other config file")
    ap.add_argument("--screen", help="monitor (name from --list), otherwise panel.screen or the second monitor")
    ap.add_argument("--list", action="store_true", help="list the monitors")
    ap.add_argument("--stop", action="store_true", help="close the window")
    ap.add_argument("--off", action="store_true", help="close the window and remove the KWin rule")
    ap.add_argument("--no-rule", action="store_true", help="do not set a KWin rule (the window then takes focus)")
    shown = ap.add_mutually_exclusive_group()
    shown.add_argument("--toggle", action="store_true", help="hide the window, or show it again (opens it if needed)")
    shown.add_argument("--hide", action="store_true", help="hide the window (it keeps running)")
    shown.add_argument("--show", action="store_true", help="show the window again (opens it if needed)")
    args = ap.parse_args(argv)
    cfg = config.load(args.config)
    if system.IS_WINDOWS:                                # pragma: no cover
        return main_windows(args, cfg)

    if args.hide or ((args.toggle or args.show) and running()):
        action = "hide" if args.hide else "toggle" if args.toggle else "show"
        if args.hide and not running():
            print("No panel is running.")
            return 0
        if window(action):
            print({"hide": "Panel hidden.", "show": "Panel shown.", "toggle": "Panel hidden or shown."}[action])
            return 0
        print("Could not reach KWin to hide or show the panel (KDE Plasma only).", file=sys.stderr)
        return 1
    # --toggle / --show while nothing runs: open it (below)

    if args.list:
        outs = outputs()
        if not outs:
            print("No monitors found (kscreen-doctor is missing or returned nothing).")
        for o in outs:
            print(f"{o['name']:10} {o['w']}x{o['h']} at {o['x']},{o['y']}" + ("  (primary)" if o["primary"] else ""))
        return 0
    if args.stop or args.off:
        print("Panel closed." if stop() else "No panel was running.")
        if args.off:
            remove_rule()
            print("KWin rule 'sc-panel' removed.")
        return 0

    url = f"http://127.0.0.1:{cfg['api']['port']}/dash/"
    if not bridge_up(url):
        print(f"Note: the bridge does not answer on {url}. The panel keeps trying by itself.", file=sys.stderr)

    out = pick_output(outputs(), args.screen or (cfg.get("panel") or {}).get("screen"))
    if args.screen and out is None:
        print(f"Monitor {args.screen} not found; check with --list.", file=sys.stderr)
        return 2
    if not args.no_rule:
        if install_rule(out):
            where = f" on {out['name']} ({out['w']}x{out['h']})" if out else ""
            print(f"KWin rule set: the panel does not take the focus{where}.")

    profile = config.resolve("cache/panel-browser")
    profile.mkdir(parents=True, exist_ok=True)
    (profile / "user.js").write_text(PREFS, encoding="utf-8")
    cmd = browser_command(url, profile)
    if cmd is None:
        print("No Firefox or Chromium found.", file=sys.stderr)
        return 2
    stop()  # close an old panel first
    proc = subprocess.Popen(cmd, env=browser_env(), start_new_session=True,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pid_file().parent.mkdir(parents=True, exist_ok=True)
    pid_file().write_text(str(proc.pid))
    time.sleep(0.5)
    if proc.poll() is not None:
        print(f"The browser stopped right away (code {proc.returncode}). Command: {' '.join(cmd)}", file=sys.stderr)
        return 1
    print(f"Panel opened ({Path(cmd[0]).name}). Close it: python -m bridge.panel --stop")
    return 0


if __name__ == "__main__":
    sys.exit(main())
