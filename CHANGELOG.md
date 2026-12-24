# Changelog

## Next release

**Before you update,** copy `~/.config/asus-turnpad` if you may want to go back: once this version has saved your settings, an older Turnpad can show them but no longer save them (`config.json` is now version 3). **After the update,** install the Blender add-on again to get version 1.0.2 (*SpaceMouse* page › *Blender*).

### New

- The buttons of a SpaceMouse Pro, Pro Wireless and Enterprise do what is printed on them, in the ready profiles too: Menu opens the dial, Esc goes back, the function keys choose functions. Nobody has tried this on these devices yet; add the ready functions again, with the SpaceMouse connected, to get their keys. On a SpaceMouse that Turnpad does not know, only the first button does something, it opens the dial, until you set the others
- On an ASUS laptop that Turnpad does not know, the setup asks whether a ring is printed on the touchpad and leads to the calibration
- The ProArt P16 with the touchpad `093A:3014` has a layout of its own, measured by one owner
- Releases have versions like 1.0.0, an .rpm each for Fedora 44 and 45, and on Arch Linux a package of their own, `asus-turnpad` (`bash packaging/arch/build.sh --release`), that replaces `asus-turnpad-git`. You can [check a download](https://github.com/sinu0/asus-turnpad/blob/master/INSTALL.md#check-a-download)
- Shared profiles say whether their shortcuts name characters or places on the keyboard; an import and the ready functions tell you when that does not fit your setting
- Settings app: Ctrl+Z does the same as *Undo* in a message, which now stays for 10 seconds; a function can be moved out of a group
- The *SpaceMouse* page notices at once when a device or spacenavd comes or goes, and says when Blender runs another version of the add-on. A CadMouse or a 3Dconnexion keyboard or numpad is no longer taken for a SpaceMouse

### Changed

- New users join only the group `input`, no longer `i2c` and `uinput`. An update does not take you out of them: [how to leave](https://github.com/sinu0/asus-turnpad/blob/master/INSTALL.md#the-packages). The setup says when it could not add you to a group, and it can now do so on Fedora Silverblue, Kinoite and Bazzite (tried only in a container)
- A driver that cannot start, for example because the touchpad appears late, keeps trying at growing intervals instead of giving up. When it was never set up, the settings app names the command to run and copies it
- The dial follows only a finger that starts in the ring or on the corner: a pointer stroke that passes through the ring no longer runs a function, and a resting palm no longer chooses one
- Only laptops with a printed dial count as DialPad models, and touchpads of other makes are no longer taken for a DialPad; the driver's log says which mode to use
- Mouse-only mode starts with a side button of your mouse and says when the mouse does not have the chosen key. With SpaceMouse mode on too, the mouse goes on working as a mouse while the SpaceMouse has the dial
- GNOME 46 or newer is needed; the dial was tested in a headless GNOME Shell of every version from 46 to 51. The .deb and the .rpm refuse a Libadwaita older than 1.5
- While the screen is locked, commands from other programs and a SpaceMouse's screen do nothing. The dial stays on while only they use it
- X11: the dial window hides after you let go and when the driver stops, and clicks go through it, so it can no longer be dragged
- Settings app: switches, sliders and selections are bronze like the buttons instead of the desktop's accent colour. *Dial Controls* shows the functions first, a narrow window shows the name of its page, and screen readers read number rows and colour buttons
- A new Scroll action scrolls down when you turn clockwise, and new installations start without a darktable profile; it is still in the ready packs

### Fixed

- After a crash the touchpad is switched on again first, even when the driver then cannot start, and on Hyprland also when the first try fails
- Turnpad no longer crashes GNOME when it starts without a keyboard connected
- The on-screen dial and the settings app connect also when the session starts slowly, and again after a lost connection
- One unusable function in the settings file no longer makes the driver forget the mode and the calibration, and a cut emoji or a damaged skin file no longer keeps the settings app from opening
- Profiles and settings from a newer Turnpad are refused with a clear message, and the settings app says at its start when it cannot save newer settings
- Settings app: closing the window asks before a change that waits to be saved replaces what another program saved, and before changes that could not be saved are lost
- Settings app: undoing an import keeps what you changed since, *Use the file* no longer closes a skin you are editing, and `Ctrl++` is understood as Ctrl and the plus key
- Switching the dial off fades the whole dial, not only its icons, and coloured icons keep their colours outside GNOME too
- Hyprland started without a session manager: the line that starts Turnpad now also hands over what the dial needs. Take the [new line](https://github.com/sinu0/asus-turnpad/blob/master/INSTALL.md#sway-or-hyprland-without-a-session-manager)
- The diagnostic report no longer shows names of profiles or functions when the settings file has an error, and the log no longer fills with `dial-debug` lines, except [when you ask for them](https://github.com/sinu0/asus-turnpad/blob/master/PORTING.md#the-physical-asus-dial-proart-studiobook)

## v0.r468 (24.12.2026)

To update, install the new version the same way as before. Then install the Blender add-on again (SpaceMouse page › Blender) to get version 1.0.1, and add the profiles for FreeCAD, Shotcut, Audacity and LibreOffice again to get their corrected keys.

### New

- New users start with Volume, Brightness, Scroll, Zoom, Undo / Redo and Media instead of old example shortcuts
- Shortcuts press the key that types their character, so Ctrl+Z is Undo on German and French keyboards too, and they follow the keyboard layout you switch to on GNOME, Plasma and X11 (on for new configurations; a switch on the Behaviour page)
- Slide the finger out of the ring before lifting to leave the menu without choosing
- The dial goes off while the screen is locked or another user's session is in front
- The pointer stays still on the dial on sway and Hyprland too
- The command `asus-turnpad`: `toggle` switches the dial, `status` shows what the driver is doing
- Settings app: a banner says when the driver is not running and starts it; the Driver page shows whether the on-screen dial runs; the setup ends with how to use the dial; a menu with Help and About; the window fits half a screen
- Settings app: removing a function, action or context can be undone; skins can be chosen with the keyboard, and the skin editor asks before it drops changes; *Use as default* chooses among several default profiles
- Names in Chinese, Japanese, Hebrew, Thai, Hindi and Arabic and emoji show on the dial and on the SpacePilot Pro's screen; small texts are larger and follow the desktop's text size (up to 125 %)
- Mouse-only mode works with a toggle key from the keyboard part of a gaming mouse, and with a mouse without a spare button when a keyboard shortcut switches the dial
- Zenbook Pro 14 (UX6404) gets its own layout, more laptops are recognised, and a ring you calibrated stays as it is
- *Copy diagnostic report* on the Driver page collects versions, devices, modes and the driver's log for a GitHub issue, without names, addresses or applications

### Changed

- Importing profiles always asks: it names what it replaces, lists every command and can be undone; *Import settings* names every profile it removes
- Profiles on sway, niri, Hyprland and X11 follow the app id or window class, so Chrome, LibreOffice and Meld get theirs; a word in a window title no longer switches to another application's profile
- Saved settings, D-Bus commands and changes of the application apply at once instead of with the next touch
- Ctrl, Shift and Alt are followed on every keyboard, also ones plugged in later
- The ready Scroll function scrolls down when the dial turns clockwise; functions you already have keep their direction
- Workspaces and Overview use Plasma's shortcuts when added on KDE Plasma
- Dial actions find programs in /usr/local/bin, ~/.local/bin and the Snap and Flatpak folders
- The shortcut field records only after a click, Space or Enter, so Tab and Esc work in the dialog
- Blender add-on 1.0.1: every command is one undo step and acts on the view under the pointer; with two Blenders open, App commands press their shortcut instead of changing the wrong file
- The .deb and .rpm restart the running driver, dial and screen on an update (.rpm: from the second update on) and stop them on removal; on KDE they no longer bring GNOME Shell and gdm
- `install.sh` copies the layouts of asus-dialpad-driver to `~/.config/asus-turnpad/old-layouts` and takes over the settings of its version 2.7.0; `asus-turnpad-setup` stops while the original driver is still on
- The installers say what the group `input` allows and how to leave it, start the driver only when it has its groups, work from any directory and stop on unknown options

### Fixed

- Settings app: Scroll, Volume and Brightness actions can be saved again, and choosing a dark or light skin or a SpaceMouse layer no longer crashes it
- A value command is stored only when you confirm it, so a half-typed command never runs
- The touchpad gets back the setting you had (off, or off with a mouse), also after a crash or a power cut
- Settings are no longer damaged or lost when two programs save at once, when another program changes them while the window is open, or when an older version saves; a linked `config.json` stays a link. One that links to a read-only file cannot be saved; the app says so
- The dial shows no value instead of "0%" without `brightnessctl`, and a value that arrives late or while you touch the centre no longer changes what it shows
- A slow command, a hanging program or a lost display no longer blocks the dial, and the clock set back no longer stops it
- Profiles keep switching after a failed or hanging window lookup
- FreeCAD, Shotcut and Audacity: Redo works on Linux; LibreOffice: tapping Zoom no longer changes the paragraph style, and Calc has its own pack without the font size keys, which mark cells there
- SpaceMouse: a spacenavd that hangs, starts again or was left muted no longer stops the dial or other 3D programs; a device plugged in later shows its name and keys
- SpacePilot Pro screen: the service tries again while the device is plugged in but cannot be opened
- The value is readable on the light skin, PNG icons show outside GNOME, more than 12 functions no longer overlap, and "no animations" is respected
- X11 on Xfce, i3 and Cinnamon: the pointer stays still on the dial; OBS gets its profile, and a code editor's profile no longer switches on in Decoder
- X11 window: it lights up the right sector, listens again after a driver restart, and one that hangs no longer stops the dial
- `install.sh` installs the window for X11 on Arch again, writes valid udev rules on every computer and gets gtk4-layer-shell for Ubuntu 24.04 again
- The driver needs much less processor time while idle

## v0.r316, first release (24.12.2026)

### Feature

- Physical ASUS Dial: the knob of the ProArt StudioBook (H5600, H7600, H7604, W7600) works as the dial: turn, press, hold to go back; turning is confirmed on an H5600, pressing and holding are not yet
- Rotation step per held key: a function can turn in finer (or coarser) steps while Ctrl, Shift or Alt is held, with or without other actions for that key (function editor › *Actions for: Ctrl held*)
- SpaceMouse mode (config `spacemouse`; needs spacenavd, optional): a 3Dconnexion SpaceMouse drives the dial: buttons with press and hold actions (macro, modifier, dial, group, function, select, back; a SpacePilot Pro default map), tilt picks a tile or steps through a list, twist turns, a push on the cap is the centre, release a button to select; other spacenavd clients are muted while the dial is on; works alone or together with Mouse-only mode; the full guide is in [SPACEMOUSE.md](SPACEMOUSE.md)
- SpaceMouse button layers (`layer` action: hold, latch or toggle; global and per application) and the cap's motion per application (sensitivity, per-axis sensitivity, inverted axes, rotation and translation off; set in spacenavd while the application has focus and given back on exit, with session buttons Rotation, Pan/Zoom, + and −)
- SpaceMouse buttons by physical key: the settings page lists the keys of the device (SpacePilot Pro: the function keys, T, R, F, Roll and ISO are dual-function keys whose long press the device reports as another button, so the default map binds 12–16 short and 17–21 long), buttons can carry a `label` for a device screen, and the config has a `screen` section (and per-profile `screen` overrides) for the SpacePilot Pro's screen
- SpaceMouse buttons: `key_hold` (keys held while the button is down, e.g. a Blender pie menu) and `none` (leave the button to the application, overriding the global map in a profile); `hide_buttons` hides exactly what the focused application's profile binds
- SpacePilot Pro screen: the colour screen of the device shows Turnpad (user service `asus-turnpad-screen.service`, started by udev when the device is plugged in, needs the optional `pyusb`): pages for the keys with their short and long actions, the dial, all buttons, the cap's motion and a clock; the screen's own keys steer the dial (OK, Up, Down) and open quick settings (brightness, dimming, theme, text size, start page, …) and a toast shows notices; it dims and switches off by itself, can follow the dial, has its pages, start page and accent per application and shows the label of each function key; the *Screen* page of the settings app sets all this with a live preview of every page
- D-Bus for programs that follow or steer the driver: `Control` (`toggle`, `dial-on`, `dial-off`, `rotate:N`, `select`, `back`, `function:N`, `group`, `button:INDEX` and `mute:MS`, which silences other spacenavd clients for a while), the `DriverState` signal and `GetDriverState()` (profile, application, dial, function, held keys, layer, motion, context, app link, offers and notices); the SpacePilot Pro screen is built on them
- Ready application packs carry SpaceMouse buttons too (the five function keys short and long, Fit and the view keys where the application has shortcuts, `none` where it reads the 3D mouse itself, a label per button for the device screen); new packs for FreeCAD (category "3D") and KiCad ("Electronics")
- Contexts editor (Dial Controls): a profile can have contexts that switch the dial menu, the SpaceMouse buttons and the screen's start page by a word in the window title or by the application's mode (for Blender: Object, Edit Mesh, Sculpt, …); the editor checks the title against a test text, lists the modes the add-on reports and lets a context keep its own menu and buttons
- Macro recorder (function editor › *Record…* next to *+*): press the keys after a 3-2-1 countdown and they become macro steps, with or without the pauses between them; it reads every real keyboard, or the window's own key events when the keyboards cannot be read
- App link: applications with an add-on (Blender) tell Turnpad their commands and mode through a private socket in the runtime directory; dial and button actions can run an application's own commands (`app` steps and actions, with the shortcut as fallback); profile contexts switch the dial menu and buttons by window title or application mode; the window title follows KDE (KWin script) and GNOME (extension); a ready-made profile is offered once per application with a notification (its button *Create profile* opens the settings app with `--add-profile <application id>`, which a running window takes over); the Blender add-on (`integrations/blender/turnpad`) is installed from the SpaceMouse page of the settings app, and the commands of a linked application are listed by the D-Bus method `GetAppCommands`
- Settings app for any computer: a first-run setup assistant detects the DialPad, touchpads, mice with a wheel, a SpaceMouse (spacenavd, USB) and its screen and suggests the modes (also from Driver › Set up devices again); the Mouse-only rows are a mouse picker and a "Press the key…" capture that reads the mouse's own events (side buttons, G-keys), the typed key name stays as the advanced entry; Calibration and SpaceMouse pages show only when the hardware can use them (Driver › Show all pages); *Export all settings* / *Import settings* move profiles, looks, gesture feel and SpaceMouse buttons between computers and keep each computer's own touchpad, devices and modes; a hint appears when a mouse key and a SpaceMouse both open the dial
- JSON configuration with per-application profiles, single-function and radial-menu modes, per-profile sensitivity, scroll speed and remembered last function
- GTK4/libadwaita settings application with function library, pre-programmed application packs, colours, ordering, import/export
- GNOME Shell overlay extension (45–51) with colours, value gauge, rotation hints and finger pointer; session D-Bus interface `io.github.sinu0.AsusTurnpad.Driver`
- Tap the centre for the function's own action, hold it to return to the menu
- Horizontal scrolling and scrolling with held modifiers (Ctrl + wheel zoom)
- Guided calibration that fits the ring and centre button from finger traces
- Skins for the on-screen dial (Dark glass, Midnight, Frost, ProArt bronze, Classic segments) and a skin editor with live preview, JSON import/export and an AI prompt; own skins live in `~/.config/asus-turnpad/skins/`

- Services run with `NoNewPrivileges=yes`, so sudo and pkexec fail in commands started from the dial, and importing profiles lists their shell commands and asks first
- Launcher functions in the library (Calculator, Terminal, Files, Screenshot, Lock screen, My script): chosen in the radial menu, they run at once
- Skins choose the dial's shape (circle, square, octagon, knurled or wavy edge, or an outline drawn in the editor by dragging points on a polar grid), the shape and size of the function tiles and a background picture; the skin editor got clear entry points and an opacity slider per colour
- Brightness of the DialPad light: follows the keyboard backlight (its brightness key dims or switches off the DialPad light too) or a fixed level 0–8, where 0 keeps the light off
- Unattended installer (`bash install.sh`; `--interactive` for the original questions)
- On-screen dial position and visibility for all apps, per profile and per function: a custom place on the screen, fading while turning (to a chosen opacity) or a small label instead of the dial
- On-screen dial position "Near the pointer": the dial appears on a chosen side of the mouse pointer at a chosen distance, never over it, and stays put while visible (GNOME; the layer-shell dial on Hyprland, elsewhere it falls back to slightly below centre)
- Arch package (`bash packaging/arch/build.sh` + `asus-turnpad-setup`): system Python libraries instead of a pip environment, layout picked when the driver starts (`auto`), tested in CI; `INSTALL.md` explains both ways to install
- `install.sh` is tested on Fedora and Ubuntu in CI; it now installs the libraries the settings app and the pip builds need there, stops when pip fails instead of reporting success, and warns when Libadwaita is too old for the settings app
- Every application pack comes in a basic variant (a short menu) and an advanced one (more functions in groups, ordered by the stages of the work, with the dial kept out of the way: a small label for brush controls, fading for the view, the top of the screen for timelines); the app asks which when it adds a profile. New Files pack; the library got play/pause, microphone, overview, pages, up/down, copy, cut, paste, select all, find, save and full screen, and ready groups (Clipboard, Media controls, System, Navigation, Documents)
- Groups: a function of the radial menu can be a group whose functions open as a straight list beside the dial (turn to move, tap the centre to choose, hold to go back one level); the library has an *Apps* group with every launcher, the settings app edits a group with a live preview, and groups work in profile import, export and the AI prompt
- Guided calibration asks to keep or revert the measured geometry (it is live meanwhile, so the dial can be tried); the Calibration page can reset the geometry to the layout's values
- KDE Plasma 6: the focused application is reported by a KWin script (Plasma 6 dropped the D-Bus call the driver used), so per-application profiles switch there
- Mouse-only mode for computers without a touchpad (*Driver → Mouse-only mode*): a key from the mouse switches the dial (F13, e.g. a side button mapped with Piper), the wheel turns it (one notch = one step), the middle button is the centre (tap and hold like on the touchpad), a left click selects, a right click goes back, and optionally the direction the mouse moves is the dial's angle (move towards a tile, circle to turn); the driver grabs the mouse while the dial is on and looks for it again when it is unplugged
- Touchpad mode for touchpads without a DialPad (*Driver → Touchpad mode*, emulates the DialPad): any touchpad, no commands to its hardware; while on, the whole touchpad is the dial and the pointer stands still; switched by holding the top-right corner or with the new D-Bus method `Toggle` (a keyboard shortcut); `install.sh` no longer stops on such touchpads
- Functions can do something else while Ctrl, Shift or Alt is held on the keyboard (turning and tapping, per function; "Actions for" in the function editor)
- Saved settings reach the driver only between gestures; a `config.json` it cannot use is refused with the reason (Driver page, `GetStatus()`), and the running settings stay

### Removed

- Nix packaging (it still used the old names and installed neither the settings app nor the extension), the empty `laptop_dialpad_layouts` list and the VS Code launch file
- `numpy` and the hard requirement of `python-periphery` (only an I2C fallback)
- Anonymous installation reports and DSDT upload of the original installer

### Fixed

- Wrong value types in `config.json`, an imported profile or a skin no longer stop the driver or the settings app; a `config.json` that cannot be read opens a dialog with the reason instead of no window at all
- The touchpad stayed switched off when the driver stopped with a finger on the dial
- A SpaceMouse unplugged with its cap turned kept turning the dial, and so did a held key of an unplugged SpacePilot Pro screen
- A dial switched on by a keyboard shortcut closed after a second
- `install.sh` run again replaced a layout chosen by hand, which switched the calibration off
- The focused application was missed after an empty niri workspace, with AT-SPI installed on sway, niri, Hyprland and X11, and after a restart of KWin; a change of window in the middle of a gesture no longer runs an action of the new application
- The driver could end at start when the focused window changed too early
- Ctrl held for zoom scrolling joined the next key
- The knob takes commands and settings while it rests and is found again after a read error
- The on-screen dial: gone after unplugging its monitor (sway on Debian 13), left on screen when the driver stopped, half the size on GNOME at 200 % without fractional scaling, hidden below fullscreen windows on GNOME
- Debian and Ubuntu: the packages lacked the layer-shell library, the X11 libraries and cffi (keyboard layout from the compositor)
- The packaged driver on sway or Hyprland without a session manager: `asus-turnpad-setup` starts it and shows the line for the compositor's config
- Settings app: editing an application's command in a macro turned it into a shortcut, editing the second of two equal steps changed the first, and a pasted skin without optional fields closed the editor
- The online layout lookup at linux-hardware.org never found anything and is gone
- Saving settings while turning could leave Ctrl held (zoom scrolling) on a replaced virtual keyboard, the replaced DialPad keyboard stayed until Python's garbage collector removed it, and the dial stopped for half a second while the new one was created
- A broken `config.json` made the driver fall back to the layout's shortcuts on the next reload
- Holding a tracked keyboard key (Ctrl, Shift, Alt) blocked every action without one
- Commands and shell scripts of dial actions blocked every further dial action until they ended (a calculator until it was closed), and programs started from the dial were killed with the driver service
- Centre actions of rotating functions were unreachable in the radial menu
- Switching application kept the previous application's selected function
- GUI configuration overridden after `dialpad_dev` reloads
- Socket overlay parsing of partial and nested messages
- Configuration written atomically

### Renamed to Turnpad (asus-turnpad), standard install layout

Run `bash install.sh` to update; it moves settings and removes the old install.

| | Before | Now |
| --- | --- | --- |
| Program | `/usr/share/asus-dialpad-driver`, owned by the user | `/opt/asus-turnpad`, owned by root |
| Settings, skins, driver state | `~/.config/asus-dialpad`, `dialpad_dev` in the program directory | `~/.config/asus-turnpad` |
| User services | `asus_dialpad_driver@$USER`, `asus_dialpad_driver_ui@$USER` | `asus-turnpad`, `asus-turnpad-ui` |
| Session D-Bus | `io.github.asuslinuxdrivers.DialPad` | `io.github.sinu0.AsusTurnpad.Driver` |
| Settings app id | `io.github.asuslinuxdrivers.DialPadControl` | `io.github.sinu0.AsusTurnpad` |
| GNOME extension | `dialpad@asus-linux-drivers` | `asus-turnpad@sinu0.github.io` |
| udev rules, modules | `/usr/lib/udev/rules.d/99-…`, two files in `/etc/modules-load.d` | `/etc/udev/rules.d/70-asus-turnpad-*.rules`, `/etc/modules-load.d/asus-turnpad.conf` |
| Legacy overlay socket | `/tmp/dialpad.sock` | `$XDG_RUNTIME_DIR/asus-turnpad.sock` |
| Logs | `/var/log/asus-dialpad-driver` | `/var/log/asus-turnpad` |

- The I2C rule now sorts before `73-seat-late.rules`, so its `uaccess` tag takes effect
- `uninstall.sh` is one script that also removes pre-rename leftovers and keeps your settings unless asked
- Supported desktops: GNOME; other desktops via a desktop support request

### Taken over from the original project (2.4.0–2.6.0)

The fork stops following the original driver here; these fixes were reviewed and ported once.

- DialPad backlight switched through the touchpad's `hidraw` node, I2C stays as a fallback (credits @lordyoyi, @ldrahnik); the node is now actually found from the touchpad's sysfs entry
- I2C tries `i2ctransfer` before python-periphery
- Separate user services for KDE Plasma Wayland that start with the Plasma session (fixes login crashes, credits @siddolo); `PATH` set in the services so `i2ctransfer` is found
- X11 libraries (`python-xlib`, `xcffib`, `xinput`) only installed and imported in X11 sessions (credits @Robin-Everaars)
- `pyinotify` without `asyncore`, which Python 3.12 removed
- Fedora Qt 6 `qdbus-qt6` detection (credits @pesoiq); no `qdbus` calls when it is missing
- `AltGr` and `Alt` modifiers on X11, active keyboard layout on Wayland (credits @bub4z0r), only key events count as modifier presses
- Events with a valid code but no known name (credits @md2z34)
- udev: `static_node` for uinput, `uaccess` for i2c-dev and hidraw (credits @Robin-Everaars)
- `PyGObject<3.52` and `xkbcommon<1.1` only pinned on systems that need them; the virtualenv sees system site packages (pyatspi)
- Settings of the legacy user interface written without `sudo`
- NixOS: `x11Support`, environment option, default config, `qttools` and `i2c-tools` in the path

# Before Turnpad: asus-dialpad-driver

These are versions of the [original project](https://github.com/asus-linux-drivers/asus-dialpad-driver) that Turnpad builds on, not of Turnpad.

## asus-dialpad-driver 2.3.0 (22.6.2026)

### Fixed

- Missing required dependency for `rpm-ostree` + added `allow inactive` + require reboot only when is needed (reported on `Fedora Silverblue`)
- Missing symlink for `wayland` and `xkbcommon` headers to `/usr/include` (reported on `OpenSUSE`)
- Default log level `DEBUG` decreased to `INFO`
- Reworked NixOS support (credits @toastal)
- Detection because missing `line`
- Name of `uinput` device variable
- Added missing `sudo` when removing `__pycache__`
- Re-loading `coactivator` keys on `Wayland` when was config not loaded yet and added re-loading on X11 completely

### Feature

- Added possibility to run `$ LOG=DEBUG bash install.sh`
- Added elimination of Stylus `9008` (fullname `ELAN9008:00 04F3:4631 Stylus`)
- Added DSDT probing script

## asus-dialpad-driver 2.2.1 (27.4.2026)

### Fixed

- Device detection during install process

## asus-dialpad-driver 2.2.0 (15.4.2026)

### Fixed

- Adding `uinput` group on BazziteOS
- Deprecated `xorg.xinput` to `xinput` for the next stable release of NixOS (credits @jalbstmeijer @MeeSumee)
- Default layout name and missing `INSTALL_DIR_PATH` when using `install_service.sh `independently without overriding from cmd
- Missing `SUDO_USER` on `qdbusSet` function
- Missing anti-repeating failure mechanism for `QDBUS`
- UI window from stealing focus on Wayland (credits @junjzhang)
- Duplication of `pywayland` dependency for NixOS

### Feature

- Added support for Wayland/X11 on Gnome using `pyatspi`
- Added support for wlroots-based Wayland compositors niri, sway and Hyprland (credits @junjzhang)
- Added support for immutable systems BazziteOS, Fedora Silverblue and Kinoite (credits @VictorPrado99)

## asus-dialpad-driver 2.1.1 (11.2.2026)

### Fixed

- Support for NixOS (credits @SamueleFacenda)
- Package names for `eopkg` / `yum` (credits @sHAKaJaada)

## asus-dialpad-driver 2.1.0 (28.1.2026)

### Fixed

- Previously added `i2c` group as not a system by recreating
- Missing dependency for NixOS `xcffib`
- Removed wayland dependency from the `requirements.txt` because existence of `requirements.wayland.txt`

### Feature

- Init `treshold` and possibility to see (only) progress in UI up to `treshold` using `socket_send_progress_above_treshold`
- Icons may be associated to `value` returned by command as alternation for sending keys

## asus-dialpad-driver 2.0.2 (16.1.2026)

### Fixed

- Added collecting of device_addresses (`0x38` or `0x15`) for kernel driver development purpose

## asus-dialpad-driver 2.0.1 (15.1.2026)

### Fixed

- Visual of pressing center button
- Shift of circle slices about 90 degree

## asus-dialpad-driver 2.0.0 (12.1.2026)

### Fixed

- Changed location of service to `$HOME/.config/systemd/user` (credits @s-badran)
- Fixed co-activator key selection for DialPad activation

### Feature

- Init of user interface including single and multi function mode

## asus-dialpad-driver 1.3.0 (3.1.2026)

### Fixed

- Detection of plasma environment (e.g. `plasmawayland` or `plasma-x11`)
- Missing support for `qdbus6`
- Plasma version detection using `kinfo`
- Running not under systemd service (when optional `systemd-python` pip package is not installed)
- When xauthority has in `tmp` folder multiple files
- Missing auto-installation of `qdbus` in supported distributions when using KDE Plasma

### Feature

- Co-activator key selection for DialPad activation
- By default DialPad automatically disable after 2 mins
- Support for `EV_REL` events with single event (opposite to release/press)
- Support for list of keys
- Example of scrolling

## asus-dialpad-driver 1.2.0 (16.12.2025)

### Fixed

- The package `smbus2` was replaced by `python-periphery` because has missing support for `python3.14` (yet) and `i2ctransfer` was added as alternative for `i2c` communication
- Nix `system` has been changed to `stdenv.hostPlatform.system` (credits @SamueleFacenda)
- Sending driver's version to GA
- `uinput`, `i2c`, `input` changed to a system groups (credits @vitaminace33)
- Setting up appropriate (not a static) `KERNEL` and `SUBSYSTEM` for `i2c` and `uinput` udev rules

### Feature

- Updated offline table for auto suggestions from gathered data (GA)

## asus-dialpad-driver 1.1.0 (8.10.2025)

### Fixed

- Missing python3 dependency when using `systemd`
- Installing `pip` package `pywayland` when is not required
- Layout `Asus Vivobook 16 x` dialpad coordinates (credits @cristianvasquez)

### Feature

- Added layout Zenbook Pro

## asus-dialpad-driver 1.0.0 (16.6.2025)

First release

## asus-dialpad-driver 0.0.1 (23.02.2025)

Init