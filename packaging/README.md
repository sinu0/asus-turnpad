# Installing, packages and releases

Read this before changing an `install*.sh` script, a package, a unit, a udev rule or a release. What users do is in [INSTALL.md](../INSTALL.md).

## Two ways to install

| | `install.sh` | Packages (Arch, .deb, .rpm) |
|---|---|---|
| Program | `/opt/asus-turnpad`, owned by root | `/usr/share/asus-turnpad` (`identity.PACKAGE_DIR`) |
| Command | `/usr/local/bin/asus-turnpad` | `/usr/bin/asus-turnpad` |
| User units | `~/.config/systemd/user` | `/usr/lib/systemd/user` |
| Per user | done by the script | `asus-turnpad-setup` |
| Dial of X11 sessions | asks for it, needs PySide6 | not included |

- Each refuses to work beside the other. Code must not assume either path: it finds files next to itself. Never write to the program directory at runtime.
- Both run the system's `/usr/bin/python3` with libraries from distribution packages only: no venv, no pip, no compiler, no `-dev` headers, no `requirements*.txt`. `tests/test_install.py` maps every imported library and GI namespace to its package.
- `turnpad_command.py` is the command `asus-turnpad` (`toggle`, `status`).
- Services keep `NoNewPrivileges=yes`. It stops accidental use of sudo by dial commands; a command can still ask the user's service manager for a process without it, so the list of commands shown at import is the protection.

## The installer

`install.sh` runs unattended; `--interactive` asks. It sources the scripts next to it:

| Script | Does |
|---|---|
| `install_paths.sh` | Every installed path and name. Scripts source it and never set defaults of their own (`tests/test_identity.py`) |
| `install_common.sh` | Options (unknown ones exit with 2), `ask()`, `needed_groups()` (see [Groups](#groups)), `installed_layout()` (an update keeps the layout of the installed unit), `session_environment()`/`session_has_target()` (units copy session variables only when the service manager lacks them, and use `default.target` only without `graphical-session.target`), `driver_groups_active()`, `explain_remaining_groups()`, `source_version()` |
| `install_packages.sh` | Package names per package manager and group (`PACKAGES_<manager>_<group>`: required, x11, plasma, optional, wayland, x11libs, systemd, ui, layershell, screen); `install_packages`, `install_optional` (one by one); rpm-ostree collects everything into one layer |
| `install_migrate.sh` | Moves installs from before the rename and removes their leftovers. Takes the original driver's `dialpad_dev` from `~/.config/asus-dialpad-driver` (2.7.0) or its program folder, copies its layouts to `~/.config/asus-turnpad/old-layouts`, removes the group `dialpad` |
| `install_user_groups.sh` | Groups, udev rules, kernel modules. The rules must match `70-asus-turnpad.rules` (`tests/test_install.py`), but the touchpad's hidraw rule names the one touchpad found |
| `install_service.sh` | The driver's unit, with `install_unit` and `start_unit` |
| `install_overlay.sh` | The dial for the desktop: GNOME → `install_gnome_extension.sh`, other Wayland sessions → `install_layer_shell_overlay.sh`, X11 → `install_user_interface.sh` |
| `install_bundled_layer_shell.sh` | On apt systems without the package: downloads Ubuntu's gtk4-layer-shell 1.3.0 (amd64, arm64, checked by SHA-256) into `$LAYER_SHELL_BUNDLE_DIR` |
| `install_screen.sh` | The unit of the SpacePilot Pro's screen |
| `install_device_check.sh` | Switches the DialPad's light on and asks whether it came on; only with `--interactive` |

- `install.sh` copies the Python folders by glob (`*.py`), so documents in them are not installed; only extension files are listed by name. It records the commit in `$INSTALL_DIR_PATH/VERSION`; packages do not ship that file.
- Before the rename the project was installed as `asus-dialpad-driver` (`/usr/share/asus-dialpad-driver`, `~/.config/asus-dialpad`, D-Bus `io.github.asuslinuxdrivers.DialPad`, extension `dialpad@asus-linux-drivers`, services `asus_dialpad_driver@$USER`).
- The new groups count only after a restart of the computer: the user's service manager keeps its old ones after a quick new login.
- `uninstall.sh` removes everything installed and the leftovers from before the rename; it keeps `~/.config/asus-turnpad` unless you confirm with `--interactive`, and prints the commands to leave the groups.
- `INSTALL_IN_CONTAINER=1` skips the touchpad check, modprobe and starting services.
- With a package manager it does not know, `install.sh` goes on only when the libraries import, and stops before it changes the groups.
- `install.sh` warns when Libadwaita is older than 1.5.

## Groups

The user needs the group `input`, for the touchpad and the keyboards. The other devices come through the udev rules: `uaccess` gives them to the user at the screen, which needs logind (`/run/systemd/seats/seat0`).

| Device | For | Opened by |
|---|---|---|
| `/dev/input/event*` | Touchpad, keyboards, mouse | group `input` |
| `/dev/uinput` | The virtual keyboard | `uaccess`; group `uinput` without logind, and with `install.sh` for a user who lingers, whose driver can start before the login |
| `/dev/hidraw*` of the touchpad or the StudioBook's knob | The DialPad and its light | `uaccess` or group `input`: the driver switches the light off when another user's session comes to the front, just when logind takes the device away |
| `/dev/i2c-*` on a DesignWare bus | The same, when hidraw fails | `uaccess`; group `i2c` without logind |

`i2c` opens every I2C bus, also those of the memory modules and the graphics card, so nobody joins it without need. Who is in `i2c` or `uinput` from an earlier version stays there. On Fedora's ostree systems the group `input` is in `/usr/lib/group`; both ways to install copy its line to `/etc/group`, because `usermod` adds nobody otherwise.

## The packages

- `version.sh [<commit>]` prints the version: `1.2.0` for the tag `v1.2.0`, `1.2.0+5.gabcdef1` five commits later, and `0.r<commits>.<hash>` before the first such tag. It leaves out the tags of asus-dialpad-driver (`v1.0.0` to `v2.7.0`), which some clones have: only tags that contain the commit "Rename to asus-turnpad" count. It refuses a shallow clone. pacman gets `1.2.0.r5.gabcdef1` and `r<commits>.<hash>`.
- `install-files.sh <root> [--no-bytecode]` is the one file list of all packages: every root `*.py` but `dialpad_ui.py`, the folders by glob, extension files by name.
- `io.github.sinu0.AsusTurnpad.metainfo.xml` is for GNOME Software and KDE Discover. They read `/usr/share/metainfo` only, so `install.sh` does not install it.
- Turnpad is GPL-2.0-only, the Blender add-on GPL-3.0-or-later; every package names both.
- `asus-turnpad-setup` (per user): [groups](#groups), the driver's service, then the extension on GNOME or the dial's service on other Wayland sessions when `Gtk4LayerShell` imports. It refuses beside an `install.sh` install and while the original driver is enabled or runs. It runs under `set -u`, so write `${XDG_CURRENT_DESKTOP:-}`.
- Units: `asus-turnpad.service` (layout `auto`), `asus-turnpad-overlay.service`, `asus-turnpad-screen.service` (no `[Install]`, started by udev, see [screen/README.md](../screen/README.md#starting-it)).
- A driver that fails is started again after 1, 2, 4 … seconds and later every ten minutes, without an end (`RestartSteps=`, in the four units of the driver). systemd counts all failures of a login, so the tenth crash in one session waits ten minutes too; *Start* in the app and `systemctl --user restart` begin anew. With exit status 0 it stays stopped.
- **Arch**: `arch/PKGBUILD` (`asus-turnpad-git`) builds the latest GitHub commit, `arch/PKGBUILD.release` (`asus-turnpad`) the tag its `pkgver` names. Only name, version and source differ, and each replaces the other. `arch/build.sh [--release]` runs `makepkg -si` in `~/.cache/asus-turnpad/makepkg`, because makepkg rewrites `pkgver` in the PKGBUILD it uses, and restarts the running services.
- **.deb and .rpm**: `build.sh` exports a commit (or `--worktree`) into a temporary folder. The .rpm holds bytecode, so each Fedora has its own file (`.fc44`, `.fc45`). Output in `~/.cache/asus-turnpad/{deb,rpm}`. The user unit is not enabled for everyone.
- Optional packages: `gtk4-layer-shell`, pyusb, `brightnessctl` and the X11 libraries are recommended, `gnome-shell` is only suggested. Fedora also needs `gobject-introspection` (cairo typelib).
- On an update the .deb restarts the services of everyone who is logged in and stops them on removal; the .rpm uses the `%systemd_user_*` macros and restarts from the second update on.
- `test-package.sh` installs without recommends, checks files and imports (`check-imports.py`), runs `asus-turnpad-setup` as a user and removes the package. `deb/test-update.sh` runs on the host, needs podman, and updates an older .deb in a Debian container with systemd.

## CI

Actions are pinned to a commit (`tests/test_install.py`); to update one, take the commit of its new tag. A new Fedora needs its number in both workflows and in `release-notes.md`.

`.github/workflows/tests.yml` runs on every pushed branch and pull request, and is called by `release.yml`:

| Job | Runs |
|---|---|
| `tests` | Unit tests, syntax checks and the overlay previews in Arch Linux (Ubuntu's GTK is too old). Settings pictures are only rendered and attached (`rendered-pictures`): they show the installed applications' icons, so they are updated locally |
| `arch-package`, `deb-package`, `rpm-package` | `test-package.sh` in clean containers |
| `deb-update` | `deb/test-update.sh` from the last release's .deb |
| `install` | `tests/install_in_container.sh`: a GNOME and a sway install on Fedora, Ubuntu, Debian and openSUSE |
| `layer-shell-dial` | `tests/layer_shell_in_container.sh`: sway at scale 1 and 2, COSMIC at scale 1 |
| `gnome-shell-dial` | `tests/gnome_shell_in_container.sh`: the extension in a headless GNOME Shell 46, 48, 49, 50 and the newest |
| `lint` | appstreamcli for the metainfo, ruff, mypy (`config`, `config_app`, `overlay`, `desktop`, `driver`, `screen`, `dialpad.py`) and shellcheck, set in `pyproject.toml` and `.shellcheckrc` |
| `settings-app` | `tests/settings_in_container.sh` on Ubuntu 24.04 (Libadwaita 1.5) |

## Making a release

1. In one commit, name the version in the top `## ` heading of `CHANGELOG.md` (`## v1.2.0 (1.2.2027)`) in `pkgver=` of `arch/PKGBUILD.release` and in `--branch` of the main `README.md`; follow its comments `HAND TEST` and `RELEASE` too.
2. Push the commit, then its tag `v1.2.0`: always three numbers, above the last release.
3. `release.yml` checks that they agree with the tag (`release.sh check`), builds the .deb and the .rpm for each Fedora, tests those very files and publishes them with `SHA256SUMS` once the workflow Tests passes for the same commit. GitHub signs a statement which workflow built them (`gh attestation verify <file> --repo sinu0/asus-turnpad`).

The notes are `release-notes.md` ("Install" and "Known limits", the same for every release: keep it up to date) followed by the top section of `CHANGELOG.md` (`release.sh notes`). Until the first tag with three numbers, `v0.r<git rev-list --count HEAD>` is a release too.

Started by hand the workflow is a dry run (artifact `release`).
