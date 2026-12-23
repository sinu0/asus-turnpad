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
- [ ] Publish the first release with the .deb and .rpm packages
- [ ] Publish the PKGBUILD on the AUR (needs the maintainer's AUR account)

## Code review 2026-12-23

Must fix:

- [ ] Check value types when config.json, settings or profiles are read; a `null` stops the driver and the settings app from starting
- [ ] Show a dialog with the reason when the settings app cannot read config.json
- [ ] Switch the touchpad on again when the driver stops in DialPad mode or the action queue is full
- [ ] Stop the dial when a SpaceMouse is unplugged with its cap turned (`EVMASK_DEV`)
- [ ] Set `last_event_time` in `activate_dialpad()`; a dial opened by a shortcut closes after a second
- [ ] Keep the installed layout when `install.sh` or `install_service.sh` runs again
- [ ] Recommend python3-xlib and python3-xcffib in the .deb and .rpm
- [ ] Use AT-SPI for the focused window only where nothing better answers (sway, niri, Hyprland, X11)
- [ ] Read niri's `null` as "no window" instead of a failure
- [ ] Define `window_title` at start; an early window change ends the driver
- [ ] Let the window poll wait for the end of a gesture like the D-Bus pushes

Should fix:

- [ ] Release a held scroll modifier before the next key press
- [ ] Apply commands and settings while the knob is idle, and open it again after a read error
- [ ] Ask KWin first to switch the touchpad off on KDE
- [ ] Keep the layer-shell windows when a monitor goes away (gtk4-layer-shell before 1.3)
- [ ] Hide the GNOME dial when the driver leaves the bus
- [ ] Keep the command when an "app" step is edited, and edit the chosen one of two equal steps
- [ ] Start the packaged driver on sway and Hyprland without a session manager, or say how
- [ ] Skip a too deeply nested line in the app link (`RecursionError`)
- [ ] Remove or repair the linux-hardware.org layout lookup (`DEVICE_URL` is never set)
- [ ] Limit the I2C udev rule to the touchpad's bus

## Blender add-on

- [ ] Find the auto-masking pie under its Blender 5.3 name (`VIEW3D_MT_mesh_paint_automasking_pie`)
