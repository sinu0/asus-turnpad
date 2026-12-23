# TODO

## Physical ASUS Dial (branch `physical-dial`, sinu0/asus-turnpad#5)

- [x] Read the StudioBook knob (ASUS2020 hidraw) as the dial, with `dial-debug` logs
- [ ] Get test results and logs from the H5600 reporter
- [x] Find where the H5600 knob shows up (hidraw1, ASUS2020, same reports with a 16-bit rotation)
- [x] Fix the settings app not opening on Ubuntu 24.04 and Pop!_OS (event codes of python-libevdev 0.5)
- [x] Test the settings app's first start in CI (Fedora, Ubuntu 26.04 and 24.04)
- [ ] Tune steps per detent and the hold time from the logs
- [ ] Remove the `dial-debug` logs before merging
- [ ] Merge into master (conflicts with the mouse-only and SpaceMouse modes)
- [ ] Document the physical Dial in AGENTS.md, PORTING.md and README
- [ ] Let the driver start without a recognised touchpad when a knob is present
