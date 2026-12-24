# TODO

## Before 1.0 (review 2026-12-24)

Must be done before 1.0 is announced:

- [x] Follow only a touch that starts inside the ring; a pointer stroke from outside that ends in it runs a function (`driver/loops.py` `dial_claims`)
- [x] Choose nothing when the followed touch becomes a palm (`dial_gesture.py` `select_dial_touch`)
- [x] Put the touchpad back before any start step that can fail (`dialpad.py`, `restore_at_start()`)
- [x] Preselect a button the mouse has in Mouse-only mode and refuse a toggle key it lacks (default F13)
- [x] Name `asus-turnpad-setup` in the banner, the toast and the last assistant page when the user is not in the group `input`
- [x] Offer DialPad mode only where a ring is printed: clean the CSV, ask on unlisted models, take ELAN touchpads only on ASUS laptops (`config_app/hardware.py` `detect()`, `driver/hardware.py` `find_touchpad()`)
- [x] Give the SpaceMouse Pro and Enterprise their own button numbers, or bind only button 0 on them (`config/schema.py` `default_spacemouse_buttons`, `config/presets.py`)
- [x] Write into shared profiles whether keys mean characters or positions, refuse newer format numbers, raise `CONFIG_VERSION` to 3
- [x] Take the version from the tag in `release.yml`, both `build.sh` and the PKGBUILD, so `v1.0.0` can be released
- [x] Start the extension in CI in a headless GNOME Shell 46, 48 and the newest; only 51 was ever run
- [x] Shorten README: which laptops and desktops work (tested, experimental, no), install, first minutes, a table of what to do when it does not work
- [ ] Do the open tests by hand below with the release candidate and write the tested version and date into README and INSTALL

Should be done before 1.0, driver and SpaceMouse:

- [x] Add a layout for the ProArt P16 with touchpad `093A:3014` (upstream PR 55: centre 496, 487, diameter 860)
- [ ] Try Scroll and Ctrl+wheel zoom in a live Plasma 6 session (upstream PR 61 had to fix it there)
- [x] Start the D-Bus service again when the session bus was slow or lost (`dialpad_dbus.py` `start_service`)
- [x] Hide profile and function names of a configuration error in the diagnostic report
- [x] Refuse the D-Bus command `button:N` while the session is locked (`driver/updates.py`)
- [x] Do not take a CadMouse, Keyboard Pro or Numpad Pro for a SpaceMouse (`spacemouse_devices.py`)
- [x] Do not grab the mouse when the SpaceMouse opened the dial (`driver/sources.py`)
- [x] Refresh the Status row of the SpaceMouse page when the device or spacenavd comes or goes

Should be done before 1.0, settings app:

- [x] Open with a message when a file holds a broken character such as `\ud800`; today no window appears
- [x] Ask before closing when saving failed, also after *Keep my changes*
- [x] Read "Ctrl++" as Ctrl and plus (`config/labels.py` `parse_keys`)
- [x] Scroll to the top when another profile is opened, and show the functions above *Profile behaviour*
- [x] Undo with Ctrl+Z, keep the toast 10 s and drop old error toasts
- [x] Remove the Darktable profile from the defaults and let a new Scroll action turn like the ready one
- [x] Say "hold the corner for 1 second", lead unlisted laptops to Calibration, say "restart the computer" everywhere
- [x] Name number rows and colour buttons for screen readers

Should be done before 1.0, on-screen dial:

- [x] Paint coloured SVG icons in their colours outside GNOME; recolour only `-symbolic.svg` (`overlay/pictures.py`)
- [x] Fade the whole dial when it is switched off, not only its icons (`extension.js`, `overlay/frontend.py`)
- [x] Label X11, Hyprland, niri and GNOME versions nobody ran as experimental
- [x] Import `HYPRLAND_INSTANCE_SIGNATURE` in the command `asus-turnpad-setup` prints

Should be done before 1.0, installing and project:

- [x] Add the group `input` to `/etc/group` in `asus-turnpad-setup` on Silverblue and Bazzite, as `install.sh` does
- [x] Give Arch and `install.sh` users the tagged version instead of master
- [x] Add users to the groups `i2c` and `uinput` only without logind
- [x] Build and test an .rpm for each supported Fedora, by number
- [x] Require Libadwaita 1.5 in the .deb and .rpm; say at removal how to leave the group `input`
- [x] Name GPL-3.0-or-later for the Blender add-on in the packages and ship its text
- [x] Add SECURITY.md, a privacy sentence and a "not affiliated" note
- [x] Switch on private vulnerability reporting on GitHub (Settings > Security)
- [x] Add AppStream metainfo
- [x] Put how to install and the known limits into the release notes
- [x] Set the description, topics and the labels `desktop-support` and `dialpad layout` on GitHub
- [x] Correct the documents: spacenavd 1.1 or newer, GNOME 46 or newer for the app, the .deb outside GNOME on Ubuntu 24.04, skins missing in the export
- [x] Move upstream's old versions in `CHANGELOG.md` under a heading of their own

Left over from the fixes:

- [ ] Try the button tables of a SpaceMouse Pro, Pro Wireless and Enterprise on the real devices
- [ ] Get the layout of the ProArt P16 with touchpad `093A:3014` confirmed by a second owner
- [x] Protect the tags `v*` and the branch `master` on GitHub and switch on immutable releases
- [ ] Publish `asus-turnpad` and `asus-turnpad-git` in the AUR after the tag
- [ ] Find a way to read the touchpad's present setting on Hyprland; until then a touch of the dial switches it on again
- [ ] Test updates of the .rpm, the Arch package and `install.sh` in CI, as for the .deb
- [ ] Check the settings app at 200 % text size
- [ ] Decide after the hand tests whether a touch that starts just outside the ring counts too (`dial_claims()`); on a ring that was never measured the dial may seem to ignore a finger
- [ ] Translate the button numbers of a ready pack when it is used, not when it is added, so it fits a SpaceMouse connected later
- [ ] Log only the touchpads when none is found, not all input devices (300 lines per start, `driver/hardware.py`)
- [ ] Try the new touch rules by hand on the PX13: a pointer stroke through the ring, a palm on the ring, sleep and wake with the dial on, `kill -9` of the driver with a finger on the dial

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
- [x] Read the settings again only when `dialpad_dev` changes, not for every file in the config directory (`config_dir_event()`)
- [x] Lock `config.json` while the settings app or the screen service reads, changes and writes it
- [x] Keep the app link quiet when no file descriptor is free (`app_link._accept()`)
- [x] Follow keymap changes after the start on X11 (`listening_touchpad_events_started` is never set)
- [x] List the layouts next to `dialpad.py`, not in the working directory, when the layout is unknown

## Blender add-on

- [x] Find the auto-masking pie under its Blender 5.3 name (`VIEW3D_MT_mesh_paint_automasking_pie`)

## Third review 2026-12-24

Fix first:

- [x] Refresh the "Layer", "Dark style" and "Light style" lists after their selection signal; choosing an entry crashes the settings app
- [x] Save Scroll, Volume and Brightness actions (`Adw.SpinRow` has no `get_value_as_int()`), with the amount reset in `refresh_fields()`
- [x] Press every Save and pick every list entry in a test of the settings app
- [x] Store a value command only when it is confirmed; in single mode the driver runs half-typed ones
- [x] Start new users with `_default_config()` instead of the layout's example shortcuts, in the app and in the driver
- [x] Give Blender commands an undo step (`runner.py`) and raise the add-on's version
- [x] Move `gnome-shell` from Recommends to Suggests in the .deb and .rpm; on KDE it brings gdm3
- [x] Send letters and punctuation of shortcuts by character, not by US key position

Driver:

- [x] Give the touchpad back its own setting, keep the marker over a reboot, and go on after one failed `gsettings` call
- [x] Follow the keyboard layout with `Gio.Settings` instead of four `gsettings` processes a second
- [x] Call `pyatspi.Registry.start(gil=False)`; it wakes the driver 99 times a second
- [x] Keep the shown value while the centre is touched ("Volume 55%" becomes "1%")
- [x] Show no value instead of "0%" when a value command gives none; recommend brightnessctl
- [x] Drop a value that arrives after its function was left
- [x] Choose nothing when the finger leaves the menu ring
- [x] Send D-Bus `Toggle` through `pending_controls` like `Control("toggle")`
- [x] End a calibration when the settings app closes or its time is up
- [x] Use a monotonic clock for gestures, inactivity and device searches
- [x] Extend the PATH of dial commands and show when a command is not found
- [x] Hold the pointer still on sway and Hyprland in DialPad mode; name niri and COSMIC in INSTALL.md

Mouse and SpaceMouse:

- [x] Let the built-in Scroll go down when the dial turns clockwise
- [x] Use the resync events of the mouse instead of dropping them
- [x] Say on the SpaceMouse page and the screen that the mode is ignored beside a touchpad
- [x] Find a toggle key on the mouse's keyboard node; recommend BTN_SIDE before F13

Focused application:

- [x] Send the focused window to a driver that has just started (GNOME extension)
- [x] Match profiles by app id or window class, exact before partial, on sway, niri, Hyprland and X11
- [x] Offer the ready profile for the focused application, not for the pack's own id
- [x] Ignore the X11 poll once the GNOME extension has named the window
- [x] Say that profiles do not switch by themselves on COSMIC
- [x] Send no App command when two Blenders are open; let a Flatpak Blender reach the app link

Profiles and import:

- [x] Ask before every file import: name replaced profiles and list all commands
- [x] Name every profile that "Import settings" removes
- [x] Add "Use as default" to default profiles
- [x] Correct Redo (Audacity, Shotcut, FreeCAD), Shotcut's zoom, and zoom in LibreOffice and the "Documents" group
- [x] Choose the keys of "Workspaces" and "Overview" by desktop

Settings app:

- [x] Keep the scroll position and the focus after a function changes
- [x] Offer Undo after removing a function, action or context
- [x] Ask before the skin editor drops changes
- [x] Let Tab, Esc and Enter leave the shortcut field
- [x] Refuse a shortcut with an unknown key; keep a typed toggle key
- [x] Show messages of a dialog inside the dialog
- [x] Show on every page that the driver is not running, and whether the on-screen dial is
- [x] End the setup assistant with how to use the dial, reachable later
- [x] Choose skins with the keyboard
- [x] Add Help, About and Ctrl+Q
- [x] Let the window fit half a laptop screen
- [x] Free closed editors (about 2.4 MB each)

On-screen dial:

- [x] Draw text with Pango, so Chinese, Hebrew and emoji show
- [x] Make the value readable on the Frost skin; enlarge the 8.5 px texts
- [x] Show PNG icons on the layer-shell dial and in the previews
- [x] Decide whether the X11 window is repaired (sectors, restart, blocking socket) or dropped

Installing and documents:

- [x] Keep changed layouts and the 2.7.0 settings of the original driver in `install.sh`
- [x] Stop `asus-turnpad-setup` when the original driver is installed
- [x] Explain what the group `input` allows, and how to leave it, in the installers and README
- [x] Check the groups of the running user manager before "Driver started"
- [x] Change to the script's folder in `install.sh` and `uninstall.sh`; stop on unknown options
- [x] Source `install_common.sh` in `install_device_check.sh`
- [x] Correct the promise about NoNewPrivileges in README and AGENTS.md
- [x] Accept journal output in the bug form until the next release
- [x] Put the dial's picture, supported machines and Install first in README
- [x] Correct the wrong statements in AGENTS.md and shorten it
- [x] Remove `SESSION_SUMMARY.md` (it was never in the repository)

Tests:

- [x] Test the touch loop, start and stop, and applying `config.json`; plain mistakes there pass today
- [x] Type-check `driver/` and `screen/` in CI
- [x] Run Tests on master again; the run of `0eaea5f` hit the time limit

Before the next push and release:

- [x] Run `python3 tools/update_previews.py` and commit the pictures; CI fails while the overlay ones are old
- [ ] Put the tag into the top heading of `CHANGELOG.md` before tagging (see `packaging/README.md`)
- [x] Watch the first run of `deb-update`
- [ ] Watch the first run of `tests.yml` called by `release.yml`

Try on real hardware and sessions:

- [ ] Leave the ring with a real finger and tune `LEAVE_RADIUS`; lock and unlock the screen
- [ ] Hold the pointer on GNOME, KWin, sway and Hyprland, also after killing the driver
- [ ] Type shortcuts and record keys on German and French keyboards and with two layouts
- [ ] Use a gaming mouse with a keyboard part, restart spacenavd, and block the SpacePilot Pro's screen
- [ ] Check the focused application on live sway, niri and Hyprland, and the window in an X11 session
- [ ] Connect a Blender from Flathub; check the GNOME dial on Shell 45 to 50 and at 200 % text size
- [ ] Update the package and restart the computer with a real driver; run `asus-turnpad toggle` and `status`

Left open by the third review:

- [x] Switch the touchpad off with xinput first on Xfce, i3 and Cinnamon (GNOME's key is there but nobody reads it)
- [ ] Follow the layout in use on sway and niri; use Plasma's own layout settings without pywayland
- [ ] Name the focused application on COSMIC (`zcosmic_toplevel_info_v1`)
- [x] Match OBS on X11 (class `obs`), and stop "code" from matching inside words such as "Decoder"
- [x] Give LibreOffice Calc its own font size keys
- [x] Show "Nothing recorded yet" again after the recorder's steps are cleared
- [x] Tell two equal profiles apart on the SpaceMouse page
- [x] Ask about an outside change of `config.json` also while the window closes
- [x] Decide for 1.0: the dial stays off after unlocking, a value command is saved with Enter or the tick, the pack variant is asked with Advanced suggested, the group `input` stays
- [x] Log `dial-debug` lines only at level DEBUG
- [x] Check the settings app with mypy
- [x] Give switches, sliders and selections the bronze of the buttons
- [ ] Decide on a COPR and an apt repository
- [x] End every process of a headless test or picture run, also when it is cut short, and keep it out of the desktop's runtime folder
- [ ] Decide whether the darktable pack gets sliders (exposure, tone, colour), which need shortcuts added to darktable
