# Contributing to Turnpad

Thank you! You need not write code: a report from hardware that nobody has tried yet helps most.

## Report a laptop, a mouse or a desktop

Also when everything works.

1. Try the dial. On a laptop with a printed ring, do the guided calibration first ([PORTING.md](PORTING.md)).
2. Press *Driver › Copy diagnostic report* in the app. It leaves out names, addresses and applications; please read it before you send it.
3. Pick a form:

| You have | Form |
| --- | --- |
| A laptop with a DialPad that is not in the list, or whose ring needed a calibration | [Layout request](https://github.com/sinu0/asus-turnpad/issues/new?template=layout-request.yml) |
| Something that does not work | [Bug report](https://github.com/sinu0/asus-turnpad/issues/new?template=bug-report.yml) |
| A desktop without the dial | [Desktop support](https://github.com/sinu0/asus-turnpad/issues/new?template=desktop-support.yml) |
| An idea | [Feature request](https://github.com/sinu0/asus-turnpad/issues/new?template=feature-request.yml) |
| A question, or "it works on my …" | [Discussions](https://github.com/sinu0/asus-turnpad/discussions) |

A security problem does not belong in a public issue: see [SECURITY.md](SECURITY.md).

## Share a profile or a skin

Show it in the [Discussions](https://github.com/sinu0/asus-turnpad/discussions/categories/show-and-tell).

- **Profile:** *Apps & Profiles › Export…* writes the file. Say which version of the application it is for. Read its commands before you share it: they can hold paths of your computer.
- **Skin:** the JSON file and its PNG from `~/.config/asus-turnpad/skins/` ([SKINS.md](SKINS.md#sharing-and-backup)). Use only pictures you may give away, and say where they come from.

A pack that every user gets is code: a pull request to `config/presets.py` ([config/README.md](config/README.md)). Use only the application's default shortcuts, checked in its documentation.

## Work on the code

```bash
git clone https://github.com/sinu0/asus-turnpad.git
cd asus-turnpad
```

Nothing has to be installed or built, and please no `pip`: the libraries come from your distribution. The easiest way to get them all is to install Turnpad once.

**The app** runs from the clone. Give it a home of its own, so that it cannot change your settings, and close the installed app first:

```bash
mkdir -p /tmp/turnpad-home
HOME=/tmp/turnpad-home python3 config_app/main.py
```

**The driver** can run once per computer, so stop the installed one. This one works on your real settings and prints everything; Ctrl+C ends it:

```bash
systemctl --user stop asus-turnpad
LOG=DEBUG python3 dialpad.py auto ~/.config/asus-turnpad/
systemctl --user start asus-turnpad
```

**Tests and checks.** They also run on every pull request, together with tests in containers:

```bash
python3 -m unittest discover -s tests        # all tests; what your computer lacks is skipped
python3 -m unittest tests.test_presets       # one module
ruff check . && mypy                         # Python
shellcheck install*.sh uninstall.sh          # shell
```

**Pictures.** When you change the look of the dial or of the app, run `python3 tools/update_previews.py` and commit the pictures it changed. `git config core.hooksPath tools/git-hooks` checks this before each push.

**Packages and install scripts.** [INSTALL.md](INSTALL.md#building-the-packages-yourself) says how to build a package of your commit, [packaging/README.md](packaging/README.md) how it all works.

### Where things are

[AGENTS.md](AGENTS.md) has the map of the folders and the rules; it is for people as much as for AI tools. Each folder's README says how that part works inside. Read the one for your part first. The rules that matter most:

- The driver never needs root, and gives back what it changes: the touchpad, held keys, a grabbed mouse, spacenavd's settings.
- Whatever can bring a command into a profile lists it and asks before importing.
- New settings go through `config/schema.py`, and old files must still load.
- The dial is painted twice, in JavaScript for GNOME and in Python for the rest. Change both.
- Tests never touch the user's settings or devices.
- For support of a new desktop, open an issue first.

## Pull requests

- One subject per pull request. For anything big, ask in an issue first, so that no work is lost.
- Say what changes for the user, why, and how you tried it: on which laptop and desktop, or "only the tests". "Not tried" is a fine answer, a wrong "tested" is not.
- Add a test for new logic, and correct the documents your change makes wrong.
- Add a line to the top section of [CHANGELOG.md](CHANGELOG.md) in words users understand.
- Write plain, short English.

**AI tools are welcome;** much of Turnpad was written with one. You are the author all the same: send only what you have read, understood and tried, answer questions about it yourself, and say that you used one.

## Licence

Turnpad is [GPL-2.0-only](LICENSE.md); the Blender add-on in `integrations/blender/` is GPL-3.0-or-later. You keep the rights to your work and give it under the licence of the part you change. Send only work that you may give away like this.
