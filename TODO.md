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

## Blender add-on

- [ ] Find the auto-masking pie under its Blender 5.3 name (`VIEW3D_MT_mesh_paint_automasking_pie`)
