# Turnpad

Turnpad puts a dial on your Linux desktop. Turn it for volume, zoom, undo or brush size; every application can have functions of its own. The dial is the DialPad printed on the touchpad of some ASUS laptops, any other touchpad, a mouse, or a 3Dconnexion SpaceMouse.

![The on-screen dial: the menu, a level gauge, an endless function and a single function](./preview/overlay-states.png)

> Turnpad builds on [asus-dialpad-driver](https://github.com/asus-linux-drivers/asus-dialpad-driver) by Lukáš Drahník and was written with substantial help from an AI assistant.

## Does it work for me?

| Your hardware | Mode | State |
| --- | --- | --- |
| ASUS ProArt PX13 or P16 | DialPad mode | Supported (P16: see the note below) |
| Another ASUS laptop with a ring printed on the touchpad, such as a Vivobook Pro | DialPad mode, after a [calibration](PORTING.md) | Experimental |
| **No ring printed:** any other touchpad, also of other makes | Touchpad mode | Supported |
| A computer without a touchpad, with a wheel mouse | Mouse-only mode | Supported |
| 3Dconnexion SpacePilot Pro, its screen included | [SpaceMouse mode](SPACEMOUSE.md) | Supported |
| Another SpaceMouse | SpaceMouse mode | Experimental |
| ASUS ProArt StudioBook with a knob | [By itself](PORTING.md#the-physical-asus-dial-proart-studiobook) | Experimental |

| Your desktop | State |
| --- | --- |
| GNOME 46–51 on Wayland | Supported. All ran in a headless GNOME Shell; only 51 is in daily use |
| KDE Plasma 6 on Wayland | Supported |
| sway, COSMIC | Supported as far as the automatic tests go; see [Known limits](#known-limits) |
| Hyprland, niri | Experimental |
| X11 sessions | A leftover of the original project: an older dial window, only with `install.sh` |

NixOS is not supported.

<!-- HAND TEST: the only place that names what was tried on real hardware. At a release, replace the
     next paragraph with: "Tried by hand with <version> on <date>: <hardware, desktop>". -->
<!-- RELEASE: before the tag v1.0.0 exists, these do not work: `build.sh --release`, `--branch v1.0.0` and
     the .rpm for each Fedora (all under Install), and "Check a download" in INSTALL.md. So publish this page
     together with the tag. At each later release put the new tag into `--branch` under Install. -->
**Tried on real hardware so far:** DialPad mode on a ProArt PX13 (HN7306WV) with GNOME 51; SpaceMouse mode and the screen on a desktop PC with a SpacePilot Pro, KDE Plasma 6, spacenavd 1.3.1 and Blender 5.2. This was during development; the tests of the coming release are still to be done.

**ProArt P16:** nobody of this project has tried one. Its ring comes from the original project's layout and, for the touchpad `093A:3014`, from one owner's measurement. Please [tell us](CONTRIBUTING.md) how it fits.

## Install

**Debian 13, Ubuntu 24.04 or newer:** download the `.deb` from [Releases](https://github.com/sinu0/asus-turnpad/releases/latest). **Fedora 44 or 45:** download the `.rpm` with your Fedora's number (`fc44` or `fc45`). Then:

```bash
sudo apt install ./asus-turnpad_*_all.deb      # Debian, Ubuntu
sudo dnf install ./asus-turnpad-*.noarch.rpm   # Fedora
asus-turnpad-setup
```

On Ubuntu 24.04 and systems based on it (Pop!_OS, Mint), the package shows the dial only on GNOME. On another desktop use `install.sh` below.

**Arch Linux, CachyOS, EndeavourOS, Manjaro:**

```bash
git clone https://github.com/sinu0/asus-turnpad.git
cd asus-turnpad
bash packaging/arch/build.sh --release
asus-turnpad-setup
```

On another desktop than GNOME, run `sudo pacman -S gtk4-layer-shell` before the last line: it shows the dial.

**openSUSE and others:**

```bash
git clone --branch v1.0.0 https://github.com/sinu0/asus-turnpad.git
cd asus-turnpad
bash install.sh
```

Both ways install the last release. For the latest commit, which may be less stable, leave out `--release` or `--branch v1.0.0`.

SpaceMouse mode needs [`spacenavd`](SPACEMOUSE.md#what-you-need). Details of every way: [INSTALL.md](INSTALL.md).

## First minutes

1. **Restart the computer.** Only then may the driver read the touchpad.
2. Open **Turnpad** from the applications menu. It looks at your hardware and suggests a mode.
3. Switch the dial on. With a DialPad or in Touchpad mode, hold the top-right corner of the touchpad for a second.
4. Touch a function on the ring and lift the finger. Then circle the finger to turn.
5. Hold the centre to go back.

The other modes and all settings: [GUIDE.md](GUIDE.md).

## It does not work

*Driver* in the app shows whether the driver and the on-screen dial run.

| You see | Why | What to do |
| --- | --- | --- |
| "The Turnpad driver is not running" or "did not start" | It was never set up, or may not read the touchpad yet | Do what the message says: run the command it names, then restart the computer |
| The dial works but does not show, GNOME | The extension is not loaded or switched off | Log out and in. In the *Extensions* app, switch on *Turnpad* and the main switch |
| The same on Plasma, sway, COSMIC and others | `gtk4-layer-shell` is missing | Install it and run `asus-turnpad-setup` again. Ubuntu 24.04 has no such package: use `install.sh` |
| The same on X11 | The packages have no dial for X11 | Log in to a Wayland session |
| The highlight does not match the printed ring | Your ring has another size | *Calibration › Guided calibration* |
| Holding the corner does nothing | Another corner size, or an unknown touchpad | *Calibration*: change the corner's area. Else send a report, see below |
| Your touchpad has no ring | It has no DialPad | *Driver › Touchpad mode* |
| SpaceMouse mode is ignored on a laptop | It does not work beside a touchpad mode | Switch on *Mouse-only mode* too |

Still stuck? Press *Driver › Copy diagnostic report* and [open an issue](https://github.com/sinu0/asus-turnpad/issues/new/choose). The report leaves out names, addresses and applications.

## What it can do

- A round menu of functions: volume, brightness, scroll, zoom, undo, media, tabs and many more, or your own shortcuts, macros and commands
- Profiles that switch with the application, and ready packs for browsers, GIMP, Krita, Inkscape, darktable, Blender, FreeCAD, KiCad, Kdenlive, LibreOffice and others
- Groups, and menus that change with the window title or Blender's mode
- Skins, and an editor for your own ([SKINS.md](SKINS.md))
- For a SpaceMouse: buttons with short and long press, layers, cap motion per application, a [Blender add-on](SPACEMOUSE.md#app-link-and-the-blender-add-on) and the SpacePilot Pro's [screen](SPACEMOUSE.md#the-spacepilot-pros-screen)

![Settings app: the functions of the dial](./preview/settings-dial-controls.png)

More pictures: [GALLERY.md](GALLERY.md).

## Known limits

- COSMIC: profiles do not switch with the application.
- COSMIC and niri: in DialPad mode the pointer moves while you turn. Touchpad mode is not affected.
- Hyprland: when you have switched the touchpad off, using the dial on it switches it on again.
- SpaceMouse mode does not work beside DialPad or Touchpad mode.
- The app is in English only.

## Update, remove, back up

| | Update | Remove |
| --- | --- | --- |
| .deb | Install the new file | `sudo apt remove asus-turnpad` |
| .rpm | Install the new file | `sudo dnf remove asus-turnpad` |
| Arch | `git pull`, `bash packaging/arch/build.sh --release` | `sudo pacman -R asus-turnpad` |
| `install.sh` | `git fetch --tags`, `git checkout` with the [newest tag](https://github.com/sinu0/asus-turnpad/releases), `bash install.sh` | `bash uninstall.sh` |

With the latest commit instead of a release, the package on Arch is `asus-turnpad-git`, and an update is `git pull` and the same command as before.

Before removing a package, run `systemctl --user disable --now asus-turnpad asus-turnpad-overlay`.

Your settings and skins stay in `~/.config/asus-turnpad`: copy that folder for a backup. *Driver › Export all settings* is for moving to another computer; it leaves out devices, calibration and your own skins.

## Security and privacy

Turnpad sends nothing: no statistics, no update check. The driver runs as your user, never as root. It needs the group `input`, and with it **every program you run can read all keyboards**. Importing a profile first lists every command in it. More, and how to report a problem: [SECURITY.md](SECURITY.md).

## Questions

**Does Secure Boot matter?** No, no kernel module is built.

**Can a shortcut switch the dial?** Yes, bind `asus-turnpad toggle` in your desktop's settings.

**I use asus-dialpad-driver.** `install.sh` replaces it. Before you install a package, remove it yourself. The anonymous installation reports of that project are gone.

<a id="layouts"></a>**Which rings are known?** See [the layouts](PORTING.md#layouts).

## Help and contributing

Ask in the [Discussions](https://github.com/sinu0/asus-turnpad/discussions). Reports from other laptops help most, also when everything works: [CONTRIBUTING.md](CONTRIBUTING.md). What changed: [CHANGELOG.md](CHANGELOG.md).

## Credits and licence

Touchpad handling, layouts and installer come from [asus-dialpad-driver](https://github.com/asus-linux-drivers/asus-dialpad-driver) by [Lukáš Drahník](https://github.com/ldrahnik) and its contributors.

[GPL-2.0-only](LICENSE.md); the Blender add-on is GPL-3.0-or-later.

Turnpad is not affiliated with ASUS, 3Dconnexion or the Blender Foundation. Their names and trademarks belong to them and only say what Turnpad works with.
