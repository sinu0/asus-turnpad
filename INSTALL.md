# Installing Turnpad

The commands for each distribution are in the [README](README.md#install), and usually that is all you need. This page has the details.

| | Arch package | .deb / .rpm package | `install.sh` |
| --- | --- | --- | --- |
| For | Arch Linux, CachyOS, EndeavourOS, Manjaro | Debian 13, Ubuntu 24.04 and newer; Fedora 44 and 45 | Distributions with systemd and apt, dnf, pacman, zypper, xbps, emerge, eopkg or rpm-ostree |
| Program | `/usr/share/asus-turnpad` | `/usr/share/asus-turnpad` | `/opt/asus-turnpad` |
| Layout of the ring | Picked when the driver starts | Picked when the driver starts | Picked at the installation, kept by updates |

Use one of them, not two: `install.sh` refuses to run while a package is installed, and `asus-turnpad-setup` refuses while an `install.sh` install is present or the original asus-dialpad-driver is still switched on. Your settings in `~/.config/asus-turnpad` are kept by all of them. NixOS is not supported.

## What is tested

What was tried by hand on real hardware is in the [README](README.md#does-it-work-for-me). The rest is checked by automatic tests on every push. They run in containers without a DialPad, so they cover packages, libraries, files, the first start of the app and removing, but not the touchpad.

| Distribution | Automatic tests |
| --- | --- |
| Arch Linux, Debian 13, Ubuntu 26.04 and 24.04, Fedora 44 and 45 | The package builds, installs, imports and removes |
| The latest Fedora, Ubuntu 26.04 and 24.04, Debian 13, openSUSE Tumbleweed | `install.sh` installs and imports, the app opens, `uninstall.sh` removes |
| Void, Gentoo, Solus | None. Only the names of the packages were compared with the distributions' lists |
| Immutable Fedora | None, see [below](#immutable-systems-bazzite-fedora-silverblue-kinoite) |

### Versions of the libraries

Ubuntu 24.04 is the oldest system Turnpad is tested on, so its versions are the minimum. Older ones may work, but nobody checks them.

| Library | Minimum | Needed for |
| --- | --- | --- |
| Python | 3.12 (`install.sh` refuses below 3.10) | everything |
| python-libevdev | 0.5 | driver, first start of the app |
| PyGObject | 3.48 | everything |
| GLib | 2.80 | everything |
| pycairo | 1.25 | app, dial outside GNOME |
| libxkbcommon | 1.6 | driver |
| systemd | 255 | user services |
| GTK | 4.14 | app, dial outside GNOME |
| Libadwaita | 1.5 (the app does not start below it) | app |
| librsvg | 2.58 | icons in the app and in the dial outside GNOME |
| gtk4-layer-shell | 1.0.4 | dial outside GNOME |
| GNOME Shell | 46 | dial on GNOME |

## The on-screen dial on your desktop

The driver works on every desktop, the dial on the screen has a program for each kind. The installer and `asus-turnpad-setup` pick it from the session they run in, so run them in a terminal of that desktop.

| Desktop | On-screen dial | How it is tested |
| --- | --- | --- |
| GNOME 46–51 | GNOME Shell extension | In a headless GNOME Shell: 46.0, 47.10, 48.7, 49.10, 50.1, 50.6 and 51.2 passed; on every push 46, 48, 49, 50 and the newest. In daily use on real hardware only 51 |
| KDE Plasma 6 | Layer-shell dial | By hand on a headless KWin 6.8, at 100 % and 200 % |
| sway | Layer-shell dial | Automatic, at 100 % and 200 % |
| COSMIC | Layer-shell dial | Automatic, at 100 % |
| Hyprland, niri | Layer-shell dial | Not tested |
| X11 sessions | The original project's window, only with `install.sh`; needs PySide6, which Ubuntu 24.04 does not have | Not tested |

The layer-shell dial is the user service `asus-turnpad-overlay.service` and needs one package. On Arch install it before `asus-turnpad-setup`; the .deb, the .rpm and `install.sh` bring it along.

| Distribution | Package |
| --- | --- |
| Arch, Fedora | `gtk4-layer-shell` |
| Debian 13, Ubuntu after 24.04 | `gir1.2-gtk4layershell-1.0` |
| openSUSE | `typelib-1_0-Gtk4LayerShell-1_0` |
| Ubuntu 24.04 and systems based on it | None. `install.sh` downloads Ubuntu's newer 1.3.0 into the program folder; with the .deb there is no dial outside GNOME |

**COSMIC** does not tell which window has the focus, so profiles do not switch by themselves, except for applications that report to accessibility when the optional `pyatspi` is installed. **COSMIC and niri** cannot switch a touchpad off while they run, so in DialPad mode the pointer follows your finger. On the other desktops the driver switches the touchpad off meanwhile and on again afterwards, also after a crash. A touchpad you switched off yourself stays off, except on **Hyprland**: it does not tell the driver, so using the dial switches the touchpad on again.

**One screen only:** the dial shows on the screen that has the focus. `/usr/bin/python3 /usr/share/asus-turnpad/overlay/layer_shell.py --output eDP-1` (`/opt/asus-turnpad/…` with `install.sh`) keeps it on one.

### sway or Hyprland without a session manager

The dial, and the driver of the packages, start with the graphical session (`graphical-session.target`). Plasma, COSMIC, niri (`niri-session`) and Hyprland with uwsm start it for you. When yours does not, `asus-turnpad-setup` says so; start both from the desktop's config instead. This is the line for sway:

```
exec systemctl --user set-environment XDG_SESSION_TYPE=wayland && systemctl --user import-environment WAYLAND_DISPLAY SWAYSOCK HYPRLAND_INSTANCE_SIGNATURE && systemctl --user restart asus-turnpad asus-turnpad-overlay
```

Hyprland: `exec-once = systemctl …`, the same command.

## SpaceMouse mode

It needs `spacenavd`, the free driver for these devices, which no package of Turnpad installs for you:

| Distribution | Command |
| --- | --- |
| Arch | `yay -S spacenavd` (AUR) |
| Fedora | `sudo dnf install spacenavd` |
| Debian, Ubuntu | `sudo apt install spacenavd` |

```bash
sudo systemctl enable --now spacenavd
```

Turnpad needs version 1.1 or newer and is tested with 1.3.1. Then switch the mode on in the app. Everything else is in [SPACEMOUSE.md](SPACEMOUSE.md).

**Blender from Flathub** cannot see the driver until you allow it. With the driver running:

```bash
flatpak override --user --filesystem=xdg-run/asus-turnpad-apps.sock org.blender.Blender
```

Then start Blender again and install the [add-on](SPACEMOUSE.md#app-link-and-the-blender-add-on) from its zip file. After the driver restarts, restart Blender too.

### The screen of a SpacePilot Pro

The screen (USB `046d:c629`) needs the optional package `python-pyusb` (Arch), `python3-usb` (Debian, Ubuntu) or `python3-pyusb` (Fedora, openSUSE). The .deb, the .rpm and `install.sh` bring it along; on Arch install it yourself. The user service `asus-turnpad-screen.service` starts by itself when the device is plugged in and stops quietly when pyusb is missing.

## The packages

`asus-turnpad-setup`, run once by each user who wants the dial, adds you to the group `input` (it asks for sudo; on a system without logind also to `i2c` and `uinput`) and switches on the driver's service and the on-screen dial. **Restart the computer afterwards:** after a quick new login your services still have the old groups. What this group allows is in [SECURITY.md](SECURITY.md).

Groups you are in already stay. Earlier versions also added you to `i2c` and `uinput`; on a system with logind the packages no longer need them, so you can leave them with `sudo gpasswd -d $USER i2c` and `sudo gpasswd -d $USER uinput`.

**Updates.** There is no PPA, COPR or AUR package yet, so an update is a new download, or on Arch `git pull` and a new build. A changed GNOME extension loads at the next login. When the services do not restart by themselves, run `systemctl --user try-restart asus-turnpad asus-turnpad-overlay asus-turnpad-screen`.

**Removing.** The first command switches your services off; without it a harmless dead link stays in `~/.config/systemd/user/graphical-session.target.wants`:

```bash
systemctl --user disable --now asus-turnpad asus-turnpad-overlay
sudo apt remove asus-turnpad         # Fedora: sudo dnf remove asus-turnpad, Arch: sudo pacman -R asus-turnpad (or asus-turnpad-git)
```

It prints how to leave the groups.

**Coming from `install.sh`:** run `bash uninstall.sh` in the old clone first; it keeps your settings.

| Path | Content |
| --- | --- |
| `/usr/share/asus-turnpad` | Driver and app |
| `/usr/share/gnome-shell/extensions/asus-turnpad@sinu0.github.io` | The dial for GNOME |
| `/usr/lib/systemd/user/asus-turnpad*.service` | The driver, the dial outside GNOME, the SpacePilot Pro's screen |
| `/usr/lib/udev/rules.d/70-asus-turnpad.rules` | Access for the logged-in user to uinput, the I2C buses of touchpads, the DialPad's hidraw node and a SpacePilot Pro (the hidraw node also for the group `input`, all I2C buses for the group `i2c`) |
| `/usr/lib/modules-load.d/asus-turnpad.conf`, `/usr/lib/sysusers.d/asus-turnpad.conf` | Kernel modules `uinput` and `i2c-dev`; groups `i2c` and `uinput` |
| `/usr/bin/asus-turnpad`, `/usr/bin/asus-turnpad-setup` | The two commands |

### Check a download

From version 1.0.0 on, each release also has the file `SHA256SUMS`. Download it to the same folder, then:

```bash
sha256sum -c --ignore-missing SHA256SUMS
gh attestation verify <file> --repo sinu0/asus-turnpad
```

The first command shows that the download is not damaged. The second needs [GitHub's command line](https://cli.github.com) and shows that GitHub built this very file from the code in this repository.

### Building the packages yourself

In a clone of the repository:

```bash
# Debian 13, Ubuntu 24.04 or newer
sudo apt install build-essential debhelper dh-python git
bash packaging/deb/build.sh
sudo apt install ~/.cache/asus-turnpad/deb/asus-turnpad_*_all.deb

# Fedora
sudo dnf install rpm-build python3-devel systemd-rpm-macros desktop-file-utils git
bash packaging/rpm/build.sh
sudo dnf install ~/.cache/asus-turnpad/rpm/asus-turnpad-*.noarch.rpm
```

These two build the commit you checked out, or the one given as argument (`--worktree` adds uncommitted changes, `-o <dir>` sets the folder of the result). A commit after a release is called `1.0.0+5.gabcdef1`. The clone must have its whole history: `git fetch --unshallow` completes a shallow one.

On Arch, `bash packaging/arch/build.sh --release` builds the last release your clone knows (package `asus-turnpad`), so run `git pull` first. Without `--release` it builds the latest commit on GitHub (`asus-turnpad-git`). One replaces the other. It runs `makepkg -si` in `~/.cache/asus-turnpad/makepkg` and passes all other arguments on to makepkg. The clone stays untouched.

## install.sh

The installer needs `sudo`. It installs the system packages it needs, copies the program to `/opt/asus-turnpad`, adds you to the same groups as [above](#the-packages) (a user whose services run without a login, "lingering", also joins `uinput` and has to stay in it), picks the layout of your laptop, and sets up the service and the on-screen dial. It asks nothing; `bash install.sh --interactive` lets you choose the layout, a co-activator key and the services. **Restart the computer afterwards.**

**Coming from asus-dialpad-driver,** it replaces that driver, takes over its state file `dialpad_dev` and copies its layouts to `~/.config/asus-turnpad/old-layouts`. Turnpad does not read them, they are kept for you.

**Updates** keep the layout. In your clone, with the newest tag from the [Releases](https://github.com/sinu0/asus-turnpad/releases) page instead of `v1.1.0`:

```bash
git fetch --tags && git checkout v1.1.0 && bash install.sh
```

For the latest commit: `git checkout master && git pull && bash install.sh`. `LAYOUT_NAME=auto bash install.sh` picks it again, a [layout's name](PORTING.md#layouts) sets that one.

**Libinput:** the installer warns when yours is older than 1.30.4 (1.31.3 for the 1.31 versions), because of [CVE-2026-50292](https://github.com/advisories/GHSA-jcq8-v68h-2c44): access to uinput, which Turnpad needs, makes that flaw worse. Install your distribution's updates.

### Uninstall

```bash
bash uninstall.sh                  # keeps your settings in ~/.config/asus-turnpad
bash uninstall.sh --interactive    # asks whether to remove them too
```

It also removes what is left from the original driver, its group `dialpad` included. You stay in the groups; it prints the commands to leave them.

### Paths

The installer and the uninstaller read these environment variables; give both the same ones:

```
INSTALL_DIR_PATH="/opt/asus-turnpad"                 # program, owned by root
CONFIG_FILE_DIR_PATH="$HOME/.config/asus-turnpad"    # settings, skins and driver state
LOGS_DIR_PATH="/var/log/asus-turnpad"                # only for install and uninstall logs
INSTALL_UDEV_DIR_PATH="/etc/udev"
COMMAND_PATH="/usr/local/bin/asus-turnpad"           # the command asus-turnpad
```

The services are in `~/.config/systemd/user/asus-turnpad*.service`, the GNOME extension in `~/.local/share/gnome-shell/extensions/`, the udev rules in `/etc/udev/rules.d/70-asus-turnpad-*.rules` and the kernel modules to load in `/etc/modules-load.d/asus-turnpad.conf`.

### Running parts of the installer

These work from any directory and take `--help`:

```bash
bash install_device_check.sh             # switch the DialPad's light on and say whether it came on
bash install_user_groups.sh              # the groups and the udev rules
bash install_user_interface.sh           # the older dial window for X11 sessions
bash install_service.sh                  # start the driver now and at every login, as your user, without sudo
USER_INTERFACE=0 bash install_service.sh # the same without that window
```

### Immutable systems (Bazzite, Fedora Silverblue, Kinoite)

Tried only in a container of Silverblue 44, not on a real computer. Layered packages need a reboot of their own:

- **The .rpm:** `sudo rpm-ostree install ./asus-turnpad-*.noarch.rpm`, reboot, `asus-turnpad-setup`, reboot.
- **`install.sh`:** `bash install.sh`, reboot, `bash install.sh` again, reboot.

### Without systemd

Install with `bash install.sh --interactive`, answer no to the question about `systemd`, and start the driver yourself. The first argument is the layout (`auto` picks it), the second the folder of the settings:

```
/usr/bin/python3 /opt/asus-turnpad/dialpad.py auto ~/.config/asus-turnpad/
```

### Python

Turnpad runs with `/usr/bin/python3` and the libraries from the distribution's packages (`install_packages.sh` lists them). Nothing comes from pip and nothing is compiled; a Python from conda or pyenv is not used. When your release does not have an optional library, the installer says so and the feature stays off, for example `python3-pywayland` on Ubuntu 24.04.
