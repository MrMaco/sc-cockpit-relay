# Own vehicle models

The panel's **Ship model** screen draws a wireframe of the vehicle you sit in, with the shield
faces around it. After `python -m bridge.scdata` that is the game's own model of the ship, read from
your `Data.p4k`, with its thrusters, guns and landing gear; without it, a generic shape for the kind
of vehicle (ship, ground vehicle, gravlev bike, boat). With a file here it draws your own model
instead: one piece, so without the gear going in and out or the thrusters lighting up.

## Adding a model

1. Take an STL or OBJ file of the ship, for example the one you 3D-print.
2. Name it after the ship's class as the game reports it, for example `AEGS_Vulture.stl` or
   `GAMA_Hyun.obj`. The bridge log shows the class each time you take a seat:
   `Ship: AEGS_Vulture (vehicle type: spaceship)`.
3. Put it in this folder. The panel picks it up the next time you sit in that ship; no restart.

A file whose name is the start of a class works for every variant: `RSI_Constellation.stl` is used
for `RSI_Constellation_Andromeda` and `RSI_Constellation_Taurus`, unless there is a file for that
variant itself.

The bridge thins a big model out and keeps only the edges that make the shape (the outline and
sharp creases), so a detailed print file works too (up to 200 MB or 3 million triangles). The
first time takes a few seconds; the result is kept in `cache/models/`.

## A model that lies the wrong way

The bridge lays a model on its flattest side with its longest side as the length. If that is wrong
(a bike on its side, a nose pointing backwards), turn it in `models.yaml` in this folder:

```yaml
AEGS_Vulture: {rotate: [0, 0, 180]}                      # degrees around x, y, z
MISC_Hull_C: {file: hull-c-print.stl, rotate: [0, 0, 90]}  # another file name
```

The files in this folder are yours and stay out of git (see `.gitignore`); nothing from the game
is shipped with this project.
