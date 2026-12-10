# Volume (plugin `audio`)

Volume up, down and mute for a Companion button (or anything else that can send a POST), so the Razer
can set the sound while the game has the focus.

- **Switch:** `plugins: {audio: false}` in `config.yaml`, or **Plugins** in the setup window (the
  bridge restarts to apply it). On by default.
- **Needs:** nothing.
- **Code:** `bridge/plugins/audio/`.

## Use

| Endpoint | Does |
| --- | --- |
| `POST /audio/up` | volume up one step |
| `POST /audio/down` | volume down one step |
| `POST /audio/mute` | mute or unmute |

In Companion: a button with a Generic HTTP POST action to `http://127.0.0.1:8766/audio/up` and so on.

- **Linux:** through `wpctl` (PipeWire). `audio:` in `config.yaml` sets the device (`target`, the
  default output `@DEFAULT_AUDIO_SINK@`), the step (`step`, `5%`) and the highest volume up goes to
  (`max_volume`, 1.5 = 150 %). `python -m bridge --check` says whether `wpctl` is there.
- **Windows:** with the volume keys of the keyboard (the same as the keys on a media keyboard).

## When it is off

`/audio/...` answers 404 and says the plugin is off.
