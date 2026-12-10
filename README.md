# SC Cockpit Relay

Star Citizen telemetry on Linux, for [Bitfocus Companion](https://bitfocus.io/companion) and a
browser cockpit panel.

The bridge reads the game's telemetry stream (gRPC on `127.0.0.1:2942`) and turns it into custom
variables in Companion, so a Razer Stream Controller (or any Companion surface) can show status,
colours, fill levels and a flashing border when you take a hit. Buttons go back to the game through
a virtual keyboard and a virtual joystick (uinput), or, from Star Citizen 5.0, straight through the
game's own `TriggerGameAction` call. The bridge also serves its own dashboard, made to sit on a
second monitor without stealing focus from the game.

The bridge's core reads the telemetry and presses keys; everything else (the dashboard, Companion,
Game.log, the black box, the panel on other screens …) is a plugin you can switch off
([docs/plugins.md](docs/plugins.md)).

> **Unofficial fan project.** Not affiliated with or endorsed by Cloud Imperium Games.
> Star Citizen® is a trademark of Cloud Imperium Rights LLC. The game's telemetry schema and
> default key profile are not included in this repository: you extract them from your own
> installation.

## What you need

- **Linux** (any distribution; see the list below) or **Windows 10/11**. Developed on CachyOS with KDE
  Plasma (Wayland). Windows support is new and **not yet tested on a real Windows PC**
  ([TESTING-WINDOWS.md](TESTING-WINDOWS.md)).
- Star Citizen: on Linux through Wine or Proton (LUG helper, Lutris, Steam), on Windows as installed by
  the RSI Launcher.
- Optional: Bitfocus Companion (developed with 5.1) with a Razer Stream Controller. The dashboard
  works without Companion.
- Linux: `/dev/uinput` writable for your user (the installer offers to set that up). Windows: vJoy
  for the touch strips as axes (optional; keys work without it).

## Install

**Linux**, in a terminal:

```sh
git clone https://github.com/MrMaco/sc-cockpit-relay.git
cd sc-cockpit-relay
bash install.sh
```

**Windows**: download
[SC-Cockpit-Relay-Setup.exe](https://github.com/MrMaco/sc-cockpit-relay/releases/download/windows-setup/SC-Cockpit-Relay-Setup.exe)
and run it. Windows may warn that the program is unknown (it is not signed): *More info*, *Run anyway*. It
downloads the newest version into `%LOCALAPPDATA%\Programs\sc-cockpit-relay` and runs `install.ps1` there; to
update, run it again (your `config.yaml`, backups and models stay). It is also in *Settings*, *Apps*, to
uninstall. Without the setup program, in PowerShell:

```powershell
irm https://raw.githubusercontent.com/MrMaco/sc-cockpit-relay/main/windows/get.ps1 | iex
```

or with Git (update with `git pull` and `install.ps1` again):

```powershell
git clone https://github.com/MrMaco/sc-cockpit-relay.git
cd sc-cockpit-relay
powershell -ExecutionPolicy Bypass -File install.ps1
```

The installer uses [uv](https://docs.astral.sh/uv/): it makes the project's own environment (`.venv`)
with Python 3.12 or newer and fetches that Python itself when the system has none, so it works the same
on every distribution, on read-only systems and on Windows, without administrator rights. Then it
installs the packages (on Linux `evdev-binary`, so no compiler is needed), the tray icon, and the start
at login (Linux: a systemd user service and the application menu; Windows: the Startup folder and the
Start menu). It opens the setup window at the end, which fills in `config.yaml` (channel and game folder).
Run the installer again to update after `git pull`; `bash install.sh --off` or `install.ps1 -Off` stops
the start at login.

### Linux distributions and desktops

| Family | Tested | The setup window's commands |
| --- | --- | --- |
| Arch: CachyOS, EndeavourOS, Manjaro, Garuda | CachyOS | `pacman`, `paru` for the AUR |
| Fedora, Nobara | not yet | `dnf` |
| Bazzite, Fedora Atomic (Silverblue, Kinoite) | not yet | `rpm-ostree` (the bridge itself needs nothing from the system) |
| SteamOS (desktop mode) | not yet | none: the system is read-only; everything stays in the project folder |
| Ubuntu, Pop!_OS, Linux Mint, Debian | not yet | `apt` |
| openSUSE | not yet | `zypper` |

Keys from the panel go to the window that has the focus, so before a key goes out the bridge makes
Star Citizen the active window again. How depends on the desktop:

- **KDE Plasma**: through KWin; the panel on the second monitor never takes the focus at all.
- **Hyprland** (`hyprctl`), **Sway** (`swaymsg`), **X11 desktops** such as XFCE, Cinnamon and MATE
  (`xdotool`): focus back to the game before a key.
- **GNOME** on Wayland does not let another program switch windows: keys from the panel go to the
  active window. Buttons through the virtual joystick work everywhere, and so do the Razer and another
  screen (tablet, TV).

### On Windows

- **Keys** go to the game as hardware scan codes (SendInput); before a key the bridge makes Star
  Citizen the active window.
- **The touch strips as axes** (speed limiter, mining power, salvage) need
  [vJoy](https://github.com/BrunnerInnovation/vJoy/releases) (signed for Windows 10/11). In
  "Configure vJoy" give device 1 the axes X, Y, Z and Rx and 32 buttons; `joystick: {vjoy_device: 1}`
  in `config.yaml` picks another device. Without vJoy everything else works.
- **The panel** on the second monitor: `python -m bridge.panel` (Start menu: SC Cockpit Relay panel)
  opens it in Edge or Chrome on the monitor that is not the main one, and it does not take the focus
  when you click it. `--list` shows the monitors, `--screen DISPLAY2` picks one.
- **Volume buttons** use Windows' volume keys.
- **Companion**: close Razer Synapse or the Loupedeck software first, they hold the Stream Controller.
- Not on Windows yet: following the mode buttons on your sticks (`sticks.follow`), and `bindings.py`
  is only tested on Linux.

## Setup window

```sh
.venv/bin/python -m bridge.setup
```

A window with four parts, so you do not need the terminal for the daily things:

- **Game channel:** switch between LIVE and PTU (and EPTU or Tech Preview when installed). Per
  channel it shows whether the game files are there, whether `user.cfg` switches the telemetry on
  (with a button that adds the two lines, after a backup), whether the telemetry schema exists and
  is newer than the game (with a button to extract it), whether that schema allows buttons through
  the game, and the state of the Razer routes and key bindings. When the bridge still runs on the
  other channel, it offers a restart.
- **Bridge service:** installed, starts at login, running, linked to the game; buttons to install,
  start, stop, restart or remove the service, and the last lines of its log.
- **Star Citizen installation:** the Wine prefix and game folder from `config.yaml`, the installed
  channels with their version, and a search of your home folder and mounted drives for other
  installations (pick one to use it).
- **Plugins:** everything but the core (the telemetry and pressing keys), each with a key to switch it
  on or off (it writes its switch in `config.yaml` and restarts the bridge): the **Panel**, **Bitfocus
  Companion**, **Scan signatures**, **The game's log**, **Black box and recap**, **Panel on other
  screens**, **Panel windows on this PC**, **Key binding backups**, **Stick mode buttons** and
  **Volume**. Some keep the switch they had (`dash.enabled`, `remote.enabled`, `keybinds.backup`,
  `sticks.follow`). A plugin that is off is left out completely; one that needs another that is off
  says so. More in `docs/plugins.md`.
- **Software:** everything the project uses (Python and its packages, `/dev/uinput`, joystick access,
  Companion, a browser, kscreen-doctor, kwriteconfig6, systemd and some optional tools), with the
  exact command to install what is missing. The window never installs anything itself.

The window is a small web page served by the setup process itself, on `127.0.0.1:8767` only, so it
works while the bridge is stopped or not installed yet. It opens as an app window (Chromium, Chrome
or Brave) or as a separate Firefox window, and stops when you close it. It only changes `channel`
and `paths.wine_prefix` in `config.yaml` (only those lines), `user.cfg` of a channel (with a backup),
the bridge service and the schema files. `python -m bridge.setup --report` prints the same checks in
the terminal. After `bash systemd/install.sh` it is in the application menu as
**SC Cockpit Relay setup**.

## Turn on the game's telemetry

The setup window does this with one button. By hand:

Add these two lines to `user.cfg` in the game folder of your channel (for example
`.../StarCitizen/LIVE/user.cfg`; create the file if it does not exist):

```
grpc.client.server.enabled = 1
server.game.telemetry.enabled = 1
```

From 5.0 add two more: buttons through the game, and once a second the frame rate, ping, server frame
rate and video memory (without that last line the panel has no ping or server FPS):

```
server.game.telemetry.trigger.actions.enabled = 1
server.game.telemetry.debug.displayinfo = 1
```

In 5.0 these are also in the game's options: Game Telemetry, Game Telemetry Actions and Game Telemetry
Debug Info, with Local Services Access (Local Only or External) above them. Keep that on Local Only:
External lets anyone on your network read your game data and trigger actions.

**The passphrase (5.0).** The game only lets an app in that sends its passphrase
(`authorization: Bearer <passphrase>`). With Game Telemetry on, the game makes one by itself and keeps
it in its profile, `user/client/0/Profiles/default/attributes.xml` (`GameTelemetryPassphrase`): the
bridge reads it there, so there is nothing to copy. After *New Game Telemetry Passphrase*
(*Regenerate*) in the game's options the game cuts every app off; the bridge reads the new one and
connects again. Only for a bridge on another computer, paste it into `config.yaml` as
`telemetry.passphrase` (in the game: select *Game Telemetry Passphrase* to copy it). The bridge never
writes it in its log; `--check` and the setup window say where it found it.

After the game has started, `Game.log` in the same folder says whether it really started its
telemetry service. `<Register Service> Service 'sc.game.telemetry.v1.GameTelemetryService' registered`
means it runs; data comes once your character has spawned (`<Initializing Game Telemetry>`).
`<GRPC Server> No services configured` means this game build starts no telemetry service at all:
then nothing on your PC can get data out of it. Several 5.0 PTU builds since late November 2026 do
this (up to at least build 13340069 of 2 December; the PTU patch notes of December still call the
telemetry disabled). The bridge reads `Game.log` while it waits and says so in its log, on the panel
and in the setup window; it connects by itself as soon as a build starts the service again.

Then extract the telemetry schema from your own `StarCitizen.exe` (the game may be closed):

```sh
.venv/bin/python -m bridge.schema                  # channel from config.yaml
.venv/bin/python -m bridge.schema --channel PTU    # or explicitly
```

This writes `sc.desc` (LIVE) or `sc-PTU.desc` (PTU) and prints a report: the game's services,
whether **TriggerGameAction** is there, which fields from `fields.yaml` the schema knows, whether it
has the **power distribution** (how many pips each system gets), and what changed since the schema
before it (new fields, fields that changed type, fields that are gone). Run it again after every
patch. The setup window shows the same under the channel; the old schema stays as
`sc-PTU.desc.previous` until a patch really changes it.

## First run, in this order

1. `.venv/bin/python -m pytest`: all tests should pass. Tests that need `sc.desc` are skipped until
   you have made it.
2. `.venv/bin/python -m bridge --check`: checks the schema, `user.cfg`, Companion, `/dev/uinput`
   and `bindings/razer.yaml`, and lists the variables that do not exist in Companion yet.
3. Create the variables in Companion (see [Set up Companion](#set-up-companion)).
   `python -m bridge --list-variables` lists them all with their source.
4. `.venv/bin/python -m bridge --demo --dry-run`: fake data, log only. Without `--dry-run` the fake
   values really go to Companion, so you can build pages without the game.
5. `.venv/bin/python -m bridge --replay capture.jsonl --dry-run --speed 0`: plays back a recording
   and logs every change of the important variables (gear, master mode, page, hits …).
6. `.venv/bin/python -m bridge`: normal run. Start the bridge before Star Citizen; it waits for the
   game by itself.

Record your own telemetry with `python capture.py --seconds 120` (read-only; writes
`capture.jsonl`).

## Options

| Option | Does |
| --- | --- |
| `--check` | check everything and stop |
| `--list-variables` | list all variables and stop |
| `--sim-auto` | test run without game and Companion: all automatic states and work modes (on foot, SCM, NAV, turret, MODE, AUTO, salvage, mining, scan) with the real engine, pages and bindings; shows OK or FAIL per step |
| `--companion-all FILE` | full export: all pages, the page trigger and the custom variables Companion keeps (the rest comes from the Companion module) |
| `--companion-page NAME FILE` | import file for one page |
| `--companion-vars FILE` | import file with all variables (`--merge EXPORT` keeps your own variables) |
| `--demo` | fake data (a 120 s loop: on foot, power-up, combat, NAV, quantum, landing, EVA, a ground vehicle) |
| `--replay FILE` | play back a recording (`.jsonl` or `.jsonl.gz`); `--speed 0` = as fast as possible, `--loop` = repeat |
| `--dry-run` | send nothing to Companion or the game, only log |
| `--no-uinput` | no virtual joystick and keyboard |
| `--no-api` | no endpoints on 127.0.0.1 |
| `--verbose` | more detail |
| `--config FILE` | another config file |

The log is in `logs/bridge.log`.

## Bindings

### Sticks

`bindings/sticks.yaml` says per stick which actions go on which button, hat or axis; an empty list
frees a button. It holds the author's setup (Thrustmaster T.16000M left, Logitech Extreme 3D Pro
right), so change it to yours. A stick from that file that has never been in your `actionmaps.xml`
(nor in its backups) is skipped with a note, so `bindings.py` also works with other sticks without
touching them. One that was there before but is missing now stops `bindings.py`: it is probably
unplugged, and then the game numbers the joysticks differently.

`python bindings.py` shows what would change in `actionmaps.xml` and writes nothing.
`python bindings.py --apply` really writes it, but only while Star Citizen and the RSI Launcher are
closed, and always with a backup first (`actionmaps.xml.backup-YYYYMMDD-HHMMSS` next to the file).
To undo: rename that backup back to `actionmaps.xml`, with the game closed. In the game an action
has only one joystick slot: put it on a stick and it disappears from any other joystick (including
the virtual "SC Bridge").

With the default profile extracted (see below), `bindings.py` also takes the game's default
bindings into account: whatever the game puts on a named button of the left stick (js1) by default
is removed there too (menu and spectator actions stay).

### The Razer

Every action in `bindings/razer.yaml` has an `sc_action` (`actionmap/action`, see
`cache/sc/actions.tsv`). `bindings.py` picks a route per action that takes nothing away:

| The SC action … | Route from the Razer |
| --- | --- |
| is on a stick | keyboard: the game's key if it is unique, otherwise a combination of its own (RCtrl + numpad and so on) |
| has a default key | button of the virtual joystick (js3); your keyboard keeps its key |
| has no key | a keyboard combination of its own |

"A stick" is every real joystick in your `actionmaps.xml`, not only those in `sticks.yaml`. When the
56 buttons of js3 are not enough (sticks that carry few actions), actions whose own key can be sent
as it is use that key instead, from the end of the list.

The touch strips are axes of js3 (`axes:` at the top of `razer.yaml`): X = speed limiter (abs),
Y = mining laser power (the game inverts that axis by default; `bindings.py` turns that off for
js3), RX = salvage beam spacing. The game has no axis for the tractor beam range (Z).
The touch strips never reach their end positions. The bridge therefore remembers the highest and
lowest position a strip ever sent (`cache/faders.json`) and scales to that, so all the way up really
is full in the game. Sliding all the way up and down once is enough. Fixed values go in
`config.yaml` (`faders: {left_max: 240}` and so on). The LIM/PWR/RANGE text and the fill on the
Razer itself keep showing the raw position.

Actions that have to be held for a while (holster, for example) get a `hold_ms` automatically.
The chosen routes go to `bindings/razer_routes.yaml` (made by `--apply`, do not edit by hand); the
bridge lays them over `razer.yaml`. Restart the bridge after an `--apply`.
An action without `sc_action` does nothing (the game has no key for it); `--check` lists them.
If a key or mouse button is taken away from the keyboard, `bindings.py` says so under "Note".

An action that is not in `actionmaps.xml` yet (it only lists what differs from the defaults) is
written as `actionmap/action`; `bindings.py` then adds it. With the default profile extracted,
`bindings.py` checks every name against it.

### Mode buttons on a stick

Missile mode is on the right stick (button6). LIVE 4.x does not report the operator mode, so the
bridge watches the sticks itself (`bridge/stickwatch.py`, through evdev, read-only: the game still
gets the button). Press such a button in SCM and the bridge sets `sc_op_mode` along with it and
the Razer goes to MISSILES; a second press goes back to SCM. On foot, in NAV or in a turret the
bridge does nothing. Which actions are followed: `FOLLOW` in `bridge/stickwatch.py` (missile,
mining and scan mode). Turn it off with `sticks: {follow: false}` in `config.yaml`.
To see which button the bridge sees: `python -m bridge.stickwatch` (press buttons, Ctrl+C stops).
If the bridge cannot see a stick, the log says so; usually it is read permission on
`/dev/input/event*`.

### Keybinds window

```sh
.venv/bin/python -m bridge.setup --page keybinds
```

Also under **Keybinds…** in the tray icon's menu and the **Keybinds** button of the setup window. A
backup tool for your Star Citizen key bindings, per channel (LIVE, PTU, …):

- **Back-ups on the left, as a timeline.** The bridge takes one every time `actionmaps.xml`
  changes (the game writes it when you change a binding or quit); the newest 30 automatic ones stay.
  **Make backup** takes one with a name of your choice; named backups stay until you delete them.
  Before every restore, copy or change the window first saves the file as it was. The older
  `actionmaps.xml.backup-…` files of `bindings.py` are listed too (read-only).
- **Bindings:** what the game uses now, per action and device (keyboard, mouse, each stick, gamepad):
  your own binding, the game's default (grey) or cleared on purpose. Search by action or key, show only
  your own, switch device columns off. Two actions of one group on the same input, with one of them
  your own, are marked: the game then does only one of the two.
- **Differences:** a backup against now, or LIVE against PTU, binding by binding.
- **Restore** a backup, **Copy to PTU** (or back), and **change single bindings**: click a cell,
  press the key or mouse button (or pick a stick button), and save. Nothing is written until you save.

Writing only happens while Star Citizen and the RSI Launcher are closed (the game would write its own
copy over it), always with a backup first, and stick bindings only change after you tick a box that
says so. The backups are in `backups/keybinds/<CHANNEL>/` (not in git). Names of actions and groups,
and the defaults, come from the extracted default profile (see
[Default profile from the game](#default-profile-from-the-game-datap4k)); without it the window shows
only your own bindings by their internal name. The automatic backups need a restart of the bridge
after an update (`systemctl --user restart sc-bridge`); `keybinds: {backup: false}` in `config.yaml`
turns them off.

## Default profile from the game (Data.p4k)

`python -m bridge.scdata` takes the default key profile and the English texts from `Data.p4k`
(read-only, the game may be running) and puts them in `cache/sc/`: `defaultProfile.xml`,
`global.ini` and `actions.tsv` (per action the English name and the default keys), and from the game
database (`Data/Game2.dcb`) `signatures.json`: the scan signature of every rock and salvage piece and
where they spawn (see *Scan signatures*), and `vehicles.json`: every vehicle's name and where its 3D
model and the parts on it (thrusters, guns, landing gear) are in `Data.p4k`, for the panel's ship
model (see *Ship model*). Run it again after a patch.

## Scan signatures

*Plugin `scan` (on by default; `plugins: scan: false` hides the block on every screen).*

After a ping your scanner shows a number per contact, the resource signature. Every kind of rock has
its own number and a group of rocks shows it that many times: 17,080 is 4 × 4,270, four iron rocks.
The game does not send that number in its telemetry, so you type it on the panel: the block **scan**
(the screen *Scanning*, or add `scan` to a screen of your own) has a number pad, and the answer comes
while you type: the rock, how many, and its rarity. OK also sends it to Companion as `sc_scan_text`
(`IRON ×4`), `sc_scan_count`, `sc_scan_kind` and `sc_scan_value`, for a key on the Razer. With the
panel's keyboard: click the number first, then type, Backspace and Enter.

- **Where you are:** pick the moon or belt under *Place* and what spawns there goes first, with its
  share (Daymar: 34.7 % of the ship rocks are quartz). From 5.0 the game says where you are and the
  bridge picks it by itself.
- **What you are doing:** when two kinds fit, the one that fits goes first: on foot gems by hand, in
  a ground vehicle the ROC gems, in a ship ship mining (salvage first in the salvage mode).
- **ROC and hand gems** all share one number (4,000 and 3,000), so the number gives the count; at a
  place you chose the list shows which gems spawn there and how often. A salvage panel is 2,000.
- **Group size:** ship rocks come in groups of a known size; a count outside it is marked
  *unusual group size* (12,680 = 4 × quantainium, which comes in groups of 1 or 2).
- The numbers come from your own game files (`bridge/datacore.py` reads the game database,
  `bridge/signatures.py` makes `cache/sc/signatures.json`), so after a patch they are right once you
  have run `python -m bridge.scdata` again. Searching the archive: `python -m bridge.scdata --list <pattern>`. Needs Python 3.14
(zstd built in) or the `zstandard` package (the installer adds it).

## Set up Companion

Companion is a plugin of the bridge (`bridge/plugins/companion/`), on by default: `plugins:
companion: false` in `config.yaml` (or **Plugins** in the setup window) leaves it out.

- **Never choose "Full Reset & Import"**: it wipes your whole Companion configuration. Always use
  **Import Preserving Unselected**.
- **Variables: the Companion module.** The bridge's values reach Companion through its own module
  (`companion-module/`): Modules → **Import module package** →
  `companion-module/sc-cockpit-relay-1.0.0.tgz`, then Connections → add **SC Cockpit Relay** and keep
  the name **scb**. Every value is then `$(scb:sc_speed)` and so on, with its meaning in the variables
  list. A variable a bridge update adds appears by itself once the bridge restarts: nothing to import
  by hand. Only what Companion keeps itself, because buttons set it (`sc_op_mode`, `sc_auto_page`,
  the strips and a few more), stays a custom variable. `python -m bridge --check` says whether the
  connection is there under the right name. More in `companion-module/README.md`.
- **Variables without the module** (old way): `python -m bridge --companion-vars
  companion/sc_variables.companionconfig`, then Import/Export → Import → only **Custom Variables** on
  → **Import Preserving Unselected** (it replaces your custom variables; `--merge <full export>`
  keeps your own). Pages made with `--companion-all` refer to the module, though.
- **All pages at once:** put the id of your Razer in `config.yaml` under `companion.surface` (see
  Surfaces in Companion) and run
  `python -m bridge --companion-all companion/sc_razer_all_pages.companionconfig`. The file holds
  fifteen pages (1 on foot, 2 SCM, 3 NAV, 4 turret, 5 salvage, 6 mining, 7 missiles, 8 refuel,
  9 work selector, 10 scan, 11-14 emotes, 15 ground vehicles), the trigger "SC: switch pages
  automatically" and the eight custom variables Companion keeps. Add the Companion module first.
  Import it with Buttons and Triggers on → **Import Preserving Unselected**. Switch on Custom
  Variables only when `--check` says some of those eight are missing: it replaces all your custom
  variables. Note: Buttons replaces *all* existing pages. The connection `scbridge` is reused by name.
- **One page:** `python -m bridge --companion-page <name> <file>` (names: on_foot, scm, nav, turret,
  salvage, mining, missile, refuel, work, scan, emotes1-4, ground). Import → *Destination Page* → link
  `scbridge`.
- **How the buttons work:** all colours, texts and fills are expressions on the button's layers
  (no feedbacks). The red border on a hit and the white border on touch are in the top layer
  "Border". The actions use full URLs to `http://127.0.0.1:8766`, so the connection's base URL does
  not matter.
- **Setting variables:** the module gets them from the bridge as numbers and text, so expressions like
  `$(scb:sc_h2_pct) < 25` work directly. The bridge also still sets custom variables with the same
  name where they exist (`POST /api/custom-variable/<name>/value`), for buttons of your own; one that
  does not exist is only a warning while the module is not connected.
- **Buttons to the game:** add the **Generic HTTP** module with base URL `http://127.0.0.1:8766`.
  A button then gets a POST action to `/key/<action>`, for example `/key/gear`. All actions are in
  `bindings/razer.yaml` (`GET /actions` lists them too).
  - Hold for a set time: `/key/exit?hold_ms=1500`
  - Press and release separately (button down/up): `/key/<action>/down` and `/key/<action>/up`.
    After `max_hold_s` (10 s) the bridge releases a stuck key by itself.
  - PANIC: `/key/panic` holds the decoy key for ~1 s and fires one noise at the same time.
  - Volume: `/audio/up`, `/audio/down`, `/audio/mute` (through `wpctl`).
  - Cockpit panel on the second monitor: `/panel/toggle`, `/panel/hide`, `/panel/show`.
- **Strips:** Surfaces → your Razer → LCD strips as *Fader / slider (legacy)*, with the variables
  `sc_fader_left` and `sc_fader_right`, and turn on **Invert Fader Values**. Without invert the
  driver measures from the top (top 0, bottom 256) and fills top to bottom; with invert the bottom
  is 0 and the top 256 and it fills bottom to top, as the colours and the joystick axes expect. The
  bridge reads them 20 times a second and puts them on the virtual joystick: X = speed limiter,
  Y = laser power (mining), Z = tractor range, RX = beam spacing (salvage). After a page switch the
  right strip does not jump: the new axis follows once you touch the strip again.
  In slider mode the Razer draws no text on the strips, only the fill (in the colour of the top
  square). The value is therefore on a key: `LIM` top left on SPD · G (speed limiter), `PWR` on
  LASER (mining) and `RANGE` on MODULE (salvage).
- **Switching pages automatically:** the bridge sets `sc_page` (see `pages` in `config.yaml`); the
  trigger "SC: switch pages automatically" puts the Razer on that page, but only while
  `sc_auto_page` = 1. The round MODE button turns automatic off (LED blue = manual): the Razer then
  stays where you put it, even when you change state in the game. The AUTO key (on the work, scan
  and missile pages) selects the default operator mode of the master mode you fly in (the bridge
  looks at `sc_master_mode` when pressed: SCM = GUNS, NAV = QUANTUM; on foot or in a turret it sends
  nothing) and turns automatic back on. BACK on the work selector only turns automatic back on.
- **Texts on the Razer** are in English, as in the game (SHLD | HULL, JETTISON, MISSILES, caution
  with the lamp names PWR, WPN, THR, SHLD …). The pages are called ON FOOT, SCM, NAV, TURRET,
  SALVAGE, MINING, MISSILES, REFUEL, WORK, SCAN, EMOTES 1-4 and GROUND.
- **Ground vehicles:** the telemetry has a vehicle type (spaceship, ground vehicle, gravlev bike or
  boat), but Star Citizen 4.x sends no vehicle data at all for ground vehicles: no name, type, speed or
  fuel, only the seat you sit in (a ROC-DS: `GRIN_ROC_DS_Turret_Mining_…`). The bridge therefore knows
  them by the start of that seat name, from the list `ground_vehicles` in `ships.yaml` (ROC, Cyclone,
  Ursa, Mule, CSV-SM, Nox, Dragonfly and the rest; `sc_no_vehicle_data` = 1 then). A vehicle type the
  game does send always counts. A vehicle missing from the list? The bridge log says
  `Seated in <name>, but the game sends no vehicle data`: add that name with a `*` behind it.
  In a ground vehicle, a gravlev bike or a boat (`sc_ground` = 1) the Razer goes to the GROUND
  page (15): power, engines, weapons, headlights, HORN (sounds while you hold it), AUTO BRAKE, doors
  and EXIT, with hull, speed in km/h (`sc_speed_kmh`), fuel and caution on the bottom row. A work
  mode (mining in a ROC, say) still gets its own page, and the mining seat of a ROC-DS goes straight
  to MINING. The horn and auto brake use the game's own keys (Space and C), so they need no
  `bindings.py --apply`. The bridge log names the type with each new vehicle:
  `Ship: GRIN_ROC_DS (vehicle type: ground; from the seat name, the game sends no vehicle data)`.
- **Modes:** the work selector sets `sc_op_mode` (salvage, mining, refuel or scan; missiles are on
  SCM). SCAN is a work mode with its own page (10): ping, scan target (hold), scan angle and radius
  on the right dials, and switches to mining and salvage. The SCAN key on salvage and mining goes
  there too. On a master mode change or when you leave the seat, the bridge sets it back to `none`.
  From 5.0 the bridge takes the mode straight from the game.
- **Emotes:** EMOTES on ON FOOT (and on WORK) goes to four emote pages (11-14) with all 40 emotes
  from the game, 10 per page. `n/4 ▶` and the right dial page through, BACK returns to the page
  that fits the game. Automatic stays on: when you board a ship, the Razer follows again.
- **Flashlight on/off:** the game has only a toggle for the flashlight and does not report whether
  it is on. The bridge counts the FLASHLIGHT presses from the Razer and the panel (`sc_flashlight`,
  green key, lit panel button); it starts at off. Switch the light with the game's own key and the
  count is wrong: press FLASHLIGHT twice to bring it back in step.
- **Helmet on/off:** the game does not report the helmet. Where there is no air the oxygen gives it
  away (with a helmet the suit supplies oxygen, without one it drops); indoors the bridge keeps
  track through the HELMET key. HELMET on ON FOOT is green with the helmet on and red without; it
  flashes when oxygen is low.

## Dashboard (the cockpit panel)

The bridge serves its own dashboard at **http://127.0.0.1:8766/dash/**. Open it in a browser while
the bridge runs. Without the game you can look at it with `python -m bridge --demo --dry-run`.

- **On foot:** the mission tracker on top, health, oxygen (with a light for breathable air), body
  temperature, heart rate, nutrition and hydration, radiation and drugs (each with a light), the
  **gear slots** (see below), and
  buttons for the suit, the mobiGlas and 16 **emotes** (wave, salute, point, cheer, dance, sit …).
  From 5.0 the game runs the emotes itself; before that they need the routes from `bindings.py --apply`.
- **Mission tracker (from 5.0):** the tracked contract with its giver, the current objective in large
  type (places in the game's emphasis are green), "Objective 2 of 4" with a bar per objective, and the
  time left (amber under 5 minutes, red under 1). A new objective lights up for a moment. Without a
  tracked contract it says so, instead of disappearing.
- **Vehicle:** one view for everything you sit in. It adapts to the vehicle type the game reports:
  - in a ship: speed, vertical speed, (radar) altitude, G-force, hydrogen, quantum fuel (from 5.0),
    boost, countermeasures, weapons, the warning lamps and the quantum state, with buttons for
    power, flight, quantum, defense and leaving;
  - in a ground vehicle, a gravlev bike or a boat (`sc_ground` = 1): speed in km/h and m/s, hull
    (from 5.0), fuel, boost and weapons; the parts that only fit a ship (altitude, G-force, quantum,
    countermeasures, gear) step aside and the Drive buttons (horn, auto brake) appear. As long as
    the game sends no data for the vehicle (Star Citizen 4.x: wheeled ground vehicles such as the ROC
    and the MDC; gravlev bikes such as the Dragonfly do send it), every block that would only show
    dashes steps aside, the readouts say so, and the buttons get the room. Shields and hull only
    show in a ground vehicle once the game sends the hull (5.0).
  On a wide screen (wider than 1100 px) the Vehicle view fills the screen height: every column is as
  tall as the screen and scrolls by itself when it holds more (a shadow along the bottom edge then
  shows there is more). The gauges take what their column has left, so the digits grow, and the
  warning lamps grow up to 40 % of the screen. What has no data steps aside: altitude and vertical
  speed in space (then speed and G are left, one above the other) and quantum fuel on LIVE. The top
  bar shows the ship's name as the game writes it ("Mustang Alpha", "C8R Pisces Rescue").
- **Components and weapons:** the weapons by the game's own name ("CF-337 Panther Repeater"), with
  their size (S3), how many sit side by side and their state: ready, "2 of 4 ready", not ready, no
  power, or not in the current weapon group. The **Components** block lists the power plant,
  thrusters, coolers, shields, weapons, quantum drive, radar, life support and gravity, each with
  a light and its state: off, on, caution or fault (from the system's warning lamp), reloading for
  the weapons, the shield level from 5.0 and spooling / ready / in transit for the quantum drive. A
  system the ship has never powered since you boarded (no gravity generator, a buggy without guns)
  stays out of the list. The game does not report which power plant, cooler or quantum drive is
  fitted (not in the telemetry, not in Game.log), so those show by system, not by model.
- **Auto** switches between On foot and Vehicle when you leave or take a seat. Pick a view
  yourself and Auto turns off until you tap it again.
- **Buttons** send the same actions as the Razer (`/key/<action>`), so with the same routes. A
  button lights green ("ON") when the game says something is on. EJECT and PANIC need a second tap
  within 3 seconds.
- **Death recap:** when you go down or die, a card opens over the panel with the most likely cause,
  where it happened, a few numbers and the last moments (see below). **RECAP** in the top bar opens it
  again for 30 minutes.
- **From 5.0** the top strip also shows your location, jurisdiction, armistice zone and CrimeStat,
  and the panel shows the tracked contract, the quantum destination with ETA, shields per face and
  a warning in the top bar when performance is poor: FPS under 25, server FPS under 10, ping over
  200 ms or VRAM over 90 % full, for at least 3 seconds (red when it gets really bad: FPS under 15,
  server FPS under 5, ping over 350 ms, VRAM over 97 %). It goes away after 6 seconds of good values.

Which buttons go where is set in `dashboard.yaml`. After a change, reload the page (F5) or run
`python -m bridge.panel` again for the panel on the second monitor; the bridge does not need a
restart. A button has an `action` (name from `bindings/razer.yaml`) and optionally `label`, `state`
(the variable that lights it), `lit` (values that mean "on"), `confirm: true` and `only: ship` or
`only: ground`. Do not use `on:`, because YAML reads that as `true`.

### Screens

Every device that shows the panel picks a **screen** with the menu at the top (or with
`?screen=<id>` in the address), and keeps that choice. A screen is a set of blocks in columns,
defined under `screens:` in `dashboard.yaml`:

| Screen | Shows |
| --- | --- |
| All in one | in a vehicle: the gauges, fuel and components, then shields and hull, quantum, weapons and mission, then the buttons with the power pips; on foot: the mission, vitals, gear and buttons |
| Instruments | the big numbers, shields and hull, fuel, countermeasures and weapons, components (on foot: also the gear) |
| Components and weapons | the power distribution (pips), the components with their state, fuel, the weapons by name and the warning lamps (on foot: the gear) |
| Buttons | only the buttons, large and spread over the screen |
| Scanning | the scan block (type a scan signature, see what rock it is) next to the gauges and fuel |
| Warnings and mission | the contract, quantum and caution, and the lamps |
| Ship model | a wireframe of the vehicle with its shield faces, next to the shields and numbers (on foot: the gear) |

You can change these or add your own from the blocks `readouts`, `body`, `gear`, `shields`, `fuel`, `arms`,
`systems`, `power`, `pips`, `model`, `lamps`, `facts`, `contract`, `scan` and `switches` (the list is in `dashboard.yaml`).
`shields` draws the four shield faces around the ship with the hull in its middle: the ship's own model
seen from above (the game's or your own, see *Ship model*), else the outline of a ship. Until Star Citizen 5.0
sends the levels it shows the shield system's state (on, off, fault) on every side. `power` is a row of
pips, one per system: lit when it has power, dark when not, amber or red for a caution or fault. The
game reports power per system as on or off, not how many pips each system gets; `pips` keeps an
estimate of those (see *Power pips*). Once a build reports the distribution, the schema report and the
setup window say so, the bridge logs which fields it found, and a field that turns from on/off into a
group of values is logged as a warning instead of giving wrong values.
A screen can lay out a view differently (`foot:` or `vehicle:`, with its own `widths`): All in one
does that on foot, with the mission tracker at the top left. On a narrow screen (a phone) the columns
stack. A button group with `style: keys` shows flat keys with the name on them, like the emotes.

**Arranging a screen in the panel:** the small key with a frame and columns, next to the screen menu,
opens the edit mode (on this PC, and on a tablet or phone that may press buttons; not on a TV or a
view-only screen). An amber bar then shows what you can do:

- drag a block by its handle (mouse or touch), or move it with the arrow keys on the handle;
- **×** on a block takes it off the screen, **+ Add block** under a column puts one back;
- **Add column**, **×** on a column, and the grip between two columns sets their widths;
- the view buttons switch between on foot and in a vehicle: each keeps its own layout, and what
  you see is what is saved;
- a block with options shows them under its name (the power pips: lying or upright);
- **Name**, **New screen**, **Delete screen**, **Back to default** (for a screen of `dashboard.yaml`
  you changed) and **Bring back a screen…** (one you deleted). The panel window on the PC never gets
  typed keys (the game keeps the focus), so tapping the name there opens a keyboard on the screen;
  the key next to the name opens it on any device.

Nothing is pressed while you arrange. **Save** sends the screen to the bridge, which writes it to
`screens.yaml` next to `dashboard.yaml` (not in git; the previous file goes to `backups/screens/`
first) and every device loads it at once. `dashboard.yaml` itself is never written: a screen in
`screens.yaml` with the same id replaces that one, another id is a new screen. When two devices
arrange at the same time, the second to save is told and saves again to keep its own.

**Folding blocks:** every block has a title bar (Instruments, Fuel, Warning lamps, Mission …). Tap it
to fold the block down to that bar, tap again to open it. The other blocks move up. Each device
remembers what you folded, per view (On foot or Vehicle), also after a reload.

### Themes

Pick a look under **Theme** in the top bar (each device keeps its own), set the default for every
device in `dashboard.yaml` (`theme: overhead`), or add `?theme=<name>` to the address for one page.
Every theme covers both views.

| Theme | Look |
|---|---|
| `overhead` | grey overhead panel with engraved letters and the B612 cockpit typeface (the default) |
| `glass` | glass multifunction display: cyan line work, corner marks, keys with a lamp strip; on a wide screen a speed tape, the speed of the last 30 seconds and G against the ship's limit |
| `maker` | follows the maker of the ship you sit in (from the game's own ship name), otherwise overhead |

And one theme per ship maker, each in the spirit of that maker's cockpits. They share five base
shapes and differ in colour, typeface and small touches:

| Theme | Base | Look |
|---|---|---|
| `aegis` | tabbed | navy and steel, cut corners, tabs as headings, the key's top edge shows its state |
| `anvil` | glass | green phosphor glass with line work, like a military display |
| `aopoa` | organic | dark teal and jade, rounded shapes with a soft glow |
| `argo` | panel | safety yellow plates with black lettering, a work vehicle |
| `banu` | organic | warm copper and rust, patchwork plates |
| `cnou` | soft | grey and orange, simple and friendly |
| `crusader` | soft | deep blue with sky-blue accents, light lettering |
| `drake` | rugged | riveted plates, hazard stripes, stencil letters, chunky keys, bulbs |
| `esperia` | organic | violet and lavender, rounded and calm |
| `gatac` | organic | dark brown with amber, rounded shapes |
| `greycat` | panel | grey work panel with a lime edge, square marks, mono digits |
| `kruger` | tabbed | dark blue with sharp cut corners |
| `mirai` | soft | black with magenta, slanted titles |
| `misc` | soft | grey-green with teal, a work ship |
| `origin` | soft | light pearl with gold and thin digits, the luxury look |
| `rsi` | panel | navy with blue and underlined titles |
| `tumbril` | rugged | olive and sand, a land vehicle |
| `vanduul` | tabbed | black and blood red, sharp and hostile |

Green, amber and red mean the same in every theme (on, caution, warning). The fonts are in `dash/`,
so the panel needs no internet. For `maker` the bridge sends `sc_ship_maker`; without the game's
texts it uses the maker code in the ship's class (e.g. `DRAK_Cutlass_Black` → `drake`).

### Tray icon

An icon in the system tray (bottom right, next to the clock) shows the bridge's state at a glance:
the bar in it is green while the telemetry is live, amber while the bridge waits for the game or
cannot reach Companion, and grey when the bridge is not running. A left click hides the panel or
brings it back. The right-click menu shows the state (telemetry, the ship you sit in or on foot,
Companion, channel) and has **Show or hide panel**, **Open panel in browser**, **Settings…** (the setup
window), **Restart bridge** (or **Start bridge**) and **Close this icon**. Its texts follow the panel's
language (`language:` in `dashboard.yaml`; auto = your desktop's language).

It needs Qt for Python, which the bridge itself does not need:

```sh
.venv/bin/pip install PySide6-Essentials
bash systemd/install.sh            # now also starts the icon at login, and right away
```

(Or use the system package, `sudo pacman -S pyside6`: `install.sh` finds it and starts the icon with
`/usr/bin/python3`.) By hand: `.venv/bin/python -m bridge.tray`. A second start does not give a second
icon. On KDE Plasma it goes through Plasma's own tray (StatusNotifierItem); other desktops need a
system tray (on GNOME the AppIndicator extension).

### Languages

The panel speaks English, Dutch (Nederlands), German (Deutsch) and French (Français). Pick one under
**Language** in the top bar (each device keeps its own), set the default for every device in
`dashboard.yaml` (`language: auto`), or add `?lang=<code>` (`en`, `nl`, `de`, `fr`) to the address
for one page. **Auto** follows the language the game runs in once the bridge can tell, and until then
the language of the device. Numbers follow the language too (1,234.5 / 1.234,5 / 1 234,5).

Translated: everything the panel writes itself, the button labels and group titles that come with
the project, and the death recap and collision messages (the bridge sends those as messages, so each
device shows them in its own language; the log and `logs/deaths.jsonl` stay in English). A label or
title you wrote yourself in `dashboard.yaml` stays as you wrote it. Names from the game itself (ships,
weapons, gear, places, mission texts) stay as the game sends them, and the warning lamps keep their
cockpit abbreviations (PWR, THR, SHLD …). The setup page, the pairing page and the Companion buttons
are still in English.

**Adding a language:** copy `dash/lang-en.json` to `dash/lang-<code>.json` and translate the values.
Keep the placeholders as they are: `{name}` is a value, `{name:1}` a number with one decimal,
`{name:3s}` a number with three significant digits, and keys ending in `.one` / `.other` are the
singular and plural. Then add the code to `LANGS` in `bridge/i18n.py` and to `LANGS` and `LOCALE` in
`dash/i18n.js`, and run `pytest tests/test_i18n.py`: it checks that every key is there with the same
placeholders. The German and French texts are a first version; corrections by native speakers are
welcome.

### Gear on foot

The telemetry says nothing about gear, but the game's own log (`Game.log`) writes a line each time an
item goes to a slot of your character. The bridge follows that log and the panel shows what you wear
and carry: helmet, core, arms, legs, undersuit, backpack, what is in your hands, the sidearm and the
weapons on your back, med and oxy pens, grenades, spare magazines and tools. The names come from the
game's texts (`python -m bridge.scdata`), for example "Lamont Corvus Undersuit".

Every slot has a light: green when something is in it, an open ring when it is empty (amber for
pens when only oxy pens are left). The helmet row says where the helmet is: **on your head** (green),
**in your hand** (amber) or **off**, and blinks red with "no air!" when it is not on while there is
no breathable air. On or not comes from `sc_helmet`, in which the bridge combines the log, the HELMET
key and, outside without air, the oxygen; where the helmet is when it is not on comes from the log.
So the panel and the Razer HELMET key always agree.

What the log does not say: an item you put in the backpack or drop, or a med pen you use. A helmet
taken off and put away therefore shows "In your hand" until something else goes into that hand; med
pens, grenades and magazines leave the hand after 15 seconds. A new spawn starts the list over.
The log is checked every 2 seconds. If CIG drops these lines from the log in a patch, the list stays
empty.

### Death recap

*Plugin `blackbox`, with the collisions and the black box below (on by default).*

The game does not say why you die (the telemetry has no cause, and since mid-November 2025 the
game's log no longer writes kills). The bridge keeps the last 90 seconds of what it does see and,
when you go down, picks the most likely cause:

| Where | Causes it can tell |
| --- | --- |
| In a vehicle | ship destroyed (hull to zero or critical, with the hits), crash (a collision just before, or from speed to a standstill without hits), killed in combat (hits in the last 30 s, or the HIT lamp still lit: it can stay lit through many hits); a power plant that went out is mentioned |
| On foot | suffocated (no air without a helmet, or the suit out of oxygen), radiation poisoning, drug overdose, hypothermia, heatstroke, dehydration, starvation, sudden heavy damage (a fall, an explosion or gunfire), health that ran out over time |

It sees you go down from your health reaching 0, from the game's "Incapacitated" notice in
`Game.log` and from the death events when the game sends them. The card shows "You went down"
first; a respawn (your loadout in `Game.log` again) turns it into "You died ... Respawned at ...", and
health coming back without one into "Revived". When the data shows nothing that explains it, it says
so instead of guessing. Every recap is also written to `logs/deaths.jsonl`.

### Collisions and the black box

The game does not report collisions either, but they show in the telemetry. Tuned on real crashes
(03-12-2026): a collision is a **spike that stands alone**. The speed drops in one frame while the
frames before and after brake far less (into a hangar wall 133 → 19 m/s, into an object in space
990 → 247 m/s), or the G meter jumps for one frame (2754 G on that space crash). The ship's own
braking is a smooth curve instead: switching from NAV to SCM at 794 m/s braked up to 552 m/s² and
showed 58 G, but every frame about as hard as the one before. Spacebrake stays under 140 m/s², and
speed gained (boost) never counts. From 5.0 shields or hull dropping while the HIT lamp stays off
lowers the bar. Quantum travel, a change of seat or vehicle and gaps in the stream are left out. A
collision shows on the panel (a short message and the red border), goes into the log and into the
death recap ("Crash: 133 → 5 m/s"), as a bump (under 10 m/s lost), a collision (10-40 m/s) or a
crash (more).

The **black box** keeps the last minute of raw telemetry in memory. On a collision, on a near miss
("maybe-collision": a spike that did not stand alone, or a G reading well above the ship's limit; at
most one per 10 seconds), and when you go down or die, it saves the 45 seconds before and the 10
seconds after to `logs/blackbox/` (the newest 200 are kept). The setup window lists the latest ones
and has **Save the last minute** for anything it missed. The files can be played back with
`python -m bridge --replay "logs/blackbox/<file>.jsonl.gz" --dry-run`. A crash it missed or a false
alarm: keep that file, it is what the thresholds in `bridge/plugins/blackbox/collision.py` are tuned with.

### Power pips

The `pips` block (on the screen *Components and weapons*) shows how the ship divides its power. The
strip at the top is the power plant, one cell per segment, coloured by the system that takes it, with
the count used of made. Below it, per system its pips; a mark under a cell is the least it needs.
Weapons, engines (thrusters) and shields have keys: `+` and `−` move one pip, `MAX` and `MIN` all the
way, `RESET` puts all three back. These are the game's own Power Triangle keys (F5, F6, F7: tap for
one more, Alt+tap for one less, hold for max or min; F8 resets), so nothing has to be bound; they are
also actions for Companion and the Razer (`pwr_wpn_up` … `pwr_shd_min`, `pwr_reset`). Coolers, radar,
life support, the quantum drive (in NAV) and mining or salvage tools take a fixed share. A system the
telemetry reports without power is drawn as an outline and does not count.

How many segments the power plant makes and what each system can take comes from the game's own data
(`python -m bridge.scdata` writes it to `cache/sc/power.json`). Where the pips are is an **estimate**:
the telemetry does not report it, not on LIVE and not in the 5.0 PTU. The bridge starts them where the
game starts them when you board (from the game's data: on LIVE each pool at half, in the 5.0 PTU at a
fifth; when that is more than the plant makes, the system with the most to spare gives first) and
counts the pips it sends itself. What you change another way, in the game's power screen or with your
own keys, it does not see: `RESET` (or F8 in the game) makes it right again. If a ship starts
differently in the game than the estimate, write its start in `power.yaml` in the project folder (as the
game's power screen shows it right after boarding; not in git):

```yaml
GAMA_Hyun: {weapons: 2, engines: 2, shields: 6}    # a class, or its start for all variants
```

Once the telemetry reports the pips, the schema report says so (see *Screens* above) and
the block can show the real ones.

### Ship model

The wireframe is seen from behind, so left is left as from the pilot's seat. The shield ring has four
faces coloured by strength (green, amber below 40 %, red below 15 %) and flashes on a hit; the hull
lines turn amber or red with the hull state and flash on a hull hit. Drag to turn it, double-tap to
go back.

With the game's own model the drawing also shows what the ship does:

| | |
|---|---|
| SCM | the ship in the panel's white, with the shield ring |
| NAV | the ship in blue with a soft glow, no shield ring (the shields are off in NAV) |
| Quantum | while the drive spools the glow pulses; in the jump it glows more and streaks go by |
| Landing gear | out: drawn; in: gone (legs that stay outside the hull stay, faint); moving: blinking |
| VTOL | the VTOL thrusters light up green, with a little exhaust downwards (a ship without VTOL thrusters of its own: its main thrusters) |
| Boost | the main thrusters glow orange with an exhaust |

Small flags in the corner name the mode and say *Decoupled*, *Cruise*, *Boost*, *VTOL* and *Gear*.
The colours of NAV and boost are `--nav` and `--boost` in `dash/dash.css`.

The shape is the game's own model of the ship, the one its holograms are made of: after
`python -m bridge.scdata` the bridge reads it from your `Data.p4k` when you take a seat (the lightest
version that still has the shape, see `bridge/scgeom.py`) and keeps the lines in `cache/models/`.
Thrusters, guns, turrets, missile racks, pods and landing gear are items of their own in the game:
the bridge puts the ones of the ship's standard loadout on their hardpoints (not what you fitted
yourself; that is not in the telemetry). Small details the lighter version leaves out (steps,
handles, gear doors) stay out.
After a patch the files move: until you run `python -m bridge.scdata` again the panel draws a generic
shape for the kind of vehicle, as it does without `vehicles.json`. Reading the models needs zstd, as
`scdata` does (Python 3.14 or the `zstandard` package, which the installer adds).

An STL or OBJ of your own (for example the one you 3D-print) in `models/`, named after the ship's class
(`AEGS_Vulture.stl`), comes first: see `models/README.md`. Nothing from the game is shipped with this
project: the models are read from your own game files and stay on your machine.

### On a tablet, phone, TV or another computer

The panel can also run on other screens in your home network: a tablet or phone, a smart TV, or
another computer (a laptop, a Raspberry Pi next to the cockpit). This is **off** by default; then
everything stays on 127.0.0.1. It is the plugin `remote`, which keeps its switch `remote.enabled`.

1. Open the setup window, go to **Other screens** and click **Switch on**. The bridge restarts and
   opens a second, separate port (8768) that only offers the panel. The window shows its address,
   like `http://192.168.1.23:8768`.
2. On the other screen, open that address in its browser. It shows a 4-digit code and asks the PC
   for permission.
3. The request appears in the setup window (and the tray icon shows a message; click it). Check that
   the code is the same and choose **Allow, view only** or **Allow with buttons**. The screen opens
   the panel by itself and keeps a key for a year.

Per device the setup window says whether it may press buttons; **Allow buttons** / **View only**
changes that at any time, **Remove** locks a device out at once. A view-only screen shows no buttons
and no screens that only have buttons, and the bridge refuses a key from it. A TV starts as view only.
**Pair with a code** is the other way round: the window shows a 6-digit code to type on the device
(choose **Type a code instead** there). If a firewall is on (ufw or firewalld), the setup window shows
the one command that lets your home network reach the port.

**A smart TV.** Use its own browser (Samsung Internet, the LG browser, or a browser app on Android TV,
Google TV or Fire TV) and save the address as a bookmark or start page. The panel knows a TV by its
browser: bigger letters, a margin for TVs that cut off the edges, **◀ ▶** to change screens and
**Cycle** to show the screens in turn (every 20 s; `?cycle=30` in the address for another pace). With
the remote: left and right (or channel up and down) change the screen, 1–9 pick one, 0 switches
between on foot, vehicle and automatic, up and down scroll, the red button turns cycling on or off.
The pointer hides while it is not moved. `?tv=1` or `?tv=0` in the address forces it on or off. The
panel needs a browser of about 2020 or newer (Chromium 69): Samsung and LG TVs from 2020 on. An older
TV gets the tablet screens below instead. On older TV browsers the themes stay off and the panel keeps
its own look. Turn off the TV's automatic standby if it should stay on.

**An old tablet or phone** (an iPad 2 on iOS 9, a tablet with Android 4): its browser cannot run the
panel, so after pairing it gets the **tablet screens**: big numbers and big buttons with their lamps,
nothing heavy, in plain ES5 for Safari 9 (`dash/lite.html`, `lite.js`, `lite.css`). That happens by
itself; any other device opens them at `/dash/lite.html`. They live in `dashboard.yaml` under
`tablets:`: four to start with (Flight, Ship, On foot, Emotes), each a list of rows of readouts
(`speed`, `shields`, `hull`, `h2`, `health` …) and buttons (`group: vehicle/Flight`, a whole `view`,
or `buttons` of your own). Without EventSource (Android 4's own browser) the page asks for the values
once a second (`/dash/state`). Buttons follow the device's permission, as on the panel.

- iPad: open `http://<pc>:8768` in Safari, then **Share > Add to Home Screen** for full screen without
  the address bar. A home-screen app keeps its own cookies, so pair from that app (it opens on the
  pairing page). Settings > Display & Brightness > **Auto-Lock: Never** keeps the screen on;
  **Guided Access** (Settings > General > Accessibility) keeps it on this page.
- Android tablet: keep the screen on while charging (Developer options > **Stay awake**). With a
  newer Android and browser on it, it runs the full panel instead; `/dash/lite.html` stays there for
  the tablet screens.

**Another computer.** The pairing page on a computer also offers a starter for Windows, Mac and Linux.
It opens the panel full screen in a browser profile of its own (Chrome, Edge, Brave, Chromium or
Vivaldi; on Linux also Firefox), so the browser you use yourself stays as it is; the first time it
asks for permission like any other screen.

- Windows: double-click `sc-cockpit-panel.cmd`. F11 leaves full screen, Alt+F4 closes. To start it at
  login: Win+R, `shell:startup`, and put a copy of the file there.
- Mac: `bash ~/Downloads/sc-cockpit-panel.command` in Terminal.
- Linux: `bash ~/Downloads/sc-cockpit-panel.sh`; `--window` for a window instead of full screen,
  `--install` for the application menu, `--remove` to take that away again.
- Raspberry Pi or another fixed screen: `bash ~/Downloads/sc-cockpit-panel.sh --autostart`. It then
  opens at every login (XDG autostart, plus labwc or Wayfire on Raspberry Pi OS). Turn off screen
  blanking: `sudo raspi-config`, Display Options, Screen Blanking.

The starter holds the PC's address and nothing else. Give the gaming PC a fixed address in your router,
or a starter (and a TV bookmark) stops working when the address changes.

How it is guarded: only addresses from the home network, a key per device (stored as a hash in
`cache/remote.json`), at most 5 waiting requests (one per address, 5 minutes each), a typed code that
works for 5 minutes and 5 tries, buttons only from the panel's own page, only for actions that are on
the panel and only from a device that may press buttons, and nothing else of the bridge on that port.
It is plain HTTP, meant for your own home network, not for the internet.

Keys from another screen go to the game like keys from the panel on the PC: through the virtual
joystick, or through the keyboard with Star Citizen made the active window first.

### On a second monitor

*Showing the windows with the game and `POST /panel/toggle` are the plugin `panelwin` (on by default); the tool `python -m bridge.panel` below works also without it.*

Keys go to the window that has focus. In a normal browser the dashboard takes focus as soon as you
click it, and then the key never reaches the game. So open it like this:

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
in the application menu too. A fixed monitor goes in `config.yaml` as `panel: {screen: DP-2}`.

**Several monitors:** in the setup window, under **Cockpit panel > Monitors**, choose per monitor
which screen from `dashboard.yaml` it shows (or "No panel"). That goes into `config.yaml` as
`panel: {windows: "DP-2=instruments, HDMI-A-1=ship"}`, and every monitor in it gets its own panel
window (own browser profile and window class, `sc-panel-dp-2`, with its own KWin rule). Hide and show
work on all of them at once. KDE Plasma, Hyprland, Sway and Windows put each window on its
monitor; on GNOME and other desktops each window opens where the desktop puts it.

**With the game:** in the same section, **With the game** shows the panel windows by itself when
Star Citizen starts (`panel: {with_game: show}`), and if you like hides them again when it stops
(`show_hide`). The bridge looks every 3 seconds whether `StarCitizen.exe` runs (the RSI Launcher alone
does not count). A panel window the bridge opens gets a
systemd scope of its own (`systemd-run --scope`), so the browser does not count against the
bridge's memory limit and stays open when the bridge restarts.

**Touchscreens:** the same list (and `--list`, or `python -m bridge.displays`) shows per monitor
whether it has a touchscreen, and which one. That only looks; linking a touchscreen to its monitor is
the desktop's job: KDE knows it per device (System Settings > Touchscreen), Hyprland from
`input:touchdevice:output`, Windows by itself. Sway does not report it; a touchscreen whose name
contains the monitor's model name is then shown as "probably" that monitor. One that belongs to no
monitor is listed separately, with where to link it.

**Hiding and showing:** the panel stays out of the taskbar, so it has its own ways back:

- the **Cockpit panel** plate in the setup window (Show, Hide);
- a keyboard shortcut: in the system settings under Shortcuts, add the menu entry
  "SC Cockpit Relay: show or hide panel" and give it a key;
- a Companion button with an HTTP POST to `http://127.0.0.1:8766/panel/toggle` (or `/panel/hide`,
  `/panel/show`).

Hiding closes the panel windows and showing opens them again, which takes a second or two. KWin
cannot minimise them: it only minimises a window that may take the focus, and the panel's rule says
it never may. Closing works on every desktop and gives the memory back while you play. (On Windows
the window is hidden and shown as it is.) On Hyprland and Sway a panel window can take the focus when
you click it; the bridge then gives the game the focus back before a key goes out.
Other screens cannot hide the PC panel: the home-network port only passes buttons.

The panel is a separate Firefox (own profile in `cache/panel-browser`, kiosk mode, as an X11
window) with the window class `sc-panel`. A KWin rule (`~/.config/kwinrulesrc`, group `sc-panel`)
makes sure that window never gets focus, stays out of the taskbar and Alt+Tab, and fills the chosen
monitor. Clicking works, but Star Citizen keeps the focus. Without Firefox the script uses Chromium
or Chrome.

- **Mouse:** while you fly, the game holds on to the mouse. You can only reach the panel when the
  game lets go of it (mobiGlas, menus, interaction mode), or after Alt+Tab. For buttons during flight
  the Razer stays handier.
- **Keys and focus:** buttons that go through the virtual joystick reach the game whatever window
  is active. Buttons that go through the virtual keyboard (mobiGlas = F1, the emote wheel, …) go to
  the active window. So before such a key from the panel goes out, the bridge asks KWin to make
  Star Citizen the active window again (a tiny KWin script, loaded and unloaded through D-Bus). Turn
  that off with `keys: {refocus_game: false}`. The log says per press whether it came from the panel
  or from Companion.
- **Updating:** the panel cannot get an F5, but it reloads itself when the files in `dash/` have
  changed and the bridge restarts.

The dashboard listens on 127.0.0.1 (the home-network port only when you switch it on, see above).
Buttons are only accepted from its own page: other websites get 403, and the page may not be put in
a frame by another site.

## PTU and 5.0

The bridge works per channel (`channel` in `config.yaml`). For a channel other than LIVE it looks
for its own files and falls back to the LIVE ones if they are not there (yet):

| What | LIVE | PTU |
| --- | --- | --- |
| schema | `sc.desc` | `sc-PTU.desc` |
| Razer routes | `bindings/razer_routes.yaml` | `bindings/razer_routes-PTU.yaml` |
| default profile, ship models | `cache/sc` | `cache/sc-PTU` |

`python -m bridge.scdata --game-dir <folder>/PTU` fills `cache/sc-PTU` (a game folder named after a
channel goes in that channel's cache, whatever `config.yaml` says).

From 5.0 the telemetry adds, among other things: shields (per face) and hull, master mode and
quantum state from the game, quantum destination, distance and ETA, your location and
jurisdiction, armistice and CrimeStat, the tracked contract, and FPS, ping, server FPS and VRAM (those
last ones only with Game Telemetry Debug Info on). Every call carries the passphrase (see *Turn on the
game's telemetry*), read from the game's profile; 4.x has none and gets nothing extra.

**Actions through the game:** if the schema has `TriggerGameAction`, the bridge asks on connect
which actions the game can run itself (`ListTriggerableActions`). A tap on the Razer or the panel
then goes straight to the game: no key, no joystick button, no focus needed. If an action is not in
that list or the game refuses it, it goes through the keyboard or js3 as before. The log says
"Actions through the game: N" on connect and "The game refuses …" when it falls back. Turn it off
with `game_actions: {enabled: false}` in `config.yaml`. Press-and-hold (`/key/<action>/down` and
`/up`) always goes through the keyboard or js3.

## What LIVE 4.10 does and does not send

- **Sent** (from recordings of 27-11-2026): power, warning lamps, gear/VTOL, lights, boost, H2,
  G-force, IFCS, countermeasures and weapons, plus the vital signs on foot.
- **Derived:** `sc_master_mode` (NAV when the qdrv lamp is on and the shields have no power),
  `sc_qt_phase` (the jump itself is recognised, spooling is estimated) and `sc_weapons_low` (the
  wpn lamp is MINOR while the weapons are empty or reloading).
- **Not sent:** shields, hull, quantum fuel and the real quantum state. Their fields are already in
  `fields.yaml` and start working once the schema has them. Until then `sc_has_shields` and
  `sc_has_hull` are 0 and `sc_qt_fuel_pct` stays empty.
- **Hits:** on LIVE only through the `hit` lamp. Every hit goes in the log.

## Design notes

- **Lamp debounce:** a warning lamp only counts after it has been on for 0.5 s
  (`lamp_debounce_s`). `shld` and `thr` flash to fault for 0.1-0.4 s during power-up; without this
  delay MASTER CAUTION would flash on every power change.
- **Power-up:** "no alarm until the shields are normal" also applies when the shields are off
  (NAV); otherwise boarding in NAV gave 10 s of silence.
- **Extra variables** for simpler buttons: `sc_page`, `sc_caution_level`, `sc_caution_flashing`,
  `sc_cm_decoy_low` / `sc_cm_noise_low`, `sc_gear_warn`, `sc_booting`, `sc_has_shields`,
  `sc_has_hull`, `sc_has_doors`, `sc_ship_profile`, `sc_ship_label` (the ship's name from the game's
  own texts, e.g. "Mustang Alpha"; needs `global.ini` from `python -m bridge.scdata`, otherwise the class
  without its maker) and `sc_ship_maker` (the maker as a theme name, e.g. `drake`; empty when you are
  not in a vehicle).
- **`sc_wpn1`-`sc_wpn8`:** -1 means "no weapon in this slot" (square hidden). Per slot also
  `sc_wpnN_name` (the game's name, e.g. "Yeng'tu Repeater"; needs `global.ini`, otherwise the class
  made readable), `sc_wpnN_size` (3 for S3) and `sc_wpnN_group` (1 = in the current weapon group).
  With more than eight weapons slot 8 stands for the rest.
- **System power:** besides `sc_pwr_main`, `_engines`, `_weapons`, `_shields`, `_emitters` and
  `_coolers` also `sc_pwr_life` (life support), `sc_pwr_sensors` (radar) and `sc_pwr_gravity`.
- **`sc_in_turret`:** 1 for a turret block or the gunner role (LIVE does not send the turret block).
- **Keys and joystick buttons:** there are too few safe key combinations for all actions (with the
  dials there are 89). The most important ones go through the keyboard (RCtrl + numpad and so on);
  the rest go to buttons of the virtual joystick, which never clash with your keyboard or the
  desktop. Combinations the desktop uses itself (Ctrl+Alt+F1-F12, Ctrl+F1-F4, Ctrl+Alt+Del/L/Esc)
  are refused.

## Start automatically

```sh
bash systemd/install.sh          # bridge as a user service + Companion in autostart + panel and setup in the menu
bash systemd/install.sh --off    # undo
journalctl --user -u sc-bridge -f
```

The setup window has buttons for all of this. `install.sh` installs the bridge as a user service (`~/.config/systemd/user/sc-bridge.service`, from
the template `systemd/sc-bridge.service`) and starts it right away; Companion goes into
`~/.config/autostart` (if it is not there yet; set `COMPANION=/path/to/companion-launcher` if it is
not in `~/apps/companion`). If a bridge you started by hand is still running, the script stops with
a message first. Restart after a change: `systemctl --user restart sc-bridge`. Stop:
`systemctl --user stop sc-bridge`.

The service creates the virtual joystick at login, so before Star Citizen starts. That keeps the
`js` numbering of your sticks stable. After the first time, check in the game that your sticks still
have the same `js` numbers.

## Troubleshooting

- **`sc_connected` stays 0:** look at the setup window or run `--check`: both read `user.cfg` and
  `Game.log`. If `Game.log` says `No services configured`, that game build starts no telemetry
  service (see [Turn on the game's telemetry](#turn-on-the-games-telemetry)); play a channel that does,
  or wait for the next build. Otherwise: is port 2942 listening (`ss -ltn | grep 2942`)? With the
  LUG helper, also look at the GRPC lines in your launch script (`collect_info.sh` lists them).
- **"Variable does not exist in Companion":** create it (import the variables); the bridge tries
  again every 30 s.
- **The game does not see the virtual joystick:** Wine sees uinput devices only through SDL or the
  evdev backend of winebus, because they have no hidraw. First check with `evtest` that "SC Bridge"
  exists, then look in the game for an extra joystick.
- **Keys do not arrive:** try one action with `curl -X POST http://127.0.0.1:8766/key/gear` while
  the game has focus. Do not use RAlt: with a layout like US-International that is AltGr. Keep
  NumLock on, because the keys use the numpad.
- **A strip runs the wrong way:** put the axis in `joystick.invert` in `config.yaml`.
- **"Failed to connect to user scope bus … `$XDG_RUNTIME_DIR` not defined":** `systemctl --user` was
  run outside your desktop session: with `sudo`, through `su` or `ssh`, or from a window that was
  started that way. Run `install.sh` and the setup window as your own user, without `sudo`, from
  your desktop (the application menu or a terminal there). The installer and the setup window now
  find your user session by themselves when it runs (`/run/user/<uid>`), and say so when there is
  none. Without a desktop login, `loginctl enable-linger $USER` keeps a user session.
- **System info for a bug report:** `bash collect_info.sh` writes `system-info.md` (read-only).
- **Something stopped working:** `bash diagnose.sh` writes `diagnose.txt` (read-only, sends no keys):
  the user session, the service, the processes, the ports, what the bridge, the setup window and
  Companion answer, and the last lines of the bridge log.

## Files

| File | Contents |
| --- | --- |
| `bridge/` | the core (telemetry, schema, mapper, engine, hitdetect, quantum, ships, shippower, passphrase, joystick, keyboard, windows, gameactions, focus, api, main), libraries the plugins and tools share (dash, screens, models, scgeom, signatures, gamefiles, loadout, keybinds, stickwatch, datacore, i18n, weapons, system, config) and the tools (setup, tray, panel, displays, scdata, demo, simulate) |
| `bridge/plugins/` | everything but the core, each on or off (`docs/plugins.md`): `dash/` (the panel's endpoints), `companion/` (client, module, variables, pages), `scan/`, `gamelog/`, `blackbox/` (black box, recap, collisions), `remote/` (server, starters), `panelwin/`, `keybinds/`, `sticks/`, `audio/` |
| `config.example.yaml` | template for `config.yaml`: channel, ports, thresholds, page numbers |
| `fields.yaml` | field paths from the telemetry to variables |
| `ships.yaml` | modes and modules per ship; ground vehicles by their seat name |
| `companion-module/` | the Companion module (`sc-cockpit-relay-1.0.0.tgz` to import; source in `src/`) |
| `bindings/razer.yaml` | actions for `/key/<action>`: key combination or joystick button |
| `bindings/sticks.yaml` | wanted stick bindings (the author's setup) |
| `dashboard.yaml` | screens and buttons of the dashboard |
| `screens.yaml` | screens arranged in the panel itself (made by the bridge, not in git; `bridge/screens.py`) |
| `dash/` | the dashboard, the ship model, the pairing page, the setup window, the keybinds window and the tablet screens for old tablets (HTML, CSS, JavaScript, fonts, texts; `compat.js` sends browsers that are too old to `lite.html`); every block is a module: `mod-<name>.js` and its `.css`, the registry `modules.js`, the shared kit `panel.js` |
| `docs/` | plans for the project (`modules.md`: blocks as modules you arrange yourself; `plugins.md`: optional parts as plugins) |
| `models/` | your own vehicle models for the wireframe, before the game's own (see `models/README.md`; the models stay out of git) |
| `capture.py` | record the telemetry stream to JSONL |
| `bindings.py` | update `actionmaps.xml` (show first, `--apply` to write) |
| `backups/` | snapshots of `actionmaps.xml` from the keybinds window and the bridge (not in git) |
| `collect_info.sh` | collect system info into `system-info.md` |
| `diagnose.sh` | collect the running state into `diagnose.txt` |
| `install.sh`, `install.ps1` | install or update on Linux and on Windows (uv, `.venv`, start at login) |
| `windows/` | the Windows setup program: `get.ps1` (download the newest version, run `install.ps1`), `uninstall.ps1` (what *Settings*, *Apps* runs) and `setup.nsi` (makes `SC-Cockpit-Relay-Setup.exe` of them; GitHub Actions builds and tests it) |
| `systemd/` | the Linux user service template and its `install.sh` |
| `TESTING-WINDOWS.md` | the checklist for the first test on a real Windows PC |
| `.github/workflows/tests.yml` | the tests on Linux and Windows for every push (GitHub Actions) |
| `.github/workflows/windows-setup.yml` | builds the Windows setup program, tries it on Windows (install, update, uninstall) and puts it on the release `windows-setup` |
| `tests/` | unit tests and a replay of a recorded flight (`tests/data/recording_hyun.jsonl.gz`) |

Made on your machine and not in git: `config.yaml`, `sc.desc` / `sc-<CHANNEL>.desc`,
`bindings/razer_routes*.yaml`, the `*.companionconfig` exports, the models in `models/`, `cache/`
(including `cache/remote.json` with the paired devices), `backups/` and `logs/`.

## Credits

- Thanks to SC Telemetry Deck and the other community tools that explored the game's gRPC
  telemetry first. No code or design from other projects is included.
- Typeface: [B612](https://github.com/polarsys/b612) by Airbus / Intactile Design, made for
  cockpit displays (SIL Open Font License 1.1, see `dash/OFL-B612.txt`).
- Theme typefaces, all SIL Open Font License 1.1: IBM Plex Mono and IBM Plex Sans Condensed by IBM
  (`dash/OFL-IBM-Plex-*.txt`), Big Shoulders and Big Shoulders Stencil by The Big Shoulders Project
  Authors (`dash/OFL-Big-Shoulders.txt`), Saira Semi Condensed by The Saira Project Authors
  (`dash/OFL-Saira.txt`), Jost by The Jost Project Authors (`dash/OFL-Jost.txt`), Exo 2 by The Exo 2
  Project Authors (`dash/OFL-Exo-2.txt`).
- The ship-maker themes are a nod to those makers' cockpits, drawn from scratch with no game art;
  Star Citizen and its ship makers belong to Cloud Imperium Games.

## Licence

MIT, see [LICENSE](LICENSE). The font files in `dash/` keep their own licence (OFL 1.1).
