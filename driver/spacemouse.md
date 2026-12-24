# SpaceMouse mode inside

Read this before changing `driver/spacemouse.py`, `spacemouse_dial.py`, `spacenav_client.py`, `spacemouse_devices.py` or the `spacemouse` section of the configuration. The user's guide is [SPACEMOUSE.md](../SPACEMOUSE.md); the rest of the driver is in [README.md](README.md), the settings page in [config_app/README.md](../config_app/README.md).

| Module | Holds |
|---|---|
| `spacemouse_dial.py` (pure) | `ButtonMachine`, `LayerState`, `SpaceCap`, `ListStepper`, `MotionSession`, `MuteLease` |
| `spacenav_client.py` | The spacenavd client in the standard library, no libspnav: `StreamParser`, `pack_request()`, `StringAssembler`, `socket_candidates()`, `SpacenavClient` |
| `restore_file.py` | `RestoreFile`: values to give back after a crash (also the touchpad's setting) |
| `spacemouse_devices.py` (pure) | The physical keys and raw indexes: `Model`, `Key`, `MODELS` (`SPACEPILOT_PRO`, `SPACEMOUSE_PRO`, `SPACEMOUSE_ENTERPRISE`), `model_for_name()`, `key_for_index()`, `index_on()`, `index_label()`, `screens_present()`, `spacemice_present()` |
| `driver/spacemouse.py` | `SpaceMouseSource` in the input loop, `run_spacemouse_action()`, the bindings in force |

Tests use `tests/fake_spacenavd.py`, never the real daemon (`socket_candidates()` is stubbed in the loop tests).

The mode works alone (no touchpad needed, `touchpad_free`) or with Mouse-only mode in the same loop. Beside a DialPad or Touchpad mode it is ignored with a warning; an ASUS laptop's touchpad with a DialPad's name (`ASUE ELAN ASUP ASUF ASCE ASCF ASCP` + "Touchpad") counts as a DialPad. Mouse-only mode is the way out: it opens no touchpad.

With both modes on, `SpaceMouseSource.opened_dial` says that the SpaceMouse switched the dial on. The mouse is then neither grabbed nor read as the dial (`MouseSource.drives`): one hand is on each device and the pointer is still needed. Its toggle key works all the same. A dial that the mouse, a shortcut or D-Bus opened is driven by both.

## The device

- **Dual-function keys** (measured on a SpacePilot Pro): the function keys, T, R, F, Roll and ISO tell a short from a long press (about 1 s) themselves. A short press sends its own index with press and release both at the release (12–16 for the function keys, never held). A long press sends another index (17–21, T 6), down when recognised and up when let go. So bind a press action to each and no hold action. The long indexes 3 7 9 11 of R, F, Roll and ISO are inferred, the rest is verified.
- **SpaceMouse Pro (Wireless) and Enterprise**: from spacenavd's `dev.c` (`bnhack_smpro()`, `bnhack_sment()`, the same in 1.1 to 1.4), not tried on a device. spacenavd numbers their keys itself, without gaps, and drops the long presses. The keys have the evdev codes of the SpacePilot Pro's, so a `Key` has the same `id` in every model and `index_on(model, index)` finds a SpacePilot Pro button on another one.
- An unknown model has no `Model`: `generic_model()` in the settings app, only button 0 in the default map. `NO_SPACEMOUSE_3DX_PRODUCTS` are the mice, keyboards and numpads that spacenavd leaves out too.
- **Axes**: raw 0 1 2 = X Y Z, 3 4 5 = RX RY RZ, before spacenavd's swap. Defaults: `tilt_axes` = `[horizontal, vertical]` = `[5, 3]` (right = axis 5 +, towards you = axis 3 +, away = top), `twist_axis` 4 with `twist_invert` true (clockwise = negative), `push_axis` 1 with `push_invert` true (push = negative). The translation axes cross-talk up to ±185 while tilting and are never read.
- `SpaceCap`: tilt gives an angle in the touch convention beyond a 35 % dead zone; twist is a rate added up into a virtual angle beyond 15 %; push has a 50/35 % hysteresis; tilt and twist exclude each other at a dominance of 1.5. `ListStepper` repeats steps through a list.

## Buttons

Config `spacemouse.buttons`: button index as text → `SpaceMouseButton(press, hold, label)`. `label` is the text for a device screen (at most 40 characters, `""` = automatic). An empty map = `default_spacemouse_buttons(device_name)`, on the SpacePilot Pro and while spacenavd names no device: Menu 0 = dial, 12–16 = functions 1–5, 17–21 = functions 6–10, Esc 22 = back, Alt/Shift/Ctrl 23–25 held, Rotation 26 and Pan/Zoom 27 = motion, + 29 and − 30 = faster and slower. No layer is bound. On another model `spacemouse_buttons_on()` moves these to the keys it has: a long press becomes the next row's key (Enterprise) or the `hold` of the same key, and what has no key is left out. `spacemouse_buttons_for(config, device_name)` gives this to the driver, the settings app and the screen; a map with an action of the user's own is never moved. The packs' maps are moved once, when the profile is made.

Action types of `SpaceMouseAction`: `macro modifier key_hold none dial group function select back layer motion app`.

- `ButtonMachine`: without a hold action a press acts at once, modifiers always act at once; a hold action acts after `hold_ms`. It also has the opener logic for release-to-select and the menu that stays open. Only a gesture button (an immediate action or a non-key hold action) ends a menu that waits for its opener; a button that holds keys, is left to other programs, or switches a layer or the motion does not.
- `key_hold` holds `keys` (any evdev keys) while the button is down, from the press or from `hold_ms` on. A key two buttons hold goes up with the last one.
- `none` leaves the button to other programs. A profile's `none` beats the global binding. A button whose press and hold are both `none` is unbound (`spacemouse_binds()`).
- `app` runs `command` of the focused application through the app link, `keys` are its fallback.
- The map in force is `spacemouse_effective_buttons()`: the global map with the profile's (or context's) over it. An entry with only a label names the binding below it and keeps its actions (`merge_spacemouse_buttons()`).
- **Held keys** are reconciled on the action thread: `reconcile_spacemouse_keys()` compares `spacemouse_target_keys` with `spacemouse_applied_keys`. It is idempotent, so late or out-of-order jobs of a full queue cannot leave a key stuck. A key that scroll steps hold stays down for them; `reset_udev_device()` presses `spacemouse_applied_keys` on the new device. Keys are released as they were pressed (`button_keys`), because the keyboard layout may have changed meanwhile.
- A profile without enabled functions but with buttons stays active for its application (`legacy_adapter._buttons_only_shortcuts()`): the dial keeps the default profile's menu.
- An unplugged device (`EVMASK_DEV`), a lost connection and the exit release every key, layer and the cap (`let_go()`).

## Layers

`SpaceMouseAction("layer", layer=name, layer_mode=hold|latch|toggle)`. Maps: `SpaceMouseConfig.layers` and `Profile.spacemouse_layers` (name → button map; `merge_spacemouse_layers()` lays the profile's over the global one per layer). A layer's map lies over the base map.

- `LayerState` keeps a stack; the newest is active and the one before returns when it ends.
- **hold**: while the button is down (`ButtonMachine` kinds `layer_down`/`layer_up`, also as a hold action; chords work). **latch**: the next press of any other button, bound or not, uses the layer and ends it; the layer button again, or another button of the same layer, cancels. **toggle**: until its button is pressed again, also when the layer rebinds that button; another toggle replaces it.
- `SpaceMouseSource.button()` runs `layers.preempt(index)` first (the owner of a latch or toggle only ends it), resolves the binding in the active layer, then `layers.consume()`.
- Latches and toggles also end when the profile or the configuration changes (`id(profile_meta())`, `gui_config`) and on connection loss. The dial opening or closing does not end a layer.
- Control `button:INDEX` honours the active layer and can run latch and toggle layers and motion actions (`run_state_action()`), never a hold layer.
- `shell_commands(profiles, spacemouse_buttons, global_layers)` lists layer macros too. The `spacemouse_*` collectors in `config/schema.py` walk `spacemouse_button_maps()`, contexts included.

## What it changes in spacenavd

Everything below is global for every client and never saved by the daemon. Turnpad never sends the daemon's save, restore or reset requests (`0x3ffe` and up).

- **Muting** (`mute_others`): sensitivity 0 while the dial is on, or while a `mute:MS` lease runs (`spacemouse_mute.wanted(dial, mute_others, now)`). Raw events go on. A cooked value active at that moment may linger for other clients until its axis group is reported again.
- **`hide_buttons`** maps exactly the buttons bound in the base map or any layer of the profile (`spacemouse_bound_buttons()`) to the unused index 63 and gives the others back, again on every focus or profile change and reload (`sync_hidden_buttons()`). A button that is physically down keeps its mapping until it is up. A button read back as index 63 counts as already hidden and is given back as itself. Buttons whose restore failed stay in the file.
- **Cap motion**: `SpaceMouseConfig.motion` and `Profile.spacemouse_motion`, normalised by `motion_rule()`: `sensitivity` 0.1–4, `axis_sensitivity` [X Y Z RX RY RZ] 0–4 (0 locks an axis), `invert` [6], `rotation`, `translation`. They are factors on spacenavd's own configuration, so the default changes and sends nothing. `sync_motion()` runs every pass after the mute decision: it compares `motion_target()` (`effective_motion()` with the application's `MotionSession` on top) with what it last applied, reads the daemon's values once before the first change and sets `motion_values(original, target)`; a neutral target sets the originals back. While muted a motion change updates `saved_sensitivity` instead, so unmuting gives the profile's value.
- Session buttons (`rotation`, `translation`, `faster`, `slower`, `reset`) live in `MotionSession` per application for the driver's run and are not saved; the speed goes through `SPEED_STEPS`.

**The restore file** `~/.config/asus-turnpad/spacenav-restore.json` gets the original values before a change and is emptied when they are back: `sensitivity`, `bnmap`, `motion` (`sens`, `axis`, `invert`) and `pid`.

- `pid` is the daemon's (`daemon_pid()`, SO_PEERCRED). An entry of another process is dropped: a restarted spacenavd has its own settings.
- It is processed on exit, at the next connection (`restore_spacenav_leftovers()`) and at every driver start, also with the mode off (`restore_spacenav_at_start()`).
- A sensitivity of 0 is never taken for spacenavd's own (`own_sensitivity()`).

## The spacenavd protocol

Facts of spacenavd 1.3.1, checked on a SpacePilot Pro. The driver's loop was also run against 1.1, 1.2 and 1.4 with a simulated device; older ones were not tried:

- Socket: `$SPNAV_SOCKET`, `socket =` in `/etc/spnavrc`, `$XDG_RUNTIME_DIR/spnav.sock`, `/var/run/spnav.sock`.
- Events, requests and responses are 32 bytes (8 int32, native order); a response's first int32 has 0x7faa in the high half.
- Handshake: write `0x7faa5501`, the reply is `0x7faa5500 | version` within 300 ms, else protocol 0. The handshake without an answer is repeated on a fresh connection with a longer wait before protocol 0 is believed, so a late reply never lands in the stream; an old daemon took the bytes for a sensitivity, so that is put back to 1.0. Protocol 0 has only the cooked press, release and motion events.
- **RAWAXIS (index, value) and RAWBUTTON (number, press) are broadcast before spacenavd's dead zone, sensitivity, button map and key emulation**, to every client with `REQ_SET_EVMASK` `0x10|0x20`. The button number is the evdev code − 256, except on the models that spacenavd numbers itself (see [The device](#the-device)).
- A string request (`REQ_DEV_NAME`) gets all chunks for one request (24 bytes in data[0..5], data[6] = remaining length, bit 0x10000 on continuations); never send it again per chunk. The name has padding spaces. It is read again on every device event.
- Events that arrive while a request waits are queued, never dropped.
- Motion requests: `REQ_SCFG_SENS` 0x3000 / `REQ_GCFG_SENS` 0x3001 (data[0] float bits), `REQ_SCFG_SENS_AXIS` 0x3002 / 0x3003 (data[0..2] translation X Y Z, data[3..5] rotation, float bits; status in data[6]), `REQ_SCFG_INVERT` 0x3006 / 0x3007 (data[0..5] 0 or 1), `REQ_SCFG_BNMAP` for the button map. Clients read raw × sensitivity × axis sensitivity after the dead zone. A change of settings broadcasts no event.
- A request without an answer raises TimeoutError and counts as a lost connection; the source looks again every 2 s. `SpacenavClient.known_v1` keeps a silent daemon from being taken for protocol 0.

## Blender

Blender 5.2 binds NDOF Menu (its 3D-mouse panel), Fit, the view axes, Roll and +/−, and leaves ISO, 1–12 and V1–V3 unbound. So `hide_buttons` is needed when Menu is the dial. In the Blender profile use `none` for Esc and Ctrl, and `key_hold` for pie menus.
