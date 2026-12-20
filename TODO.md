# TODO

## Physical ASUS Dial (branch `physical-dial`, sinu0/asus-turnpad#5)

- [x] Read the StudioBook knob (ASUS2020 hidraw) as the dial, with `dial-debug` logs
- [ ] Get test results and logs from the H5600 reporter
- [x] Find where the H5600 knob shows up (hidraw1, ASUS2020, same reports with a 16-bit rotation)
- [ ] Tune steps per detent and the hold time from the logs
- [ ] Remove the `dial-debug` logs before merging
- [ ] Document the physical Dial in AGENTS.md, PORTING.md and README
- [ ] Let the driver start without a recognised touchpad when a knob is present
