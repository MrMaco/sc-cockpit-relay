# Ship models (plugin `models`)

The ship's own shape on the panel: a wireframe of the vehicle you sit in, with its shield ring, its
landing gear and thrusters, and the same ship seen from above between the faces of the shields block.
The shape comes from your own game files, or from a model of your own (the one you 3D-print, say).

- **Switch:** `plugins: {models: {enabled: false}}` in `config.yaml`, or **Plugins** in the setup window (the
  bridge restarts to apply it). On by default.
- **Status:** tried with Star Citizen 5.0 (24-12-2026).
- **Needs:** nothing; its block is on the [panel](../../../../dash/README.md), and the panel on other
  screens ([`remote`](../../links/remote/README.md)) shows it too.
- **Code:** `bridge/plugins/processors/models/`; the readers stay in `bridge/` because `python -m bridge.scdata`
  uses them too: `scgeom.py` (the game's models in `Data.p4k`), `scanim.py` (their landing and VTOL
  animations) and `models.py` (your own STL and OBJ files, the cache).
- **Settings:** `plugins: {models: {folder: models}}` in `config.yaml`, the folder with your own models.

Reading a model from `Data.p4k` is the heaviest thing the panel does; with this plugin off the bridge
never opens the game's archive for the panel.

## The wireframe

The wireframe is seen from behind, so left is left as from the pilot's seat. The shield ring has four
faces coloured by strength (green, amber below 40 %, red below 15 %) and flashes on a hit; the hull
lines turn amber or red with the hull state and flash on a hull hit. Drag to turn it, double-tap to
go back. Left alone for 3 seconds it turns round (once in about 40 seconds) and tilts between 50
degrees from above and 50 from below (up and down in about 30 seconds), so you see every side: `TURN`
and `TILT` at the top of `dash/model.js`. With reduced motion on in your system it stays still.

The hull and its parts (gear, weapons, thrusters) are drawn filled, like a hologram, with faint lines
over them: the bridge sends their triangles with the lines (at most 4000 for the hull and as many for
the parts together, thinned out piece by piece, so a small piece such as an engine pod keeps touching
the hull beside it; the lines are made piece by piece too, so none stretches across a gap when pieces move
apart as the ship lands), and the panel fills them evenly in the hull's colour (every triangle
the same way round, so a closed part such as a leg is filled too); the gear fades in and out with its
lines, and thrusters at work keep their glowing lines over the fill.
How strong the fill and the lines are is `HOLO` at the top of `dash/model.js`. The generic shapes
stay lines.

With the game's own model the drawing also shows what the ship does:

| | |
|---|---|
| SCM | the ship in the panel's white, with the shield ring |
| NAV | the ship in blue with a soft glow, no shield ring (the shields are off in NAV) |
| Quantum | while the drive spools the glow pulses; in the jump it glows more and streaks go by |
| Landing gear | out: drawn, the ship in its landed pose (see below); in: gone (legs that stay outside the hull stay, faint, folded in); moving: the ship moves from one pose to the other in the 3.4 seconds the game takes, the gear fading in or out (a pose that cannot move: blinking) |
| VTOL | the ship moving into its VTOL pose (thrusters or wings turned) and the VTOL thrusters lit green, with exhaust downwards (a ship without VTOL thrusters of its own: its main thrusters). Only for a ship that has VTOL thrusters or a VTOL pose, or whose VTOL the game was seen to switch: the game reports VTOL on for every ship that cannot do it (Mustang, Pisces, Hyūn, Pitbull, Dragonfly) |
| Boost | the main thrusters glow orange with a flickering exhaust and a longer, fainter flame |

Small flags in the corner name the mode and say *Decoupled*, *Cruise*, *Boost*, *VTOL* and *Gear*.
The shields block draws the same ship from straight above, in the same pose and with the same glow,
thrusters and exhaust.
The colours of NAV and boost are `--nav` and `--boost` in `dash/dash.css`.

The shape is the game's own model of the ship, the one its holograms are made of: after
`python -m bridge.scdata` the bridge reads it from your `Data.p4k` when you take a seat (the lightest
version that still has the shape, with every piece that version leaves out taken from the lightest
heavier version that has it, see `bridge/scgeom.py`) and keeps the lines in `cache/models/`.
Thrusters, guns, turrets, missile racks, pods and landing gear are items of their own in the game:
the bridge puts the ones of the ship's standard loadout on their hardpoints (not what you fitted
yourself; that is not in the telemetry). A light version can leave whole pieces out (on the Hyūn
the arms that hold its engines and the mounts of its guns); those come from a heavier version, the
first time a little slower. After a patch the files move: until you run `python -m bridge.scdata`
again the panel draws a generic shape for the kind of vehicle, as it does without `vehicles.json`.
Reading the models needs zstd, as `scdata` does (Python 3.14 or the `zstandard` package, which the
installer adds).

## Poses: landed and VTOL

Many ships change shape when the gear goes out: the Mustang and the Arrow fold their wings up, the
Defender swings its wings down onto the ground, doors open, legs unfold out of the hull, and a Gatac
Hyūn opens like a tent and stands on its tail (the Syulen too: "vertically orientated upon landing").
The game does that with animations, and `python -m bridge.scdata` reads them (`bridge/scanim.py`):
the ship's Mannequin database says which animations play when the gear goes out (group
`Landing_Gear`, `Deploy`) and when VTOL turns on (group `VTOL`); its `.chrparams` says in which file
each one is (a `.caf` of its own or an entry of a `.dba`). From those it keeps, per node of the hull
or of a landing leg with a skeleton of its own, where it is before and after: the first and the last
key, never the model's own pose, because some models are kept landed and others in flight. They go
into `vehicles.json`, and the panel gets the ship three times on the same scale: in flight, landed
(gear out or moving) and in VTOL, when something moves for those. The landed and VTOL poses are
the same lines as in flight, moved, so the panel moves the drawing from one to the other while the
gear goes out or in; a ship that stands on its tail turns upright on the way.

Two things come from the ship's records in the game's DataCore and not from its animations. Some
legs sit turned on their mount point (the landing system's `rotationalOffset`: -73° for the Hyūn's
four legs, -90° for the Syulen's three), so they are drawn turned the same way and stand on their
pads instead of sticking out of the hull. And some parts move because the gear goes out without
being in the gear animations: the Hyūn's cargo grid slides out on its rails when it lands (its
cargo bay state follows the landing gear and plays `cargo_deploy`), so that animation is added to
its landed pose.

A ship whose legs put it on its tail is drawn standing up; any other is drawn level, also when its
legs would tilt it a few degrees (that is within what the legs in their default pose can say). Legs
drawn as a skinned mesh (`.skin`, many small ships) stay in the pose they are made in; only node
animations are followed. Of the 159 vehicle models in the game (December 2026), 117 move for landing
and 42 for VTOL.

## Your own model

An STL or OBJ of your own (for example the one you 3D-print) in `models/`, named after the ship's class
(`AEGS_Vulture.stl`), comes first: see [`models/README.md`](../../../../models/README.md). Nothing from
the game is shipped with this project: the models are read from your own game files and stay on your
machine.

## Endpoint

`GET /dash/model?ship=<class>`: the model of that vehicle as a set of edges (your own file first, then
the game's), or 404 when there is none (the panel then draws a generic shape for the kind of vehicle).
A game model may have `poses` as well: `landed` and `vtol`, each with its own edges, parts and
nozzles on the same scale. `morph` lists what follows the model in flight line for line (`edges` and
the groups of parts), so the panel can move between them; `turn` [radians, y, z] is the turn about x
(and the move, in thousandths) of a ship that stands on its tail, whose lines then come before that turn.
The panel asks it when you take a seat, on this PC and on other screens.

## Files

| File | What |
| --- | --- |
| `models/` | your own vehicle models, named after the ship's class (not in git; see [`models/README.md`](../../../../models/README.md)) |
| `cache/sc/vehicles.json` | where every vehicle's model and parts are in `Data.p4k`, and what moves for landing and VTOL (made by `python -m bridge.scdata`, not in git) |
| `cache/models/` | the lines of the models read so far (not in git) |

`python -m bridge --check` says how many own models there are, whether `vehicles.json` is there and
whether zstd is available.

## When it is off

The wireframe block is on no screen, the shields block draws the outline of a ship between its faces,
and `/dash/model` answers that the plugin is off. The bridge does not read `Data.p4k` for the panel.
