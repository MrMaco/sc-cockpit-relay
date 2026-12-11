# Example profiles

Starting points, not settings: nothing here is read until you copy it into place.

| File | For | Copy to |
|---|---|---|
| `sticks-t16000m-extreme3d.yaml` | the author's sticks: Thrustmaster T.16000M left, Logitech Extreme 3D Pro right | `bindings/sticks.yaml`, then adapt it to your sticks |

`bindings/sticks.yaml` is your own file (it is not in git): `bindings.py --apply` writes it into the
game's `actionmaps.xml`, and the plugin `sticks` follows the mode buttons in it. Without it both leave
your sticks as they are. Which devices belong to your setup at all is chosen in the setup window
(Core › Your setup), not here.

`bindings/razer.yaml` is the layout of the Razer Stream Controller pages that the Companion import
files are made from; another button board can use it as it is, or a copy of your own.
