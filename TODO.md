# TODO

## Physical ASUS Dial (sinu0/asus-turnpad#5)

- [x] Read the StudioBook knob (ASUS2020 hidraw) as the dial, with `dial-debug` logs
- [x] Find where the H5600 knob shows up (hidraw1, ASUS2020, same reports with a 16-bit rotation)
- [x] Fix the settings app not opening on Ubuntu 24.04 and Pop!_OS (event codes of python-libevdev 0.5)
- [x] Test the settings app's first start in CI (Fedora, Ubuntu 26.04 and 24.04)
- [x] Merge master into the branch (Mouse-only and SpaceMouse modes) and use their dial functions for the knob
- [x] Keep the DialPad on laptops that have the ASUS2020 device without a knob (PX13)
- [x] Let the driver start without a recognised touchpad when a knob is present
- [x] Document the physical Dial in AGENTS.md, PORTING.md and README
- [ ] Get the H5600 reporter's answer about pressing and holding the knob
- [ ] Tune steps per detent and the hold time from the logs
- [ ] Remove the `dial-debug` logs once pressing and holding are confirmed

## Release

- [x] Fine control: a rotation step of its own while Ctrl, Shift or Alt is held (#1)
- [x] Publish the first release with the .deb and .rpm packages
- [ ] Publish the PKGBUILD on the AUR (needs the maintainer's AUR account)

## Code review 2026-12-23

Must fix:

- [x] Check value types when config.json, settings or profiles are read; a `null` stops the driver and the settings app from starting
- [x] Show a dialog with the reason when the settings app cannot read config.json
- [x] Switch the touchpad on again when the driver stops in DialPad mode or the action queue is full
- [x] Stop the dial when a SpaceMouse is unplugged with its cap turned (`EVMASK_DEV`)
- [x] Set `last_event_time` in `activate_dialpad()`; a dial opened by a shortcut closes after a second
- [x] Keep the installed layout when `install.sh` or `install_service.sh` runs again
- [x] Recommend python3-xlib and python3-xcffib in the .deb and .rpm
- [x] Use AT-SPI for the focused window only where nothing better answers (sway, niri, Hyprland, X11)
- [x] Read niri's `null` as "no window" instead of a failure
- [x] Define `window_title` at start; an early window change ends the driver
- [x] Let the window poll wait for the end of a gesture like the D-Bus pushes

Should fix:

- [x] Release a held scroll modifier before the next key press
- [x] Apply commands and settings while the knob is idle, and open it again after a read error
- [x] Ask KWin first to switch the touchpad off on KDE
- [x] Keep the layer-shell windows when a monitor goes away (gtk4-layer-shell before 1.3)
- [x] Hide the GNOME dial when the driver leaves the bus
- [x] Keep the command when an "app" step is edited, and edit the chosen one of two equal steps
- [x] Start the packaged driver on sway and Hyprland without a session manager, or say how
- [x] Skip a too deeply nested line in the app link (`RecursionError`)
- [x] Remove or repair the linux-hardware.org layout lookup (`DEVICE_URL` is never set)
- [x] Limit the I2C udev rule to the touchpad's bus

Left open by the fixes:

- [x] Apply D-Bus commands, saved settings and focus changes at once in DialPad and Touchpad mode (they wait for the next touch)
- [ ] Try the SpaceMouse unplug, the KWin touchpad switch and the setup on sway or Hyprland on real hardware and sessions

## Second review and refactoring 2026-12-24

Driver (`dialpad.py`):

- [x] Clean up when a keymap listener ends the driver (SIGUSR1 has no handler)
- [x] Give value commands a time limit
- [x] Take `/tmp/xauth_*` only from files of the user
- [x] Switch the dial off for inactivity on the thread that owns it, not beside a gesture
- [x] Follow Ctrl, Shift and Alt on every keyboard, also USB and Bluetooth
- [x] Split `dialpad.py` into the package `driver/` with one state object; no side effects on import
- [x] Import the driver in the tests instead of cutting functions out with `ast.parse()`

Settings app:

- [x] Show names with `&` and `<` (rows read them as markup)
- [x] Say so when the settings cannot be saved
- [x] Split `config_app/main.py` into one module per page

Runtime:

- [x] Ask a window backend again after a failure, with a time limit per question
- [x] Wait for the key thread before the SpacePilot Pro's USB handle closes
- [x] Write `config.json` through a temporary file of its own per process and flush it
- [x] Unpin layer-shell windows without relying on `hash()`

Installers and packages:

- [x] Write complete udev rules without `/dev/i2c-0` or `/dev/uinput`, with `uaccess` for uinput
- [x] Keep `/etc/group` valid when the group `input` has no members
- [x] Never ask during an unattended install (libinput check)
- [x] Download the bundled layer-shell library from a permanent address
- [x] Require librsvg2 in the .rpm; name every service to restart after an update

Checks:

- [x] Run ruff, mypy (config, overlay, desktop) and shellcheck in CI
- [x] Run the settings app on Ubuntu 24.04 in CI
- [x] Test the syntax of the whole GNOME extension
- [x] Run the layout test without `XDG_RUNTIME_DIR`
- [x] Narrow the broad `except` clauses

One source for both dials:

- [x] Share constants, shapes and icon rules between JS and Python in one JSON file
- [x] Compare `resolveSkin()` and `resolve_skin()` in a test
- [x] Test the D-Bus names and signatures across the driver, the extension and the layer-shell dial

Product:

- [x] Build and publish releases from a tag in CI
- [x] Copy a diagnostic report from the Driver page
- [ ] Translate the settings app (gettext; about 610 texts to wrap, then packaging)
- [ ] Decide whether the settings app follows the light style (it is always dark)

Left for later:

- [ ] Try the split driver by hand: centre hold, Ctrl variants, calibration, sleep and wake, X11, StudioBook knob, SpaceMouse
- [ ] Read the settings again only when `dialpad_dev` changes, not for every file in the config directory (`config_dir_event()`)
- [ ] Lock `config.json` while the settings app or the screen service reads, changes and writes it
- [ ] Keep the app link quiet when no file descriptor is free (`app_link._accept()`)
- [ ] Follow keymap changes after the start on X11 (`listening_touchpad_events_started` is never set)
- [ ] List the layouts next to `dialpad.py`, not in the working directory, when the layout is unknown

## Blender add-on

- [x] Find the auto-masking pie under its Blender 5.3 name (`VIEW3D_MT_mesh_paint_automasking_pie`)
