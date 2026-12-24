## Install

| System | What to do |
| --- | --- |
| Debian 13, Ubuntu 24.04 or newer | Download the `.deb` below, then `sudo apt install ./asus-turnpad_*_all.deb` |
| Fedora 44 or 45 | Download the `.rpm` with your Fedora's number (`fc44` or `fc45`) below, then `sudo dnf install ./asus-turnpad-*.noarch.rpm` |
| Arch Linux and others | [With a clone of the repository](https://github.com/sinu0/asus-turnpad/blob/@REF@/README.md#install) |

After a first installation of a package run `asus-turnpad-setup` once as your user, then restart the computer. An update needs neither; on GNOME log out and in, so that the dial is the new one too. All ways to install, update and remove Turnpad: [INSTALL.md](https://github.com/sinu0/asus-turnpad/blob/@REF@/INSTALL.md).

To check a download: `sha256sum --check --ignore-missing SHA256SUMS`, or with GitHub's command line `gh attestation verify <file> --repo sinu0/asus-turnpad`.

## Known limits

- The driver needs the group `input`, and with it every program you run can read all keyboards ([SECURITY.md](https://github.com/sinu0/asus-turnpad/blob/@REF@/SECURITY.md)).
- Ubuntu 24.04: the `.deb` shows the dial only on GNOME; elsewhere use `install.sh`.
- COSMIC: profiles do not switch with the application. COSMIC and niri: in DialPad mode the pointer moves while you turn.
- Hyprland: a touchpad you switched off is on again after you used the dial.
- Hyprland and niri are not tested. X11 has only the older dial window of `install.sh`.
- SpaceMouse mode does not work beside DialPad or Touchpad mode.
- The app is in English only.

