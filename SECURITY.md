# Security

## Supported versions

Only the [latest release](https://github.com/sinu0/asus-turnpad/releases/latest) gets fixes. Please check that the problem is still there.

## Report a problem

Please do not describe it in a public issue.

1. If the repository's [Security page](https://github.com/sinu0/asus-turnpad/security) shows *Report a vulnerability*, use it: only the maintainer sees the report.
2. If it does not, [open a blank issue](https://github.com/sinu0/asus-turnpad/issues/new/choose) that says only "I found a security problem, please contact me", without any detail. The maintainer then opens a private advisory on GitHub and invites you to it.

Say which version you use, what an attacker needs, and what they gain. Turnpad is a hobby project of one person, so an answer can take some days. You are named in the release notes if you like.

## What Turnpad can read and do

- **It sends nothing.** The driver, the app and the dial have no code for the network: no statistics, no crash reports, no update check. They talk to each other, to `spacenavd` and to Blender on your computer only. *Help on the web* opens your browser. `install.sh` uses your package manager and, on Ubuntu 24.04, downloads one library whose checksum it checks.
- **Keyboards.** Setting Turnpad up adds you to the group `input`. The driver needs it for the touchpad, for Ctrl, Shift and Alt, and the app for recording keys. But then **every program you run can read all keyboards**, also on Wayland. To leave the group: `sudo gpasswd -d $USER input`, then restart; the driver cannot read the touchpad after that.
- **Other devices** (the virtual keyboard, the DialPad's light, a SpacePilot Pro) open for the user at the screen, without a group. Earlier versions also added you to `i2c`, which opens every I2C bus of the computer, and to `uinput`: [how to leave them](INSTALL.md#the-packages).
- **Typing.** The driver presses keys and turns the wheel through `uinput`. That is what a dial is for, and a profile can press any key.
- **Commands.** A function can run a command, with your rights. The services set `NoNewPrivileges=yes`, so `sudo` and `pkexec` fail in them. This stops accidents; it is not a sandbox, because a command can still ask the service manager for a process without it.
- **Importing** a profile or settings asks first and lists every command. That list is your protection, so read it. Skins only describe looks and cannot run anything.
- **The focused window.** The driver reads its application and title to choose a profile. The log on your computer (`journalctl --user -u asus-turnpad`) can name applications and functions; *Copy diagnostic report* leaves applications, titles and commands out.
- **Downloads** can be [checked](INSTALL.md#check-a-download): GitHub signs which code a package was built from.
- **Root.** The driver never runs as root. The installed program belongs to root, so other programs you run cannot change it.
- **Other programs of yours** can steer the driver over the session D-Bus and a socket only your user can open. They can run what your profiles already contain, not commands of their own.

Some versions of libinput have a known flaw that access to uinput makes worse: see [INSTALL.md](INSTALL.md#installsh).
