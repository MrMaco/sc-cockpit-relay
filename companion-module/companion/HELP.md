## SC Cockpit Relay

Shows the values of the SC Cockpit Relay bridge (Star Citizen) as variables of this connection.

- The bridge must run on this PC (`python -m bridge`, or the service). It listens on 127.0.0.1:8766.
- Keep the connection name **scb**: the Razer pages of the bridge use `$(scb:sc_speed)` and so on.
- Every variable has its meaning next to it in the variables list.
- New variables in a bridge update appear by themselves after the bridge restarts.
- A few variables stay custom variables, because buttons set them: `sc_op_mode`, `sc_auto_page`,
  the strips (`sc_fader_left`, `sc_fader_right`) and the like.

The connection shows **OK** while the bridge sends values, and an error while the bridge is not running.
