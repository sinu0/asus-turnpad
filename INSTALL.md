# Installing Turnpad

The short version is in the [README](README.md#install). This page has the details of both ways to install.

| | Arch package | .deb / .rpm package | `install.sh` |
| --- | --- | --- | --- |
| Distributions | Arch Linux and derivatives (CachyOS, EndeavourOS, Manjaro) | Debian 13, Ubuntu 24.04 and newer; Fedora | Any distribution with systemd and one of the package managers below: Fedora, Ubuntu, Debian, openSUSE, Gentoo, Solus, immutable Fedora; Void and others [without systemd](#without-systemd) with a manual start |
| Program | `/usr/share/asus-turnpad`, managed by pacman | `/usr/share/asus-turnpad`, managed by apt or dnf | `/opt/asus-turnpad` |
| Python libraries | Distribution packages | Distribution packages | Distribution packages, installed by `install.sh` (no pip) |
| Layout of your laptop | Picked when the driver starts (`auto`) | Picked when the driver starts (`auto`) | Picked during installation, kept by updates |
| Update | `git pull`, then `bash packaging/arch/build.sh` | Install the new file (downloaded or built again) | `git pull`, then `bash install.sh` again |
| Remove | `sudo pacman -R asus-turnpad-git` | `sudo apt remove asus-turnpad` / `sudo dnf remove asus-turnpad` | `bash uninstall.sh` |

Use one of them, not both: `install.sh` refuses to run while a package is installed, and `asus-turnpad-setup` refuses while an `install.sh` install is present or the original asus-dialpad-driver is still switched on. NixOS is not supported. Your settings in `~/.config/asus-turnpad` are kept by both and work with both.

| Distribution | Tested | Result |
| --- | --- | --- |
| CachyOS (Arch), GNOME 51 | On a ProArt PX13 | Everything |
| Arch Linux (package) | CI, every push | Package builds, installs, imports, removes |
| Ubuntu 26.04 and 24.04 LTS, Debian 13 (.deb) | CI, every push | Package builds, installs, imports, removes |
| Fedora 44 (.rpm) | CI, every push | Package builds, installs, imports, removes |
| Fedora 44 (`install.sh`) | CI, every push | Installs, imports, opens the settings app, uninstalls |
| Ubuntu 26.04 LTS (`install.sh`) | CI, every push | Installs, imports, opens the settings app, uninstalls |
| Ubuntu 24.04 LTS (`install.sh`) | CI, every push | Installs, imports, opens the settings app, uninstalls |
| Debian 13 and openSUSE Tumbleweed (`install.sh`) | CI, every push | Installs, imports, opens the settings app, uninstalls |
| Void, Gentoo, Solus | No | The installer's package names were checked against the distributions' package lists; installing was not tried |
| Immutable Fedora | No | Uses Fedora's package names; layering them with rpm-ostree was not tried |

The CI tests run in containers without a DialPad, so they cover packages, the libraries the driver and the settings app import, the settings app's first start (`install.sh`), files and the uninstaller, not the touchpad itself. The settings app needs Libadwaita 1.5 (GNOME 46, Ubuntu 24.04, Debian 13 or newer); the installer warns when it is older.

### Versions of the libraries

Ubuntu 24.04 LTS is the oldest system Turnpad is tested on, so its versions are the minimum. Older ones may work but nobody checks them.

| Library | Minimum | Needed for |
| --- | --- | --- |
| Python | 3.12 (`install.sh` refuses below 3.10) | everything |
| python-libevdev | 0.5 | driver, first start of the settings app |
| PyGObject | 3.48 | everything |
| GLib | 2.80 | everything |
| pycairo | 1.25 | settings app, layer-shell dial |
| libxkbcommon | 1.6 | driver |
| systemd | 255 | user services |
| GTK | 4.14 | settings app, layer-shell dial |
| Libadwaita | 1.5 (required, the app does not start below it) | settings app |
| librsvg | 2.58 | icons in the settings app and the layer-shell dial |
| gtk4-layer-shell | 1.0.4 (Debian 13; tested by hand on sway) | on-screen dial outside GNOME |
| GNOME Shell | 45 (tested on 51, on 46 only in a headless session) | on-screen dial on GNOME |

### The on-screen dial on your desktop

The driver works on every desktop. The dial on the screen comes from a different part per desktop; the installer and `asus-turnpad-setup` pick it from the session they run in (`XDG_CURRENT_DESKTOP`, `XDG_SESSION_TYPE`), so run them from a terminal of that desktop.

| Desktop | On-screen dial | Packages | Tested |
| --- | --- | --- | --- |
| GNOME 45–51 | GNOME Shell extension | none extra | On a ProArt PX13 (GNOME 51) |
| sway | Layer-shell dial, user service `asus-turnpad-overlay.service` | `gtk4-layer-shell` (Arch, Fedora), `gir1.2-gtk4layershell-1.0` and `libgtk4-layer-shell0` (Debian 13, Ubuntu after 24.04), `typelib-1_0-Gtk4LayerShell-1_0` (openSUSE) | CI, every push: headless sway, screenshots compared with the GNOME dial, at 100 % and 200 % |
| KDE Plasma 6 | Layer-shell dial, as for sway | as for sway | By hand: the same test on headless KWin 6.8 at 100 % and 200 % (KWin needs a GPU render node, which the CI machines do not have) |
| COSMIC | Layer-shell dial, as for sway. Application profiles do not switch by themselves there, except for applications that report to accessibility when the optional `pyatspi` is installed | as for sway | CI, every push: the same test on cosmic-comp at 100 % |
| Hyprland, niri | Layer-shell dial, as for sway | as for sway | Not tested |
| X11 sessions | The original project's window (`dialpad_ui.py`), only with `install.sh`; the packages do not contain it | PySide6 (Ubuntu 24.04 does not have it) | Not tested |

On niri and COSMIC the pointer follows the finger while you turn the dial in DialPad mode, because these desktops cannot switch a touchpad off while they run; Touchpad mode is not affected. On the other desktops the driver keeps a small note in `~/.local/state/asus-turnpad` while the touchpad is switched off, and switches it on again after a crash.

Ubuntu 24.04 does not package gtk4-layer-shell: there `install.sh` adds Ubuntu's newer 1.3.0 to the program directory; with the .deb package the dial is left out on non-GNOME desktops and the driver works without it. The layer-shell dial and the driver of the packages start with the graphical session (`graphical-session.target`), which Plasma, COSMIC, niri (`niri-session`) and Hyprland with uwsm start for you. When sway or Hyprland is started without such a session, start both from its config instead (this is the sway line; Hyprland: `exec-once = systemctl …`, with `HYPRLAND_INSTANCE_SIGNATURE` instead of `SWAYSOCK`):

```
exec systemctl --user set-environment XDG_SESSION_TYPE=wayland && systemctl --user import-environment WAYLAND_DISPLAY SWAYSOCK && systemctl --user restart asus-turnpad asus-turnpad-overlay
```

`asus-turnpad-setup` prints this command when the session needs it, and one for X11 window managers. The driver installed by `install.sh` also starts with the login itself there, so only the dial needs the line.

Logs: `journalctl --user -u asus-turnpad-overlay`. It shows on the output that has focus; `/usr/bin/python3 /opt/asus-turnpad/overlay/layer_shell.py --output eDP-1` (or `/usr/share/asus-turnpad/...` for the packages) pins it to one.

### SpaceMouse mode

A 3Dconnexion SpaceMouse (tested: SpacePilot Pro) needs `spacenavd`, the free driver for these devices. Turnpad is one more client of it and needs no library, so it is optional and none of the packages or `install.sh` pulls it in. Install it from your distribution and start it once:

| Distribution | Package |
| --- | --- |
| Arch, CachyOS | `spacenavd` from the AUR (`yay -S spacenavd`) |
| Fedora, Debian, Ubuntu | `spacenavd` (`sudo dnf install spacenavd`, `sudo apt install spacenavd`) |

```bash
sudo systemctl enable --now spacenavd
```

Then switch SpaceMouse mode on in the app (the first-run assistant does it when it finds the device, or the *SpaceMouse* page) and let it restart the driver. The mode works on a computer without a touchpad, alone or together with Mouse-only mode; with a DialPad or Touchpad mode it is ignored for now. Everything about the buttons, the cap and the screen is in [SPACEMOUSE.md](SPACEMOUSE.md).

**Blender:** for Turnpad to run Blender's own commands (and to read its mode), Blender needs the Turnpad add-on. The *SpaceMouse* page of the settings app has a *Blender* group with *Install the Blender add-on*: it builds the add-on from the program directory (`integrations/blender/turnpad`) and installs it into your Blender with `blender --command extension`, or, without Blender on the `PATH` or when that fails, writes a zip and shows how to install it from Edit › Preferences › Get Extensions › Install from Disk. Nothing is installed system-wide. After an update of Turnpad install the add-on again the same way.

Blender from Flathub cannot see the driver's socket until you allow it. With the driver running:

```bash
flatpak override --user --filesystem=xdg-run/asus-turnpad-apps.sock org.blender.Blender
```

Then start Blender again and install the add-on from the zip. After the driver restarts, restart Blender too.

### The screen of a SpacePilot Pro

A 3Dconnexion SpacePilot Pro (USB `046d:c629`) has a small screen that shows Turnpad's keys, dial and clock. It needs the optional package `pyusb` (`python-pyusb` on Arch, `python3-usb` on Debian and Ubuntu, `python3-pyusb` on Fedora and openSUSE); `install.sh` installs it when the distribution has it, the Arch, Debian and Fedora packages list it as optional or recommended. The user service `asus-turnpad-screen.service` starts by itself when the device is plugged in (the udev rule for USB `046d:c629` is installed with the other rules, by `install.sh` and by every package), needs no enabling, and stops quietly when pyusb or the device is missing. Logs: `journalctl --user -u asus-turnpad-screen`.

## Arch package

```bash
git clone https://github.com/sinu0/asus-turnpad.git
cd asus-turnpad
bash packaging/arch/build.sh   # builds the latest commit on GitHub and installs it with pacman
asus-turnpad-setup             # once, as your user
```

`build.sh` runs `makepkg -si` in `~/.cache/asus-turnpad/makepkg` rather than in the clone (makepkg writes the version into the PKGBUILD it builds from, which would get in the way of `git pull`); arguments are passed on to makepkg. Running `makepkg -si` in `packaging/arch` yourself works too.

Restart the computer. `asus-turnpad-setup` adds you to the groups `input`, `i2c` and `uinput` (asks for sudo; the driver gets them only after a restart, because your service manager keeps the old ones after a quick new login) and enables the driver's user service and the on-screen dial: the GNOME extension, or on other Wayland desktops the layer-shell dial's user service (install `gtk4-layer-shell` first, see [the dial on your desktop](#the-on-screen-dial-on-your-desktop)). It changes nothing for other users; each user who wants the dial runs it once.

Then open **Turnpad**. If it says that the driver is not running, press *Start*; the *Driver* page also shows whether the on-screen dial runs.

What the package installs:

| Path | Content |
| --- | --- |
| `/usr/share/asus-turnpad` | Driver and settings app |
| `/usr/share/gnome-shell/extensions/asus-turnpad@sinu0.github.io` | The on-screen dial for GNOME |
| `/usr/lib/systemd/user/asus-turnpad.service` | The driver as a user service (enabled per user by `asus-turnpad-setup`) |
| `/usr/lib/systemd/user/asus-turnpad-overlay.service` | The on-screen dial on Wayland desktops other than GNOME (enabled per user by `asus-turnpad-setup`) |
| `/usr/lib/systemd/user/asus-turnpad-screen.service` | The screen of a SpacePilot Pro (started by udev when the device is plugged in; needs `python-pyusb`) |
| `/usr/lib/udev/rules.d/70-asus-turnpad.rules` | Access to uinput, the I2C buses of touchpads, the DialPad touchpad's hidraw node and a SpacePilot Pro for the logged-in user (all I2C buses for the group `i2c`) |
| `/usr/lib/modules-load.d/asus-turnpad.conf`, `/usr/lib/sysusers.d/asus-turnpad.conf` | Kernel modules `uinput` and `i2c-dev`; groups `i2c` and `uinput` |
| `/usr/bin/asus-turnpad-setup` | The per-user setup above |
| `/usr/bin/asus-turnpad` | `asus-turnpad toggle` switches the dial on or off, `asus-turnpad status` shows the driver's state |

**Update:** `git pull`, then `bash packaging/arch/build.sh` (it always builds the latest commit on GitHub and restarts the driver). A changed GNOME extension loads at the next login.

**Remove:**

```bash
systemctl --user disable --now asus-turnpad asus-turnpad-overlay
sudo pacman -R asus-turnpad-git
```

**Coming from `install.sh`:** run `bash uninstall.sh` in the old clone first (it keeps your settings), then install the package.

## .deb and .rpm packages (Debian, Ubuntu, Fedora)

Download the package from [Releases](https://github.com/sinu0/asus-turnpad/releases/latest), install it with `sudo apt install ./asus-turnpad_*_all.deb` or `sudo dnf install ./asus-turnpad-*.noarch.rpm` and run `asus-turnpad-setup` once as your user. There is no PPA or COPR repository yet, so updates are a new download. To build the newest version from a clone instead:

```bash
git clone https://github.com/sinu0/asus-turnpad.git
cd asus-turnpad

# Debian 13, Ubuntu 24.04 or newer
sudo apt install build-essential debhelper dh-python git
bash packaging/deb/build.sh
sudo apt install ~/.cache/asus-turnpad/deb/asus-turnpad_*_all.deb

# Fedora
sudo dnf install rpm-build python3-devel systemd-rpm-macros desktop-file-utils git
bash packaging/rpm/build.sh
sudo dnf install ~/.cache/asus-turnpad/rpm/asus-turnpad-*.noarch.rpm

asus-turnpad-setup             # once, as your user
```

`build.sh` builds the checked-out commit (or the one given as argument; `--worktree` adds uncommitted changes) from a copy made with `git archive` in a temporary directory, so the clone stays untouched, and puts the package in `~/.cache/asus-turnpad/deb` or `rpm` (`-o <dir>` for another place). The version is `0.r<commits>.<hash>`, like the Arch package's. apt or dnf installs the libraries from the distribution; `python3-pywayland` is only recommended (Ubuntu 24.04 has none).

The package installs the same files as the Arch package (one list for all three, `packaging/install-files.sh`), and `asus-turnpad-setup` works the same way: restart the computer afterwards.

**Update:** install the new file, downloaded or built again after `git pull`. The packages restart the running services themselves (the .rpm from the second update on); if not, run `systemctl --user try-restart asus-turnpad asus-turnpad-overlay asus-turnpad-screen`. A changed GNOME extension loads at the next login.

**Remove:**

```bash
systemctl --user disable --now asus-turnpad asus-turnpad-overlay
sudo apt remove asus-turnpad     # or: sudo dnf remove asus-turnpad
```

The package stops the services of everyone who is logged in. Without the first line a harmless dead link stays in `~/.config/systemd/user/graphical-session.target.wants`.

## install.sh (all distributions)

```bash
git clone https://github.com/sinu0/asus-turnpad.git
cd asus-turnpad
bash install.sh
```

The installer needs `sudo`. It installs the required system packages with your package manager (apt, dnf, pacman, zypper, xbps, emerge, eopkg, rpm-ostree), the Python libraries included (see [Python](#python)), copies the program to `/opt/asus-turnpad`, adds you to the groups `input`, `i2c` and `uinput`, picks the layout of your laptop, and sets up the user service and the on-screen dial of your desktop (see [above](#the-on-screen-dial-on-your-desktop)). It asks no questions; `bash install.sh --interactive` lets you choose the layout, a co-activator key and the services yourself. **Restart the computer afterwards:** your service manager keeps its old groups after a quick new login.

Coming from the original asus-dialpad-driver, `install.sh` replaces it, takes over its state file `dialpad_dev` and copies its layouts to `~/.config/asus-turnpad/old-layouts`, where Turnpad does not read them.

The layout comes from `laptop_touchpad_dialpad_layouts.csv`, by the laptop's name and then by the touchpad's vendor and product id. When neither is listed, the driver starts with `proartp16`, and you measure the dial with *Calibration → Guided calibration* in the app.

**Update:** `git pull`, then `bash install.sh` again. It keeps the layout of the installed driver; `LAYOUT_NAME=auto bash install.sh` lets the driver pick it again, a layout's name sets that one.

### Uninstall

```bash
bash uninstall.sh                  # keeps your settings in ~/.config/asus-turnpad
bash uninstall.sh --interactive    # asks whether to remove them too
```

It removes the services (the dial's too), the GNOME extension, `/opt/asus-turnpad`, the udev rules and module list, the installer's logs, and anything left from a version before the rename or from the original driver, its group `dialpad` included. It uses the same paths as the installer (`install_paths.sh`), so pass the same environment variables if you changed them. You stay in the groups `input`, `uinput` and `i2c`; it prints the commands to leave them.

### Custom paths

The installer and the uninstaller read these environment variables (defaults in `install_paths.sh`):

```
# ENV VARS (with the defaults, see install_paths.sh)
INSTALL_DIR_PATH="/opt/asus-turnpad"                 # program, owned by root
CONFIG_FILE_DIR_PATH="$HOME/.config/asus-turnpad"    # settings, skins and driver state
LOGS_DIR_PATH="/var/log/asus-turnpad"                # only for install and uninstall logs
INSTALL_UDEV_DIR_PATH="/etc/udev"
COMMAND_PATH="/usr/local/bin/asus-turnpad"             # the command asus-turnpad
```

Where things go follows the Filesystem Hierarchy Standard for software installed outside the package manager:

| Path | Content |
| --- | --- |
| `/opt/asus-turnpad` | Driver, settings app, GNOME extension source (read-only for users) |
| `~/.config/asus-turnpad` | `config.json`, `skins/`, driver state `dialpad_dev` |
| `~/.config/systemd/user/asus-turnpad.service` | The driver as a user service, started with the graphical session |
| `~/.local/share/gnome-shell/extensions/asus-turnpad@sinu0.github.io` | The on-screen dial for GNOME |
| `~/.config/systemd/user/asus-turnpad-screen.service` | The screen of a SpacePilot Pro, started by its udev rule |
| `/etc/udev/rules.d/70-asus-turnpad-*.rules`, `/etc/modules-load.d/asus-turnpad.conf` | Access to the touchpad's I2C and hidraw nodes, to uinput and to a SpacePilot Pro; kernel modules loaded at boot |
| `/usr/local/bin/asus-turnpad` | `asus-turnpad toggle` switches the dial on or off, `asus-turnpad status` shows the driver's state |
| `/var/log/asus-turnpad` | Logs of the installer only |

### Running parts of the installer

Every script takes `--help` and works from any directory.

Switch the light of the DialPad on and say whether it came on (`install.sh` does this only with `--interactive`):

```bash
$ bash install_device_check.sh
```

Add your user to the groups `i2c`, `input` and `uinput`:

```bash
$ bash install_user_groups.sh
```

Start the driver now and at every login (run as your user, not with `sudo`; it uses `systemctl --user`):

```bash
# with user interface
$ bash install_user_interface.sh
$ bash install_service.sh

# with no user interface
$ USER_INTERFACE=0 \
 bash install_service.sh
```

### Immutable systems (BazziteOS, Fedora Silverblue, Kinoite)

The default paths are writable on immutable distributions (`/opt` and `/etc`); expect two reboots:

```bash
# First run - installs system packages
$ bash install.sh

# Reboot when prompted (required for package layering)
$ systemctl reboot

# Second run - completes driver installation
$ bash install.sh

# Final reboot (required for group membership)
$ systemctl reboot
```

**Why two reboots?** Immutable systems require a reboot after layering packages and another after group membership changes.

### Without systemd

Install with `bash install.sh --interactive` and answer no to the question about `systemd`, then start the driver yourself. The first argument is the layout (`auto` picks the one of this laptop), the second the directory for the driver state `dialpad_dev`:

```
/usr/bin/python3 /opt/asus-turnpad/dialpad.py <auto|asusvivobook16x|proartp16|..> ~/.config/asus-turnpad/
```

### Python

Turnpad runs with the distribution's Python, `/usr/bin/python3` (3.10 or newer), and the Python libraries from its packages; `install_packages.sh` lists them per package manager. Nothing is downloaded with pip and nothing is compiled. A Python from conda or pyenv in your `PATH` is not used. Installs from before kept a Python environment in `/opt/asus-turnpad/.env`; `install.sh` and `uninstall.sh` remove it.

Some libraries are optional: when your release does not package one, the installer says so and the feature it serves stays off (for example `python3-pywayland` on Ubuntu 24.04, `python3-periphery` outside Debian and Ubuntu, and PySide6 for the legacy on-screen dial window on X11).
