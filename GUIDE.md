# Using Turnpad

You are here after [installing](README.md#install) Turnpad. Every setting is in the **Turnpad** app; changes apply at once.

## Modes

The first start of the app looks at your hardware and suggests a mode; *Driver › Set up…* does it again. *How to use the dial* in the app's menu shows the gestures of your mode.

| | DialPad mode | Touchpad mode | Mouse-only mode | [SpaceMouse mode](SPACEMOUSE.md) |
| --- | --- | --- | --- | --- |
| For | An ASUS laptop with a ring printed on the touchpad | Any other touchpad | A computer without a touchpad | A 3Dconnexion SpaceMouse |
| On and off | Hold the symbol in the top-right corner for a second | Hold the top-right corner for a second | Press the toggle key | Press Menu; on a model Turnpad does not know, the first button |
| Turn | Circle a finger, starting on the printed ring | Circle a finger anywhere | Turn the wheel | Twist the cap |
| Choose | Touch the ring where the function is and lift the finger | Touch where the function is and lift the finger | Left click | Tilt towards the function, then let go of Menu or push the cap |
| Centre button | Tap the centre | Tap the middle | Middle click | Push the cap |
| Back | Hold the centre | Hold the middle | Right click, or hold the middle button | Esc, or hold the cap down |
| Switched on by | The setup | *Driver › Touchpad mode* | *Driver › Mouse-only mode* | The *SpaceMouse* page |

SpaceMouse mode works alone or together with Mouse-only mode. Beside DialPad or Touchpad mode it is ignored: on a laptop, switch Mouse-only mode on too. The knob of an ASUS ProArt StudioBook is the dial without any setting: turn it, press it to choose, hold it to go back.

A command switches the dial in every mode, for a keyboard shortcut of your desktop:

```bash
asus-turnpad toggle     # on or off
asus-turnpad status     # what the driver is doing
```

The dial also switches itself off after some time without use (2 minutes, *Behaviour* page), and while the screen is locked or another user's session is in front. Some lock programs, such as swaylock, do not tell the system that they lock.

### DialPad mode

When the dial on the screen does not match the printed ring, run *Calibration › Guided calibration* once. Another laptop model: [PORTING.md](PORTING.md).

A touch belongs to the dial only when it starts in the ring. One that starts beside it moves the pointer, also when it passes through the ring. If the corner switches the dial on by accident, let it need a key as well: *Behaviour › Keys to hold with the corner*.

### Touchpad mode

The whole touchpad is the dial while it is on, and the pointer stands still. A touch near the middle is the centre button (its size is on the *Driver* page), anywhere else is the ring. Nothing is printed there, so leave the dial on the screen visible.

The corner is about 1.5 cm wide. You can switch it off on the *Driver* page and use only the keyboard shortcut. No calibration is needed.

### Mouse-only mode

While the dial is on, the pointer and the clicks stand still and the wheel does not scroll the window. When a SpaceMouse opened the dial, the mouse stays a mouse.

- **Toggle key.** Turnpad suggests a side button; *Press the key…* on the *Driver* page takes another one. When the button switches the dial on, it also does its own work, such as *Back* in a browser. To avoid that, map it to F13 (Logitech G mice with Piper, others with the maker's software).
- **No spare button?** Choose your mouse in the *Mouse* list and use a keyboard shortcut with `asus-turnpad toggle`.
- **Wheel.** Down turns clockwise; one notch is one step.
- **Moving the mouse** (*Move the mouse around the dial*, off by default). In the menu, move towards a function to highlight it. In a function, move in circles: one lap of your hand is one turn, whatever its size. A smaller *Size of the movement* reacts to shorter strokes.
- **Which mouse.** By default the first one that has the toggle key and a wheel. One that is not plugged in yet is looked for every 2 seconds.

If Touchpad mode is on as well, Mouse-only mode wins.

## In the menu and in a function

- **Choose nothing:** slide the finger out of the ring before you lift it.
- **A function** runs while you turn. Turning faster scrolls faster. A tap on the centre runs its own action, or goes back when it has none.
- **A launcher** has only a tap action, so it runs as soon as you choose it.
- **A group** opens a list beside the dial. Turn to move along it and tap the centre to choose; holding the centre goes back one level.

## Functions

*Dial Controls* shows the functions of a profile in the order of the dial.

- **Library:** volume, brightness, keyboard light, mute, workspaces, scroll, zoom, tabs, back and forward, arrow keys, media, seek, undo, font size, brush size, frames, timeline zoom, launchers, ready groups and more. Brightness and keyboard light show their value only with `brightnessctl` installed.
- **Your own:** turning clockwise, turning counter-clockwise and tapping each run a list of steps: a shortcut, a media key, volume, brightness, scrolling (also sideways, or with Ctrl, Shift or Alt held), a command or a wait. The ⓘ button in the action editor explains them.
- **Macro recorder:** *Record…* writes down what you type, after a countdown and with your pauses if you want.
- **With a key held:** a function can do something else while Ctrl, Shift or Alt is held, or turn in finer steps. The application sees the held key too.
- **Live value:** a command that prints a number fills the centre of the dial, with a gauge for percent.
- **Your keyboard layout:** shortcuts send the character you see, so Ctrl+Z is Undo on German and French keyboards. With several layouts, GNOME, Plasma and X11 tell Turnpad which one is in use; elsewhere the first one counts.

## Profiles

*Apps & Profiles* holds a default profile and one for each application. Turnpad switches with the focused window; on Wayland the last application's profile stays while no window has the focus.

- **Ready packs**, basic or advanced: browsers, GIMP, Krita, Inkscape, darktable, Blender, FreeCAD, KiCad, Kdenlive, DaVinci Resolve, Shotcut, Audacity, OBS Studio, LibreOffice, code editors, file managers, Spotify and video players. When you use one of these without a profile, a notification offers to create it.
- **Single function:** the dial always controls one function, without a menu.
- **Contexts:** other functions while the window title contains a text, or while Blender is in a mode such as Edit Mesh. The first one that matches wins.
- Sensitivity, scroll speed, the last used function and the look of the dial can differ in each profile.
- **Import and export:** an import lists every command it would run and asks first. Profiles press keys, so use only those you trust. The question also says when the shortcuts were made for another kind of keyboard.

**With an AI assistant:** *Copy prompt for AI* at the bottom of *Dial Controls* copies the format and your profile. Paste it into any assistant, say what you want ("Inkscape: zoom, rotate canvas, layers, undo"), copy the answer and press *Paste from AI*.

## The dial on the screen

*Skins* sets its size, place, skin and colour, and whether it stays visible, fades while you turn, or shows only a small label. A profile or a single function can have its own place and visibility. Make your own skin: [SKINS.md](SKINS.md).

On X11 the older window of the original project shows instead, low on the screen and without skins.

## The pages of the app

| Page | What is there |
| --- | --- |
| Dial Controls | The functions of a profile, single function, sensitivity, contexts, AI prompt |
| Apps & Profiles | Profiles, ready packs, import and export |
| Skins | Skins and their editor, size, place and visibility of the dial |
| Behaviour | Hold times, keys to hold with the corner, switching off by itself, DialPad light, rotation step, small movements, keyboard layout |
| Calibration | Guided calibration, the ring and the corner by hand, reset |
| SpaceMouse | Device, buttons, layers, cap motion, Blender add-on |
| Screen | The SpacePilot Pro's screen |
| Driver | State of the driver and the dial, modes and devices, export and import of all settings, diagnostic report |

After you remove or import something, *Undo* in the message or Ctrl+Z takes it back, for 10 seconds. Pages that do not fit your hardware are hidden; *Driver › Show all pages* brings them back.

## Another computer, and backups

*Driver › Export all settings* writes what does not belong to one computer: profiles, look, gestures and SpaceMouse buttons. It leaves out devices, modes, calibration and your own skins; for those, copy the files in `~/.config/asus-turnpad/skins/`. For a full backup copy the whole folder:

| In `~/.config/asus-turnpad` | Content |
| --- | --- |
| `config.json` | Everything you set in the app. When the driver cannot use a changed file, it keeps its old settings and the *Driver* page says why |
| `skins/` | Your own skins |
| `dialpad_dev` | Whether the dial is on |
| `app.json`, `suggested.json` | What the app shows; applications a profile was offered for |

If `config.json` is deleted, the app starts again with its first functions. Before you go back to an older version of Turnpad, keep a copy: an older app does not save settings that a newer one wrote.

## Logs

A driver that cannot start tries again by itself, first after a second, later every ten minutes. *Start* in the app tries at once.

*Driver › Copy diagnostic report* collects what an issue needs. The logs themselves:

```bash
journalctl --user -u asus-turnpad            # the driver, SpaceMouse mode too
journalctl --user -u asus-turnpad-overlay    # the dial outside GNOME
journalctl --user -u asus-turnpad-screen     # the SpacePilot Pro's screen
```

For more detail, for a short time only:

```bash
systemctl --user set-environment LOG=DEBUG && systemctl --user restart asus-turnpad
systemctl --user unset-environment LOG && systemctl --user restart asus-turnpad
```

Errors of the GNOME extension:

```bash
gdbus call --session --dest org.gnome.Shell --object-path /org/gnome/Shell --method org.gnome.Shell.Extensions.GetExtensionErrors asus-turnpad@sinu0.github.io
```

What the driver tells other programs over D-Bus is described in [driver/README.md](driver/README.md#d-bus-contract).
