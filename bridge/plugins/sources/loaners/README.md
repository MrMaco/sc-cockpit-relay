# RSI loaner list (plugin `loaners`)

RSI's [Loaner Ship Matrix](https://support.robertsspaceindustries.com/hc/en-us/articles/360003093114-Loaner-Ship-Matrix)
for the [fleet page](../../../../README.md#fleet-page): which ship you get to fly while a ship you pledged for
is not in the game yet (a Pioneer gives a Caterpillar and a Nomad). The fleet page shows them under the
pledge they come with.

- **Switch:** `plugins: {loaners: {enabled: true}}` in `config.yaml`, or the card **RSI loaner list** under
  **Plugins** in the setup window (the bridge restarts to apply it). Off by default: it is a part of the
  relay that asks a website something.
- **Status:** tried with Star Citizen 5.0 (24-12-2026).
- **Needs:** the plugin [`fleet`](../../processors/fleet/README.md), whose page has the button.
- **Code:** all of it is in `bridge/plugins/sources/loaners/__init__.py`.

## When it asks

Only when you press **Get the loaner list** on the fleet page, once per press: a plain request for RSI's
support article "Loaner Ship Matrix", through the help centre's own API (the article as JSON), else the
article's page. No account, no cookies, nothing about you goes with it. If RSI's site does not answer it,
save that page in your browser (Ctrl+S) and pick the file with **Pick a saved copy**: the plugin reads the
same table from it. Nothing runs by itself, not at start and not on a schedule.

## What it takes from the page

Per row of the table only the fields of the data kind `fleet.loaner`
([data kinds](../../../../docs/plugins.md#offers-and-wants-the-data-plugins-hand-each-other)):

| Field | What |
| --- | --- |
| ship | the ship you own, as RSI writes it (`Carrack / Carrack Expedition`, `600i Explorer and Executive`, `X1 (+ Velocity, Force)`) |
| loaners | the ships you fly for it (`C8 Pisces`, `URSA Rover`) |
| updated | the date the list says it was last updated (`December 16th, 2026`) |
| build | the game version it names (`4.10.3-live.13165946`) |

The plugin keeps nothing: the fleet page keeps the list in `cache/fleet-loaners.json` (not in git) until
you get it again. The page finds a pledge's row by its name, your name for it or the game's: the same name
first, else the longest one its name starts with (`Dragonfly` for a *Dragonfly Star Kitten Edition*); `w/`
counts as *with*, `and` and `/` give each ship of a row, `(+ LX)` the variants. The list says the date and
game version RSI gave it, so you can see when it is from before a patch: loaners change when ships come
into the game. RSI's notes stand: loaners do not stack, are not yours to keep, and support does not swap them.

## When it is off

The fleet page has no button and no file to pick for the list; a list you got before stays in
`cache/fleet-loaners.json` and the page keeps showing it. Nothing asks RSI's support site.
