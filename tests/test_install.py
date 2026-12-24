"""The installers copy directories and extension files by name; one missing
there only fails on the next start or login. Libraries come from
distribution packages only (install_packages.sh); a library imported
without a package there only fails on the user's laptop."""

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

from config import identity

ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "gnome" / "extension"
PACKAGES_SCRIPT = ROOT / "install_packages.sh"

# Package managers whose names are tested in containers (CI or by hand).
MANAGERS = ("apt", "dnf", "pacman", "zypper")

# Every library a shipped module imports: its group in install_packages.sh
# and the package per manager (None: not packaged there, the import is
# optional).
LIBRARIES = {
    "libevdev": ("required", {"apt": "python3-libevdev", "dnf": "python3-libevdev", "pacman": "python-libevdev", "zypper": "python3-libevdev"}),
    "gi": ("required", {"apt": "python3-gi", "dnf": "python3-gobject", "pacman": "python-gobject", "zypper": "python3-gobject"}),
    "cairo": ("required", {"apt": "python3-gi-cairo", "dnf": "python3-cairo", "pacman": "python-cairo", "zypper": "python3-gobject-cairo"}),
    "pyatspi": ("optional", {"apt": "python3-pyatspi", "dnf": "python3-pyatspi", "pacman": "python-atspi", "zypper": "python3-atspi"}),
    "periphery": ("optional", {"apt": "python3-periphery", "dnf": None, "pacman": None, "zypper": None}),
    "pywayland": ("wayland", {"apt": "python3-pywayland", "dnf": "python3-pywayland", "pacman": "python-pywayland", "zypper": "python3-pywayland"}),
    "Xlib": ("x11libs", {"apt": "python3-xlib", "dnf": "python3-xlib", "pacman": "python-xlib", "zypper": "python3-python-xlib"}),
    "xcffib": ("x11libs", {"apt": "python3-xcffib", "dnf": "python3-xcffib", "pacman": "python-xcffib", "zypper": "python3-xcffib"}),
    "systemd": ("systemd", {"apt": "python3-systemd", "dnf": "python3-systemd", "pacman": "python-systemd", "zypper": "python3-systemd"}),
    # The screen of a SpacePilot Pro (screen/); optional.
    "usb": ("screen", {"apt": "python3-usb", "dnf": "python3-pyusb", "pacman": "python-pyusb", "zypper": "python3-pyusb"}),
    "PySide6": ("ui", {"apt": "python3-pyside6.qtwidgets", "dnf": "python3-pyside6", "pacman": "pyside6", "zypper": "python3-pyside6"}),
}

# GObject introspection namespaces (gi.require_version): their group in
# install_packages.sh and the package that brings the typelib (itself or as
# a dependency) per manager.
TYPELIBS = {
    "GLib": ("required", {"apt": "python3-gi", "dnf": "python3-gobject", "pacman": "python-gobject", "zypper": "python3-gobject"}),
    "Gio": ("required", {"apt": "python3-gi", "dnf": "python3-gobject", "pacman": "python-gobject", "zypper": "python3-gobject"}),
    # GLib 2.80 and newer (overlay/layer_shell.py falls back to GLib before);
    # gir1.2-glib-2.0, glib2 and typelib-1_0-GLibUnix-2_0 come with PyGObject.
    "GLibUnix": ("required", {"apt": "python3-gi", "dnf": "python3-gobject", "pacman": "python-gobject", "zypper": "python3-gobject"}),
    "Gtk": ("required", {"apt": "gir1.2-gtk-4.0", "dnf": "gtk4", "pacman": "gtk4", "zypper": "typelib-1_0-Gtk-4_0"}),
    "Gdk": ("required", {"apt": "gir1.2-gtk-4.0", "dnf": "gtk4", "pacman": "gtk4", "zypper": "typelib-1_0-Gtk-4_0"}),
    "GdkPixbuf": ("required", {"apt": "gir1.2-gtk-4.0", "dnf": "gtk4", "pacman": "gtk4", "zypper": "typelib-1_0-Gtk-4_0"}),
    # Pango draws the dial's texts; GTK 4 needs its typelibs.
    "Pango": ("required", {"apt": "gir1.2-gtk-4.0", "dnf": "gtk4", "pacman": "gtk4", "zypper": "typelib-1_0-Gtk-4_0"}),
    "PangoCairo": ("required", {"apt": "gir1.2-gtk-4.0", "dnf": "gtk4", "pacman": "gtk4", "zypper": "typelib-1_0-Gtk-4_0"}),
    "Adw": ("required", {"apt": "gir1.2-adw-1", "dnf": "libadwaita", "pacman": "libadwaita", "zypper": "typelib-1_0-Adw-1"}),
    # Optional on Debian and Ubuntu (overlay/gtk_icons.py works without it);
    # elsewhere the required librsvg has it.
    "Rsvg": ("optional", {"apt": "gir1.2-rsvg-2.0", "dnf": "librsvg2", "pacman": "librsvg", "zypper": "typelib-1_0-Rsvg-2_0"}),
    # The on-screen dial on Wayland desktops other than GNOME; not packaged
    # by Ubuntu 24.04 (the dial is then left out).
    "Gtk4LayerShell": ("layershell", {"apt": "gir1.2-gtk4layershell-1.0", "dnf": "gtk4-layer-shell",
                                      "pacman": "gtk4-layer-shell", "zypper": "typelib-1_0-Gtk4LayerShell-1_0"}),
}


def shipped_modules():
    """Python files install.sh copies to the program directory."""
    files = list(ROOT.glob("*.py"))
    for package in ("config", "config_app", "desktop", "driver", "overlay", "layouts", "screen"):
        files += (ROOT / package).glob("*.py")
    return files


def package_groups():
    """{(manager, group): [names]} from PACKAGES_<manager>_<group>="..." lines."""
    text = PACKAGES_SCRIPT.read_text()
    groups = {}
    for manager, group, names in re.findall(r'^PACKAGES_([a-z]+)_([a-z0-9]+)="([^"]*)"', text, re.M):
        groups[(manager, group)] = names.split()
    return groups


class InstallTest(unittest.TestCase):
    def test_installers_copy_every_extension_file(self):
        files = sorted(path.name for path in EXTENSION.iterdir() if path.suffix in {".js", ".json", ".css"})
        for script in ("install.sh", "install_gnome_extension.sh"):
            text = (ROOT / script).read_text()
            for name in files:
                with self.subTest(script=script, file=name):
                    self.assertIn(f"gnome/extension/{name}", text)

    def test_installer_copies_modules_the_driver_imports(self):
        tree = ast.parse("\n".join(path.read_text() for path in (ROOT / "dialpad.py", *(ROOT / "driver").glob("*.py"))))
        names = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
        names |= {node.module.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module}
        text = (ROOT / "install.sh").read_text()
        for name in sorted(names):
            if (ROOT / f"{name}.py").exists():
                with self.subTest(module=name):
                    self.assertIn("for module in *.py; do", text)
                    self.assertNotIn(f"{name}.py ]]", text)  # not left out of the loop
            elif (ROOT / name / "__init__.py").exists():
                with self.subTest(package=name):
                    self.assertIn(f"{name}/*.py", text)

    def test_package_copies_what_the_installer_copies(self):
        packaged = (ROOT / "packaging" / "install-files.sh").read_text()  # shared by all packages
        installer = (ROOT / "install.sh").read_text()
        # Every module next to the driver but the legacy PySide window.
        self.assertIn("for module in *.py; do\n        [[ $module == dialpad_ui.py ]] || sudo install -m 644 ", installer)
        self.assertIn("for module in *.py; do", packaged)
        self.assertIn("$module == dialpad_ui.py ]] || MODULES+=", packaged)
        for package in ("config", "config_app", "desktop", "driver", "layouts", "overlay", "screen"):
            with self.subTest(package=package):
                self.assertIn(f"{package}/*.py", installer)
                self.assertRegex(packaged, rf"for dir in [^;]*\b{package}\b")
        for name in sorted(path.name for path in EXTENSION.iterdir() if path.suffix in {".js", ".json", ".css"}):
            with self.subTest(file=name):
                self.assertRegex(packaged, rf"gnome/extension/\{{[^}}]*\b{re.escape(name)}\b")
        # The Blender add-on, py and toml, in the installer and the packages.
        self.assertIn("integrations/blender/turnpad/*.py integrations/blender/turnpad/*.toml", installer)
        self.assertIn("integrations/blender/turnpad/*.py integrations/blender/turnpad/*.toml", packaged)
        # The command asus-turnpad, a link to the program.
        self.assertIn('ln -sfn "$INSTALL_DIR_PATH/turnpad_command.py" "$COMMAND_PATH"', installer)
        self.assertIn('ln -sr "$APP/turnpad_command.py" "$ROOT/usr/bin/$SLUG"', packaged)
        self.assertIn('"$COMMAND_PATH"', (ROOT / "uninstall.sh").read_text())
        for name in ("laptop_touchpad_dialpad_layouts.csv", "config_app/icon.svg", "config_app/style.css"):
            with self.subTest(file=name):
                self.assertIn(name, installer)
                self.assertIn(name, packaged)

    def test_every_package_installs_the_shared_file_list(self):
        # One list for the Arch, Debian and RPM packages, so a new file
        # cannot be missing from one of them.
        for recipe in ("arch/PKGBUILD", "deb/debian/rules", "rpm/asus-turnpad.spec"):
            text = (ROOT / "packaging" / recipe).read_text()
            with self.subTest(recipe=recipe):
                self.assertRegex(text, r"(?m)^\s*bash packaging/install-files\.sh ")
                self.assertNotRegex(text, r"(?m)^\s*install -")

    def test_rpm_lists_what_install_files_installs(self):
        # rpmbuild fails on installed but unlisted files only in a Fedora
        # container; every directory install-files.sh writes needs a line.
        spec = (ROOT / "packaging" / "rpm" / "asus-turnpad.spec").read_text()
        files = spec.split("\n%files\n", 1)[1]
        for path in ("%{_datadir}/%{name}\n", "%{_datadir}/gnome-shell/extensions/%{extension_uuid}\n",
                     "%{_datadir}/applications/", "%{_datadir}/icons/", "%{_userunitdir}/", "%{_udevrulesdir}/",
                     "%{_modulesloaddir}/", "%{_sysusersdir}/", "%{_bindir}/", "%{_docdir}/%{name}\n"):
            with self.subTest(path=path):
                self.assertIn(path, files)

    def test_debian_scripts_keep_the_debhelper_snippets(self):
        # dh_python3 adds py3compile/py3clean there; without them the
        # package has no bytecode.
        for script in ("postinst", "prerm", "postrm"):
            path = ROOT / "packaging" / "deb" / "debian" / script
            with self.subTest(script=script):
                self.assertIn("\n#DEBHELPER#\n", path.read_text())
                self.assertTrue(path.stat().st_mode & 0o111, "not executable")


class InstallHelpersTest(unittest.TestCase):
    """The functions of install_common.sh; sourcing it changes nothing."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.units = Path(directory.name)

    def run_bash(self, script, **env):
        base = {"PATH": os.environ["PATH"], "HOME": str(self.units), "SERVICE_INSTALL_DIR_PATH": str(self.units)}
        result = subprocess.run(["bash", "-c", "source ./install_common.sh; source ./install_paths.sh; " + script],
                                cwd=ROOT, env={**base, **env}, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.stderr, "")
        return result.stdout.strip()

    def test_update_keeps_the_installed_layout(self):
        self.assertEqual(self.run_bash("installed_layout"), "")
        for layout, kept in (("zenbookpro14", "zenbookpro14"), ("auto", "auto"), ("gone", "")):
            (self.units / "asus-turnpad.service").write_text(
                f"[Service]\nExecStart=/usr/bin/python3 /opt/asus-turnpad/dialpad.py {layout} /home/me/.config/asus-turnpad/\n")
            with self.subTest(layout=layout):
                self.assertEqual(self.run_bash("installed_layout"), kept)
        installer = (ROOT / "install.sh").read_text()
        self.assertLess(installer.index("LAYOUT_NAME=$(installed_layout)"), installer.index("source install_layout_auto_suggestion.sh"))
        self.assertIn("LAYOUT_NAME=${LAYOUT_NAME:-auto}", (ROOT / "install_service.sh").read_text())

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_installer_notes_the_commit_of_the_clone(self):
        installer = (ROOT / "install.sh").read_text()
        block = installer[installer.index('    sudo rm -f "$INSTALL_DIR_PATH/VERSION"'):installer.index('    sudo install -t "$INSTALL_DIR_PATH/layouts"')]
        clone, installed = self.units / "clone", self.units / "installed"
        installed.mkdir()
        self.run_bash(f"""git init -q {clone}; mkdir {clone}/archive
            git -C {clone} -c user.name=t -c user.email=t@example.org commit -q --allow-empty -m one; git -C {clone} tag v0.r1""")
        for folder, expected in ((clone, "v0.r1\n"), (clone / "archive", None)):  # the second replaces the first
            with self.subTest(folder=folder.name):
                self.run_bash(f'sudo() {{ "$@"; }}; cd {folder}; {block}', INSTALL_DIR_PATH=str(installed))
                version = installed / "VERSION"
                self.assertEqual(version.read_text() if version.exists() else None, expected)

    def test_session_type_of_an_unattended_install(self):
        for env, expected in (
            ({"XDG_SESSION_TYPE": "x11", "WAYLAND_DISPLAY": "wayland-0"}, "x11"),
            ({"XDG_SESSION_TYPE": "tty", "WAYLAND_DISPLAY": "wayland-1", "DISPLAY": ":0"}, "wayland"),
            ({"XDG_SESSION_TYPE": "tty", "DISPLAY": ":0"}, "x11"),
            ({}, "wayland"),
            ({"DISPLAY": "localhost:10.0"}, "wayland"),  # ssh -X
            ({"XDG_SESSION_TYPE": "tty", "INTERACTIVE": "1"}, "tty"),  # asks
        ):
            with self.subTest(env=env):
                self.assertEqual(self.run_bash('echo "$XDG_SESSION_TYPE"', **env), expected)

    def test_units_copy_only_what_the_session_does_not_provide(self):
        def lines(manager, active=True):
            fake = 'systemctl() { case "$*" in *is-active*) return %d ;; *) printf "%%s\\n" %s ;; esac; }; ' % (0 if active else 1, manager)
            return self.run_bash(fake + "session_environment DISPLAY WAYLAND_DISPLAY XDG_SESSION_TYPE",
                                 WAYLAND_DISPLAY="wayland-1", XDG_SESSION_TYPE="wayland").splitlines()
        copied = ['Environment="WAYLAND_DISPLAY=wayland-1"', 'Environment="XDG_SESSION_TYPE=wayland"']
        self.assertEqual(lines("WAYLAND_DISPLAY=wayland-0 XDG_SESSION_TYPE=wayland"), [])
        self.assertEqual(lines("WAYLAND_DISPLAY=wayland-0 XDG_SESSION_TYPE=tty"), copied[1:])
        # Without graphical-session.target the unit starts before the compositor.
        self.assertEqual(lines("WAYLAND_DISPLAY=wayland-0 XDG_SESSION_TYPE=wayland", active=False), copied)
        for unit in ("asus-turnpad.wayland.service", "asus-turnpad.x11.service", "asus-turnpad-ui.x11.service"):
            with self.subTest(unit=unit):
                text = (ROOT / unit).read_text()
                self.assertIn("\n$SESSION_ENV_LINES\n", text)
                self.assertIn("\nWantedBy=$WANTED_BY\n", text)
                self.assertNotRegex(text, r'Environment="(DISPLAY|WAYLAND_DISPLAY|XAUTHORITY|XDG_|DBUS_)')
        # remove_legacy_install() tells the X11 window's unit by this text.
        self.assertIn("XAUTHORITY=", (ROOT / "asus-turnpad-ui.x11.service").read_text())

    def test_co_activator_key(self):
        config = self.units / "dialpad_dev"
        for chosen, expected in (("", "Shift"), ("Alt", "Alt"), ("None", "")):
            config.write_text("[main]\ntop_right_icon_coactivator_key = Shift\n")
            with self.subTest(chosen=chosen):
                # non_sudo_check.sh refuses root (CI containers); the script itself needs no rights.
                self.run_bash("source() { :; }; . ./install_coactivator_select.sh",
                              CONFIG_FILE_PATH=str(config), COACTIVATOR_KEY=chosen)
                self.assertEqual(config.read_text().split("=")[1].strip(), expected)

    def test_command_for_sessions_without_a_session_manager(self):
        # swaymsg finds sway through SWAYSOCK, hyprctl Hyprland through its signature.
        command = ("systemctl --user set-environment XDG_SESSION_TYPE=wayland"
                   " && systemctl --user import-environment WAYLAND_DISPLAY SWAYSOCK HYPRLAND_INSTANCE_SIGNATURE"
                   " && systemctl --user restart asus-turnpad asus-turnpad-overlay")
        for path in ("INSTALL.md", "install_layer_shell_overlay.sh", "packaging/asus-turnpad-setup"):
            with self.subTest(path=path):
                self.assertIn(command, (ROOT / path).read_text())

    def test_i2c_rules_open_only_touchpad_buses_to_the_session(self):
        for path in ("install_user_groups.sh", "packaging/70-asus-turnpad.rules"):
            rules = [line for line in (ROOT / path).read_text().splitlines() if 'KERNEL=="i2c-[0-9]*"' in line]
            with self.subTest(path=path):
                self.assertEqual(len(rules), 2)
                self.assertIn('GROUP="i2c", MODE="0660"', rules[0])
                self.assertNotIn("uaccess", rules[0])
                self.assertIn('DRIVERS=="i2c_designware|i2c-designware-pci", TAG+="uaccess"', rules[1])

    def test_installer_writes_the_packaged_udev_rules(self):
        rules = self.units / "rules.d"
        rules.mkdir()
        # sudo only writes the rules here (their folder is redirected);
        # non_sudo_check.sh refuses root (CI containers).
        self.run_bash('sudo() { [ "$1" != tee ] || "$@"; }; id() { echo "tester input"; }; source() { :; }; '
                      '. ./install_user_groups.sh >/dev/null',
                      INSTALL_UDEV_DIR_PATH=str(self.units), MODULES_LOAD_FILE_PATH=str(self.units / "modules"),
                      INSTALL_IN_CONTAINER="1", USER="tester")

        def parsed(text):
            return {frozenset(line.split(", ")) for line in text.splitlines() if line and not line.startswith("#")}

        def is_touchpad_hidraw(rule):
            # The packages name every touchpad the driver knows, the installer the one it finds.
            return 'SUBSYSTEM=="hidraw"' in rule and 'KERNELS=="0018:0B05:0220.*"' not in rule
        written = parsed("".join(path.read_text() for path in rules.iterdir()))
        packaged = parsed((ROOT / "packaging" / "70-asus-turnpad.rules").read_text())
        self.assertEqual({rule for rule in written if not is_touchpad_hidraw(rule)},
                         {rule for rule in packaged if not is_touchpad_hidraw(rule)})
        # Of ELAN, which also makes touchscreens, they ask for a touchpad.
        actions = {frozenset(part for part in rule if not part.startswith(("KERNELS", "PROGRAM"))) for rule in filter(is_touchpad_hidraw, packaged)}
        for rule in filter(is_touchpad_hidraw, written):
            self.assertIn(frozenset(part for part in rule if not part.startswith("KERNELS")), actions)
        self.assertEqual((self.units / "modules").read_text().split(), ["uinput", "i2c-dev"])

    def test_the_hidraw_rule_leaves_out_elan_touchscreens(self):
        rules = (ROOT / "packaging" / "70-asus-turnpad.rules").read_text()
        command = re.search(r'KERNELS=="i2c-ELAN\*", PROGRAM=="/bin/sh -c \'(.*?)\'"', rules)[1]
        for name, status in (("ELAN1406:00 04F3:309D Touchpad", 0), ("ELAN9008:00 04F3:4359 Stylus", 1)):
            device = self.units / name.split(":")[0]
            (device / "device" / "input" / "input7").mkdir(parents=True)
            (device / "device" / "input" / "input7" / "name").write_text(name + "\n")
            with self.subTest(name=name):
                self.assertEqual(subprocess.run(["/bin/sh", "-c", command.replace("/sys%p", str(device))], timeout=20).returncode, status)

    def test_groups_the_user_joins(self):
        # The udev rules open the other devices through logind.
        script = (ROOT / "install_common.sh").read_text()
        seat, linger = self.units / "seat0", self.units / "linger"
        linger.mkdir()
        (self.units / "common.sh").write_text(script.replace("/run/systemd/seats/seat0", str(seat)).replace("/var/lib/systemd/linger", str(linger)))

        def needed():
            return self.run_bash(f"source {self.units}/common.sh; needed_groups", USER="tester")
        self.assertEqual(needed(), "input i2c uinput")
        seat.touch()
        self.assertEqual(needed(), "input")
        (linger / "tester").touch()  # the driver can start before the login
        self.assertEqual(needed(), "input uinput")

    def test_groups_from_before_stay(self):
        script = (ROOT / "install_user_groups.sh").read_text()
        block = script[script.index("GROUPS_TO_JOIN="):script.index("sudo usermod")]
        for joined, expected in (("tester", "input"), ("tester i2c", "input i2c"), ("tester uinput input i2c", "input i2c uinput")):
            with self.subTest(joined=joined):
                self.assertEqual(self.run_bash(f'needed_groups() {{ echo input; }}; JOINED_BEFORE="{joined}"; {block} echo "$GROUPS_TO_JOIN"'), expected)

    def test_an_unknown_package_manager_ends_before_the_groups(self):
        installer = (ROOT / "install.sh").read_text()
        block = installer[installer.index("    PACKAGES_FAILED=0\n"):installer.index("    # https://github.com/asus-linux-drivers/asus-numberpad-driver/pull/255")]
        self.assertLess(installer.index(block), installer.index("source install_user_groups.sh"))
        for libraries, expected in (("false", "1"), ("true", "went on\n0")):
            with self.subTest(libraries=libraries):
                output = self.run_bash(f'(PACKAGE_MANAGER=; PYTHON={libraries}; {block} echo "went on"); echo $?')
                self.assertEqual(output.split("issues).\n")[1].replace(
                    "Error: Something went wrong during installing packages\nDo you want to continue anyway? -> n\n", ""), expected)

    def test_user_joins_the_group_input_in_etc_group(self):
        expression = re.search(r'sudo sed -i ("s/\^input.*") /etc/group', (ROOT / "install_user_groups.sh").read_text())[1]
        for line, expected in (("input:x:104:", "input:x:104:tester"),
                               ("input:x:104:anna", "input:x:104:anna,tester"),
                               ("input:x:104:anna,jan", "input:x:104:anna,jan,tester"),
                               ("inputs:x:105:", "inputs:x:105:")):
            with self.subTest(line=line):
                self.assertEqual(self.run_bash(f'sed {expression} <<< "{line}"', USER="tester"), expected)

    def test_vulnerable_libinput_stops_only_an_interactive_install(self):
        script = "libinput() { echo 1.25.0; }; source() { :; }; (. ./install_security_check.sh) <<< '%s' >/dev/null 2>&1; echo $?"
        for interactive, answer, status in (("0", "", "0"), ("1", "", "1"), ("1", "y", "0")):
            with self.subTest(interactive=interactive, answer=answer):
                self.assertEqual(self.run_bash(script % answer, INTERACTIVE=interactive), status)

    def test_layer_shell_falls_back_to_launchpad(self):
        # The Ubuntu pool drops a version when a newer one is published.
        output = self.run_bash("""
            . ./install_bundled_layer_shell.sh
            dpkg() { echo amd64; }
            sha256sum() { cat >/dev/null; }
            dpkg-deb() { return 1; }  # stop before anything is installed
            download_file() { echo "$1"; [[ $1 == https://launchpad.net/* ]]; }
            install_bundled_layer_shell""")
        deb = "libgtk4-layer-shell0_1.3.0-1_amd64.deb"
        self.assertEqual(output.splitlines()[1:], [f"http://archive.ubuntu.com/ubuntu/pool/universe/g/gtk4-layer-shell/{deb}",
                                                   f"https://launchpad.net/ubuntu/+archive/primary/+files/{deb}"])


class DistributionPackagesTest(unittest.TestCase):
    def test_no_python_environment_or_pip(self):
        # The program runs with /usr/bin/python3 and distribution packages;
        # only install_migrate.sh may name the old environment, to remove it.
        scripts = sorted(ROOT.glob("*.sh")) + sorted(ROOT.glob("*.service"))
        for script in scripts:
            text = script.read_text()
            with self.subTest(script=script.name):
                self.assertNotRegex(text, r"\bpip3?\s+install|venv_pip|virtualenv|-m venv|requirements[\w.]*\.txt")
                if script.name != "install_migrate.sh":
                    self.assertNotRegex(text, r"/\.env\b")
        self.assertEqual(sorted(ROOT.glob("requirements*.txt")), [])

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_packages_are_not_built_from_a_shallow_clone(self):
        # The version counts the commits.
        with tempfile.TemporaryDirectory() as directory:
            def run(*command):
                return subprocess.run(command, cwd=directory, env={"PATH": os.environ["PATH"], "HOME": directory},
                                      capture_output=True, text=True, timeout=20)
            run("git", "init", "-q", "full")
            for name in ("one", "two"):
                run("git", "-C", "full", "-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-q", "--allow-empty", "-m", name)
            run("git", "clone", "-q", "--depth", "1", f"file://{directory}/full", "shallow")
            for clone, refused in (("shallow", True), ("full", False)):
                for kind in ("deb", "rpm"):
                    script = Path(directory, clone, "packaging", kind, "build.sh")
                    script.parent.mkdir(parents=True)
                    shutil.copy(ROOT / "packaging" / kind / "build.sh", script)
                    shutil.copy(ROOT / "packaging" / "version.sh", script.parents[1])
                    with self.subTest(clone=clone, kind=kind):
                        result = run("bash", str(script), "-o", f"{directory}/out")
                        self.assertNotEqual(result.returncode, 0)  # the full one has no package files
                        self.assertEqual("This clone is shallow" in result.stderr, refused)

    def test_updates_restart_every_service(self):
        for message in ("arch/asus-turnpad.install", "deb/debian/postinst", "rpm/asus-turnpad.spec"):
            with self.subTest(message=message):
                self.assertIn("'systemctl --user try-restart asus-turnpad asus-turnpad-overlay asus-turnpad-screen'",
                              (ROOT / "packaging" / message).read_text())
        # start would leave the old program running.
        for script in ("install_service.sh", "install_screen.sh", "packaging/asus-turnpad-setup", "packaging/arch/build.sh"):
            with self.subTest(script=script):
                self.assertNotRegex((ROOT / script).read_text(), r"systemctl --user start\b")
        # A service that failed too often refuses to start again.
        for script in ("install_service.sh", "packaging/asus-turnpad-setup"):
            with self.subTest(script=script):
                self.assertRegex((ROOT / script).read_text(), r'systemctl --user reset-failed ("\S+") 2>/dev/null\n +systemctl --user restart \1')

    def test_packages_require_what_the_installer_requires(self):
        packaging = ROOT / "packaging"
        groups = package_groups()
        control = (packaging / "deb" / "debian" / "control").read_text().split("\nDepends:", 1)[1].split("\nRecommends:", 1)[0]
        # envsubst and curl are for install.sh alone; python3-gi-cairo brings python3-cairo.
        for manager, required, left_out in (
            ("dnf", re.findall(r"(?m)^Requires: +(\S+)", (packaging / "rpm" / "asus-turnpad.spec").read_text()), {"gettext-envsubst"}),
            ("pacman", re.search(r"(?s)\ndepends=\((.*?)\)", (packaging / "arch" / "PKGBUILD").read_text())[1].replace("'", "").split(), {"gettext"}),
            ("apt", control.replace(",", "").split(), {"curl", "gettext-base", "python3-cairo"}),
        ):
            with self.subTest(manager=manager):
                self.assertEqual(set(groups[(manager, "required")]) - left_out - set(required), set())
        # The settings app does not start with an older one (Debian 12).
        self.assertIn("\n gir1.2-adw-1 (>= 1.5),\n", control)
        self.assertRegex((packaging / "rpm" / "asus-turnpad.spec").read_text(), r"(?m)^Requires: +libadwaita >= 1\.5$")

    def test_packages_recommend_the_x11_libraries(self):
        # The driver exits on X11 without them.
        control = (ROOT / "packaging" / "deb" / "debian" / "control").read_text()
        spec = (ROOT / "packaging" / "rpm" / "asus-turnpad.spec").read_text()
        for name in package_groups()[("apt", "x11libs")]:
            self.assertIn(f"\n {name},\n", control.split("Recommends:", 1)[1])
        # apt and dnf install recommendations: GNOME's Shell would bring gdm to KDE systems.
        self.assertNotIn("\n gnome-shell,\n", control.split("Recommends:", 1)[1].split("\nSuggests:", 1)[0])
        self.assertNotRegex(spec, r"(?m)^Recommends: +gnome-shell$")
        # On Debian the typelib does not pull in its library.
        self.assertIn("\n libgtk4-layer-shell0,\n", control.split("Recommends:", 1)[1])
        # Neither does its pywayland pull in cffi, which it imports.
        self.assertIn("\n python3-cffi-backend,\n", control.split("Recommends:", 1)[1])
        for name in package_groups()[("dnf", "x11libs")]:
            self.assertRegex(spec, rf"(?m)^Recommends: +{name}$")

    def test_no_compiler_or_headers(self):
        for (manager, group), names in sorted(package_groups().items()):
            for name in names:
                with self.subTest(manager=manager, group=group, package=name):
                    self.assertNotRegex(name, r"gcc|clang|pkg-?conf|-devel$|-dev$|virtualenv|\bpip\b")

    def test_services_run_the_system_python(self):
        paths = (ROOT / "install_paths.sh").read_text()
        self.assertIn('PYTHON="/usr/bin/python3"', paths)
        self.assertIn("$PYTHON", (ROOT / "install_service.sh").read_text())
        for template in sorted(ROOT.glob("*.service")):
            with self.subTest(service=template.name):
                self.assertRegex(template.read_text(),
                                 r"(?m)^ExecStart=\$PYTHON \$INSTALL_DIR_PATH/(dialpad(_ui)?|overlay/layer_shell|screen/service)\.py\b")
        for unit in sorted((ROOT / "packaging").glob("*.service")):
            with self.subTest(service=unit.name):
                self.assertRegex(unit.read_text(), r"(?m)^ExecStart=/usr/bin/python3 /usr/share/asus-turnpad/")

    def test_dial_actions_find_the_users_programs(self):
        units = [ROOT / f"asus-turnpad.{kind}.service" for kind in ("wayland", "x11", "plasma-wayland")]
        for unit in (*units, ROOT / "packaging" / "asus-turnpad.service"):
            with self.subTest(service=str(unit.relative_to(ROOT))):
                folders = re.search(r'(?m)^Environment="PATH=(.*)"$', unit.read_text())[1].split(":")
                # /usr/sbin: i2ctransfer on Debian. A user's program never replaces a system one.
                self.assertEqual(folders[:3], ["/usr/sbin", "/usr/bin", "/bin"])
                for folder in ("/usr/local/bin", "%h/.local/bin", "/snap/bin", "/var/lib/flatpak/exports/bin"):
                    self.assertIn(folder, folders)

    def test_updates_restart_the_running_services(self):
        units = "%{name}.service %{name}-overlay.service %{name}-screen.service"
        spec = (ROOT / "packaging" / "rpm" / "asus-turnpad.spec").read_text()
        self.assertIn(f"\n%systemd_user_postun_with_restart {units}\n", spec)
        self.assertIn(f"\n%systemd_user_preun {units}\n", spec)
        # The .deb: packaging/deb/test-update.sh.

    def test_release_waits_for_the_tests(self):
        release = (ROOT / ".github" / "workflows" / "release.yml").read_text()
        self.assertIn("\n  tests:\n    uses: ./.github/workflows/tests.yml\n", release)
        self.assertRegex(release, r"\n  publish:\n    needs: \[collect, tests, attest\]\n")
        # Without a branch filter a tag would start them twice.
        self.assertIn('\n  push:\n    branches: ["**"]\n', (ROOT / ".github" / "workflows" / "tests.yml").read_text())

    def test_a_failing_driver_is_tried_again_and_again(self):
        # Slower each time; the start limit must not end it.
        for unit in (*sorted(ROOT.glob("asus-turnpad.*.service")), ROOT / "packaging" / "asus-turnpad.service"):
            with self.subTest(service=str(unit.relative_to(ROOT))):
                values = dict(re.findall(r"(?m)^(Restart\w*|StartLimit\w+)=(.*)$", unit.read_text()))
                self.assertEqual(values["Restart"], "on-failure")  # exit status 0: it stays stopped
                self.assertEqual((values["RestartSec"], values["RestartMaxDelaySec"]), ("1", "10min"))
                steps = int(values["RestartSteps"])
                delays = [min(600 ** (number / steps), 600) for number in range(steps + 5)]  # as systemd.service(5) says
                starts = [sum(delays[:number]) for number in range(len(delays))]
                window = int(values["StartLimitIntervalSec"])
                self.assertLess(max(sum(first <= start < first + window for start in starts) for first in starts),
                                int(values["StartLimitBurst"]) / 2)

    def test_a_crash_at_import_reaches_the_journal(self):
        for unit in (*sorted(ROOT.glob("*.service")), *sorted((ROOT / "packaging").glob("*.service"))):
            with self.subTest(service=str(unit.relative_to(ROOT))):
                self.assertNotRegex(unit.read_text(), r"(?m)^StandardError=(?!journal$)")
                # Without the line it follows StandardOutput.
                if "\nStandardOutput=null\n" in unit.read_text():
                    self.assertIn("\nStandardError=journal\n", unit.read_text())

    def test_layer_shell_dial_service(self):
        # Exit status 3 = no layer-shell here (GNOME, X11): never restarted.
        for unit in (ROOT / "asus-turnpad-overlay.service", ROOT / "packaging" / "asus-turnpad-overlay.service"):
            text = unit.read_text()
            with self.subTest(service=str(unit.relative_to(ROOT))):
                self.assertRegex(text, r"(?m)^ExecStart=(\$PYTHON|/usr/bin/python3) \S+/overlay/layer_shell\.py$")
                for line in ("PartOf=graphical-session.target", "Restart=on-failure", "RestartPreventExitStatus=3",
                             "NoNewPrivileges=yes", "WantedBy=graphical-session.target"):
                    self.assertIn(f"\n{line}\n", text)
                self.assertRegex(text, r"(?m)^After=graphical-session\.target\b")

    def test_screen_service(self):
        # Started by the udev rule of the SpacePilot Pro, so no [Install]
        # section and no graphical-session.target; exit status 3 = nothing to
        # do (no screen, no pyusb, switched off): never restarted.
        rule = 'ATTR{idVendor}=="046d", ATTR{idProduct}=="c629", TAG+="uaccess", TAG+="systemd", ENV{SYSTEMD_USER_WANTS}+="asus-turnpad-screen.service"'
        for unit in (ROOT / "asus-turnpad-screen.service", ROOT / "packaging" / "asus-turnpad-screen.service"):
            text = unit.read_text()
            with self.subTest(service=str(unit.relative_to(ROOT))):
                self.assertRegex(text, r"(?m)^ExecStart=(\$PYTHON \$INSTALL_DIR_PATH|/usr/bin/python3 /usr/share/asus-turnpad)/screen/service\.py$")
                for line in ("Description=Turnpad on the SpaceMouse screen", "Restart=on-failure", "RestartSec=2",
                             "RestartPreventExitStatus=3", "NoNewPrivileges=yes"):
                    self.assertIn(f"\n{line}\n", text)
                self.assertNotRegex(text, r"(?m)^\[Install\]")
                self.assertNotRegex(text, r"(?m)^[^#\n]*graphical-session")
                # Not for the user managers of system users (the greeters of gdm and sddm).
                self.assertIn("\nConditionUser=!@system\n", text)
                self.assertLess(text.index("ConditionUser=!@system"), text.index("[Service]"))
                self.assertNotIn("Commands of dial actions", text)
        for rules in ("packaging/70-asus-turnpad.rules", "install_user_groups.sh"):
            with self.subTest(rules=rules):
                body = (ROOT / rules).read_text()
                self.assertIn('ACTION!="remove", SUBSYSTEM=="usb", ENV{DEVTYPE}=="usb_device", ' + (rule if rules.endswith(".rules")
                              else rule.replace("asus-turnpad-screen.service", "'\"$SCREEN_SERVICE\"'")), body)
        installer = (ROOT / "install.sh").read_text()
        self.assertIn("source install_screen.sh", installer)
        self.assertLess(installer.index("source install_overlay.sh"), installer.index("source install_screen.sh"))
        self.assertIn("$(packages screen)", installer)
        self.assertIn('install_unit "$SCREEN_SERVICE" "$SCREEN_SERVICE"', (ROOT / "install_screen.sh").read_text())
        self.assertIn('"$SCREEN_SERVICE"', (ROOT / "uninstall.sh").read_text())
        self.assertIn('"$UDEV_RULE_SCREEN"', (ROOT / "uninstall.sh").read_text())
        self.assertIn("screen/*.py", installer)

    def test_overlay_per_desktop(self):
        overlay = (ROOT / "install_overlay.sh").read_text()
        self.assertIn("source install_gnome_extension.sh", overlay)
        self.assertIn("source install_layer_shell_overlay.sh", overlay)
        # The layer-shell dial comes after the services, whose functions it uses.
        installer = (ROOT / "install.sh").read_text()
        self.assertLess(installer.index("source install_service.sh"), installer.index("source install_overlay.sh"))
        dial = (ROOT / "install_layer_shell_overlay.sh").read_text()
        self.assertIn('install_unit "$OVERLAY_SERVICE" "$OVERLAY_SERVICE"', dial)
        self.assertIn("install_optional $(packages layershell)", dial)
        # The legacy window only on X11.
        self.assertEqual(sorted(path.name for path in ROOT.glob("*-ui.*.service")), ["asus-turnpad-ui.x11.service"])
        self.assertIn('install_unit "$SLUG-ui.x11.service" "$UI_SERVICE"', (ROOT / "install_service.sh").read_text())
        uninstall = (ROOT / "uninstall.sh").read_text()
        self.assertIn('"$OVERLAY_SERVICE"', uninstall)

    def test_every_manager_has_every_group(self):
        groups = package_groups()
        managers = sorted({manager for manager, _ in groups})
        names = sorted({group for _, group in groups})
        self.assertEqual(names, sorted(["required", "x11", "plasma", "optional", "wayland", "x11libs", "systemd", "ui",
                                                "layershell", "screen"]))
        for manager in managers:
            for group in names:
                with self.subTest(manager=manager, group=group):
                    self.assertIn((manager, group), groups)

    def test_the_legacy_window_gets_qt_svg(self):
        # Arch only suggests it with pyside6, and dialpad_ui.py imports QtSvg.
        self.assertIn("qt6-svg", package_groups()[("pacman", "ui")])

    def test_the_program_behind_the_brightness_value_is_recommended(self):
        groups = package_groups()
        for manager in ("apt", "dnf", "pacman", "zypper"):
            self.assertIn("brightnessctl", groups[(manager, "optional")])
        for recipe in ("arch/PKGBUILD", "deb/debian/control", "rpm/asus-turnpad.spec"):
            self.assertIn("brightnessctl", (ROOT / "packaging" / recipe).read_text())

    def test_every_imported_library_has_a_package(self):
        local = {path.stem for path in ROOT.glob("*.py")} | {"config", "config_app", "desktop", "driver", "overlay", "layouts", "screen"}
        imported = {}
        for path in shipped_modules():
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    modules = [node.module]
                else:
                    continue
                for module in modules:
                    top = module.split(".")[0]
                    if top not in sys.stdlib_module_names and top not in local and top != "__future__":
                        imported.setdefault(top, set()).add(path.name)
        for module, users in sorted(imported.items()):
            with self.subTest(module=module, used_by=sorted(users)):
                self.assertTrue(module in LIBRARIES,
                                f"{module} has no distribution package in install_packages.sh (tests/test_install.py LIBRARIES)")
        groups = package_groups()
        for module, (group, names) in sorted(LIBRARIES.items()):
            for manager in MANAGERS:
                with self.subTest(module=module, manager=manager):
                    self.assertIn(manager, names)
                    if names[manager] is not None:
                        self.assertIn(names[manager], groups[(manager, group)])

    def test_every_typelib_has_a_package(self):
        namespaces = set()
        for path in shipped_modules():
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "require_version" and node.args:
                    namespaces.add(node.args[0].value)
        groups = package_groups()
        for namespace in sorted(namespaces):
            with self.subTest(namespace=namespace):
                self.assertIn(namespace, TYPELIBS, "no package in tests/test_install.py TYPELIBS")
                group, names = TYPELIBS[namespace]
                for manager in MANAGERS:
                    # Required groups bring required typelibs; the others
                    # turn one feature off when missing.
                    installed = groups[(manager, "required")] + groups[(manager, group)]
                    self.assertIn(names[manager], installed)

    def test_native_libraries_and_tools(self):
        # libxkbcommon (keyboard layouts), i2ctransfer, envsubst (service files).
        groups = package_groups()
        for manager in MANAGERS:
            required = " ".join(groups[(manager, "required")])
            with self.subTest(manager=manager):
                for name in ("libxkbcommon", "i2c-tools"):
                    self.assertIn(name, required)
                self.assertRegex(required, r"gettext|envsubst")
        # install_bundled_layer_shell.sh downloads on apt systems only.
        self.assertIn("curl", groups[("apt", "required")])


@unittest.skipUnless(shutil.which("git"), "needs git")
class ReleaseTest(unittest.TestCase):
    """packaging/version.sh and release.sh in a clone with the tags of asus-dialpad-driver."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.clone = Path(directory.name) / "asus-turnpad"
        (self.clone / "packaging" / "arch").mkdir(parents=True)
        self.env = {"PATH": os.environ["PATH"], "HOME": directory.name, "GIT_CONFIG_NOSYSTEM": "1"}
        self.run_in_clone("git init -q; git config user.name t; git config user.email t@example.org")
        self.commit("the original driver", "v1.0.0", "v2.7.0")
        own = self.commit("rename", "v0.r2")
        for name in ("version.sh", "release.sh", "release-notes.md"):
            shutil.copy(ROOT / "packaging" / name, self.clone / "packaging")
        version = self.clone / "packaging" / "version.sh"
        text = re.sub(r"(?m)^OWN_COMMIT=[0-9a-f]{40}$", f"OWN_COMMIT={own}", version.read_text())
        self.assertIn(own, text)
        version.write_text(text)
        (self.clone / "packaging" / "arch" / "PKGBUILD.release").write_text("pkgver=1.10.0\n")
        (self.clone / "CHANGELOG.md").write_text("# Changelog\n\n## v1.10.0 (1.1.2027)\n\n- New\n\n## v1.9.0\n\n- Old\n")
        (self.clone / "README.md").write_text("git clone --branch v1.10.0 https://example.org\n")

    def run_in_clone(self, script):
        result = subprocess.run(["bash", "-c", script], cwd=self.clone, env=self.env, capture_output=True, text=True, timeout=20)
        self.errors = result.stderr
        return result.stdout.strip()

    def commit(self, message, *tags):
        self.run_in_clone(f"git commit -q --allow-empty -m '{message}'; for tag in {' '.join(tags)}; do git tag $tag; done")
        return self.run_in_clone("git rev-parse HEAD")

    def versions(self):
        """Of the .deb and .rpm, and what pkgver() of the Arch package makes of it."""
        recipe = ROOT / "packaging" / "arch" / "PKGBUILD"
        return self.run_in_clone("bash packaging/version.sh"), self.run_in_clone(f"source {recipe}; cd ..; pkgver")

    def test_version(self):
        commit = self.run_in_clone("git rev-parse --short=7 HEAD")
        self.assertEqual(self.versions(), (f"0.r2.{commit}", f"r2.{commit}"))
        self.run_in_clone("git tag v1.1.0-rc1")
        self.assertEqual(self.versions()[0], f"0.r2.{commit}")
        self.commit("release", "v1.9.0")
        self.assertEqual(self.versions(), ("1.9.0", "1.9.0"))
        self.commit("release", "v1.10.0")
        self.assertEqual(self.versions(), ("1.10.0", "1.10.0"))
        commit = self.commit("later")[:7]
        self.assertEqual(self.versions(), (f"1.10.0+1.g{commit}", f"1.10.0.r1.g{commit}"))
        self.assertEqual(self.run_in_clone("bash packaging/version.sh v1.9.0"), "1.9.0")

    def test_version_without_the_history_of_turnpad(self):
        self.run_in_clone("sed -i 's/^OWN_COMMIT=.*/OWN_COMMIT=0123456789012345678901234567890123456789/' packaging/version.sh")
        self.assertRegex(self.versions()[0], r"^0\.r2\.[0-9a-f]{7}$")

    def test_release_check(self):
        def check(tag):
            status = self.run_in_clone(f"bash packaging/release.sh check {tag} >/dev/null; echo $?")
            return status + self.errors
        self.commit("release", "v1.10.0")
        self.assertEqual("0", check("v1.10.0"))
        for tag in ("v1.0.0", "v1.10.1", "1.10.0", "v0.r3"):
            with self.subTest(tag=tag):
                self.assertRegex(check(tag), "^1::error::this commit is v1.10.0")
        (self.clone / "README.md").write_text("git clone --branch v1.9.0 https://example.org\n")
        self.assertRegex(check("v1.10.0"), "^1::error::README.md")
        (self.clone / "packaging" / "arch" / "PKGBUILD.release").write_text("pkgver=1.9.0\n")
        self.assertRegex(check("v1.10.0"), "^1::error::packaging/arch/PKGBUILD.release")
        self.commit("release", "v1.11.0")
        self.assertRegex(check("v1.11.0"), "^1::error::the top section of CHANGELOG.md")

    def test_release_check_before_the_first_release_tag(self):
        (self.clone / "packaging" / "arch" / "PKGBUILD.release").write_text("pkgver=0.r2\n")
        (self.clone / "CHANGELOG.md").write_text("## v0.r2 (1.1.2027)\n\n- New\n")
        self.assertIn("v0.r2: the tag", self.run_in_clone("bash packaging/release.sh check v0.r2"))

    def test_release_notes(self):
        notes = self.run_in_clone("bash packaging/release.sh notes v1.10.0")
        self.assertRegex(notes, r"^## Install\n(?s:.)*\n## Known limits\n(?s:.)*\n## Changes\n\n- New$")
        self.assertNotIn("@REF@", notes)
        links = re.findall(r"\]\(([^)]*)\)", notes)
        self.assertGreater(len(links), 2)
        for link in links:
            with self.subTest(link=link):
                path = re.fullmatch(r"https://github\.com/sinu0/asus-turnpad/blob/v1\.10\.0/([\w.]+)(#[\w-]+)?", link)
                self.assertIsNotNone(path, "not an absolute link to the release")
                self.assertTrue((ROOT / path[1]).exists())
        (self.clone / "CHANGELOG.md").write_text("## v1.10.0\n\n## v1.9.0\n\n- Old\n")
        self.assertEqual(self.run_in_clone("bash packaging/release.sh notes v1.10.0"), "")


class PackageFilesTest(unittest.TestCase):
    def test_the_two_arch_recipes_differ_only_in_name_and_source(self):
        def recipe(name):
            text = (ROOT / "packaging" / "arch" / name).read_text()
            text = re.sub(r"(?s)\npkgver\(\) \{.*?\n\}\n", "", text)
            return [line for line in text.splitlines()
                    if line and not re.match(r"#|(pkgname|pkgver|provides|conflicts|source)=", line)], text
        latest, latest_text = recipe("PKGBUILD")
        release, release_text = recipe("PKGBUILD.release")
        self.assertEqual(latest, release)
        self.assertRegex(release_text, r"\npkgname=asus-turnpad\n_pkgname=asus-turnpad\npkgver=[\w.]+\n")
        self.assertIn('\nconflicts=("$_pkgname-git")\n', release_text)
        self.assertIn('\nprovides=("$_pkgname")\nconflicts=("$_pkgname")\n', latest_text)
        self.assertIn('#tag=v$pkgver")\n', release_text)

    def test_the_license_of_the_blender_add_on_goes_with_it(self):
        add_on = "integrations/blender/turnpad"
        self.assertIn("SPDX:GPL-3.0-or-later", (ROOT / add_on / "blender_manifest.toml").read_text())
        self.assertIn("GNU GENERAL PUBLIC LICENSE\n                       Version 3,", (ROOT / add_on / "LICENSE").read_text())
        for path in ("install.sh", "packaging/install-files.sh", "packaging/rpm/asus-turnpad.spec"):
            with self.subTest(path=path):
                self.assertIn(f" {add_on}/LICENSE", (ROOT / path).read_text())
        self.assertIn(f"\nFiles: {add_on}/*\nCopyright: Mariusz Pacek\nLicense: GPL-3.0-or-later\n",
                      (ROOT / "packaging" / "deb" / "debian" / "copyright").read_text())
        self.assertIn("\nlicense=('GPL-2.0-only' 'GPL-3.0-or-later')\n", (ROOT / "packaging" / "arch" / "PKGBUILD").read_text())
        self.assertRegex((ROOT / "packaging" / "rpm" / "asus-turnpad.spec").read_text(), r"\nLicense: +GPL-2\.0-only AND GPL-3\.0-or-later\n")

    def test_metainfo(self):
        app_id = identity.APP_ID
        root = ElementTree.parse(ROOT / "packaging" / f"{app_id}.metainfo.xml").getroot()
        self.assertEqual((root.findtext("id"), root.findtext("launchable")), (app_id, f"{app_id}.desktop"))
        self.assertTrue((ROOT / "config_app" / f"{app_id}.desktop").exists())
        self.assertEqual(root.findtext("summary"), identity.APP_SUMMARY)
        self.assertIn('"packaging/$APP_ID.metainfo.xml"', (ROOT / "packaging" / "install-files.sh").read_text())
        pictures = [image.text for image in root.iter("image")]
        self.assertGreater(len(pictures), 1)
        for picture in pictures:
            with self.subTest(picture=picture):
                self.assertTrue((ROOT / picture.removeprefix("https://raw.githubusercontent.com/sinu0/asus-turnpad/master/")).exists())

    def test_removing_says_how_to_leave_the_groups(self):
        for path in ("arch/asus-turnpad.install", "deb/debian/prerm", "rpm/asus-turnpad.spec"):
            with self.subTest(path=path):
                self.assertIn("sudo gpasswd -d <user> input", (ROOT / "packaging" / path).read_text())


class WorkflowTest(unittest.TestCase):
    def test_no_rights_by_default_and_pinned_actions(self):
        for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
            text = path.read_text()
            with self.subTest(path=path.name):
                self.assertIn("\npermissions:\n  contents: read\n", text)
                for action in re.findall(r"uses: (\S+)", text):
                    self.assertRegex(action, r"^\./|@[0-9a-f]{40}$")

    def test_a_release_has_an_rpm_for_every_tested_fedora(self):
        # Its bytecode is for the Python of one Fedora.
        tests = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
        release = (ROOT / ".github" / "workflows" / "release.yml").read_text()
        fedoras = re.findall(r"fedora:(\d+)", re.search(r"\n  rpm-package:(?s:.*?)image: \[(.*)\]", tests)[1])
        self.assertGreater(len(fedoras), 1)
        for fedora in fedoras:
            with self.subTest(fedora=fedora):
                self.assertIn(f"- name: rpm-fedora-{fedora}\n            kind: rpm\n            image: fedora:{fedora}\n", release)
                self.assertIn(f'- {{name: rpm-fedora-{fedora}, kind: rpm, image: "fedora:{fedora}"}}\n', release)
                self.assertIn(f"*.fc{fedora}.noarch.rpm", release)
                self.assertIn(f"`fc{fedora}`", (ROOT / "packaging" / "release-notes.md").read_text())


if __name__ == "__main__":
    unittest.main()
