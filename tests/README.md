# Tests

`python3 -m unittest discover -s tests -v` runs everything. Tests that need mutter, gjs, PySide6 or an X server skip themselves without it. Tests must never touch the user's settings, driver or devices: a test that opens the settings app or saves a configuration uses a HOME of its own.

| Helper | For |
|---|---|
| `driver_case.py` | `DriverTestCase`: replaces driver functions and state, puts them back |
| `fake_spacenavd.py`, `fake_bpy.py` | Stand-ins for spacenavd and Blender |
| `dial_cases.py`, `render_dial_reference.js` | Shared states of the two dials, painted by the JavaScript side |
| `virtual_keyboard.py`, `virtual_pointer.py`, `kwin_fake_input.py` | Input for a headless compositor |

## The settings app in a headless mutter

`headless.py` starts a probe in a headless mutter with a D-Bus session and a runtime folder of its own (`tools/private_session.py`, also used by `update_previews.py`); no window appears. Do not start windows with a bare `dbus-run-session`: when a run is cut short, the services D-Bus started stay behind, and in the desktop's runtime folder they replace its document portal. `test_private_session.py` checks that nothing is left.

- `layout_probe.py` (by `test_settings_layout.py`): visits every page and dialog at the window sizes of monitors from 1080p to 4K and half of the PX13's screen, and fails on widgets past the edge, a window that cannot shrink, or GTK warnings. Add new pages to `PAGES` and new dialogs to `dialogs()`. It also opens the setup assistant and the key capture and checks *Show all pages* (`visibility_faults()`). `TURNPAD_PROBE_TRACE=1` prints which dialogs it opened.
- `settings_actions_probe.py` (by `test_settings_actions.py`): uses the editors like a user. Names of single checks can be given as arguments.
- `shell_probe.py` (by `test_settings_shell.py`): the banner, skins, imports, setup and saving, with an empty HOME.
- `dialog_steps.py`: both wait for events with it instead of a fixed time. Libadwaita 1.5 does not close a dialog that is not up yet, and can crash.
- `test_settings_handlers.py` tests handlers without a window. `test_app_names.py` checks that every `self` name of the mixins exists.
- The probes and `tools/screenshot_settings.py` use `demo_hardware()`: a computer with every device, no files written.
- Without mutter: `gtk4-broadwayd` with `GDK_BACKEND=broadway BROADWAY_DISPLAY=:N dbus-run-session -- python3 tests/layout_probe.py out.json "4K"`. The window is then 1029 px wide whatever was asked, which the probe reports as its only fault.
- The oldest supported Libadwaita: `podman run --rm -v "$PWD:/src:ro" ubuntu:24.04 bash /src/tests/settings_in_container.sh /src`

## The dials

- `test_overlay_placement.py` runs the placement of `dial.js` for common monitors and scale factors: the dial stays on screen, top ≤ center ≤ lower ≤ bottom, `pointer` keeps it beside the pointer, a group's list stays on screen beside it.
- `tests/gnome_shell_in_container.sh /src [OUT]` runs the extension in the real GNOME Shell of the container's distribution, headless and without a GPU: `podman run --rm -v "$PWD:/src:ro" ubuntu:24.04 bash /src/tests/gnome_shell_in_container.sh /src`. `gnome_shell_check.py` sends the dial's states through the driver's D-Bus service and reads the Shell with `org.gnome.Shell.Eval`: menu, icons, list, value, small label, clicks that go through, a new look, lock and unlock, switching the dial and the extension off and on, a driver that dies, no errors in the log. CI runs it on GNOME 46, 48, 49, 50 and the newest. GNOME 47 only by hand: its image (`fedora:41`) gets no updates any more. A new GNOME version goes into `metadata.json` after it passed here.
- `tests/layer_shell_in_container.sh /src sway OUT [scale]` runs the layer-shell dial on headless sway. `cosmic` instead of `sway` is cosmic-comp nested in headless sway; its keys come through `virtual_keyboard.py`, because wtype's own key codes arrive as other keys in a nested compositor. `kwin` runs by hand with `podman run --device /dev/dri/renderD128`, because KWin 6.8 has no renderer without a DRM render node; its output scale goes through `kwinoutputconfig.json`, not `--scale`.

## Installing

`tests/install_in_container.sh` runs `install.sh` and `uninstall.sh` in a container, once for GNOME and once for sway. The packages have their own `test-package.sh`, see [packaging/README.md](../packaging/README.md).
