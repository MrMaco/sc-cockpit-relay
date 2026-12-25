# The game's log (plugin `gamelog`)

Star Citizen writes a log next to the game, `Game.log`, with things the telemetry does not send.
Every two seconds this plugin reads what the game added to it and passes on what it finds: your gear
and helmet, a respawn, the game's HUD notifications, and, while no telemetry comes, why not.

- **Switch:** `plugins: {gamelog: {enabled: false}}` in `config.yaml`, or **Plugins** in the setup window (the
  bridge restarts to apply it). On by default.
- **Status:** tried with Star Citizen 5.0 (24-12-2026).
- **Needs:** nothing. The death recap of the plugin [`blackbox`](../../processors/blackbox/README.md) uses its
  respawns and notifications. The [panel](../../../../dash/README.md)'s gear block comes with this
  plugin: only `Game.log` fills it.
- **Code:** `bridge/plugins/sources/gamelog/`; the readers `bridge/gamefiles.py` (finding and following
  `Game.log`, and the old logs in `logbackups/` for the missions window) and `bridge/loadout.py` (the
  gear) stay in `bridge/`, because the setup window and `--check` read the logs too.
- **Data it offers** ([offers and wants](../../../../docs/plugins.md#offers-and-wants-the-data-plugins-hand-each-other)):
  `log.notification`, `log.mission`, `log.respawn`, `log.vehicles`, `log.party`, `log.gear`. It is a source: it keeps
  nothing of its own.

It reads `Game.log` of the channel in `config.yaml` (for LIVE
`.../StarCitizen/LIVE/Game.log`); with `--demo` the gear comes from the demo, with `--replay` there is
no `Game.log`.

## Gear on foot

The telemetry says nothing about gear, but `Game.log` writes a line each time an item goes to a slot
of your character. The plugin follows those lines and the panel's `gear` block shows what you wear and
carry: helmet, core, arms, legs, undersuit, backpack, what is in your hands, the sidearm and the
weapons on your back, pens, throwables, ammo and tools. The names come from the
game's texts (`python -m bridge.scdata`), for example "Lamont Corvus Undersuit".

Every slot has a light: green when something is in it, an open ring when it is empty. The helmet row says where the helmet is: **on your head** (green),
**in your hand** (amber) or **off**, and blinks red with "no air!" when it is not on while there is
no breathable air. On or not comes from `sc_helmet`, in which the bridge combines the log, the HELMET
key and, outside without air, the oxygen; where the helmet is when it is not on comes from the log.
So the panel and the Razer HELMET key always agree.

What the log does not say: an item you put in the backpack or drop, or a med pen you use. A helmet
taken off and put away therefore shows "In your hand" until something else goes into that hand; med
pens, grenades and magazines leave the hand after 15 seconds. A new spawn starts the list over. If
CIG drops these lines from the log in a patch, the list stays empty.

## Respawns and notifications

A new loadout in the log after you went down means you respawned; the game's HUD notifications
("Incapacitated" and the rest) are in the log too. The plugin offers both (`log.respawn`,
`log.notification`) to the plugins that want them, so the
death recap can say "You died ... Respawned at ..." (see [`blackbox`](../../processors/blackbox/README.md)).

## Contracts and blueprints

The log also has a notification for every contract you accept, complete, fail or lose, and for every
blueprint you get ("Received Blueprint: …", right after the contract that gave it). The plugin offers
those (`log.mission`), with the contract's title, to the plugins that want them; the plugin
[`missions`](../../processors/missions/README.md) shows what the contract you took can still give you. Only these
notifications go on, so nothing of other players (a shared contract's sender) does.

## Your vehicles

When you log in, the game fetches your vehicles and logs how many it got ("Retrieved 30 entitlements
out of 30 vehicules"). The plugin offers that count (`log.vehicles`: the time, how many it listed, the
total), no names and no account number; the plugin [`fleet`](../../processors/fleet/README.md) compares it
with the ships in your fleet.

## Pens, throwables and ammo

The telemetry says nothing about your pockets, but Game.log names every item that goes into one, by its
class: `crlf_consumable_healing_01` in `oxyPen_attach_1` is a MedPen in an oxy pen slot. The gear block
shows what is in the pockets by name, not by the kind of slot: **Pens** (the med and oxy pen slots),
**Throwables** (the grenade slots) and **Ammo** (the magazine slots), for example "3× MedPen (Hemozal)",
"2× Green QuikFlarePro" (a glow stick) and "Cambio SRT Canister". The names come from the game's texts;
for an item whose name key is not its class (a glow stick's class is `Carryable_1H_CU_Glowstick_Blue`, its
name "Cyan QuikFlarePro") **Read the game files** writes the name key to `cache/sc/gear.json`. An item the
game's texts do not name shows as "1 pen", "1 throwable" or "1 magazine". The values `gear_medpens` and
`gear_oxypens` count by what the item is (its type in `gear.json`: FPS_Consumable/MedPack and OxygenCap),
by the slot when `gear.json` does not know it.

Game.log names an item when it goes in, not when you use it, and not what is already in a piece of armour
you put on. Which piece holds which pockets comes from the game data (the rrs specialist heavy and kap combat
light sets, the explorer and odyssey undersuits, 24-12-2026): the core grenades and magazines, the legs med
and oxy pens and tools, an undersuit magazines, tools and pens. When a core or legs go on or come off, their
pockets are counted again from what the log names from then on (what came in the same go stays), with the
line GL01 ([log codes](../../../../docs/log-codes.md)); the undersuit's pockets go with the rest when it
changes (below). In Star Citizen 5.0 a slot you empty gets the class `Default` in the log: that slot counts
as empty.

## What Game.log does not say you took off

When you put on another undersuit or flight suit, or take yours off, the game takes off everything else you
wear: armour, helmet, backpack, the weapons on it and what is in its pockets (seen in the game, 25-12-2026).
Game.log names only the suit. So the block does the same: all else goes, except what is in your hands and
what came in the same second (a whole loadout put on at once), with the line GL02 that says what went. The
backpack hangs on the core: a core taken off takes it with it, also GL02. Which cores carry a backpack comes
from `cache/sc/gear.json` (**Read the game files**); without it the backpack stays.

A helmet hung at your hip (`helmethook_attach`) means your head is empty, until a helmet comes on your head
again (`Helmet: off` in the log). If you wear one helmet and hang another at your hip, the block says you
have none: Game.log gives no way to tell.

## Your gear by class

Besides the names on the gear block, the plugin offers what you wear by slot as the game's class names
(`log.gear`: helmet on your head, core, arms, legs, undersuit, backpack; empty when a slot is), each time
it changes. The plugin [`figure`](../../processors/figure/README.md) uses it to find the models of your
armour for the body status figure.

## Your ships by their number

When you get a ship from a terminal, the game logs its vehicle entity id (`SetVehicleSpawningInformations`) and
soon names it with its class (`GAMA_Hyun_<id>`). Your own ship keeps that number across sessions until you
claim it: a claim or a wipe gives a new one (your logs of 12-11 to 25-12-2026: one Galaxy kept its number
through 11 sessions and 27 retrievals). The plugin tells the core's power pips which ship of a class you got,
by the number's hash (from which the number does not come back), so the pips start where you left that ship,
as in the game; `bridge.log` says `Ship retrieved (Game.log): GAMA_Hyun, …` with the class only. The number
itself is not kept and never logged. A claim line names only an entitlement of your account, nothing about the
ship, so it is not used.

## Your party

The game logs every party change as a HUD notification: you joined or created a party, someone joined
or left, came online or went offline, a new leader, an invite, a launch, the party disbanded, you were
removed. Most of these hold a player's name, and they take two lines in the log (the title, then the
text). The plugin turns each into a kind of event (`gamefiles.party_note`) and offers only that
(`log.party`: the time, the kind and a number), never the name. Whether a new leader is you is worked
out by comparing with your handle in memory.

The game also logs a party marker for every member it loads for you, your own included, and none
outside a party; each marker line carries that member's player id. The plugin passes on only how many
are loaded (kind `markers`). The plugin [`party`](../../processors/party/README.md) shows the party on the
panel and in Companion.

## Who you are

The login line of `Game.log` has your handle. The plugin hands it to the bridge, which keeps it in
memory only: it goes into no file and no log line, and the panel shows it only with
`identity.show: true` (see *Your handle* in the [main README](../../../../README.md)).

## Why the telemetry does not come

While the bridge has no telemetry, the plugin looks in `Game.log` for the reason and says it once per
change, in the bridge's log and on the panel's link lamp:

- `<Register Service> Service 'sc.game.telemetry.v1.GameTelemetryService' registered`: the game runs
  its telemetry service; data comes once your character has spawned (`<Initializing Game Telemetry>`).
- `<GRPC Server> No services configured`: this game build starts no telemetry service at all, so
  nothing on your PC can get data out of it. Several 5.0 PTU builds of late November 2026 did this
  (up to at least build 13340069 of 2 December); PTU build 13461600 and LIVE 5.0 (19 December) have
  the service. The bridge connects by itself as soon as a build starts the service again.
- the game was closed, or has not started yet.

The setup window and `python -m bridge --check` read the same lines themselves, also while this plugin
or the bridge is off.

## When it is off

`Game.log` is not read by the bridge: the gear block is on no screen, the helmet only follows the HELMET
key and the oxygen, the death recap does not see respawns or the "Incapacitated" notice (it still
sees your health), the plugin `party` gets nothing (the party block says you are not in a party), and the
bridge's log does not say why no telemetry comes.
