# AGENTS.md – Turnpad

Turnpad (technical name `asus-turnpad`) turns the DialPad of ASUS laptops, any other touchpad, a mouse or a 3Dconnexion SpaceMouse into a dial: a radial menu of functions, profiles per application, an on-screen dial. A driver runs as a user service, a GTK 4 app edits its settings, both talk over D-Bus. One repository, one application, no build step.

This page is the map, the rules a change must not break, and the commands. The details are in the documents next to the code; **read the one for the part you change first.**

## Where to read on

| Document | Read it before you change |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Anything for a new desktop; the big picture and what repaints when |
| [driver/README.md](driver/README.md) | The driver: touch loop, modes, threads, actions, profiles in force, focused window, app link, **D-Bus contract** |
| [driver/spacemouse.md](driver/spacemouse.md) | SpaceMouse mode, layers, cap motion, the spacenavd protocol |
| [config/README.md](config/README.md) | `config.json`, first start, portable settings, contexts, ready packs, profile import |
| [config_app/README.md](config_app/README.md) | The settings app: pages, editors, assistant, the report for issues |
| [overlay/README.md](overlay/README.md) | The on-screen dials (GNOME extension and layer-shell), skins, previews |
| [screen/README.md](screen/README.md) | The screen of a SpacePilot Pro |
| [integrations/blender/README.md](integrations/blender/README.md) | The Blender add-on |
| [packaging/README.md](packaging/README.md) | Install scripts, packages, groups, units, udev rules, CI, versions, releases |
| [tests/README.md](tests/README.md) | Tests of windows and dials, containers |

For users: `README.md` (does it work for me, first minutes, what to do when it does not work), `INSTALL.md`, `GUIDE.md` (modes, functions, profiles, files, logs), `SPACEMOUSE.md`, `SKINS.md`, `PORTING.md` (other laptops and devices, layouts), `GALLERY.md` (all pictures; the README shows only the main ones), `CHANGELOG.md`. For contributors: `CONTRIBUTING.md`, `SECURITY.md`. Tell each fact in one of them and link to it.

## Map

| Path | What it is |
|---|---|
| `dialpad.py`, `driver/` | The driver; `dialpad.py` starts and stops it, `driver/` does the work |
| `dialpad_dbus.py` | The driver's D-Bus service |
| `dial_gesture.py`, `mouse_dial.py`, `physical_dial.py`, `spacemouse_dial.py` | Pure gesture logic without hardware imports |
| `spacenav_client.py`, `spacemouse_devices.py` | The spacenavd client; the physical keys of SpaceMice |
| `keyboards.py` | The one reader of `/proc/bus/input/devices` |
| `layout_detect.py`, `laptop_touchpad_dialpad_layouts.csv`, `layouts/` | Which laptop has which ring; layouts hold geometry only |
| `app_link.py`, `app_suggest.py`, `launch.py`, `backlight.py`, `dir_watch.py` | Link to add-ons, offers of ready profiles, starting programs, the DialPad's light, folder watching |
| `turnpad_command.py` | The command `asus-turnpad` (`toggle`, `status`) |
| `config/` | Configuration model, ready packs, skins, labels, identifiers |
| `config_app/` | The settings app |
| `desktop/` | Everything that differs per desktop on the Python side |
| `gnome/extension/`, `overlay/` | The on-screen dial for GNOME Shell and for layer-shell compositors |
| `dialpad_ui.py` | The dial of X11 sessions (PySide6, only with `install.sh`) |
| `screen/` | The screen of a SpacePilot Pro, a process of its own |
| `integrations/blender/turnpad/` | The Blender add-on |
| `install*.sh`, `uninstall.sh`, `packaging/` | Installing; Arch, .deb and .rpm |
| `tools/`, `preview/` | Rendering the pictures |
| `examples/skins/` | An example skin |

**User data** is in `~/.config/asus-turnpad/`: `config.json`, `skins/`, `dialpad_dev` (whether the dial is on), `app.json` (the app's own preferences), `suggested.json`, `spacenav-restore.json`. The note of a switched-off touchpad is in `~/.local/state/asus-turnpad/`.

**Services** (user units): `asus-turnpad.service`, `asus-turnpad-overlay.service` (layer-shell dial), `asus-turnpad-screen.service`, `asus-turnpad-ui.service` (X11).

**Installed**: `/opt/asus-turnpad` by `install.sh`, `/usr/share/asus-turnpad` by packages. Source and installed version can differ: compare them before you debug.

## Words

The modes, as the UI and documents name them:

| Mode | Hardware | In code and config |
|---|---|---|
| DialPad mode | ASUS laptop with the printed DialPad | the default |
| Touchpad mode | Any other touchpad | `emulation` |
| Mouse-only mode | A mouse, no touchpad needed | `mouse`, "mouse dial" |
| SpaceMouse mode | A 3Dconnexion SpaceMouse through spacenavd | `spacemouse` |

"DialPad" names the ASUS hardware feature, "Turnpad" the project. A *function* (`Segment`) is one entry of the dial, a *group* a function with a list of its own, a *profile* the dial of one application, a *context* a variant of a profile for a window title or a mode of the application.

**Desktops**: GNOME (Shell extension) and Wayland compositors with layer-shell: KDE Plasma 6, Hyprland, sway, niri, COSMIC. CI tests the extension in GNOME Shell 46, 48, 49, 50 and the newest, and the layer-shell dial on sway and COSMIC. GNOME 47 and KWin are tested by hand, Hyprland and niri are untested. X11 sessions keep the older window. Another desktop starts with an issue (`.github/ISSUE_TEMPLATE/desktop-support.yml`); do not add one unasked.

## Rules

Safety and trust:

- Services keep `NoNewPrivileges=yes`. The driver needs no root rights.
- Every import of profiles or settings asks first and lists every command (`config.schema.shell_commands()`). A new place that can hold a command must be in that list.
- Nothing received over the app link is executed by the driver. Skins stay data only.
- The driver puts back what it changes for the user, also after a crash: the touchpad's setting (`pointer_hold`), spacenavd's settings (`RestoreFile`), held keys, a grabbed mouse. A touchpad the user switched off stays off, except on Hyprland, which does not tell the setting.
- The report for issues must not show applications, titles or commands: a new log line with one needs a rule in `config_app/diagnostics_report.py`.
- `physical_dial.find_hidraw()` answers only for a StudioBook: never drop that check.

Driver:

- Only the input loop changes the dial's state; other threads set `state.pending_*` under `driver_state_lock`.
- Commands, macros and values run on the action thread (`enqueue_action()`), never in the touch loop.
- Shared data is in `driver.state.state`; calls between driver modules are written `module.function()`; importing `dialpad` starts nothing.
- Never call `send_key_event()` while holding `uinput_lock`.
- The signature of `OverlayState` is fixed. New data goes into `OverlayDetails` or `DriverState`.
- Pure modules stay free of hardware and GTK imports, so they can be tested.

Configuration and names:

- A new setting goes through the repairing decoders of `config/schema.py`, is on exactly one side of the portable settings, and raises `CONFIG_VERSION`.
- Never write to the program directory at runtime; never assume its path.
- Identifiers live in `config/identity.py` and `install_paths.sh`; `tests/test_identity.py` keeps them and their twins in JavaScript, JSON and `.desktop` files equal.

Twins, change both sides together:

- `gnome/extension/dial.js` and `overlay/look.py`, `painter.py`, `text.py`, `config/skins.py`. Values both need go into `gnome/extension/dial_spec.json` only.
- `config/profile_share.PROFILE_FORMAT` and the schema.
- `app_link.py` and `integrations/blender/turnpad/protocol.py`.
- The udev rules in `install_user_groups.sh` and `packaging/70-asus-turnpad.rules`; the units in the repository root and in `packaging/`.
- The dependency lists of `install_packages.sh`, the PKGBUILD, `debian/control` and the .rpm spec; `PKGBUILD` and `PKGBUILD.release` but for name, version and source.
- *Known limits* in `README.md` and in `packaging/release-notes.md`.

Installing:

- Users join only the group `input`. Another device is opened by a udev rule with `uaccess`, not by a group.
- Libraries come from distribution packages only: no venv, no pip, no compiler.
- The settings app must work with Libadwaita 1.5 and GTK 4.14; a newer widget needs a fallback.
- A new document for users must be listed in `packaging/install-files.sh`.
- A new extension file must be listed in `install.sh`, `install_gnome_extension.sh` and `packaging/install-files.sh`. Python files are copied by folder.

## Commands

| For | Run |
|---|---|
| All tests | `python3 -m unittest discover -s tests -v` |
| One module | `python3 -m unittest tests.test_presets` |
| Linters | `ruff check .`, `mypy`, shellcheck (`shellcheck install*.sh uninstall.sh`; settings in `pyproject.toml` and `.shellcheckrc`) |
| Syntax | `python3 -m compileall -q dialpad.py driver config config_app desktop overlay screen tools`, `bash -n install*.sh uninstall.sh` |
| The configuration code alone | `python3 -m config.runtime && python3 -m config.legacy_adapter` |
| The pictures | `python3 tools/update_previews.py` (`--check` only reports) |
| Desktop file | `desktop-file-validate config_app/io.github.sinu0.AsusTurnpad.desktop` |

- Run the linters and tests before a push. Before a push that touches the extension, settings app, painters or skins, run `update_previews.py` and commit the changed pictures: CI fails when the overlay pictures are old.
- Start the settings app or any program that loads or saves a configuration for a test with a `HOME` of its own, never with the user's.
- GNOME Shell loads changed extension code only after logging out and in.
- After a change of the extension also run `tests/gnome_shell_in_container.sh`: only this runs it in a real GNOME Shell. A new GNOME version goes into `gnome/extension/metadata.json` after it passed there.
- After a change of the painters also run `tests/layer_shell_in_container.sh` at scale 2, see [tests/README.md](tests/README.md).

## The computer it is developed on

CachyOS (Arch), GNOME Shell 51 on Wayland, Python 3.14, GTK 4.24, Libadwaita 1.10. ASUS ProArt PX13 HN7306WV, touchpad `ASCF1A00:00 2808:0220` (x 0–4010, y 0–2443); layout `proartp16`, whose geometry may not match the PX13: calibrate. A SpacePilot Pro with Blender 5.2.

## Writing

- All files use LF line endings. Texts and comments are plain, short English.
- `CHANGELOG.md` has one unreleased section at the top, in words users understand. Its links are absolute, because the section becomes the notes of the release.
- What was tried on real hardware is named in one place, marked `HAND TEST` in `README.md`; the comment `RELEASE` next to it says what else to change there at a release. Never write "tested" for anything else than what was.
- Open and finished work is in `TODO.md` as task lists (`- [ ]` open, `- [x]` done), so tools can count it. Use checkboxes only for tasks.
- When a change makes a document wrong, correct it in the same commit.
