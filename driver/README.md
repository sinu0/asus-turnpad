# The driver

How the driver works inside: input, state, actions, profiles, D-Bus. Read it before changing `dialpad.py`, `driver/`, `desktop/`, `app_link.py`, `mouse_dial.py`, `physical_dial.py` or `dialpad_dbus.py`. The SpaceMouse has its own page, [spacemouse.md](spacemouse.md); the big picture is in [ARCHITECTURE.md](../ARCHITECTURE.md).

## Modules

`dialpad.py` starts and stops the driver; the work is in `driver/`:

| Module | Holds |
|---|---|
| `loops.py` | The input loops: touchpad, knob, mouse and SpaceMouse |
| `dial.py` | The functions that change the dial's state: menu, lists, selected function |
| `updates.py` | What other threads asked for, applied by the input loop |
| `sources.py`, `spacemouse.py` | The mouse and the SpaceMouse as input sources |
| `keymap.py`, `characters.py` | The keyboard layout in use, held keys, which keys type a character |
| `virtual_device.py` | The virtual keyboard and wheel |
| `actions.py`, `worker.py` | Macros, commands and values on the action thread `dialpad-actions` |
| `hardware.py`, `pointer_hold.py` | The touchpad and its light; keeping the pointer still |
| `window.py`, `profile.py` | The focused application, its profile and context |
| `config_file.py`, `config_sync.py` | `dialpad_dev` and `config.json` |
| `publish.py`, `remote.py` | D-Bus out and in |
| `calibration.py` | The guided calibration |

- All shared data is in one object (`from driver.state import state`). Modules hold only constants and `log`; there is no `global`, and importing `dialpad` starts nothing.
- Calls between driver modules are written `module.function()`, so tests can replace them (`tests/driver_case.py`: `DriverTestCase.replace()`, `set_state()`).
- A lost display ends the driver through `cleanup()` with exit status 1; SIGTERM (`stop_on_sigterm()`) ends it with 0.
- As a service it logs only to the journal, otherwise to stderr (and to the journal with python-systemd). It runs as `asus-turnpad.service` with the system `/usr/bin/python3`.
- `keyboards.py` is the one reader of `/proc/bus/input/devices`: `input_devices_text()`, `parse_input_devices()` (gives `InputDevice` with name, node, vendor, product, key_mask, rel_mask, phys), `has_bit()`, `own_device()`, `keyboard_nodes()` (all 26 letters, the driver's own devices left out). `mouse_dial.find_mouse()`, `config_app/hardware.py` and `diagnostics_report.py` use it.

## Threads and state

- The input loop alone changes the dial's state. Other threads (D-Bus, the config watcher, the window poll) set `state.pending_*` under `driver_state_lock`; `process_pending_driver_updates()` applies them at the start of each touch frame and every 50 ms (`INPUT_POLL_SECONDS`) without one. It also switches the dial off after the inactivity time; a resting finger counts as activity.
- Configuration reloads, application changes and commands wait while the dial tracks a finger or a centre button is down (`gesture_idle=False`); they are applied at the end of the lift frame. Calibration requests do not wait.
- Actions, shell macros and value queries run on the action thread through `enqueue_action()`; never call subprocesses from the touch loop. A job that must not be lost when the queue is full uses `required=True`. One exception is known: on sway, Hyprland and X11 `pointer_hold` runs a program at touch down and lift, with a time limit of 1 s.
- Every time of the loops and every `state.*` timestamp is `time.monotonic()`, imported as `time` so tests can replace it.
- Every send to the virtual device holds `uinput_lock`. `send_key_event()` first releases held scroll modifiers and takes `scroll_modifier_lock` before `uinput_lock`; never call it while holding `uinput_lock`.
- `reset_udev_device()` swaps the virtual device under both locks, releases held scroll modifiers on the old one and destroys that with `close_virtual_device()` (python-libevdev's reference cycles would keep it alive). It runs on the action thread after a reload, on the keymap threads otherwise.

## Touch input

`listen_touchpad_events()` works on whole frames: events are kept per slot and the gesture logic runs once per `SYN_REPORT`.

- Constants: `DEBOUNCE_MS=30`, `SETTLE_FRAMES=3`; the hysteresis is `gesture.hysteresis`. Radius and bounds are computed anew in every frame, so calibration works live.
- `dial_gesture.py` holds the pure maths (angle, slices, `RotationTracker`, `CalibrationSession`), without hardware imports. `RotationTracker.reset()` must run on touch down, lift, in the centre and when the ring is left, or the next touch jumps.
- The dial follows one finger (`dial_touch_id`, chosen by `select_dial_touch()`): the one it already follows, else the newest touch that **started** inside the ring or on the corner icon. `dial_claims()` is asked once per tracking id, in the touch's first frame, and the answer stays in the slot (`claimed`). So a pointer stroke that comes in from outside stays with the pointer until it lifts, and so does a finger that was down when the dial went on, also in Touchpad mode; only the corner's own touch goes on as the dial.
- Other fingers and a resting palm are ignored; lifting the followed finger is a release even while others stay down. A followed touch that the touchpad re-labels `MT_TOOL_PALM`, or that a calibration takes over, ends without choosing anything (`touch_lost`) and is not followed again.
- Never clear `slots` on release: the kernel sends only what differs from the slot's last touch, so `update_touch_slots()` keeps position and tool. It also takes the events of `d_t.sync()` after lost events, and the loop then runs one frame of its own so a lift among the lost events counts.
- Leaving the ring by more than 15 % of its radius (`LEAVE_RADIUS`) in the plain menu clears the highlight, so lifting there chooses nothing. Touchpad mode has no outside and no such way.
- In a selected function a tap on the centre runs its `macro_center`, or goes back to the menu without one; holding it for `gesture.center_hold_time` goes back while still touching.

**Holding the pointer still.** `pointer_hold.py` switches the touchpad off for the desktop while a finger is on the dial (and during a calibration, and while Touchpad mode's dial is on). `hold()` reads the user's setting, notes it in `$XDG_STATE_HOME/asus-turnpad/touchpad-off-<way>.json` (default `~/.local/state`) and switches off. `release()`, the exit (`restore_at_exit()`) and the next start (`restore_at_start()`, called in `prepare()` before anything that can end the driver) give exactly that setting back; the note goes only when the desktop confirms it. A way that failed rests 10 s. A touchpad the user switched off is never touched. The ways are in `desktop/touchpad_events.py`: GNOME's send-events key (also Budgie and Pantheon), KWin's `enabled` property over D-Bus, `swaymsg`, `hyprctl` (which cannot tell the present setting, so there a touchpad the user switched off is on again after a touch of the dial), and on X11 also xinput and synclient; none on niri and COSMIC. Tests: `tests/test_pointer_hold.py`, `tests/test_touchpad_events.py`.

**Light.** `backlight.py`: `commands_for_level()` (0 = light off while the dial works, 1–8 = values `0x41`–`0x48` after `0x01`) and `KeyboardBacklight` (UPower `KbdBacklight` on the system bus, keyboard off = light off); config section `backlight` (`follow_keyboard`, `level`). The driver applies it through `apply_backlight()` on the action thread, never on the touch thread. The driver needs no privileges for it: hidraw through uaccess or the group `input`, I2C through uaccess on DesignWare controllers; the group `i2c` only without logind. A hidraw node that worked before stays in use after an error (I2C for that one command); one that never worked is given up.

**Which touchpad, which layout.** `find_touchpad()` takes a touchpad with one of ASUS's names for a DialPad only when `layout_detect.may_have_dialpad()` says so: the DMI vendor is ASUS, or the table knows the laptop. ELAN makes touchpads for everybody. `choose_layout()` goes by the touchpad's id, because the same model comes with different touchpads (ProArt P16: `2808:0234` and `093A:3014`), then by the laptop's name. The table lists only series with a printed dial (the StudioBooks have the knob). A laptop that is not in it starts with `FALLBACK` and a warning that says to calibrate.

**Calibration.** `CalibrationSession` fits the ring and the centre button from finger traces (`fit_circle`, `angular_coverage`). While `state.calibration` is set the driver gives it whole frames and skips activation and dial actions. A finger that is down when it starts or ends belongs to neither it nor the dial. A calibration that nobody ends stops after 120 s, also without a touch; the settings app cancels it when it closes. `apply_gui_settings()` ignores the geometry in `config.json` only when it belongs to another layout (`device_name`) and equals that layout's own file values; a measured ring stays, also when a newer laptop table names another layout for the laptop.

## The other input modes

**Touchpad mode** (config `emulation`: `enabled`, `corner`, `center_size`). Read once at start. Any touchpad (`layout_detect.is_touchpad()`), no hidraw or I2C: `send_value_to_touchpad()` sends nothing. The geometry comes from `dial_gesture.emulated_dial()`: the ring is the whole touchpad, the centre `center_size` % of the shorter side, the corner 15 mm, `x_scale` evens out unequal axis resolutions. While the dial is on, `set_emulated_dial_owns_touchpad()` grabs the evdev device and holds the pointer (on the action thread), so libinput starts afresh when it gets the touchpad back. Every touch is the dial except one that starts on the corner. The driver starts with the dial off and refuses calibration. Tests: `tests/test_emulation.py`.

**Mouse-only mode** (config `mouse`: `enabled`, `device`, `toggle_key`, `motion`, `motion_radius` 50–2000). `mouse_mode` is read once at start and wins over `emulation`: no touchpad is opened (`d_t`/`fd_t` are `None`), nothing is sent to one, no calibration. `mouse_dial.py` is pure:

- `find_mouse()` returns `MouseNodes(wheel, key)`. The toggle key may come from another event node of the same device, such as a mouse's keyboard part (`same_device()` compares Phys); that node is opened as `state.mouse_key_device`, read for the toggle key only and never grabbed. A mouse chosen by name is used without the key too (`key` is None): a keyboard shortcut switches the dial then. `device` is part of the name, `""` the first mouse with the key and a wheel. The driver's own devices are skipped.
- `MouseDial` turns the toggle key, `REL_WHEEL` notches (down = clockwise, `REL_WHEEL_HI_RES` ignored), `BTN_MIDDLE`, `BTN_LEFT` and `BTN_RIGHT` plus `tick(now)` into `toggle`, `rotate`, `center_press`, `center_hold` (once, middle button only), `center_release(duration, hold_fired)` and `back`. The left button is the centre too; its release always has duration 0, a tap. One centre button at a time.
- `MousePointer` is the optional motion: the dial's angle is the direction the hand moves over the last `motion_radius / 2` counts of travel (up = 0, right = 90), one turn of the dial per lap whatever its size. After `reset()` there is no angle (`in_dead_zone`) until the hand has travelled 35 % of `motion_radius`. A wiggle with a net movement under 25 % of its travel keeps the angle. `jumped` says that the hand reversed (more than 100°): the driver starts the `RotationTracker` again instead of counting a turn.

`listen_input_sources()` runs on the main thread instead of the touch loop: one `select` with a 50 ms limit over `InputSource.handles` of the connected sources (`MouseSource`, `SpaceMouseSource`). Each looks for its device every 2 s and drops it on `OSError`. `CenterGesture` is their shared centre button. The sources call the same state functions as the touch loop: `rotate_dial()`, `rotate_menu_highlight()`, `move_submenu_highlight()`, `rotate_selected_function()`, `release_center()`, `leave_function()`, `highlight_menu_slice()`, `turn_selected_function()`. The mouse is grabbed while the dial is on (`set_mouse_grab()`, under `mouse_lock`; `close_mouse()` at the end), except while the SpaceMouse opened the dial (`InputSource.opened_dial`, `MouseSource.drives`): then it stays a mouse. It is switched over only while no key or button of it is down (`MouseSource.pressed` is empty), so the desktop sees both press and release. The press of the toggle key itself still reaches the desktop; a key it does not know, such as F13, avoids a side effect.

**The physical ASUS Dial** (`physical_dial.py`, pure, `tests/test_physical_dial.py`): the knob of the ProArt StudioBook, hidraw `ASUS2020` (0018:0B05:0220).

- DialPad laptops can have the same device (seen on the PX13), so `find_hidraw()` answers only when the product name contains "StudioBook". Never drop that check: a found knob switches the touchpad's DialPad off.
- Read once at start, not with Touchpad or Mouse-only mode on; it wins over SpaceMouse mode and needs no recognised touchpad (`touchpad_free`: its listener then runs on the main thread, otherwise on the thread `dialpad-knob`).
- Reports run on the action thread (`physical_dial_event()`) through `rotate_dial()`, `release_center()` and `go_back()`. The listener applies pending updates while the knob rests and looks for a lost node every 2 s.
- The `dial-debug` log lines (level DEBUG, see PORTING.md) stay until the H5600 reporter confirms pressing and holding (sinu0/asus-turnpad#5).

## Keyboard layouts and shortcuts

- With `shortcuts_by_character` (new configurations) a letter, digit or punctuation key in a macro is the character it types on a US keyboard. `virtual_device.resolve_evdev_keys()` finds its key, and the Shift or AltGr it needs, in the keymap in use (`state.character_keys`, made by `characters.py`), then in a Latin layout of the keymap, then at the US position. Shift with a character that needs a modifier itself in this layout means the shifted US character (Shift+= is +). Without the setting (older files) names are key positions.
- `keymap.follow_layout()` follows the layout in use: on Plasma Wayland `keyboard_layout.follow_kwin()` (`org.kde.keyboard`, `/Layouts`, `org.kde.KeyboardLayouts`; there only while several layouts are set), else `follow_gnome_sources()` (the `changed` signal of GNOME's input sources). The index is `state.layout_index`. On X11 every `MappingNotify` loads the keymap again. On sway, Hyprland, niri and COSMIC the first layout counts.
- `wl_seat_capabilities_handler()` asks a seat for its keyboard only when it has one: mutter 51 crashes otherwise.
- Without pywayland the keymap is compiled from the desktop's settings (`keyboard_layout.rule_names()`: GNOME, localectl, `XKB_DEFAULT_*`).
- `listen_keyboard_events()` follows Ctrl, Shift, Alt and the co-activator keys on every keyboard, also on one plugged in later. It only follows keys in `modifiers`, which `enable_config_macro_capabilities()` fills.

## Actions

- Macros run through `actions.run_shortcut()` and `config.runtime.MacroExecutor`; shortcuts are the legacy adapter's dictionaries with `{"macro": [...]}`.
- `launch.py` starts Command and Shell steps in a `systemd-run --user --scope` of their own, so they survive driver restarts, and waits at most 2 s. A launcher's last step is started with `wait=0`, so its window never holds up the next action; turning steps wait, because each may read the value the step before wrote. A program that ends with an error leaves a line in the journal.
- A function without turning actions is a launcher: `select_multifunction_segment()` runs its tap action straight from the menu.
- Value commands get 2 s; one that prints nothing shows no value. A value that arrives after its function was left is dropped (`function_is_shown()`).
- The driver services set `NoNewPrivileges=yes`, and a PATH with `/usr/local/bin`, `~/.local/bin` and the Snap and Flatpak folders. `NoNewPrivileges` stops accidental use of sudo by dial commands; a command can still ask the user's service manager for a process without it, so the list of commands shown at import is the protection.

## The dial's behaviour

- `mode`: `multi` (radial menu) or `single` (one function bound, `single_function`). `sensitivity` divides rotation thresholds, `scroll_speed` multiplies scroll units, `remember_last` reopens the last function.
- `last_function_by_app` holds `(group, function)` per application, keyed `(app, context)` while a context is in force (group `None` in the menu). Going back to the menu or to a group's list forgets it. A focus change never keeps the function of the application before.
- **Groups**: choosing a group's sector opens its list (`open_submenu()`; `state.submenu` = the group's title, `submenu_index`). Turning moves the highlight one item per `SUBMENU_STEP_DEGREES / sensitivity` and stops at the ends; lifting the finger keeps the list; a centre tap runs `select_multifunction_segment()` on the highlighted item (a launcher runs and the list stays). Holding the centre runs `leave_function()`: one level back, from a function to its list, from the list to the menu. Look titles up with `profile.function_entry()` (the open group first, then the menu), never with `app_specific_shortcuts[title]`.
- **Held keys**: `shortcuts_for_modifiers()` runs a function's entries for a held Ctrl, Shift or Alt, otherwise the plain ones. `held_tresholds` carry the rotation step of a held key, which is not capped at `SCROLL_TRIGGER_DEGREES` for scrolling.
- **Session**: `desktop/login_session.py` follows logind. `LoginSession` looks up the user's present graphical session, `LockedHint` and `Active` again at every change, so the session after the next login counts; without logind or a graphical session the user counts as present. While the session is locked or not in front, `state.session_away` is set: the dial goes off through `queue_control()`, `activate_dialpad()` refuses, SpaceMouse buttons do nothing and Control commands are dropped, except `dial-off` (`tests/test_login_session.py`).
- **Dial look**: the driver merges the overlay overrides of profile and function (`overlay_look()`) into `details.look`; the menu uses the profile's. The dials resolve the rest, see [overlay/README.md](../overlay/README.md).

## Focused application, profiles and contexts

- `desktop/active_window.py`: backends registered with `@backend`, tried in order, return `WindowInfo(app_id, binary, title)`. A failed one rests 2, 4, 8 … 30 s (`rests=False` only for x11); `_output()` and the GNOME call wait at most 2 s. `check_window()` gives an answer to the input loop only when it changed, and polls every 2 s while pushes name the window. A change waits while a gesture runs, so no action runs in the new application.
- `window.profile_for_window()` takes the exact id over all profiles before a partial match, and never looks at the title. `polled_application()` uses the program's path only where it alone selects a profile.
- After a push over D-Bus (`state.focus_pushed`) only pushes name the application, until the driver restarts. For a push without a title (`SetActiveApplication`) the polled title still selects the profile's context. AT-SPI is only the fallback: its events are ignored once a push or a desktop backend named the application (`focus_known`).
- **KDE Plasma 6** has no `activeWindow` call any more, so `desktop/kwin_script.py` loads a KWin script (`start_kwin_script()` in `driver/window.py`) each time `org.kde.KWin` appears on the bus (`watch_kwin()`). Its `windowActivated` handler calls `SetActiveWindow(desktopFileName || resourceClass, caption)` and follows `captionChanged` of the active window only. Plasma Wayland only (on KDE X11 the x11 backend polls), only with an `XDG_RUNTIME_DIR` (a private 0700 directory, checked). `KWinScript.load()` runs `unloadScript`, `loadScript` and `start`, tries again after 2, 5 and 15 s, one load at a time; the script is unloaded when `start` fails, on `cleanup()` and when the driver stops while it loads. `tests/test_kwin_script.py` uses a fake bus.
- **Contexts**: `select_profile_context()` runs in `window_was_changed()` with the window title and the mode the app link reports. The first context whose conditions all hold wins (it needs at least one), none = the plain profile. The dial restarts only when the menu titles differ. `profile_meta()` is a dict of its own per context, and the SpaceMouse's layer and hidden-button logic watches its `id()`. The data model is in [config/README.md](../config/README.md#contexts).
- **Profile offers** (`app_suggest.py`, `desktop/notifications.py`): on a real focus change to an application without a profile whose id matches a pack (`presets.pack_for_app()`), `suggest_profile()` offers the ready profile once per application id (remembered in `~/.config/asus-turnpad/suggested.json`, written before the offer): `suggest` in DriverState for about 20 s, and a notification whose button *Create profile*, or a click on it, runs `config_app/main.py --add-profile <app id>` for as long as it is there. The id is the focused application's own; the pack's only when the program's name does not lead to the pack. Not after configuration reloads. An offer whose notification could not be sent is made again in the next run (`Suggester.unsent()`).
- `desktop/color_scheme.py` (light or dark) is asynchronous: the XDG portal is asked whenever it appears on the bus, gsettings answers until then. `desktop/pointer.py` knows the pointer's position for the layer-shell dial (Hyprland only). `desktop/gnome_settings.py`: `open_settings()` gives a Gio.Settings, or None on desktops whose compositor does not read GNOME's keys. `desktop/xauthority.py` finds the user's newest `/tmp/xauth_*` file.

## App link

`app_link.py`, started by `start_app_link()` in `driver/remote.py`: the driver is the server of the Unix socket `$XDG_RUNTIME_DIR/asus-turnpad-apps.sock` (`config.identity.app_link_socket_path()`, twin `SOCKET_NAME` in `integrations/blender/turnpad/protocol.py`), in a thread of its own. The message format is described at the top of `app_link.py`. Rules:

- The socket has mode 0600 in a runtime directory that must be the user's alone (no symlink, right uid, no group or other bits). No runtime directory = no link, never `/tmp`. Peers are checked with SO_PEERCRED. A stale socket is removed, a live one of another driver left alone.
- Lines of at most 64 KiB (a longer one drops the client); nothing counts before `hello`; a catalog of more than 500 commands is ignored and the old one stays. An unexpected error drops the client it came from and the server goes on.
- **Nothing received is ever executed by the driver.** `AppLink.run(window_id, id)` sends a `run` only when exactly one client matches the focused window (`app_matches()`: `blender` is `org.blender.Blender.desktop`, `/usr/bin/blender`, `Blender`) and the id is in that client's own catalog. Otherwise it answers `no-client`, `several-clients`, `unknown-command` or `busy`.
- `run_app_command()` (action thread) then presses the step's fallback keys; without keys it logs and sets the DriverState `notice`. A failed `result` sets a notice too.
- The context is that of the client that spoke last. A change (`hello`, `context`, gone) sets `pending_context_refresh`, so the input loop looks at the contexts again.
- Used by the macro step `app` (`command`, optional `keys`) and the SpaceMouse action `app`. `tests/test_app_link.py` speaks the wire format. The Blender side: [integrations/blender/README.md](../integrations/blender/README.md).

## D-Bus contract

| Item | Value |
|---|---|
| Bus name / Interface | `io.github.sinu0.AsusTurnpad.Driver` |
| Object path | `/io/github/sinu0/AsusTurnpad/Driver` |
| Signal | `OverlayState` – signature `bsasasidsbbb` (enabled, title, titles, icons, value, value_angle_start, unit, center_pressed, value_show_only_progress, touching). Keep it fixed for older extensions |
| Signal | `OverlayDetails(s)` – JSON, see below |
| Signal | `DriverState(s)` – JSON, see below |
| Signal | `CalibrationProgress(s)` – JSON of `CalibrationSession.state()` plus layout, touchpad_max_x, touchpad_max_y and the latest `point` |
| Methods | `SetActiveWindow(ss)` (application id, window title), `SetActiveApplication(s)` (the same without a title; drops a pushed one), `GetAppCommands(s) -> s` (JSON `{app, name, version, connected, context, commands[]}`, while connected also `addon`, the add-on's own version, `""` when it does not tell it, for a link application name or desktop id; not connected = the last catalog seen, unknown = empty), `GetStatus() -> a{sv}`, `GetOverlayDetails() -> s`, `ReloadConfig() -> b`, `StartCalibration() -> b` (false in Touchpad and Mouse-only mode), `CancelCalibration() -> b`, `Toggle() -> b`, `GetDriverState() -> s` (the JSON of the last `DriverState`), `Control(s) -> b` |

`tests/test_dbus_contract.py` checks every caller against the interface. `dialpad_dbus.py` started alone emits one invisible state and exits. The service tries again every 5 s until it is stopped, when the session bus is slow, its name is still taken or the connection is lost; its main loop runs between the attempts too, because the signals of logind and UPower arrive in it.

**OverlayDetails**: profile, mode (`multi`/`single`), colors[] (menu order), color, hints {cw, ccw, center}, hold_returns, pointer (degrees, -1 = none), look (profile, group, then function overrides of `config.schema.OVERLAY_RULE_KEYS`; `{}` = the defaults), icon (the selected function's), parent (its group, `""` = none), submenu (`null`, or the open list: title, index (its menu sector), items[], icons[], colors[], selected). While a list is open `OverlayState` carries the menu titles and the highlighted function as title, so older extensions show the menu. Sent with `send_to_socket({"details": {...}})`, before `OverlayState` in the same idle callback; a payload with details only emits no `OverlayState`, and details never go to the Unix socket of the X11 window.

**DriverState**, for programs that follow the driver: profile (`""` = none), app (as last detected), dial, mode, group (the open list's title), function (`""` = in the menu), modifiers (`Ctrl`/`Shift`/`Alt` held by SpaceMouse buttons), keys_held (other keys held by `key_hold`), spacemouse, spacemouse_device, layer, motion (`{sensitivity, rotation, translation}` of the focused application), config_revision, app_link (the focused application has a connected add-on), app_context (`{mode, label, detail}` or `{}`), context (name of the profile context in force), suggest (pack on offer, about 20 s), notice (`{id, text}` of the last app command that could not run, about 6 s; the id grows). It is sent only when the text changes: `emit_driver_state()` compares the sorted-key JSON, so `publish_driver_state()` is cheap to call often.

**Control** is a dial command from another program; `true` = understood, not that it changed anything. `dialpad_dbus.parse_control()` reads it, `queue_control()` stores it under `driver_state_lock` and `apply_control()` runs it on the input loop, after a gesture. `Toggle` goes the same way. At most 32 commands wait; the oldest are dropped. A command counts as use of the dial for the inactivity time. Grammar:

- `toggle`, `dial-on`, `dial-off`, `select`, `back`, `rotate:N` (N -10..10 except 0, clockwise when positive, only with the dial on)
- `function:N` (menu slot from 0, switches the dial on), `function=TITLE`, `group` (the first one), `group=TITLE`
- `button:INDEX`: the press action of a SpaceMouse button, in the active layer; `false` for `modifier`, `key_hold`, `none`, hold layers and unbound buttons
- `mute:MS` (0..5000): silence the other spacenavd clients for MS milliseconds, 0 ends it. It is a lease, granted at once, so a program that crashed lets go by itself. Only in SpaceMouse mode with spacenavd protocol 1, else accepted and ignored.

**ReloadConfig** reads and converts `config.json` at once (`read_gui_config()`); `false` = unusable, the driver keeps what it runs. At the start there is nothing to keep: when only profiles are unusable, mode, geometry and timings still apply (`settings_without_profiles()`) with the default functions. The input loop applies it between gestures. `GetStatus()` has `config_revision` (first 12 hex digits of the applied file's SHA-256, `""` = the default functions without a `config.json`), `config_error` (why a newer file was not applied) and `config_pending`, and `emulation`, `mouse`, `mouse_device`, `spacemouse`, `spacemouse_device`, `touchpad`, `layout`.

The driver reads `dialpad_dev` again only when its version (`config_file.file_version()`: inode, time, size) is not the one it last read or wrote.

## The X11 window

`dialpad_ui.py` (PySide6) is the dial of X11 sessions, in `asus-turnpad-ui.service`, only installed by `install.sh`. It reads newline-delimited JSON from a Unix socket and applies only the keys present. It binds the socket again when the file was removed. The driver's side does not block: messages for a window that hangs are dropped. `tests/test_x11_window.py` paints it offscreen (needs PySide6).

## Tests

`tests/test_touch_loop.py` (side effects of the touch loop), `test_driver_lifecycle.py` (`dialpad.main()` and `cleanup()`), `test_driver_reload.py`, `test_dial_actions.py` (macro steps, launchers, shown values), `test_mouse_dial.py`, `test_mouse_source.py`, `test_active_window.py`, `test_focused_profile.py`, `test_contexts.py`, `test_app_suggest.py`.
