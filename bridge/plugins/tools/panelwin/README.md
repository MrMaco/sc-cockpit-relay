# Panel windows on this PC (plugin `panelwin`)

Keys go to the window that has focus. In a normal browser the panel takes the focus as soon as you
click it, and then a key never reaches the game. So the panel on this PC's monitors opens in windows
of its own that never take the focus. This plugin is the bridge's side of those windows: it shows
them when Star Citizen starts (and hides them when it stops, if you like), and it lets a Companion
button or the tray icon show and hide them.

- **Switch:** `plugins: {panelwin: {enabled: false}}` in `config.yaml`, or **Plugins** in the setup window (the
  bridge restarts to apply it). On by default.
- **Status:** tried with Star Citizen 5.0 (24-12-2026).
- **Needs:** nothing; the windows show the core's [panel](../../../../dash/README.md).
- **Code:** `bridge/plugins/tools/panelwin/`. The windows themselves are the tool `python -m bridge.panel`
  (`bridge/panel.py`, `bridge/displays.py`): it works without the bridge and without this plugin,
  and the tray icon and the setup window use it directly.

## The windows

```sh
.venv/bin/python -m bridge.panel --list         # list the monitors and their touchscreens
.venv/bin/python -m bridge.panel                # open on the second monitor (or on every chosen one)
.venv/bin/python -m bridge.panel --screen DP-2  # or one window on this monitor
.venv/bin/python -m bridge.panel --hide         # hide it: its windows close
.venv/bin/python -m bridge.panel --show         # show it: its windows open again
.venv/bin/python -m bridge.panel --toggle       # hide or show, whichever it is not now
.venv/bin/python -m bridge.panel --off          # close it and remove the KWin rules
```

After `bash systemd/install.sh`, **SC Cockpit Relay** and **SC Cockpit Relay: show or hide panel** are
in the application menu too (on Windows in the Start menu: **SC Cockpit Relay panel**). A fixed
monitor goes in `config.yaml` as `plugins: {panelwin: {screen: DP-2}}`.

**Several monitors:** in the setup window, on the card **Panel windows on this PC** (under **Plugins**), at **Monitors**, choose per monitor
which screen from `dashboard.yaml` it shows (or "No panel"). That goes into `config.yaml` as
`panel: {windows: "DP-2=instruments, HDMI-A-1=ship"}`, and every monitor in it gets its own panel
window (own browser profile and window class, `sc-panel-dp-2`, with its own KWin rule). Hide and show
work on all of them at once. KDE Plasma, Hyprland, Sway and Windows put each window on its
monitor; on GNOME and other desktops each window opens where the desktop puts it.

**Touchscreens:** the same list (and `--list`, or `python -m bridge.displays`) shows per monitor
whether it has a touchscreen, and which one. That only looks; linking a touchscreen to its monitor is
the desktop's job: KDE knows it per device (System Settings > Touchscreen), Hyprland from
`input:touchdevice:output`, Windows by itself. Sway does not report it; a touchscreen whose name
contains the monitor's model name is then shown as "probably" that monitor. One that belongs to no
monitor is listed separately, with where to link it.

On Linux the panel is a separate Firefox (own profile in `cache/panel-browser`, kiosk mode, as an X11
window) with the window class `sc-panel`. A KWin rule (`~/.config/kwinrulesrc`, group `sc-panel`)
makes sure that window never gets focus, stays out of the taskbar and Alt+Tab, and fills the chosen
monitor. Clicking works, but Star Citizen keeps the focus. Without Firefox the tool uses Chromium or
Chrome. On Windows it opens in Edge or Chrome on the monitor that is not the main one, and does not
take the focus when you click it.

## With the game

In the setup window, on the card **Panel windows on this PC**, **With the game** shows the panel windows by itself when
Star Citizen starts (`panel: {with_game: show}`), and if you like hides them again when it stops
(`show_hide`). The plugin looks every 3 seconds whether `StarCitizen.exe` runs (the RSI Launcher
alone does not count), and reads the setting again at every change of the game. A panel window it
opens gets a systemd scope of its own (`systemd-run --scope`), so the browser does not count against
the bridge's memory limit and stays open when the bridge restarts.

## Hiding and showing

The panel stays out of the taskbar, so it has its own ways back:

- the card **Panel windows on this PC** in the setup window (Show, Hide);
- the tray icon: a left click, or **Show or hide panel** in its menu;
- a keyboard shortcut: in the system settings under Shortcuts, add the menu entry
  "SC Cockpit Relay: show or hide panel" and give it a key;
- a Companion button with an HTTP POST to `http://127.0.0.1:8766/panel/toggle` (or `/panel/hide`,
  `/panel/show`): that is this plugin.

Hiding closes the panel windows and showing opens them again, which takes a second or two. KWin
cannot minimise them: it only minimises a window that may take the focus, and the panel's rule says
it never may. Closing works on every desktop and gives the memory back while you play. (On Windows
the window is hidden and shown as it is.) On Hyprland and Sway a panel window can take the focus when
you click it; the bridge then gives the game the focus back before a key goes out.

## Good to know

- **Mouse:** while you fly, the game holds on to the mouse. You can only reach the panel when the
  game lets go of it (mobiGlas, menus, interaction mode), or after Alt+Tab. For buttons during flight
  the Razer stays handier.
- **Keys and focus:** buttons that go through the virtual joystick or through the game itself reach
  the game whatever window is active. Buttons that go through the virtual keyboard (mobiGlas = F1,
  the emote wheel, …) go to the active window, so before such a key goes out the core makes Star
  Citizen the active window again (on KDE a tiny KWin script, loaded and unloaded through D-Bus).
  Turn that off with `keys: {refocus_game: false}`.
- **Updating:** the panel cannot get an F5, but it reloads itself when the files in `dash/` have
  changed and the bridge restarts.

## Endpoints

`POST /panel/toggle`, `/panel/show`, `/panel/hide`: hide or show every panel window.

## When it is off

The bridge does not open or hide the windows with the game, and `/panel/...` answers 404 and says
the plugin is off. The tool `python -m bridge.panel`, the tray icon and the setup window still open,
hide and show the windows themselves.
