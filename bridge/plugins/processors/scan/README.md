# Scan signatures (plugin `scan`)

After a ping your scanner shows a number per contact, the resource signature. Every kind of rock has
its own number and a group of rocks shows it that many times: 17,080 is 4 × 4,270, four iron rocks.
The game does not send that number in its telemetry, so you type it on the panel, and this plugin
says what it is.

- **Switch:** `plugins: {scan: {enabled: false}}` in `config.yaml`, or **Plugins** in the setup window (the
  bridge restarts to apply it). On by default.
- **Status:** tried with Star Citizen 5.0 (24-12-2026).
- **Needs:** nothing; its block is on the [panel](../../../../dash/README.md), here and on other screens.
- **Code:** `bridge/plugins/processors/scan/`; the blocks on the panel are `dash/mod-scan.js` (with the lookup they share),
  `dash/mod-scan_input.js` and `dash/mod-scan_result.js`. The signatures
  themselves are read by the core's `bridge/datacore.py` and `bridge/signatures.py`, which
  `python -m bridge.scdata` uses anyway.

## Use

The block **scan** (the screen *Scanning*, or add `scan` to a screen of your own) has a number pad,
and the answer comes while you type: the rock, how many, and its rarity. OK also sends it to
everyone as `sc_scan_text` (`IRON ×4`), `sc_scan_count`, `sc_scan_kind` and `sc_scan_value`, so
Companion can show it on a key of the Razer. With the panel's keyboard: click the number first, then
type, Backspace and Enter.

- **Where you are:** pick the moon or belt under *Place* and what spawns there goes first, with its
  share (Daymar: 34.7 % of the ship rocks are quartz). From 5.0 the game says where you are and the
  bridge picks it by itself.
- **What you are doing:** when two kinds fit, the one that fits goes first: on foot gems by hand, in
  a ground vehicle the ROC gems, in a ship ship mining (salvage first in the salvage mode).
- **ROC and hand gems** all share one number (4,000 and 3,000), so the number gives the count; at a
  place you chose the list shows which gems spawn there and how often. A salvage panel is 2,000.
- **Group size:** ship rocks come in groups of a known size; a count outside it is marked
  *unusual group size* (12,680 = 4 × quantainium, which comes in groups of 1 or 2).

### Three blocks

The lookup comes in three blocks, so you can put the keys and the answer where you want them:

| Block | What |
| --- | --- |
| `scan` | both: the number, the place, the keys and what it is |
| `scan_input` | only the number, the place and the keys |
| `scan_result` | only what it is, with the number small on top |

They share one lookup: type in `scan_input` (or `scan`) and every `scan_result` on the screen, or on
another screen, follows. The screen *Scanning* has `scan` in a vehicle and the two halves apart on foot;
in the panel's edit mode you put any of them on any screen.

## Where the numbers come from

From your own game files: `python -m bridge.scdata` reads the game database (`Data/Game2.dcb` in
`Data.p4k`) and writes `cache/sc/signatures.json`: the scan signature of every rock and salvage piece
and where they spawn. After a patch the numbers are right once you have run it again. Searching the
archive: `python -m bridge.scdata --list <pattern>`. It needs Python 3.14 (zstd built in) or the
`zstandard` package (the installer adds it). `python -m bridge --check` says whether the file is
there.

## Endpoint

`GET /dash/scan`: the lookup the block uses, on this PC and on the panel for the home network.

## When it is off

The scan block is left out of every screen (also the screens you arranged yourself), and
`/dash/scan` says the plugin is off.
