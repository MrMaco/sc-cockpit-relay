# Panel on other screens (plugin `remote`)

The panel on other screens in your home network: a tablet or phone, a smart TV, or another computer
(a laptop, a Raspberry Pi next to the cockpit). The plugin opens a second, separate port (8768) that
only offers the panel, for devices you pair once.

- **Switch:** `plugins: {remote: {enabled: true}}` in `config.yaml`, or the switch on the card **Panel on
  other screens** under **Plugins** in the setup window (the bridge restarts to apply it). **Off by default**: it is
  the only part of the bridge that listens on more than 127.0.0.1.
- **Status:** tried with Star Citizen 5.0 (21-12-2026).
- **Needs:** nothing: it serves the core's [panel](../../../../dash/README.md), with the blocks and paths
  of the plugins that are on (the scan block, the ship models). Not with `--no-api`.
- **Code:** `bridge/plugins/links/remote/`: `server.py` (the port, the pairing, the guards), `starters.py`
  (the starters for other computers). The page for old tablets is `dash/lite.html`, the pairing page
  `dash/pair.html`.

## Switch it on and pair a screen

1. Open the setup window and switch the card **Panel on other screens** on. The bridge restarts and
   opens the port 8768. The window shows its address, like `http://192.168.1.23:8768`.
2. On the other screen, open that address in its browser. It shows a 4-digit code and asks the PC
   for permission.
3. The request appears in the setup window (and the tray icon shows a message; click it). Check that
   the code is the same and choose **Allow, view only** or **Allow with buttons**. The screen opens
   the panel by itself and keeps a key for a year.

Per device the setup window says whether it may press buttons; **Allow buttons** / **View only**
changes that at any time, **Remove** locks a device out at once. A view-only screen shows no buttons
and no screens that only have buttons, and the bridge refuses a key from it. A TV starts as view only.
A device with buttons may press the buttons of the panel's views and those a block draws itself where
that block is on a screen (the power distribution's -, +, MIN, MAX and RESET); any other key is refused
with a line in the log.
**Pair with a code** is the other way round: the window shows a 6-digit code to type on the device
(choose **Type a code instead** there). If a firewall is on (ufw or firewalld), the setup window shows
the one command that lets your home network reach the port. On Windows the firewall may ask once,
the first time the bridge opens the port: allow it for private networks.

## A smart TV

Use its own browser (Samsung Internet, the LG browser, or a browser app on Android TV, Google TV or
Fire TV) and save the address as a bookmark or start page. The panel knows a TV by its browser: bigger
letters, a margin for TVs that cut off the edges, **◀ ▶** to change screens and **Cycle** to show the
screens in turn (every 20 s; `?cycle=30` in the address for another pace). With the remote: left and
right (or channel up and down) change the screen, 1–9 pick one, 0 switches between on foot, vehicle
and automatic, up and down scroll, the red button turns cycling on or off. The pointer hides while it
is not moved. `?tv=1` or `?tv=0` in the address forces it on or off. The panel needs a browser of
about 2020 or newer (Chromium 69): Samsung and LG TVs from 2020 on. An older TV gets the tablet
screens below instead. On older TV browsers the themes stay off and the panel keeps its own look. Turn
off the TV's automatic standby if it should stay on.

## An old tablet or phone

An iPad 2 on iOS 9 or a tablet with Android 4 cannot run the panel, so after pairing it gets the
**tablet screens**: big numbers and big buttons with their lamps, nothing heavy, in plain ES5 for
Safari 9 (`dash/lite.html`, `lite.js`, `lite.css`). That happens by itself; any other device opens
them at `/dash/lite.html`. They live in `dashboard.yaml` under `tablets:`: four to start with
(Flight, Ship, On foot, Emotes), each a list of rows of readouts (`speed`, `shields`, `hull`, `h2`,
`health` …) and buttons (`group: vehicle/Flight`, a whole `view`, or `buttons` of your own). Without
EventSource (Android 4's own browser) the page asks for the values once a second (`/dash/state`).
Buttons follow the device's permission, as on the panel.

- iPad: open `http://<pc>:8768` in Safari, then **Share > Add to Home Screen** for full screen without
  the address bar. A home-screen app keeps its own cookies, so pair from that app (it opens on the
  pairing page). Settings > Display & Brightness > **Auto-Lock: Never** keeps the screen on;
  **Guided Access** (Settings > General > Accessibility) keeps it on this page.
- Android tablet: keep the screen on while charging (Developer options > **Stay awake**). With a
  newer Android and browser on it, it runs the full panel instead; `/dash/lite.html` stays there for
  the tablet screens.

## Another computer

The pairing page on a computer also offers a starter for Windows, Mac and Linux. It opens the panel
full screen in a browser profile of its own (Chrome, Edge, Brave, Chromium or Vivaldi; on Linux also
Firefox), so the browser you use yourself stays as it is; the first time it asks for permission like
any other screen.

- Windows: double-click `sc-cockpit-panel.cmd`. F11 leaves full screen, Alt+F4 closes. To start it at
  login: Win+R, `shell:startup`, and put a copy of the file there.
- Mac: `bash ~/Downloads/sc-cockpit-panel.command` in Terminal.
- Linux: `bash ~/Downloads/sc-cockpit-panel.sh`; `--window` for a window instead of full screen,
  `--install` for the application menu, `--remove` to take that away again.
- Raspberry Pi or another fixed screen: `bash ~/Downloads/sc-cockpit-panel.sh --autostart`. It then
  opens at every login (XDG autostart, plus labwc or Wayfire on Raspberry Pi OS). Turn off screen
  blanking: `sudo raspi-config`, Display Options, Screen Blanking.

The starter holds the PC's address and nothing else. Give the gaming PC a fixed address in your
router, or a starter (and a TV bookmark) stops working when the address changes.

## How it is guarded

Only addresses from the home network (private and link-local ranges), a key per device (stored as a
hash in `cache/remote.json`), at most 5 waiting requests (one per address, 5 minutes each), a typed
code that works for 5 minutes and 5 tries, a `Host` that must be an IP address or this computer's name
(against DNS rebinding), buttons only from the panel's own page, only for actions that are on the
panel and only from a device that may press buttons, and nothing else of the bridge on that port: no
`/key/`, no `/status`, no other plugin. It is plain HTTP, meant for your own home network, not for the
internet. Other screens cannot hide the PC panel.

Keys from another screen go to the game like keys from the panel on the PC: through the virtual
joystick, through the game itself (5.0), or through the keyboard with Star Citizen made the active
window first.

## Settings and files

`plugins: {remote: {...}}` in `config.yaml`: `enabled`, `host` (`0.0.0.0`) and `port` (8768). The paired devices are
in `cache/remote.json` (not in git).

## When it is off

Port 8768 stays closed and everything of the bridge stays on 127.0.0.1. Paired devices keep their
key, so switching it on again needs no new pairing.
