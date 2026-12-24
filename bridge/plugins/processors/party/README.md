# Party (plugin `party`)

Whether you are in a party in the game, how many are in it, whether you lead it, and what just
happened: someone joined or left, an invite, a launch. All of it from `Game.log`, on the panel's block
`party` and in Companion. No names are kept, nothing is written and nothing leaves this PC.

- **Switch:** `plugins: {party: {enabled: false}}` in `config.yaml`, or **Plugins** in the setup window
  (the bridge restarts to apply it). On by default.
- **Status:** tried with Star Citizen 5.0 (24-12-2026).
- **Needs:** the plugin [`gamelog`](../../sources/gamelog/README.md) (data kind `log.party`); its block is
  on the [panel](../../../../dash/README.md), here and on other screens.
- **Code:** `bridge/plugins/processors/party/` (`state.py`: what the log lines add up to); the log lines
  themselves are read in `bridge/gamefiles.py` (`party_note`, `GameLog`). The block is `dash/mod-party.js`
  and `dash/mod-party.css`.

## What it shows

| Value | What it is |
| --- | --- |
| `sc_party` | 0/1: you are in a party |
| `sc_party_members` | how many are in it, you included; at least this many |
| `sc_party_here` | party members the game has loaded for you, you included (0 while changing servers) |
| `sc_party_lead` | 0/1: you lead the party |
| `sc_party_event` | what happened in the last minute: `joined`, `created`, `left`, `member_joined`, `member_left`, `member_online`, `member_offline`, `leader`, `launch`, `launch_ask`, `invite`, `invite_expired`, `declined`, `disbanded`, `kicked`; empty otherwise |

The block shows a light and "In a party" or "Not in a party", the number of members with "You lead"
when you do, how many of them are loaded around you when that is fewer, and the last event for a
minute. It comes on the screen *Warnings and mission*; put it elsewhere with `party` in
`dashboard.yaml` or in the panel's edit mode.

## How it knows

The game writes a HUD notification to `Game.log` for every party change (seen in logs from October to
December 2026):

| Notification | Kind |
| --- | --- |
| You have joined / You have created, text "party" | `joined`, `created` (you lead it) |
| New Member Joined: … has joined the party. | `member_joined` |
| Member Left: … has left the party. | `member_left` |
| Party: … connected. / disconnected. | `member_online`, `member_offline` |
| New Party Leader: … is now party leader. | `leader` (you lead when the name is your handle) |
| Party Launch; Party Launching: Join Party In PU? | `launch`, `launch_ask` |
| …: Party Invite Received: Accept Invitation? | `invite` |
| Invite Expired; Invitation Declined | `invite_expired`, `declined` |
| Party Disbanded; You have been kicked from the party. | `disbanded`, `kicked` |

The log has no member list. The count comes from two things: who joins and leaves after you, and the
party markers, one per member the game has loaded for you (yours included; none outside a party). The
count is the higher of the two, and a party you join has at least 2. A member who was there before you
and is somewhere else is not counted until the game loads them: hence "at least".

Leaving a party yourself writes no line. All the markers go away, as they also do while you change
servers or wait in the menu after a party launch (seen for up to 5 minutes). So the plugin counts you
out only after 10 minutes without any marker; when they come back, you are in a party again.

The notifications hold player names; the log reader (`gamefiles.party_note`) turns them into a kind of
event before anything else sees them, and compares a new leader's name with your handle in memory. The
marker lines hold player ids; only how many are loaded is passed on.

## What it does not know

Which ships the others fly: the log names a member's ship only when it is destroyed. Sharing ships
between players needs a link between them; the plan for a safe, opt-in, encrypted one is in the
document *Party: sharing ships with your crew*.

## When it is off

The party block is left out of every screen (here and on other screens) and Companion gets no
`sc_party*` values. The plugin `gamelog` still reads the party lines, and passes them to no one.
