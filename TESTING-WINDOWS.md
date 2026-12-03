# Testing SC Cockpit Relay on Windows

The Windows support is written and its parts pass the tests with fakes, but it has not run on a real
Windows PC with Star Citizen yet. This list is for whoever tests it first. Note per step: works, does
not work (with the message), or unclear. Send the list and `logs/bridge.log` back (open an issue on
GitHub or send them to Manuel).

You need: Windows 10 or 11, Star Citizen installed through the RSI Launcher, about 30 minutes. A Razer
Stream Controller and Companion are optional (step 8).

## 1. Install

1. Download the project (green "Code" button on GitHub, "Download ZIP") and unpack it, for example to
   `Documents\sc-cockpit-relay`. Or `git clone https://github.com/MrMaco/sc-cockpit-relay.git`.
2. Open PowerShell in that folder (in Explorer: File, Open Windows PowerShell; or Shift + right click).
3. `powershell -ExecutionPolicy Bypass -File install.ps1`
   - [ ] uv is installed (or was already there), `.venv` is made, the packages install without errors.
   - [ ] The Start menu has a folder "SC Cockpit Relay" with four entries.
   - [ ] The setup window opens (an Edge window).
   - [ ] An icon appears next to the clock (maybe under the ^ arrow).

## 2. The setup window

- [ ] "Star Citizen installation" shows your game folder and the channels (LIVE, maybe PTU). If not:
      "Search this PC" and pick it.
- [ ] "Game channel": the button that adds the telemetry lines to `user.cfg` works (a backup appears
      next to it).
- [ ] "Bridge": shows that it is running and starts at login.
- [ ] "Software": vJoy, Companion and Edge are shown correctly.

## 3. Telemetry

1. Start Star Citizen (LIVE), wait until you are in the game, sit in a ship.
   - [ ] The tray icon turns green ("Telemetry live"); its menu shows the ship.
   - [ ] The panel in the browser (tray menu, "Open panel in browser") shows speed, fuel, lamps.

## 4. Keys from the panel

1. Open the panel on your second monitor: Start menu, "SC Cockpit Relay panel".
   - [ ] It fills the second monitor (no frame, no task bar button).
2. In the game, free the mouse (F1 / mobiGlas, or Alt+Tab), click a button on the panel that is a
   key, for example **Lights** or **mobiGlas** (on foot).
   - [ ] The game does it.
   - [ ] Star Citizen stays (or becomes) the active window; the panel did not take the focus.
3. Click **Toggle** in the tray menu ("Show or hide panel").
   - [ ] The panel hides and comes back.

## 5. vJoy (only with vJoy installed)

1. In "Configure vJoy": device 1 with the axes X, Y, Z, Rx and 32 buttons. Restart the bridge (tray
   menu, "Restart bridge").
   - [ ] `logs/bridge.log` says "vJoy device 1 as the virtual joystick".
   - [ ] Star Citizen, Options, Keybindings, Advanced: the vJoy device appears as a joystick.
2. With Companion and the Razer: move the left touch strip in a ship.
   - [ ] The speed limiter in the game follows.
3. A question we do not know the answer to yet:
   - [ ] Does the game react to the vJoy device while another window has the focus?

## 6. Volume

- [ ] The volume buttons (Companion, or `curl -X POST http://127.0.0.1:8766/audio/up`) change the
      Windows volume.

## 7. The keybinds window

- [ ] Start menu, "SC Cockpit Relay keybinds": your bindings are listed; "Make backup" works.
- [ ] With the game closed: change one key, save; the game has it the next time it starts.

## 8. Companion and the Razer Stream Controller (optional)

1. Close Razer Synapse / Loupedeck. Start Companion, import the pages (README, "Set up Companion").
   - [ ] The buttons show the ship's state; pressing them does what they say.

## 9. Other screens (optional)

- [ ] Setup window, "Other screens", Switch on: Windows asks whether Python may use the network
      (allow it for private networks). A phone or tablet can open the panel and pair.

## 10. After a restart of Windows

- [ ] The bridge and the tray icon start by themselves.

Thank you!
