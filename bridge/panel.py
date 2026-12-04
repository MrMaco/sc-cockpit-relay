"""The cockpit panel in its own window on a second monitor, without taking the focus away from the game.

    python -m bridge.panel                  open it: one window per monitor in panel.windows, otherwise one
                                            on panel.screen (or the second monitor)
    python -m bridge.panel --screen DP-2    one window on this monitor (names: --list)
    python -m bridge.panel --list           list the monitors, with their touchscreens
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

Several monitors: panel.windows in config.yaml (the setup window writes it), e.g.
"DP-2=vehicle, HDMI-A-1=combat" opens a window per monitor, each with its own screen from
dashboard.yaml. Every window has its own browser profile and window class (sc-panel-dp-2), so
KWin gets a rule per window. Hyprland and Sway have no rule for "never take the focus": there the
window is moved to its monitor (hyprctl / swaymsg) and the bridge gives the game the focus back
before a key from the panel (bridge/focus.py). Hiding and showing work on KDE and Windows.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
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


# ------------------------------------------------------------------ one window per monitor
def slug(name: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-")


def parse_windows(value) -> list[dict]:
    """panel.windows: "DP-2=vehicle, HDMI-A-1=all", or a YAML list of {output, screen}."""
    if isinstance(value, list):
        items = [(str(v.get("output") or ""), str(v.get("screen") or "")) for v in value if isinstance(v, dict)]
    else:
        items = [tuple(x.strip() for x in part.partition("=")[::2])
                 for part in re.split(r"[,;]", str(value or "")) if part.strip()]
    out, seen = [], set()
    for output, screen in items:
        output = output.strip()
        if output and slug(output) and slug(output) not in seen:
            seen.add(slug(output))
            out.append({"output": output, "screen": screen.strip() or None})
    return out


def format_windows(wins: list[dict]) -> str:
    return ", ".join(f"{w['output']}={w.get('screen') or 'all'}" for w in wins)


@dataclass
class Win:
    """One panel window. key "" = the single window of before (class sc-panel, cache/panel.pid)."""
    output: str | None = None
    screen: str | None = None
    key: str = ""

    @property
    def app_id(self) -> str:
        return f"{APP_ID}-{self.key}" if self.key else APP_ID

    @property
    def rule(self) -> str:
        return self.app_id

    def pid_file(self) -> Path:
        return config.resolve(f"cache/panel-{self.key}.pid" if self.key else "cache/panel.pid")

    def hwnd_file(self) -> Path:
        return config.resolve(f"cache/panel-{self.key}.hwnd" if self.key else "cache/panel.hwnd")

    def profile(self, windows: bool = False) -> Path:
        base = "cache/panel-browser-win" if windows else "cache/panel-browser"
        return config.resolve(f"{base}-{self.key}" if self.key else base)

    def url(self, port: int) -> str:
        q = {k: v for k, v in (("screen", self.screen), ("win", self.key)) if v}
        return f"http://127.0.0.1:{port}/dash/" + ("?" + urllib.parse.urlencode(q) if q else "")


def planned(cfg: dict, screen: str | None = None) -> list[Win]:
    """--screen: one window there. Otherwise panel.windows, or the single window on panel.screen."""
    p = cfg.get("panel") or {}
    if screen:
        return [Win(screen)]
    wins = parse_windows(p.get("windows"))
    if wins:
        return [Win(w["output"], w["screen"], slug(w["output"])) for w in wins]
    return [Win(p.get("screen"))]


def pid_files() -> list[Path]:
    return sorted(config.resolve("cache").glob("panel*.pid"))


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


def _ours(rule: str) -> bool:
    return rule == RULE or rule.startswith(RULE + "-") or rule in LEGACY_RULES


def install_rules(wins: list[tuple[Win, dict | None]], run=subprocess.run) -> bool:
    """A KWin rule per window; rules of panel windows that are no longer wanted go."""
    write, read = _kconf("kwriteconfig"), _kconf("kreadconfig")
    if not write or not read:
        print("kwriteconfig6/kreadconfig6 not found: without a KWin rule the panel does take the focus.",
              file=sys.stderr)
        return False
    wanted = []
    for win, out in wins:
        entries = rule_entries(out)
        if win.key:
            # exactly this class (sc-panel-dp-2), not every sc-panel*. wmclasscomplete must be off:
            # with it KWin compares "name class" ("sc-panel-dp-2 sc-panel-dp-2"), and an exact match fails.
            entries.update({"Description": entries["Description"] + f" ({win.output})",
                            "wmclass": win.app_id, "wmclassmatch": "1", "wmclasscomplete": "false"})
        for key, value in entries.items():
            run([write, "--file", "kwinrulesrc", "--group", win.rule, "--key", key, value], check=True)
        if not out:
            for key in ("position", "positionrule", "size", "sizerule"):
                run([write, "--file", "kwinrulesrc", "--group", win.rule, "--key", key, "--delete"], check=False)
        wanted.append(win.rule)
    cur = run([read, "--file", "kwinrulesrc", "--group", "General", "--key", "rules"],
              capture_output=True, text=True).stdout.strip()
    rules = [r for r in cur.split(",") if r and not _ours(r)]
    for old in (r for r in cur.split(",") if r and _ours(r) and r not in wanted):
        _drop_group(old, write, run)
    _set_rules(rules + wanted, write, run)
    reconfigure(run)
    return True


def install_rule(out: dict | None, run=subprocess.run) -> bool:
    return install_rules([(Win(), out)], run)


def remove_rule(run=subprocess.run) -> None:
    write, read = _kconf("kwriteconfig"), _kconf("kreadconfig")
    if not write or not read:
        return
    cur = run([read, "--file", "kwinrulesrc", "--group", "General", "--key", "rules"],
              capture_output=True, text=True).stdout.strip()
    _set_rules([r for r in cur.split(",") if r and not _ours(r)], write, run)
    for group in {*(r for r in cur.split(",") if r and _ours(r)), RULE, *LEGACY_RULES}:
        _drop_group(group, write, run)
    reconfigure(run)


def reconfigure(run=subprocess.run) -> None:
    run(["dbus-send", "--session", "--type=method_call", "--dest=org.kde.KWin", "/KWin",
         "org.kde.KWin.reconfigure"], check=False)


# ------------------------------------------------------------------ browser
def browser_command(url: str, profile: Path, which=shutil.which, app_id: str = APP_ID) -> list[str] | None:
    """Kiosk window with window class sc-panel(-<monitor>). Firefox first (it is usually installed already)."""
    ff = which("firefox")
    if ff:
        return [ff, "--new-instance", "--no-remote", "--profile", str(profile),
                "--class", app_id, "--name", app_id, "--kiosk", url]
    for name in ("chromium", "google-chrome-stable", "google-chrome", "brave"):
        exe = which(name)
        if exe:
            return [exe, f"--user-data-dir={profile}", f"--class={app_id}", "--ozone-platform=x11",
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


def _alive(path: Path) -> bool:
    try:
        return system.pid_alive(int(path.read_text().strip()))
    except (OSError, ValueError):
        return False


def running() -> bool:
    """Is a panel window still running (from the pid files)?"""
    return any(_alive(p) for p in pid_files())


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


def _focus_rules(value: str, run, which) -> bool:
    """Set acceptfocusrule of every panel rule (2 = force 'no focus', 0 = leave it to the window).

    KWin only minimises a window that can take the focus (X11Window::isMinimizable asks
    wantsTabFocus), and the rule says it never may. So hiding lets go of that rule for a moment."""
    write = next((which(n) for n in ("kwriteconfig6", "kwriteconfig5", "kwriteconfig") if which(n)), None)
    read = next((which(n) for n in ("kreadconfig6", "kreadconfig5", "kreadconfig") if which(n)), None)
    if not write or not read:
        return False
    cur = run([read, "--file", "kwinrulesrc", "--group", "General", "--key", "rules"],
              capture_output=True, text=True).stdout.strip()
    groups = [r for r in cur.split(",") if r and _ours(r)]
    for g in groups:
        run([write, "--file", "kwinrulesrc", "--group", g, "--key", "acceptfocusrule", value], check=False)
    reconfigure(run)
    return bool(groups)


def window(action: str, run=subprocess.run, which=shutil.which, settle_s: float = 0.45) -> bool:
    """Minimise ('hide'), restore ('show') or flip ('toggle') the panel windows through a KWin script."""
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

    relaxed = False
    try:
        if action != "show":                         # showing needs no focus; hiding does (see above)
            relaxed = _focus_rules("0", run, which)
            if relaxed:
                time.sleep(settle_s)                 # KWin rereads its rules 200 ms after reconfigure
        call("org.kde.kwin.Scripting.unloadScript", f"string:{name}")
        ok = call("org.kde.kwin.Scripting.loadScript", f"string:{path}", f"string:{name}")
        ok = ok and call("org.kde.kwin.Scripting.start")
        time.sleep(0.1)
        call("org.kde.kwin.Scripting.unloadScript", f"string:{name}")
        return ok
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        if relaxed:
            _focus_rules("2", run, which)            # never takes the focus again


def stop() -> bool:
    """Close every panel window. True when there was one."""
    any_ = False
    for p in pid_files():
        try:
            pid = int(p.read_text().strip())
        except (OSError, ValueError):
            p.unlink(missing_ok=True)
            continue
        if system.pid_alive(pid):
            any_ = True
            try:
                os.killpg(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            except PermissionError:
                os.kill(pid, signal.SIGTERM)
        p.unlink(missing_ok=True)
    return any_


# ------------------------------------------------------------------ started by the bridge
def spawn(flag: str, popen=subprocess.Popen, which=shutil.which, env: dict | None = None) -> None:
    """python -m bridge.panel <flag> in the background, from the bridge (a Companion button, the game).

    The bridge usually runs as a systemd service; a browser started from there would count against the
    service's memory limit and close with every restart of the bridge. So it gets a scope of its own
    (systemd-run --scope), with the desktop's DISPLAY or WAYLAND_DISPLAY when the service lacks them."""
    cmd = [sys.executable, "-m", "bridge.panel", flag]
    env = system.desktop_env(env)
    if not system.IS_WINDOWS and env.get("INVOCATION_ID") and which("systemd-run"):
        unit = f"sc-cockpit-panel-{os.getpid()}-{int(time.time() * 1000)}"
        cmd = ["systemd-run", "--user", "--scope", "--quiet", f"--unit={unit}", "--", *cmd]
    popen(cmd, cwd=str(config.PROJECT_DIR), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
          **system.detached())


# ------------------------------------------------------------------ with the game
WITH_GAME = ("off", "show", "show_hide")


def game_running(procs=None) -> bool:
    """Is StarCitizen.exe running (under Wine or on Windows)? The RSI Launcher alone does not count."""
    for _pid, argv in system.processes() if procs is None else procs:
        for arg in argv[:3]:
            if re.split(r"[\\/]", arg)[-1].lower() == "starcitizen.exe":
                return True
    return False


class WithGame:
    """Shows the panel windows when Star Citizen starts, and hides them again when it stops if you
    want (panel.with_game in config.yaml: off, show or show_hide). Read again at every start, so the
    setup window can change it without a restart. Looks every few seconds; only a change counts,
    so a bridge that starts while the game runs leaves the panel as it is."""

    def __init__(self, cfg_path=None, every: float = 3.0, spawn_fn=None, procs=None, load=None):
        self.cfg_path = cfg_path
        self.every = every
        self.spawn = spawn_fn or spawn
        self.procs = procs
        self.load = load or config.load
        self.was: bool | None = None
        self._next = 0.0

    def mode(self) -> str:
        try:
            value = str((self.load(self.cfg_path).get("panel") or {}).get("with_game") or "off")
        except Exception:                            # noqa: BLE001 - a broken config.yaml: do nothing
            return "off"
        return value if value in WITH_GAME else "off"

    def tick(self, now: float) -> str | None:
        if now < self._next:
            return None
        self._next = now + self.every
        running = game_running(self.procs() if callable(self.procs) else self.procs)
        if self.was is None or running == self.was:
            self.was = running
            return None
        self.was = running
        mode = self.mode()
        if running and mode in ("show", "show_hide"):
            self.spawn("--show")
            return "show"
        if not running and mode == "show_hide":
            self.spawn("--hide")
            return "hide"
        return None


# ------------------------------------------------------------------ Hyprland and Sway
def _clients(desktop: str, run) -> set[str]:
    """Window classes that are open now."""
    try:
        if desktop == "hyprland":
            res = run(["hyprctl", "clients", "-j"], capture_output=True, text=True, timeout=3)
            return {str(c.get("class") or "") for c in json.loads(res.stdout or "[]")}
        res = run(["swaymsg", "-t", "get_tree", "-r"], capture_output=True, text=True, timeout=3)
        found: set[str] = set()

        def walk(node):
            props = node.get("window_properties") or {}
            found.update(x for x in (props.get("class"), node.get("app_id")) if x)
            for child in (node.get("nodes") or []) + (node.get("floating_nodes") or []):
                walk(child)

        walk(json.loads(res.stdout or "{}"))
        return found
    except (OSError, ValueError, subprocess.SubprocessError):
        return set()


def place(desktop: str, win: Win, out: dict | None, run=subprocess.run, tries: int = 40,
          sleep=time.sleep) -> bool:
    """Hyprland and Sway: wait for the window, then move it to its monitor (full screen there)."""
    for _ in range(tries):
        if win.app_id in _clients(desktop, run):
            break
        sleep(0.25)
    else:
        return False
    if out is None:
        return True
    if desktop == "hyprland":
        sel = f"class:^({win.app_id})$"
        if out.get("workspace") is not None:
            run(["hyprctl", "dispatch", "movetoworkspacesilent", f"{out['workspace']},{sel}"],
                capture_output=True, text=True, timeout=3)
        for prop in ("nofocus", "no_focus"):        # the name changed between Hyprland versions
            run(["hyprctl", "setprop", sel, prop, "1"], capture_output=True, text=True, timeout=3)
        return True
    crit = f'[class="^{win.app_id}$"]'
    run(["swaymsg", f"{crit} move container to output {out['name']}"], capture_output=True, text=True, timeout=3)
    run(["swaymsg", f"{crit} fullscreen enable"], capture_output=True, text=True, timeout=3)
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


def hwnd_files() -> list[Path]:
    return sorted(config.resolve("cache").glob("panel*.hwnd"))


def _hwnds() -> list[int]:
    out = []
    for f in hwnd_files():
        try:
            out.append(int(f.read_text().strip()))
        except (OSError, ValueError):
            continue
    return out


def main_windows(args, cfg) -> int:                      # pragma: no cover - only on Windows
    from . import windows as win

    if args.list:
        from .displays import describe, survey

        lines = describe(survey())
        print("\n".join(lines) if lines else "No monitors found.")
        return 0
    if args.stop or args.off:
        closed = False
        for p in pid_files():
            try:
                pid = int(p.read_text().strip())
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
                closed = True
            except (OSError, ValueError):
                pass
            p.unlink(missing_ok=True)
        for f in hwnd_files():
            f.unlink(missing_ok=True)
        print("Panel closed." if closed else "No panel was running.")
        return 0
    if (args.hide or args.toggle or args.show) and running() and _hwnds():
        hw = _hwnds()
        show = args.show or (args.toggle and not any(win.is_visible(h) for h in hw))
        for h in hw:
            win.show_panel(h, show)
        print("Panel shown." if show else "Panel hidden.")
        return 0
    if args.hide:
        print("No panel is running.")
        return 0

    exe = win_browser()
    if exe is None:
        print("No Edge, Chrome or Brave found.", file=sys.stderr)
        return 2
    mons = win.monitors()
    port = cfg["api"]["port"]
    opened = []
    for w in planned(cfg, args.screen):
        mon = win_pick(mons, w.output)
        if w.output and mon is None:
            print(f"Monitor {w.output} not found; check with --list.", file=sys.stderr)
            continue
        profile = w.profile(windows=True)
        profile.mkdir(parents=True, exist_ok=True)
        cmd = [exe, f"--app={w.url(port)}", f"--user-data-dir={profile}", "--no-first-run",
               "--no-default-browser-check", "--disable-features=Translate"]
        if mon:
            cmd += [f"--window-position={mon['x']},{mon['y']}", f"--window-size={mon['width']},{mon['height']}"]
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **system.detached())
        w.pid_file().parent.mkdir(parents=True, exist_ok=True)
        w.pid_file().write_text(str(proc.pid))
        title = f"[{w.key}]" if w.key else WIN_TITLE    # the panel puts [key] in its title (dash.js)
        for _ in range(40):                              # the window appears after a moment
            found = win.find_window(title)
            if found:
                if mon and not args.no_rule:
                    win.place_panel(found, mon)
                w.hwnd_file().write_text(str(found))
                opened.append((mon["name"] if mon else "") + (f" ({w.screen})" if w.screen else ""))
                break
            time.sleep(0.25)
        else:
            print(f"The panel window for {w.output or 'the panel'} did not appear within 10 seconds.", file=sys.stderr)
    if not opened:
        return 1
    where = ", ".join(o for o in opened if o)
    print(f"Panel opened{' on ' + where if where else ''}; it does not take the focus when you click it.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bridge.panel", description="SC Cockpit Relay panel on a second monitor")
    ap.add_argument("--config", help="other config file")
    ap.add_argument("--screen", help="one window on this monitor (name from --list); otherwise panel.windows, "
                                     "panel.screen or the second monitor")
    ap.add_argument("--list", action="store_true", help="list the monitors and their touchscreens")
    ap.add_argument("--stop", action="store_true", help="close the panel windows")
    ap.add_argument("--off", action="store_true", help="close the panel windows and remove the KWin rules")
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
        from .displays import describe, survey

        lines = describe(survey())
        print("\n".join(lines) if lines else "No monitors found.")
        return 0
    if args.stop or args.off:
        print("Panel closed." if stop() else "No panel was running.")
        if args.off:
            remove_rule()
            print("KWin rule 'sc-panel' removed.")
        return 0
    return open_windows(cfg, args.screen, args.no_rule)


def monitors_for(desktop: str, run=subprocess.run) -> list[dict]:
    """Monitors with position, for placing the windows (KDE, Hyprland, Sway)."""
    if desktop == "kde":
        return outputs(run)
    if desktop in ("hyprland", "sway"):
        from . import displays

        return (displays.monitors_hyprland if desktop == "hyprland" else displays.monitors_sway)(run)
    return []


def open_windows(cfg: dict, screen: str | None = None, no_rule: bool = False, run=subprocess.run,
                 which=shutil.which, desktop: str | None = None, popen=subprocess.Popen) -> int:
    from . import focus

    port = cfg["api"]["port"]
    if not bridge_up(f"http://127.0.0.1:{port}/dash/"):
        print(f"Note: the bridge does not answer on http://127.0.0.1:{port}/dash/. The panel keeps trying by itself.",
              file=sys.stderr)
    d = desktop or focus.desktop()
    mons = monitors_for(d, run)
    placed: list[tuple[Win, dict | None]] = []
    for win in planned(cfg, screen):
        out = pick_output(mons, win.output) if mons else None
        if win.output and out is None and (mons or screen):
            print(f"Monitor {win.output} not found; check with --list.", file=sys.stderr)
            if screen:
                return 2
            continue
        placed.append((win, out))
    if not placed:
        print("None of the monitors in panel.windows is connected.", file=sys.stderr)
        return 2
    if d == "kde" and not no_rule and install_rules(placed, run):
        print("KWin rule set: the panel does not take the focus.")
    stop()  # close old panels first
    opened, exe = [], ""
    for win, out in placed:
        profile = win.profile()
        profile.mkdir(parents=True, exist_ok=True)
        (profile / "user.js").write_text(PREFS, encoding="utf-8")
        cmd = browser_command(win.url(port), profile, which, win.app_id)
        if cmd is None:
            print("No Firefox or Chromium found.", file=sys.stderr)
            return 2
        exe = Path(cmd[0]).name
        proc = popen(cmd, env=browser_env(), start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        win.pid_file().parent.mkdir(parents=True, exist_ok=True)
        win.pid_file().write_text(str(proc.pid))
        time.sleep(0.5)
        if proc.poll() is not None:
            print(f"The browser stopped right away (code {proc.returncode}). Command: {' '.join(cmd)}", file=sys.stderr)
            return 1
        if d in ("hyprland", "sway") and not place(d, win, out, run):
            print(f"The window for {win.output or 'the panel'} did not appear; it stays where it opened.",
                  file=sys.stderr)
        where = out["name"] if out else (win.output or "")
        opened.append(where + (f" ({win.screen})" if win.screen else ""))
    if d in ("hyprland", "sway"):
        focus.for_desktop(config.resolve("cache/focus-game.js"), which=which, run=run)()   # the game again
    where = ", ".join(o for o in opened if o)
    print(f"Panel opened{' on ' + where if where else ''} ({exe}). Close it: python -m bridge.panel --stop")
    return 0


if __name__ == "__main__":
    sys.exit(main())
