# The screen of a SpacePilot Pro

A separate process, `screen/service.py`, run by `asus-turnpad-screen.service`. Read this before changing anything in `screen/` or its unit and udev rule. The settings page is described in [config_app/README.md](../config_app/README.md), the user's guide is in [SPACEMOUSE.md](../SPACEMOUSE.md).

| Module | Holds |
|---|---|
| `canvas.py` | The panel's buffer: 240×320 RGB565, transposed; `device_surface()` paints in landscape through a matrix, `frame_bytes()` = 512-byte header + pixels, `preview_surface()` for pictures |
| `content.py` | What the screen shows: `resolve()`, `key_entries()`, `bar_chips()`, `change_notice()` |
| `ui.py` | `ScreenUI`, a state machine with the time passed in: the nine screen keys, page picker, quick settings, toast, dimming. Its effects are `control`, `brightness`, `save`, `redraw` |
| `pages.py` | Cairo painters for 320×240; content ends at `SAFE_BOTTOM` 238, because the bezel hides the last rows |
| `preview.py` | `render()`: a page as a picture, never raises; for the settings app and `tools/render_screen_preview.py` |
| `icons.py`, `device.py` | Symbolic icons through Rsvg (none when missing); the USB side through pyusb |
| `service.py` | The process: D-Bus, spacenavd, configuration, rendering |
| `game.py` | The hidden mini-game |

All but `service.py`, `device.py` and `icons.py` are pure. Tests: `tests/test_screen_*.py`.

## Hardware facts

- USB `046d:c629`. Only interface 0 is the screen; interface 1 is spacenavd's, never touch it.
- The configuration's brightness is 0–100 %; `raw_brightness()` maps it onto the raw byte (`RAW_MAX` = 200). Measured: the control transfer takes up to 255 and the backlight gets brighter above 100, brightest around 200; 0 = off.
- `_close_device()` joins the key thread before the USB handle closes; never call `device.close()` directly.

## Content

`content.resolve(config, driver_state, commands)` makes everything from the DriverState:

- The profile, and the context named by `context` (`effective_profile()`): its `segments` replace the dial menu for function slots, its buttons and layers lie over the profile's, its `screen` over the profile's. The name stays the profile's.
- `effective_screen()` = `config.screen` with the overrides (`pages`, `start_page`, `accent`).
- The active layer (`layer_map()`), laid over the base map. Faces the layer does not bind are `KeyFace.inherited` and painted dimmed.
- A `label` wins for a key's title; function slots are the n-th menu entry. `app` faces take the title from the application's catalog (`catalog_index()`), else the prettified id.
- `change_notice()` gives the toast of a new DriverState: a notice by its `id`, a new `suggest`, a motion change; none for the first state and none when profile, app or context changed too. `resolution_key()` says when the faces must be made again.

## The service

- It follows the driver (`OverlayState`, `OverlayDetails`, `DriverState`), sends `Control` for OK, Up and Down, and fetches `GetAppCommands(app)` when the app link comes up or an application is new.
- It is a second spacenavd client (raw buttons for press feedback, raw axes for the motion page) and never changes spacenavd.
- At most 30 frames a second, only changed ones.
- It writes only the `screen` section back (`save_screen_fields()`, after 1 s of quiet).
- SIGTERM paints "Turnpad stopped".
- Exit status: 0 = stopped, or the device was unplugged (udev starts it again); 1 = the screen is plugged in but cannot be opened (systemd tries again); 3 = switched off, no pyusb or no screen (no restart).

## Starting it

The unit has no `[Install]` section. The udev rule for the device (`TAG+="uaccess"`, `TAG+="systemd"`, `ENV{SYSTEMD_USER_WANTS}+="asus-turnpad-screen.service"`) starts it while the device is present. The rule is written by `install_user_groups.sh` (`UDEV_RULE_SCREEN`) and is the same line in `packaging/70-asus-turnpad.rules`. `RestartPreventExitStatus=3`, `RestartSec=2`; `ConditionUser=!@system` keeps the login screen's user manager off the device. `install_screen.sh` and `asus-turnpad-setup` start it when the device is already plugged in. pyusb is optional (package group `screen`).

## The mini-game

The Konami code on the screen keys (Up Up Down Down Left Right Left Right Back OK, `screen.game.Konami`) starts "Space Pilot". Tilt steers, push or OK fires, a hard twist is a smart bomb, Back pauses, Menu leaves. While it plays, the screen does not dim and the service renews a driver mute lease (`mute:3000` every second, `MuteHeartbeat`), so the cap does not move the user's 3D program. It ends when the dial turns on or after 60 s without input. The best score is in `~/.config/asus-turnpad/screen-game.json`. It is a surprise: do not list it in the interface or the user documents.
