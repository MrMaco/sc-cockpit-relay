# SC Cockpit Relay

Star Citizen's telemetry on your desk, on Linux and Windows. A bridge that reads what the game reports
about your ship and your character, and presses keys in the game for a Razer Stream Controller, a
panel on a second screen or anything else that can send a request.

The bridge reads the game's telemetry stream (gRPC on `127.0.0.1:2942`) and works out from it what a
cockpit needs: speed, fuel, shields and hull, the warning lamps, the master mode, hits, the quantum
jump, the vehicle you sit in. Buttons go back to the game through a virtual keyboard and a virtual
joystick, or, from Star Citizen 5.0, straight through the game's own `TriggerGameAction` call, and
the bridge shows it all on its own cockpit panel, made to sit on a second monitor. That is the
**core**. Everything you build on it is a **plugin**: Bitfocus Companion, the death recap, the ship's
3D model and the rest. 23 come with the project and 15 of them are on from the start, so after
the install everything works.

> **Unofficial fan project.** Not affiliated with or endorsed by Cloud Imperium Games.
> Star Citizen® is a trademark of Cloud Imperium Rights LLC. The game's telemetry schema and
> default key profile are not included in this repository: you extract them from your own
> installation.

## Screenshots

Taken with `--demo` (made-up telemetry: a Gatac Hyūn at Hurston) and example data: no real player,
fleet or inventory. The setup window shows an example game folder.

<table>
<tr>
<td width="50%"><img src="docs/screenshots/01-panel-ship.png" alt="The cockpit panel in a ship: instruments, shields and hull, components and buttons"><br>The cockpit panel in a ship</td>
<td width="50%"><img src="docs/screenshots/02-panel-on-foot.png" alt="The cockpit panel on foot: mission, vitals, gear and buttons"><br>The same panel on foot</td>
</tr>
<tr>
<td><img src="docs/screenshots/04-setup-window.png" alt="The setup window: bridge, game and telemetry at a glance, the core and the plugins"><br>The setup window</td>
<td><img src="docs/screenshots/05-crafting.png" alt="The crafting window: what you can make with what is in your inventory"><br>Crafting: what you can make with your inventory</td>
</tr>
<tr>
<td><img src="docs/screenshots/06-inventory.png" alt="The inventory page: materials and items per lot, with quality and place"><br>Your inventory</td>
<td><img src="docs/screenshots/07-fleet.png" alt="The fleet page: ships by how you have them, with the loaners of your pledges"><br>Your fleet, with the loaners of your pledges</td>
</tr>
<tr>
<td><img src="docs/screenshots/08-missions.png" alt="The missions window: which missions give a blueprint, where and from what standing"><br>Missions: which ones give a blueprint</td>
<td align="center"><img src="docs/screenshots/03-panel-phone.png" width="200" alt="The cockpit panel on a phone"><br>The panel on a phone</td>
</tr>
</table>

### Panel themes

Every theme of the panel (Theme in its top bar) at the same moment of `--demo`, taken on 01-01-2027. What
each one is, and which ones follow the ship you sit in: [the themes](dash/README.md#themes).

<img src="docs/screenshots/09-themes.png" alt="All 24 panel themes side by side, each with its name: the overhead panel, the glass MFD and one or more per ship maker, among them Roberts Space Industries (classic), Mirai (classic), Origin Jumpworks (2026) and Drake Interplanetary (classic)">

## How it is put together

### The core

- **The telemetry:** the bridge reads the game's stream (or a recording with `--replay`, or fake data
  with `--demo`), turns its fields into values (`fields.yaml`) and works out what the game does not
  say directly (see [What the bridge works out](#what-the-bridge-works-out)). Start it before the
  game: it waits for the game by itself and connects again after a restart or a patch.
- **Pressing keys:** every action in `bindings/razer.yaml` goes to the game through the game itself
  (5.0), a button or axis of the virtual joystick "SC Bridge", or a key of the virtual keyboard, with
  Star Citizen made the active window first (see [Pressing keys](#pressing-keys)).
- **The panel** at `http://127.0.0.1:8766/dash/`: the live values, warning lamps and buttons in a
  browser, with screens you arrange in the panel itself (see [The panel](#the-panel)).
- **The local endpoints** on `127.0.0.1:8766`: `/key/<action>` to press, `/status`, `/actions` and
  the panel's `/dash/`. The plugins add their own next to them.

The core runs with every plugin off: it then reads the telemetry, shows it on the panel and presses
keys for the panel and for whatever else sends `/key/<action>`.

### The plugins

| Plugin | What it does | On from the start | Tried in 5.0 | Its block on the panel |
| --- | --- | --- | --- | --- |
| [Bitfocus Companion](bridge/plugins/links/companion/README.md) (`companion`) | the values to Companion and the Razer Stream Controller, the touch strips and work mode back, the fifteen Razer pages | yes | yes (24-12-2026) | |
| [The game's log](bridge/plugins/sources/gamelog/README.md) (`gamelog`) | your gear and helmet from `Game.log`, respawns and notifications, why the telemetry does not come | yes | yes (24-12-2026) | gear |
| [Black box and recap](bridge/plugins/processors/blackbox/README.md) (`blackbox`) | the death recap, collisions, the last minute of telemetry saved | yes | yes (24-12-2026) | the recap card |
| [Ship models](bridge/plugins/processors/models/README.md) (`models`) | the ship's own 3D shape, from your game files or a model of your own | yes | yes (24-12-2026) | model |
| [Scan signatures](bridge/plugins/processors/scan/README.md) (`scan`) | which rock is the number your scanner shows | yes | yes (24-12-2026) | scan |
| [Compass](bridge/plugins/processors/compass/README.md) (`compass`) | the heading as a tape like the HUD's | yes | yes (24-12-2026) | compass |
| [More readouts](bridge/plugins/processors/details/README.md) (`details`) | the rest of the telemetry on the panel: flight assists, the quantum drive, the surroundings, HUD and weapon settings, performance | yes | yes (24-12-2026) | assists, quantum, surroundings, settings, perf |
| [Body status](bridge/plugins/processors/figure/README.md) (`figure`) | on foot: a figure lit by the gear you wear, its outline in the colour of your health, with oxygen, temperature, radiation and intoxication | yes | not yet | figure |
| [Party](bridge/plugins/processors/party/README.md) (`party`) | whether you are in a party in the game, how many are in it and whether you lead it, from `Game.log` (no names) | yes | yes (24-12-2026) | party |
| [Missions and blueprints](bridge/plugins/processors/missions/README.md) (`missions`) | what missions pay and the blueprints you have (the missions window), and what the contract you took can still give you | yes | yes (24-12-2026) | missions |
| [Crafting helper](bridge/plugins/processors/crafting/README.md) (`crafting`) | every recipe and a shopping list with the quality to look for per slot (the crafting window), and the blueprint you tap in the missions search in full | yes | yes (24-12-2026) | blueprint |
| [Inventory](bridge/plugins/processors/stock/README.md) (`stock`) | what you hold, filled in by you (the inventory page), so the crafting window shows what you can make with it | yes | not yet | |
| [Wikelo collector](bridge/plugins/processors/wikelo/README.md) (`wikelo`) | Wikelo's collection contracts from your game files: what each asks and gives and the rank it needs, a tracker and one shopping list against what you hold (the Wikelo page) | yes | not yet | |
| [Fleet](bridge/plugins/processors/fleet/README.md) (`fleet`) | your ships sorted into pledged, loaner and bought or earned in the game, to see what a wipe keeps (the fleet page) | **no** | yes (24-12-2026) | |
| [Panel windows on this PC](bridge/plugins/tools/panelwin/README.md) (`panelwin`) | shows the panel windows with the game, `/panel/toggle` for a button | yes | yes (24-12-2026) | |
| [Panel on other screens](bridge/plugins/links/remote/README.md) (`remote`) | the panel on a tablet, phone, TV or another computer in your home network | **no** | yes (21-12-2026) | |
| [Key binding backups](bridge/plugins/tools/keybinds/README.md) (`keybinds`) | a copy of your key bindings after every change | yes | not yet | |
| [Stick mode buttons](bridge/plugins/sources/sticks/README.md) (`sticks`) | the mode buttons on your joysticks set the work mode | **no** | no use from 5.0 | |
| [Your org](bridge/plugins/sources/org/README.md) (`org`) | your org and rank as you fill them in, for the panel and Companion | **no** | not yet | |
| [HangarXPLOR import](bridge/plugins/sources/hangarxplor/README.md) (`hangarxplor`) | your pledged ships from a HangarXPLOR export, imported on the fleet page | **no** | works; does not depend on the game (17-12-2026) | |
| [RSI loaner list](bridge/plugins/sources/loaners/README.md) (`loaners`) | RSI's loaner list for the fleet page, asked only when you press its button | **no** | yes (24-12-2026) | |
| [Ship prices](bridge/plugins/sources/shipprices/README.md) (`shipprices`) | where you can buy a ship in the game and for how much aUEC (the Buy ships page), from UEX, asked only when you press its button | **no** | does not depend on the game; UEX answered (01-01-2027) | |
| [Test checks](bridge/plugins/processors/checks/README.md) (`checks`) | for a test set-up: log lines with a code and a message on the panel while you test | **no** | yes (24-12-2026) | |

The plugins come in four kinds, each in its own folder under `bridge/plugins/`: **sources** read
something outside the relay (`gamelog`, `org`, `hangarxplor`, `loaners`, `shipprices`, `sticks`), **processors** work out what you see
(`missions`, `crafting`, `stock`, `wikelo`, `fleet`, `blackbox`, `scan`, `compass`, `details`, `figure`, `party`, `models`, `checks`), **links** send things out of this PC (`companion`,
`remote`) and **tools** stand on their own (`keybinds`, `panelwin`). They hand
each other data by name (a source offers `log.mission`, `missions` wants it), so a plugin that needs
data from a plugin that is off says so in the setup window and in `--check`
([offers and wants](docs/plugins.md#offers-and-wants-the-data-plugins-hand-each-other)).

The panel on other screens, the loaner list and the ship prices start off: they are the parts of the bridge that reach
beyond this PC. The bridge does not send your telemetry to other players or to a service on the internet; only the loaner
list asks RSI's support site and the ship prices ask UEX, each when you press its button. Switch any plugin under **Plugins** in the setup window (that
restarts the bridge), or in `config.yaml`:

```yaml
plugins:
  companion:
    enabled: true
    port: 8000          # its own settings sit under it
  remote:
    enabled: false
  ...
```

`config.yaml` is laid out in three parts, in the same order as the setup window: what matters most
(`channel`, `paths`), the core (`telemetry`, `keys`, `joystick`, `game_actions`, `dash`, `api`,
`identity`, and `advanced` for what you rarely change) and `plugins`, one block each with `enabled`
and its own settings. Every line in `config.example.yaml` says what it is for. An older `config.yaml`
(with `companion:`, `thresholds:`, `remote: {enabled: ...}` at the top) still works; `--check` says
what moved, `python -m bridge.config --migrate` shows your file in the new layout and
`python -m bridge.config --migrate --write` saves it, after a dated copy in `backups/config/`. Every change
the setup window makes copies the file there first too (`config-<time>-setup.yaml`, the newest 50 kept) and
leaves a line in `logs/setup.log` (CF01: what changed, from what to what).

A plugin that is off runs none of its code: no threads, no ports, no files, and its block is on no
screen of the panel. No plugin needs another one: each works on the core alone. Each plugin's README
(linked above) describes it in full; [docs/plugins.md](docs/plugins.md) is for making one.

### The tools

Programs that run next to the bridge, also while it is stopped:

| Tool | What |
| --- | --- |
| `python -m bridge.setup` | the [setup window](#setup-window), with the keybinds window (`--page keybinds`) and the [missions window](#missions-window) (`--page missions`) |
| `python -m bridge.tray` | the [tray icon](#tray-icon) next to the clock |
| `python -m bridge.panel` | the panel windows on your monitors (see [Panel windows on this PC](bridge/plugins/tools/panelwin/README.md)) |
| `python -m bridge.schema` | the telemetry schema from your `StarCitizen.exe` |
| `python -m bridge.scdata` | the default key profile, the game's texts, scan signatures, power data and ship models from `Data.p4k` |
| `bindings.py` | your stick bindings and the routes for the actions in `actionmaps.xml` |
| `capture.py` | record the telemetry stream |
| `collect_info.sh`, `diagnose.sh` | system info and the running state for a bug report |

## What you need

- **Linux** (any distribution; see the list below) or **Windows 10/11**. Developed on CachyOS with KDE
  Plasma (Wayland). Windows support is new and **not yet tested on a real Windows PC**
  ([TESTING-WINDOWS.md](TESTING-WINDOWS.md)).
- Star Citizen: on Linux through Wine or Proton (LUG helper, Lutris, Steam), on Windows as installed by
  the RSI Launcher.
- Optional: Bitfocus Companion (developed with 5.1) with a Razer Stream Controller. The panel works
  without Companion.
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
Every plugin comes with it: nothing to install separately. Run the installer again to update after
`git pull`; `bash install.sh --off` or `install.ps1 -Off` stops the start at login.

### Linux distributions and desktops

| Family | Tested | The setup window's commands |
| --- | --- | --- |
| Arch: CachyOS, EndeavourOS, Manjaro, Garuda | CachyOS | `pacman`, `paru` for the AUR |
| Fedora, Nobara | not yet | `dnf` |
| Bazzite, Fedora Atomic (Silverblue, Kinoite) | not yet | `rpm-ostree` (the bridge itself needs nothing from the system) |
| SteamOS (desktop mode) | not yet | none: the system is read-only; everything stays in the project folder |
| Ubuntu, Pop!_OS, Linux Mint, Debian | not yet | `apt` |
| openSUSE | not yet | `zypper` |

Keys go to the window that has the focus, so before a key goes out the bridge makes Star Citizen the
active window again. How depends on the desktop:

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
- **Companion**: close Razer Synapse or the Loupedeck software first, they hold the Stream Controller.
- Not on Windows yet: the stick mode buttons (plugin `sticks`), and `bindings.py` is only tested on
  Linux.

## Setup window

```sh
.venv/bin/python -m bridge.setup
```

A window for the daily things, so you do not need the terminal. It is laid out like `config.yaml`:
what matters most on top, then the core, then the plugins.

The first time (no `config.yaml` yet) it starts with the **first setup** (`/first`), in four steps:
the game (channel and folder, with the telemetry switch in `user.cfg`), your setup (which connected
devices count), the parts (which plugins; links to the outside stay off until you switch them on)
and done (start the bridge at login, show the panels with the game). Each step saves as you go on;
**Run the first setup again** under Core › Your setup goes through it once more.

- **Overview:** the bridge (since when, restart or stop), the game (channel, version, running), the
  telemetry (live or waiting) and what you are doing now (ship, seat, location with 5.0). Below it
  **Attention needed**: only what needs you, most urgent first, each with the button that fixes it
  (switch the telemetry on in `user.cfg`, make the schema, read the game files, restart the bridge
  after a change) or the command to copy. When nothing does, it says so.
- **Core**, always on:
  - **Game and channel:** switch between LIVE and PTU (and EPTU or Tech Preview when installed). Per
    channel it shows whether the game files are there, whether `user.cfg` switches the telemetry on
    (with a button that adds the lines, after a backup), whether the telemetry schema exists and is
    newer than the game (with a button to extract it), whether that schema allows buttons through the
    game, and the state of the Razer routes and key bindings. Below that the Wine prefix and game
    folder, the installed channels, and a search of your home folder and mounted drives for other
    installations (pick one to use it). When the bridge still runs on the other channel, it offers a
    restart.
  - **Your setup:** the joysticks, throttles, pedals and gamepads of this PC, and which of them count.
    Only a device that counts gives a notice when it is missing, and a new one gets one question
    (does it count?), so everyone gets notices about their own setup only (`devices:` in
    `config.yaml`; nothing about one person's sticks is built in). It also shows the number Star
    Citizen gave each joystick in your key bindings (js1, js2 …): when a device that came before the
    bridge's virtual joystick is missing, the game gives that one a lower number at its next start and
    buttons through it land on other actions, so the window says so before you start the game.
  - **Bridge service:** installed, starts at login, running, linked to the game; buttons to install,
    start, stop, restart or remove the service, and the last lines of its log.
  - **Telemetry**, **Keys** and **Panel on this PC:** their settings, each with one line that says
    what it does.
  - **Advanced:** hits and hull, warnings, quantum (only 4.x), reading the telemetry and the log.
    A setting you changed shows its default and a key to go back to it.
- **Plugins:** one card per plugin, in the order of `config.yaml`, with what it is doing now and a
  switch. A card opens on the plugin's own settings and buttons: Companion's address and pages, the
  black box's latest saves with **Save the last minute**, the panel windows (show or hide, which
  screen each monitor shows, whether they come with the game; plugin
  [`panelwin`](bridge/plugins/tools/panelwin/README.md)), the ship models (**Read the game files**), and the
  panel on other screens (pair devices and say per device whether it may press buttons; plugin
  [`remote`](bridge/plugins/links/remote/README.md)). A switch writes `plugins.<name>.enabled` and restarts
  the bridge.
- **Tools:** everything the project uses (Python and its packages, `/dev/uinput`, joystick access,
  Companion, a browser, kscreen-doctor, kwriteconfig6, systemd and some optional tools), with the
  exact command to install what is missing, the full check and the output of the last job. The window
  never installs anything itself.

The window is a small web page served by the setup process itself, on `127.0.0.1:8767` only, so it
works while the bridge is stopped or not installed yet. It opens as an app window (Chromium, Chrome
or Brave) or as a separate Firefox window, and stops when you close it. It only changes what you
click: lines in `config.yaml` (the channel, the game folder, a plugin's switch, the panel's monitors,
a setting you change; only those lines, each checked before it is kept), `user.cfg` of a channel (with a backup), the bridge service and the schema files.
`python -m bridge.setup --report` prints the same checks in the terminal, also with what needs you first. After
`bash systemd/install.sh` it is in the application menu as **SC Cockpit Relay setup**.

## Missions window

```sh
.venv/bin/python -m bridge.setup --page missions
```

What Star Citizen's missions pay, above all blueprints, and which blueprints you already have. Open it
with **Missions** at the top of the setup window, from the tray icon or with the command above. It is
part of the plugin [`missions`](bridge/plugins/processors/missions/README.md) (on by default); while that is off,
the window is not there.

- **This session:** the contracts of this game session's `Game.log`: open ones first, then how the
  others ended (completed, failed, withdrawn, abandoned) and when. Per contract what it pays
  (aUEC, reputation, items), how many of the blueprints it can give are not yours yet, and your
  chance that completing it gives you one of those; a completed one also says which blueprints it
  gave you. The window reads only the contracts' and blueprints' notifications (and the game's own
  *mission ended* line for a contract that ends without one), and looks again while the tab is open.
- **Blueprints:** every blueprint that makes an item, with a lamp: green is yours, a green ring one
  everyone starts with. Search on a name ("corbel", "deltamax"), pick a kind (armor, FPS weapon, ship
  component …) and star systems, and show only the ones that are not yours yet. Pick one to see the
  missions that give it: who gives them, where, from what standing, and your chance per mission.
- **Missions:** the same the other way round: per mission (the mobiGlas tab, the giver, where, the
  standing it needs) what it pays: reputation, items, a fixed amount of aUEC when it has one (most
  pay an amount the game works out), and per blueprint reward the blueprints it draws from, with how
  many of them are not yours yet. Missions that pay the same in several places or difficulties are
  one line. Searching here also finds a mission by a blueprint it gives. Each mission says whether your
  standing lets you take it (✓), how much reputation you still need and with whom, or that you
  outgrew it; *I can take them* / *Not yet* shows only those.
- **Items:** every item a mission gives (MG Scrip, Council Scrip, an armour set …; no ships, and Wikelo's
  bundles are on the [Wikelo page](#wikelo-page)): in how many missions and how many per mission, how much
  the contracts in your logs gave you, and how much is on your lots on the [inventory page](#inventory-page).
  Pick one for the missions that give it; **All missions** takes you back to the full list.
- **Reputation:** the factions whose missions need a standing, the ones with the most blueprints first.
  The game sends your reputation nowhere the bridge can read it (not in the telemetry, not in
  `Game.log`), so you set it once per faction: pick the standing the contract manager shows, or type
  the exact number. Until you do, it shows what the completed contracts in your logs paid there, as a
  start you can take over (what you had before your oldest log is not in it). From then on every contract you complete adds what the game data says it pays
  (shown with ≈ and how many contracts), with how much more you need for the next standing and the
  faction's blueprint missions by standing. Set it again when the game shows something else. Kept in
  `cache/reputation.json` (`reputation-PTU.json` for PTU), not in git.

The missions come from your own game files (`missions.json`, see
[Default profile from the game](#default-profile-from-the-game-datap4k)), so they match your patch;
without them the window offers **Read the game files**. Which blueprints you have comes from
`Game.log` and the logs in `logbackups/`: the game writes *Received Blueprint* there for every
blueprint you get, right after *Contract Complete* of the contract that gave it. The window reads only
those two lines (a backed-up log it read before is not read again, the current log every time it
changed) and keeps per blueprint when you first got it and from which contract in
`cache/blueprints.json` (`blueprints-PTU.json` for PTU); nothing else from the log, not your handle
and not who you played with. A blueprint you got before your oldest log, or on another PC, you tick
yourself (**I have it**); **I don't have it** overrules the log, **Let the log decide** takes your
tick away. While the window is open it looks for new blueprints every 20 seconds.

While you play, the plugin [`missions`](bridge/plugins/processors/missions/README.md) uses the same data: when you
accept a contract, the panel's contract block and Companion show how many of the blueprints it can give
are not yours yet and your chance of one, and a new blueprint lights up there as it comes in. The
panel's missions block shows the same standing marks and can show only the missions you can take.

Organisation sites such as scorg.org can read the same lines from your logs, so their list and this
one agree when you import your logs there now and then.

## Crafting window

```sh
.venv/bin/python -m bridge.setup --page crafting
```

Every crafting recipe from your game files and a shopping list with the quality to look for. Open it
with **Crafting** at the top of the setup window, from the tray icon or with the command above. It is
part of the plugin [`crafting`](bridge/plugins/processors/crafting/README.md) (on by default); while that is
off, the window is not there.

- **Recipes:** search on a name or a kind, or pick a material to see every recipe that takes it (how
  much, at which quality); **Only my blueprints** keeps the ones you have. Pick one to see its slots: what each costs (a material in SCU
  or items), the minimum quality, which stats the quality of that material changes (×0.8 at 0, ×1.0 at
  500, ×1.2 at 1,000), and its 0-point: from that quality nothing is below normal. A stat the item does
  not have is struck through: the quality of all 29 backpacks' materials does nothing. **+** puts an item
  on the list.
- **Shopping list:** the items and how many, and per material how much at which quality. Per slot one
  quality: your own for the stats you ticked, the 0-point for the rest, 0 where quality does nothing,
  never below the recipe's minimum. Open an item to see its slots and to tick what matters for that item
  alone.
- **What matters:** your quality for important slots, in general (1,000 until you change it), per kind
  of item (900 for power plants, say) and per item on the list, and the ticks per kind of item, with
  damage and fire rate on for FPS weapons and the like for armour, components and ship weapons from the
  start. Where a stat is at its most below your quality the list asks no more: a power plant has all its
  pips from 900.
- **What I can make:** your blueprints against what you hold (the
  [inventory page](#inventory-page)): ×3 when your lots cover it three times, with the quality one craft
  gets per slot, or what is missing for one. **Every recipe** lists all of them, not only your blueprints.
  **Made one** takes what a craft used off your lots. The shopping list shows per quality whether what you
  hold covers it.
- **Sharing:** **Share** makes a code of your list (or a file) that you paste into Discord, so someone
  else can look for your materials; their **From others** tab shows it, with a box per line to mark what
  they found. The code holds the list's name, the items and the materials with their qualities, never your
  handle; the relay sends nothing itself. Lists from others are kept in `cache/crafting-shared.json`.

The recipes come from your own game files (`crafting.json`, see
[Default profile from the game](#default-profile-from-the-game-datap4k)), so they match your patch;
without them the window offers **Read the game files**. The list is kept in `cache/crafting-list.json`
(`crafting-list-PTU.json` for PTU), not in git. What you hold you fill in yourself on the inventory page:
the game shares your materials and their quality nowhere the bridge can read them.

## Inventory page

```sh
.venv/bin/python -m bridge.setup --page stock
```

What you hold, filled in by you: per lot the material or item, how much (SCU or pieces), its quality and
where it is. The same material at another quality or in another place is another lot; the page groups
them per material with the total and the best quality, and in how many recipes it is used (a link to
those recipes in the crafting window). Open it with **Inventory** at the top of the setup
window, from the tray icon, from **Your inventory** in the crafting window or with the command above. It
is part of the plugin [`stock`](bridge/plugins/processors/stock/README.md) (on by default); while that is
off, the page is not there.

The game does not tell what you hold (its telemetry has no inventory, `Game.log` names a thing only when
you move it, without an amount or a quality), so the bridge cannot fill this in. The form offers the names
the recipes use. Kept in `cache/stock.json` (`stock-PTU.json` for PTU), not in git, and never in a list
you share.

Every material the recipes use has its own lines on the left: per quality and place how much you hold, typed in
place (**+** for another line), with the total and the average quality (weighted by how much) on top. Lines of
the same quality and place become one, as the game stacks them. The page remembers your home (mission rewards
go there, and it asks before you change it: you pick it once per patch), and **Move everything** takes all of it
there after a major patch. **History** on the right shows every change and where it came from: by hand, from a
contract, crafted or moved home.

One thing it can count: what your contracts give. `Game.log` and the logs in `logbackups/` say which
contracts you completed, and the game data what each gives and what Wikelo asks for (from the plugins
`missions` and `wikelo`). The box **From your contracts** first shows what all the contracts in your logs gave
and took together; **Count my past contracts** puts that on your lots, and from then on every new contract is
counted when the page opens. **Undo** takes an entry back without touching what you changed by hand. Trades,
loot, mining and buying are not in the logs: you change those yourself with **Edit**.

## Wikelo page

```sh
.venv/bin/python -m bridge.setup --page wikelo
```

Wikelo's collection contracts, from your own game files: per contract what he asks (items, and commodities in
SCU), what he gives (a ship, gear, a blueprint, reputation) and the rank with him it needs. Search a contract
or an item; tap an item to see how many contracts ask for it and which ones give it (a Wikelo Favor comes from
Turn Things to Favor, 50 Carinite). **Track** the contracts you want: the shopping list adds up what they ask,
with what you hold from the [inventory page](#inventory-page) and what you still need. When `Game.log` or a
log in `logbackups/` says you accepted or completed one of his contracts, the contract shows it, with the time
(only those notifications' own text is read). Open it with **Wikelo** at the top of the setup window, from the
tray icon or with the command above. It is part of the plugin
[`wikelo`](bridge/plugins/processors/wikelo/README.md) (on by default); while that is off, the page is not
there. The contracts come from **Read the game files** (`cache/sc/wikelo.json`); your tracker is kept in
`cache/wikelo-tracked.json` (`wikelo-tracked-PTU.json` for PTU), not in git.

## Fleet page

```sh
.venv/bin/python -m bridge.setup --page fleet
```

Your ships, grouped by how you have them: pledged, loaner, bought, earned or rented in the game, and
someone else's. Each group says whether a wipe keeps it. Open it with **Fleet** at the top of the setup
window, from the tray icon or with the command above. It is part of the plugin
[`fleet`](bridge/plugins/processors/fleet/README.md) (off by default); while that is off, the page is not there.

- **Import your hangar:** pick the file a hangar export made, for example `shiplist.json` from the
  HangarXPLOR browser extension (plugin [`hangarxplor`](bridge/plugins/sources/hangarxplor/README.md),
  off by default). An import replaces the ships of the import before; your own stay.
- **Seen in the game:** a vehicle you sat in that is not in your fleet is asked once: pledged, loaner,
  bought, earned, rented, someone else's or ignore. A lamp on a ship means you flew it.
- **Loaners:** **Get the loaner list** asks RSI's support site once for its loaner list (plugin
  [`loaners`](bridge/plugins/sources/loaners/README.md), off by default), or pick a saved copy of that
  page. Every pledge on the list has the ships you fly for it right under it, each marked *Loaner*
  (with a note when you own that ship as well). Loaners do not stack: a ship two pledges give is one
  loaner, marked under the second as the same one, and counted once with what the game lists. A ship you
  flew that is one of them is asked with *Loaner* lit.
- **Add a ship by hand:** for anything an export does not hold; you can change the kind of
  those or take them out again.
- **Only what a wipe keeps** hides what you bought, earned or rented in the game.
- **Model:** every ship in the game has this button. It opens the ship's wireframe (with the plugin
  [`models`](bridge/plugins/processors/models/README.md) on), its kind and size, when you last sat in one,
  its weapons as last seen (from the telemetry, with the date) and its factory loadout from the game data,
  marked as the standard one, not necessarily yours. Under **Your parts** you choose what is in your own
  ship (power plant, shield generators, coolers, radar, life support, quantum drive, from what fits); the
  panel's power pips use it from the next time you board ([more](bridge/plugins/processors/fleet/README.md#your-parts)).

At the top the page says how many vehicles the game lists for you (from `Game.log`), and how many of
those your fleet does not have yet. The fleet is kept in `cache/fleet.json`, the vehicles you sat in in
`cache/fleet-seen.json` (with the weapons as last seen), the loaner list in `cache/fleet-loaners.json`,
the factory loadouts in `cache/sc/loadouts.json`, the component slots in `cache/sc/parts.json` and your parts in
`cache/power-fit.json`; none goes into git. Nothing here
reads your RSI account.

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

**Your handle (5.0).** The game puts your handle in every frame (`actor.state.player_name`), and
`Game.log` has it in its login line. The bridge takes it out of each frame before anything else sees
the frame (`bridge/privacy.py`): the black box, `capture.py` recordings, the log and the plugins never
get it. It stays in memory, for links you switch on yourself. `identity.show: true` in `config.yaml`
gives it to the panel and Companion as `sc_handle`; `identity.handle` is for when neither the
telemetry nor `Game.log` says it.

After the game has started, `Game.log` in the same folder says whether it really started its
telemetry service. `<Register Service> Service 'sc.game.telemetry.v1.GameTelemetryService' registered`
means it runs; data comes once your character has spawned (`<Initializing Game Telemetry>`).
`<GRPC Server> No services configured` means this game build starts no telemetry service at all:
then nothing on your PC can get data out of it. Several 5.0 PTU builds of late November 2026 did
this (up to at least build 13340069 of 2 December); PTU build 13461600 (18 December) runs the service
again, and LIVE 5.0 (build 13468618, 19 December) has the same schema. The setup window and `--check`
read `Game.log` for you, and while the bridge waits the plugin
[`gamelog`](bridge/plugins/sources/gamelog/README.md) says so in its log and on the panel; the bridge
connects by itself as soon as a build starts the service again.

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
2. `.venv/bin/python -m bridge --check`: checks the schema, `user.cfg`, `/dev/uinput` and
   `bindings/razer.yaml`, and every plugin with its state (Companion and its variables, the panel,
   `Game.log`, the scan signatures …).
3. With a Razer: set up Companion (see [Bitfocus Companion](bridge/plugins/links/companion/README.md#set-up-companion)).
   `python -m bridge --list-variables` lists every variable with its source.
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
| `--check` | check everything, every plugin included, and stop |
| `--list-variables` | list all variables and stop |
| `--sim-auto` | test run without game and Companion: all automatic states and work modes (on foot, SCM, NAV, turret, MODE, AUTO, salvage, mining, scan) with the real engine, pages and bindings; shows OK or FAIL per step |
| `--demo` | fake data (a 120 s loop: on foot, power-up, combat, NAV, quantum, landing, EVA, a ground vehicle) |
| `--replay FILE` | play back a recording (`.jsonl` or `.jsonl.gz`); `--speed 0` = as fast as possible, `--loop` = repeat |
| `--dry-run` | send nothing to Companion or the game, only log |
| `--no-uinput` | no virtual joystick and keyboard |
| `--no-api` | no endpoints on 127.0.0.1 |
| `--verbose` | more detail |
| `--config FILE` | another config file |

The plugin [`companion`](bridge/plugins/links/companion/README.md#options-of-python--m-bridge) adds
`--companion-all`, `--companion-page` and `--companion-vars` for Companion's import files. The log is
in `logs/bridge.log`.

## Pressing keys

### Actions and endpoints

All actions are in `bindings/razer.yaml` (`GET /actions` lists them). Anything on this PC presses one
with a POST to the bridge's local port: a Companion button (the **Generic HTTP** module with base URL
`http://127.0.0.1:8766`), the panel, a script or `curl`:

| Request | Does |
| --- | --- |
| `POST /key/<action>` | tap, for example `/key/gear` (actions that have to be held for a while, holster for example, get a `hold_ms` automatically) |
| `POST /key/<action>?hold_ms=1500` | hold for a set time |
| `POST /key/<action>/down`, `/up` | press and release separately (button down and up); after `max_hold_s` (10 s) the bridge releases a stuck key by itself |
| `POST /key/panic` | holds the decoy key for ~1 s and fires one noise at the same time |
| `GET /status` | the bridge's state as JSON: connected or not, every value, the plugins that are on |
| `GET /actions` | every action as JSON |

The endpoints listen on `127.0.0.1` only. A web page in your browser cannot press keys: a request with
an `Origin` is refused unless it comes from the panel's own page, and so is a foreign `Host`. A path
of a plugin that is off answers 404 and says the plugin is off. The log says per press whether it
came from the panel or from Companion.

### Three ways into the game

1. **Through the game (5.0):** if the schema has `TriggerGameAction`, the bridge asks on connect
   which actions the game can run itself (`ListTriggerableActions`). A tap then goes straight to the
   game: no key, no joystick button, no focus needed. If an action is not in that list or the game
   refuses it, it goes one of the two ways below. The log says "Actions through the game: N" on
   connect and "The game refuses …" when it falls back; the list itself goes to
   `cache/sc-<CHANNEL>/game-actions.tsv` (category, action, holdable). Turn it off with
   `game_actions: {enabled: false}` in `config.yaml`. Press-and-hold (`/down` and `/up`) always goes
   through the keyboard or the joystick.
2. **The virtual joystick "SC Bridge"** (js3 in the game; Linux: uinput, Windows: vJoy): 56 buttons
   that never clash with your keyboard or the desktop, and the axes the touch strips drive.
3. **The virtual keyboard:** the game's own key where it is unique, otherwise a combination of its
   own (RCtrl + numpad and so on). Combinations the desktop uses itself (Ctrl+Alt+F1-F12,
   Ctrl+F1-F4, Ctrl+Alt+Del/L/Esc) are refused. Keys go to the active window, so before a key goes
   out the bridge makes Star Citizen the active window (`keys: {refocus_game: false}` turns that off).

There are too few safe key combinations for all actions (with the dials there are 89), so the most
important ones go through the keyboard and the rest to joystick buttons. `bindings.py` picks the
route per action (below).

### Sticks

`bindings/sticks.yaml` says per stick which actions go on which button, hat or axis; an empty list
frees a button. It is your own file (not in git), and without it `bindings.py` leaves the sticks
alone. To start from the author's layout (Thrustmaster T.16000M left, Logitech Extreme 3D Pro right),
copy `bindings/examples/sticks-t16000m-extreme3d.yaml` to `bindings/sticks.yaml` and change it to
your sticks. A stick from that file that has never been in your `actionmaps.xml`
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

### Routes for the actions

Every action in `bindings/razer.yaml` has an `sc_action` (`actionmap/action`, see
`cache/sc/actions.tsv`). `bindings.py` picks a route per action that takes nothing away:

| The SC action … | Route |
| --- | --- |
| is on a stick | keyboard: the game's key if it is unique, otherwise a combination of its own (RCtrl + numpad and so on) |
| has a default key | button of the virtual joystick (js3); your keyboard keeps its key |
| has no key | a keyboard combination of its own |

"A stick" is every real joystick in your `actionmaps.xml`, not only those in `sticks.yaml`. When the
56 buttons of js3 are not enough (sticks that carry few actions), actions whose own key can be sent
as it is use that key instead, from the end of the list.

The axes of js3 are at the top of `razer.yaml` (`axes:`): X = speed limiter (abs), Y = mining laser
power (the game inverts that axis by default; `bindings.py` turns that off for js3), RX = salvage beam
spacing. The game has no axis for the tractor beam range (Z). The Razer's touch strips drive them
through the plugin [`companion`](bridge/plugins/links/companion/README.md#the-touch-strips).

The chosen routes go to `bindings/razer_routes.yaml` (made by `--apply`, do not edit by hand); the
bridge lays them over `razer.yaml`. Restart the bridge after an `--apply`. An action without
`sc_action` does nothing (the game has no key for it); `--check` lists them. If a key or mouse button
is taken away from the keyboard, `bindings.py` says so under "Note".

An action that is not in `actionmaps.xml` yet (it only lists what differs from the defaults) is
written as `actionmap/action`; `bindings.py` then adds it. With the default profile extracted,
`bindings.py` checks every name against it.

## What the bridge works out

The telemetry sends raw fields; the core turns them into values every plugin can use (`python -m
bridge --list-variables` lists them all). Some it has to work out itself:

- **The vehicle:** the telemetry has a vehicle type (spaceship, ground vehicle, gravlev bike or
  boat), but Star Citizen 4.x sent no vehicle data at all for ground vehicles: no name, type, speed or
  fuel, only the seat you sit in (a ROC-DS: `GRIN_ROC_DS_Turret_Mining_…`). 5.0 (build 13486822) sends
  none for the MTC, the MDC and the ROC either (tried 24-12-2026); the MTC's driver seat is
  `GRIN_MXC_…`. The bridge therefore knows
  them by the start of that seat name, from the list `ground_vehicles` in `ships.yaml` (ROC, Cyclone,
  Ursa, Mule, CSV-SM, Nox, Dragonfly and the rest; `sc_no_vehicle_data` = 1 then). A vehicle type the
  game does send always counts, and `sc_ground` = 1 in any ground vehicle, gravlev bike or boat. A
  vehicle missing from the list? After 20 s the bridge log says
  `SE01 FAIL - seated in <name>: no vehicle data from the game, not a known ground vehicle`
  ([log codes](docs/log-codes.md)): add that name with a `*` behind it. The log
  names the type with each new vehicle:
  `Ship: GRIN_ROC_DS (vehicle type: ground; from the seat name, the game sends no vehicle data)`.
- **The work mode** (`sc_op_mode`: none, missile, salvage, mining, refuel or scan): set by the Razer's
  work selector and the stick mode buttons (plugin [`sticks`](bridge/plugins/sources/sticks/README.md)). On a
  master mode change or when you leave the seat, the bridge sets it back to `none`. From 5.0 the
  bridge takes the mode straight from the game (in NAV the game reports its quantum mode, `quantum`).
- **Out of the game:** in the menu, on the loading screen (`sc_game_state`, 5.0) or when no frame came
  for `telemetry.no_data_s` (3 s: the game closed), the Razer's page goes to ON FOOT and what was open (a
  ground vehicle, a turret) ends, once each time (`GS02` in the log, [log codes](docs/log-codes.md)).
- **The master mode:** from 5.0 the game sends it, with whether the switch has finished. Before 5.0
  (4.x) `sc_master_mode` was NAV when the qdrv lamp was on and the shields had no power, and
  `sc_qt_phase` recognised the jump itself and estimated the spooling; the bridge still does that when
  the fields are missing (an old recording).
- **The helmet:** the game does not report it. Where there is no air the oxygen gives it away (with a
  helmet the suit supplies oxygen, without one it drops); indoors the bridge keeps track through the
  HELMET key, and the plugin [`gamelog`](bridge/plugins/sources/gamelog/README.md) reads it from `Game.log`.
  `sc_helmet` combines them.
- **The flashlight:** the game has only a toggle and does not report whether it is on. The bridge
  counts the FLASHLIGHT presses from the Razer and the panel (`sc_flashlight`); it starts at off.
  Switch the light with the game's own key and the count is wrong: press FLASHLIGHT twice to bring it
  back in step.
- **Hits:** through the `hit` lamp (`sc_hit`, the red border) and, from 5.0, dropping shields and hull;
  every hit goes in the log. Before 5.0 the lamp was the only source.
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
  With more than eight weapons slot 8 stands for the rest. `sc_weapons_low`: the wpn lamp is MINOR
  while the weapons are empty or reloading.
- **System power:** besides `sc_pwr_main`, `_engines`, `_weapons`, `_shields`, `_emitters` and
  `_coolers` also `sc_pwr_life` (life support), `sc_pwr_sensors` (radar) and `sc_pwr_gravity`.
- **`sc_in_turret`:** 1 for a turret block or the gunner role (4.x did not send the turret block; in 5.0
  it is not seen yet either).

## The panel

The cockpit panel at **http://127.0.0.1:8766/dash/** is part of the core: on foot your vitals, gear
and the mission; in a vehicle the gauges, fuel, shields and hull, components and weapons, the warning
lamps and the power pips; buttons for everything. Seven screens to start with, which you rearrange in
the panel itself, a theme for every ship maker and four languages. It only listens on this PC; the
plugins put it on your monitors ([`panelwin`](bridge/plugins/tools/panelwin/README.md)) and on other screens
([`remote`](bridge/plugins/links/remote/README.md)), and add blocks to it (the gear, the ship model, the
scan block). [Full description](dash/README.md).

## Plugins

Each plugin in short; its README has the rest.

### Bitfocus Companion

Every value to Companion through its own module (`companion-module/`), so a Razer Stream Controller
shows status, colours, fill levels and a flashing border on a hit; the touch strips and the work mode
come back. Fifteen Razer pages to import, which switch by themselves with what you do in the game.
Plugin `companion`, on from the start (`plugins.companion`).
[Full description](bridge/plugins/links/companion/README.md).

### The game's log

Reads `Game.log` every two seconds: the gear you wear and carry for the panel, the helmet on or off,
respawns and the game's notifications for the death recap, and, while no telemetry comes, why not.
Plugin `gamelog`, on from the start (`plugins.gamelog`).
[Full description](bridge/plugins/sources/gamelog/README.md).

### Black box and recap

When you go down or die, a card on the panel with the most likely cause and the last moments. Bumps,
collisions and crashes are told apart from the ship's own braking, and the black box saves the
minute around each one to `logs/blackbox/` for a replay. Plugin `blackbox`, on from the start
(`plugins.blackbox`). [Full description](bridge/plugins/processors/blackbox/README.md).

### Ship models

The ship you sit in as a wireframe on the panel, from the game's own model in your `Data.p4k` or an
STL or OBJ of your own: the shield ring, the landing gear and thrusters, NAV, quantum and boost, and
the same ship seen from above in the shields block. With the game's model it takes the game's own
poses: wings that fold up when you land, legs that unfold, VTOL thrusters that turn, a Gatac ship that
stands on its tail. Plugin `models`, on from the start
(`plugins.models`). [Full description](bridge/plugins/processors/models/README.md).

### Scan signatures

Type the number your scanner shows on the panel and see which rock or wreck it is, how many and how
rare, from your own game files. The keys and the answer are also two blocks of their own (`scan_input`,
`scan_result`). Plugin `scan`, on from the start (`plugins.scan`).
[Full description](bridge/plugins/processors/scan/README.md).

### Compass

The heading as a tape like the one at the top of the HUD, with the degrees and the direction (N, NE,
E …), on the panel's block `compass`. The game sends only the heading: no pitch, roll or bearing to a
target. Plugin `compass`, on from the start (`plugins.compass`).
[Full description](bridge/plugins/processors/compass/README.md).

### More readouts

The rest of the telemetry on the panel, as five blocks in the panel's own style: the flight assists as
lamps (lit when working, a ring when on but waiting), the quantum drive (spool, calibration,
destination, distance, arrival), the surroundings (air, temperature, gravity, pressure), the HUD and
weapon settings, and how the game runs (your PC, the connection, the server). Together they are the
screen *Details*. Plugin `details`, on from the start (`plugins.details`).
[Full description](bridge/plugins/processors/details/README.md).

### Body status

On foot, the panel's block `figure`: a figure that lights up with the gear you wear (helmet, core, arms,
legs, backpack, undersuit, from `Game.log`), its outline in the colour of your health, and next to it
health, oxygen, body temperature, radiation and intoxication. The body and the armour you wear are
silhouettes from your own game files (after **Read the game files**; kept in `cache/figure/`, not in git),
a man's or a woman's figure per screen. The game sends one health for the whole body, nothing per arm or
leg. It comes above the gear on the screens with a gear block. Plugin `figure`,
on from the start (`plugins.figure`). [Full description](bridge/plugins/processors/figure/README.md).

### Party

Whether you are in a party in the game, how many are in it (at least: the log has no member list),
whether you lead it and what just happened (someone joined or left, an invite, a launch), on the panel's
block `party` and in Companion (`sc_party`, `sc_party_members`, `sc_party_lead`, `sc_party_event`). All
of it from `Game.log`; no names are kept and nothing leaves this PC. Plugin `party`, on from the start
(`plugins.party`). [Full description](bridge/plugins/processors/party/README.md).

### Missions and blueprints

When you accept a contract, the panel's contract block and Companion show how many of the blueprints it
can give are not yours yet and your chance of one, from the game data and the blueprints of the
[missions window](#missions-window); the panel's block `missions` searches blueprints and missions,
with options for what it shows. Plugin `missions`, on from the start (`plugins.missions`).
[Full description](bridge/plugins/processors/missions/README.md).

### Crafting helper

Every recipe from your game files and a shopping list: per material how much at which quality, with your
own quality for the stats you tick and the 0-point (from there nothing is below normal) for the rest, in
the [crafting window](#crafting-window). On the panel the block **blueprint** shows the blueprint you tap
in the missions search in full (materials, the quality to look for, what quality changes), and the
search shows every blueprint's materials. Plugin `crafting`, on from the start (`plugins.crafting`).
[Full description](bridge/plugins/processors/crafting/README.md).

### Inventory

What you hold, per lot (material or item, SCU or pieces, quality, where), filled in by you on the
[inventory page](#inventory-page): the game does not tell it, apart from what your contracts give and Wikelo
asks for (counted from `Game.log` once you say so). The crafting window's tab **What I can make** counts your
blueprints against it. Plugin `stock`, on from the start (`plugins.stock`).
[Full description](bridge/plugins/processors/stock/README.md).

### Wikelo collector

Wikelo's collection contracts from your game files, on the [Wikelo page](#wikelo-page): what each asks and
gives and the rank it needs, a tracker and one shopping list against what you hold. A line in the bridge log
(WK02) when `Game.log` says you accepted or completed one of his contracts. Plugin `wikelo`, on from the start
(`plugins.wikelo`). [Full description](bridge/plugins/processors/wikelo/README.md).

### Fleet

Your ships sorted into pledged, loaner and bought, earned or rented in the game, on the
[fleet page](#fleet-page): pledges from a hangar export, the ships you fly noted while the bridge runs,
the rest by hand, and how many vehicles the game lists for you; per ship its model, its weapons as last
seen and its factory loadout. Plugin `fleet`, **off** from the start
(`plugins.fleet`). [Full description](bridge/plugins/processors/fleet/README.md).

### Panel windows on this PC

Shows the panel windows on your monitors when Star Citizen starts (and hides them when it stops, if
you like), and `POST /panel/toggle` for a Companion button. The windows never take the focus from the
game. Plugin `panelwin`, on from the start (`plugins.panelwin`).
[Full description](bridge/plugins/tools/panelwin/README.md).

### Panel on other screens

The panel on a tablet, phone, smart TV or another computer in your home network, on a port of its own
(8768) with a key per paired device; old tablets get simple screens of their own. Plugin `remote`,
**off** from the start (`plugins.remote.enabled`): switch it on in the setup window, on the card **Panel on other screens**.
[Full description](bridge/plugins/links/remote/README.md).

### Your org

Your org and your rank in it, as you fill them in on its card in the setup window, for the panel and
Companion (`sc_org`, `sc_org_name`, `sc_org_rank`). Nothing asks a website for it: the plugin `rsi`, which
read your public RSI page, is gone (28-12-2026). Plugin `org`, **off** from the start.
[Full description](bridge/plugins/sources/org/README.md).

### HangarXPLOR import

Your pledged ships from the file the HangarXPLOR browser extension saves (`shiplist.json` or `.csv`),
imported on the [fleet page](#fleet-page): only name, ship code, your name for it and the pledge are
kept, and it reads nothing on its own. Plugin `hangarxplor`, **off** from the start.
[Full description](bridge/plugins/sources/hangarxplor/README.md).

### RSI loaner list

RSI's loaner list (the Loaner Ship Matrix on its support site) for the [fleet page](#fleet-page): which
ship you fly while one you pledged for is not in the game yet. It asks only when you press **Get the
loaner list** there, without an account or anything about you; or you pick a saved copy of the page.
Plugin `loaners`, **off** from the start. [Full description](bridge/plugins/sources/loaners/README.md).

### Ship prices (UEX)

Where you can buy a ship in the game for aUEC, and for how much: the **Buy ships** page of the setup window,
per ship every shop that sells it, where that shop is, the price and how old that price is, with a search box.
The game encrypts its shops' prices, so they come from [UEX](https://uexcorp.space), where players keep them
up (not CIG's; prices in the game can differ). It asks UEX only when you press **Get the prices** there, with
no account or anything about you. Plugin `shipprices`, **off** from the start.
[Full description](bridge/plugins/sources/shipprices/README.md).

### Test checks

For a test set-up: while you test something in the game (a ground vehicle, a turret, the loaner list), it
writes what happened to the log with a code and shows a short message on the panel, so that what you saw
and what the log says can be compared. Plugin `checks`, **off** from the start. The codes, also the short
ones written for everyone: [docs/log-codes.md](docs/log-codes.md).
[Full description](bridge/plugins/processors/checks/README.md).

### Key binding backups

A copy of `actionmaps.xml` in `backups/keybinds/<CHANNEL>/` every time it changes, to undo a patch or
a reset in the keybinds window. Plugin `keybinds`, on from the start (`plugins.keybinds.enabled`).
[Full description](bridge/plugins/tools/keybinds/README.md).

### Stick mode buttons

A button on your joystick that switches the game to missiles, mining or scanning also sets the
bridge's work mode, so the Razer and the panel follow. Plugin `sticks`, off from the start: from 5.0 the
game reports the mode itself (`plugins.sticks.enabled`); Linux only for now. [Full description](bridge/plugins/sources/sticks/README.md).

## Default profile from the game (Data.p4k)

`python -m bridge.scdata` takes the default key profile and the English texts from `Data.p4k`
(read-only, the game may be running) and puts them in `cache/sc/`: `defaultProfile.xml`,
`global.ini` and `actions.tsv` (per action the English name and the default keys), and from the game
database (`Data/Game2.dcb`) `signatures.json`: the scan signature of every rock and salvage piece and
where they spawn (plugin [`scan`](bridge/plugins/processors/scan/README.md)), `power.json`: what each ship's
power plant makes and its systems take (the panel's power pips), and `vehicles.json`: every vehicle's
name and where its 3D model and the parts on it (thrusters, guns, landing gear) are in `Data.p4k`,
with what its landing and VTOL animations move (`bridge/scanim.py`), for the panel's
[ship model](bridge/plugins/processors/models/README.md), and `missions.json`: every contract with what it pays
(blueprints with their chance, items, aUEC, reputation) and every blueprint with the item it makes,
for the [missions window](#missions-window) (made by the plugin [`missions`](bridge/plugins/processors/missions/README.md) while it is on),
and `crafting.json`: every recipe with its slots, their costs and what quality does in each, for the
[crafting window](#crafting-window) (plugin [`crafting`](bridge/plugins/processors/crafting/README.md)). Run it again after a patch.
Searching the archive: `python -m bridge.scdata --list <pattern>`. It needs Python 3.14 (zstd built
in) or the `zstandard` package (the installer adds it).

## Channels and Star Citizen 5.0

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
last ones only with Game Telemetry Debug Info on). The bridge also passes on, as variables for Companion
and the panel: the heading (`sc_heading`, `sc_heading_dir` N/NE/…), the ship's maker and whether it is
changing shape (`sc_manufacturer`, `sc_transform`), every IFCS assist both as your setting (`_set`) and
whether it works now (`sc_coupled_set`, `sc_stability`, `sc_grav_comp`, `sc_prox_landing` …), the HUD and
weapon HUD settings (`sc_hud_*`, `sc_pips_*`, `sc_precision_lines` …) and the weapon preset number, the top
of each vital (health, hunger and thirst become a percentage of it on the panel), gravity, air pressure
and the outside temperature, your aUEC (`sc_uec`), the contract's id and revision, the ids of your
location and quantum destination, the game's state and mode (`sc_game_state` menu/loading/in_game,
`sc_game_mode`), more of the debug info (frame, GPU and thread times, packet loss, network in and out,
server hitches and frame times, shard id, the server's clock), the game's last event (`sc_last_event`:
enter_seat, leave_seat, spawn, dead, downed, respawn) and how often the stream paused for more than a
second (`sc_stream_gaps`, from the game time; the frame numbers skip by design: the game counts its own
frames and the stream sends about 20 a second). LIVE runs 5.0 since 19-12-2026 (build 13468618, the
same schema as PTU build 13461600); some of these fields already came in the last weeks of 4.10 (from
12-12-2026: the heading, gravity, pressure, the outside temperature, the tops of the vitals, the IFCS
and HUD settings, aUEC). A field the running game does not send stays empty or 0. `python -m bridge
--list-variables` lists them all. Every call carries the passphrase (see *Turn on the game's
telemetry*), read from the game's profile; 4.x had none and got nothing extra. Buttons can go through
the game itself (see [Three ways into the game](#three-ways-into-the-game)).

## What 4.10 sent (before 5.0)

LIVE runs 5.0 since 19-12-2026. This is what 4.10 sent, for recordings from before then and for the
fallbacks the bridge keeps for them:

- **Sent** (from recordings of 27-11-2026): power, warning lamps, gear/VTOL, lights, boost, H2,
  G-force, IFCS, countermeasures and weapons, plus the vital signs on foot.
- **Derived:** `sc_master_mode`, `sc_qt_phase` and `sc_weapons_low` (see
  [What the bridge works out](#what-the-bridge-works-out)).
- **Not sent:** shields, hull, quantum fuel and the real quantum state; `sc_has_shields` and
  `sc_has_hull` stay 0 and `sc_qt_fuel_pct` stays empty with such a recording. 5.0 sends them all.
- **Hits:** only through the `hit` lamp.

## Tray icon

An icon in the system tray (bottom right, next to the clock) shows the bridge's state at a glance:
the bar in it is green while the telemetry is live, amber while the bridge waits for the game or
cannot reach Companion, and grey when the bridge is not running. A left click hides the panel or
brings it back. The right-click menu shows the state (telemetry, the ship you sit in or on foot,
Companion, channel) and has **Show or hide panel**, **Open panel in browser**, **Keybinds…**,
**Settings…** (the setup window), **Restart bridge** (or **Start bridge**) and **Close this icon**. Its
texts follow the panel's language (`language:` in `dashboard.yaml`: English unless you pick another;
auto = your desktop's language).

It needs Qt for Python, which the bridge itself does not need; the installer adds it. By hand:

```sh
.venv/bin/pip install PySide6-Essentials
bash systemd/install.sh            # now also starts the icon at login, and right away
```

(Or use the system package, `sudo pacman -S pyside6`: `install.sh` finds it and starts the icon with
`/usr/bin/python3`.) Run it yourself with `.venv/bin/python -m bridge.tray`. A second start does not
give a second icon. On KDE Plasma it goes through Plasma's own tray (StatusNotifierItem); other
desktops need a system tray (on GNOME the AppIndicator extension).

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
- **A part does not work, or its address says "the plugin … is off":** look under **Plugins** in the
  setup window, or at the plugin lines of `--check`. A plugin that needs another that is off stays
  off. Each plugin's README has its own troubleshooting.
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
  your desktop (the application menu or a terminal there). The installer and the setup window
  find your user session by themselves when it runs (`/run/user/<uid>`), and say so when there is
  none. Without a desktop login, `loginctl enable-linger $USER` keeps a user session.
- **System info for a bug report:** `bash collect_info.sh` writes `system-info.md` (read-only).
- **Something stopped working:** `bash diagnose.sh` writes `diagnose.txt` (read-only, sends no keys):
  the user session, the service, the processes, the ports, what the bridge, the setup window and
  Companion answer, and the last lines of the bridge log.

## Files

| File | Contents |
| --- | --- |
| `bridge/` | the core (`telemetry`, `schema`, `mapper`, `engine`, `hitdetect`, `quantum`, `ships`, `shippower`, `passphrase`, `keyboard`, `joystick`, `windows`, `gameactions`, `focus`, `api`, `main`, and the panel: `dash`, `screens`), libraries the plugins and tools share (`models`, `scgeom`, `signatures`, `gamefiles`, `loadout`, `keybinds`, `stickwatch`, `datacore`, `i18n`, `weapons`, `system`, `config`) and the tools (`setup`, `tray`, `panel`, `displays`, `scdata`, `demo`, `simulate`) |
| `bridge/plugins/` | the plugins, each a folder with its code and its README: `companion/`, `gamelog/`, `blackbox/`, `models/`, `scan/`, `panelwin/`, `remote/`, `keybinds/`, `sticks/` |
| `config.example.yaml` | template for `config.yaml`, in its layout: what matters most, the core, advanced, the plugins (each line says what it is for) |
| `fields.yaml` | field paths from the telemetry to variables |
| `ships.yaml` | modes and modules per ship; ground vehicles by their seat name |
| `bindings/razer.yaml` | the actions for `/key/<action>`: key combination or joystick button |
| `bindings/sticks.yaml` | your wanted stick bindings (your own file, not in git; without it `bindings.py` and the plugin `sticks` leave the sticks alone) |
| `bindings/examples/` | example profiles to start from, such as the author's stick layout ([README](bindings/examples/README.md)) |
| `dashboard.yaml` | screens and buttons of the panel |
| `screens.yaml` | screens arranged in the panel itself (made by the bridge, not in git) |
| `dash/` | the panel (its [README](dash/README.md)), the pairing page, the setup window, the keybinds window, the missions window and the tablet screens for old tablets (HTML, CSS, JavaScript, fonts, texts; `compat.js` sends browsers that are too old to `lite.html`); every block is a module: `mod-<name>.js` and its `.css`, the registry `modules.js`, the shared kit `panel.js` |
| `companion-module/` | the Companion module (`sc-cockpit-relay-1.0.0.tgz` to import; source in `src/`) |
| `models/` | your own vehicle models for the wireframe, before the game's own (see `models/README.md`; the models stay out of git) |
| `docs/` | `plugins.md`: how the core and the plugins work together and how to make a plugin; `modules.md`: the panel's blocks as modules |
| `capture.py` | record the telemetry stream to JSONL |
| `bindings.py` | update `actionmaps.xml` (show first, `--apply` to write) |
| `backups/` | snapshots of `actionmaps.xml` and of `screens.yaml` (not in git) |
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
`bindings/razer_routes*.yaml`, the `*.companionconfig` exports, the models in `models/`,
`screens.yaml`, `power.yaml`, `cache/` (including `cache/remote.json` with the paired devices and
`cache/blueprints.json` with the blueprints you have and `cache/crafting-list.json` with your shopping list),
`backups/` and `logs/`.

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
