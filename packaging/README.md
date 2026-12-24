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
| `install_common.sh` | Options (unknown ones exit with 2), `ask()`, `DRIVER_GROUPS`, `installed_layout()` (an update keeps the layout of the installed unit), `session_environment()`/`session_has_target()` (units copy session variables only when the service manager lacks them, and use `default.target` only without `graphical-session.target`), `driver_groups_active()`, `explain_remaining_groups()`, `source_version()` |
| `install_packages.sh` | Package names per package manager and group (`PACKAGES_<manager>_<group>`: required, x11, plasma, optional, wayland, x11libs, systemd, ui, layershell, screen); `install_packages`, `install_optional` (one by one); rpm-ostree collects everything into one layer |
| `install_migrate.sh` | Moves installs from before the rename and removes their leftovers. Takes the original driver's `dialpad_dev` from `~/.config/asus-dialpad-driver` (2.7.0) or its program folder, copies its layouts to `~/.config/asus-turnpad/old-layouts`, removes the group `dialpad` |
| `install_user_groups.sh` | Groups, udev rules, kernel modules. The uinput and i2c rules must match `70-asus-turnpad.rules` (`tests/test_install.py`) |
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
- `install.sh` warns when Libadwaita is older than 1.5.

## The packages

- `install-files.sh <root> [--no-bytecode]` is the one file list of all packages: every root `*.py` but `dialpad_ui.py`, the folders by glob, extension files by name.
- `asus-turnpad-setup` (per user): groups, the driver's service, then the extension on GNOME or the dial's service on other Wayland sessions when `Gtk4LayerShell` imports. It refuses beside an `install.sh` install and while the original driver is enabled or runs. It runs under `set -u`, so write `${XDG_CURRENT_DESKTOP:-}`.
- Units: `asus-turnpad.service` (layout `auto`), `asus-turnpad-overlay.service`, `asus-turnpad-screen.service` (no `[Install]`, started by udev, see [screen/README.md](../screen/README.md#starting-it)).
- **Arch** (`arch/PKGBUILD`, `asus-turnpad-git`) builds the latest GitHub commit. `arch/build.sh` runs `makepkg -si` in `~/.cache/asus-turnpad/makepkg`, because makepkg rewrites `pkgver` in the PKGBUILD it uses, and restarts the running services.
- **.deb and .rpm**: `build.sh` exports a commit (or `--worktree`) into a temporary folder; the version is `0.r<commits>.<hash>`, so a shallow clone is refused. Output in `~/.cache/asus-turnpad/{deb,rpm}`. The user unit is not enabled for everyone.
- Optional packages: `gtk4-layer-shell`, pyusb, `brightnessctl` and the X11 libraries are recommended, `gnome-shell` is only suggested. Fedora also needs `gobject-introspection` (cairo typelib).
- On an update the .deb restarts the services of everyone who is logged in and stops them on removal; the .rpm uses the `%systemd_user_*` macros and restarts from the second update on.
- `test-package.sh` installs without recommends, checks files and imports (`check-imports.py`), runs `asus-turnpad-setup` as a user and removes the package. `deb/test-update.sh` runs on the host, needs podman, and updates an older .deb in a Debian container with systemd.

## CI

`.github/workflows/tests.yml` runs on every pushed branch and pull request, and is called by `release.yml`:

| Job | Runs |
|---|---|
| `tests` | Unit tests, syntax checks and the overlay previews in Arch Linux (Ubuntu's GTK is too old). Settings pictures are only rendered and attached (`rendered-pictures`): they show the installed applications' icons, so they are updated locally |
| `arch-package`, `deb-package`, `rpm-package` | `test-package.sh` in clean containers |
| `deb-update` | `deb/test-update.sh` from the last release's .deb |
| `install` | `tests/install_in_container.sh`: a GNOME and a sway install on Fedora, Ubuntu, Debian and openSUSE |
| `layer-shell-dial` | `tests/layer_shell_in_container.sh`: sway at scale 1 and 2, COSMIC at scale 1 |
| `lint` | ruff, mypy (`config`, `overlay`, `desktop`, `driver`, `screen`, `dialpad.py`) and shellcheck, set in `pyproject.toml` and `.shellcheckrc` |
| `settings-app` | `tests/settings_in_container.sh` on Ubuntu 24.04 (Libadwaita 1.5) |

## Making a release

1. Commit everything and count: the tag is `v0.r<git rev-list --count HEAD>` of the commit you tag, in a full clone.
2. The top `## ` heading of `CHANGELOG.md` must contain that tag, and its section becomes the release notes. The commit that writes the heading counts too.
3. Push the tag. `release.yml` checks both, builds the .deb and .rpm, tests those very files and publishes them with `SHA256SUMS` once the workflow Tests passes for the same commit.

Started by hand the workflow is a dry run (artifact `release`).
