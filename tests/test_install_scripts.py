"""The installer scripts and asus-turnpad-setup as they run, with stand-ins for
the programs that would change this computer."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STARTED_BY_USERS = ("install.sh", "uninstall.sh", "install_device_check.sh", "install_user_groups.sh",
                    "install_user_interface.sh", "install_service.sh")
ALL_GROUPS = "tester input i2c uinput"


class ScriptCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.home = self.folder / "home"
        self.programs = self.folder / "bin"
        self.calls = self.folder / "calls"
        for folder in (self.home, self.programs):
            folder.mkdir()
        for name in ("sudo", "gsettings", "gnome-extensions", "systemctl", "systemd-run"):
            self.stand_in(name)
        self.groups(joined=ALL_GROUPS, active=ALL_GROUPS)

    def stand_in(self, name, script=""):
        """A program that notes its call and does what ``script`` says."""
        path = self.programs / name
        path.write_text(f'#!/bin/sh\necho "{name} $*" >> "{self.calls}"\n{script}\n')
        path.chmod(0o755)

    def groups(self, joined, active):
        """The user's groups in the user database, and those of the user's service manager."""
        self.stand_in("id", f'case "$*" in -u) echo 1000 ;; *) echo "{joined}" ;; esac')
        # The status of id when the manager still has a group that was removed.
        self.stand_in("systemd-run", f'echo "{active} 1002"; exit 1')

    def called(self):
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def run_script(self, *command, answers="", **env):
        base = {"PATH": f"{self.programs}:{os.environ['PATH']}", "HOME": str(self.home), "USER": "tester"}
        return subprocess.run(command, cwd=self.folder, env={**base, **env}, input=answers,
                              capture_output=True, text=True, timeout=20)


class OptionsTest(ScriptCase):
    def test_help_changes_nothing_and_works_from_any_directory(self):
        for name in STARTED_BY_USERS:
            for option, status in (("--help", 0), ("--nonsense", 2)):
                with self.subTest(script=name, option=option):
                    result = self.run_script("bash", str(ROOT / name), option)
                    self.assertEqual(result.returncode, status, result.stderr)
                    self.assertIn(f"Usage: bash {name}", result.stdout if status == 0 else result.stderr)
                    self.assertNotIn("No such file", result.stderr)
        self.assertEqual({call.split()[0] for call in self.called()}, {"id"})

    def test_help_wins_over_the_environment(self):
        self.assertIn("Usage:", self.run_script("bash", str(ROOT / "uninstall.sh"), "--help", INTERACTIVE="1").stdout)


class DeviceCheckTest(ScriptCase):
    def check(self, answers):
        clone = self.folder / "clone"
        clone.mkdir(exist_ok=True)
        for name in ("non_sudo_check.sh", "install_common.sh"):
            shutil.copy(ROOT / name, clone)
        (clone / "devices").write_text('N: Name="ASUE1234:00 04F3:1234 Touchpad"\nP: Phys=i2c-ASUE1234:00\nS: Sysfs=/devices/i2c-1/i2c-ASUE1234:00\n')
        text = (ROOT / "install_device_check.sh").read_text().replace("/proc/bus/input/devices", "devices")
        for tool in ("i2cdetect", "i2ctransfer"):
            text = text.replace(f"command -v /usr/sbin/{tool}", "true")
        (clone / "install_device_check.sh").write_text(text)
        return self.run_script("bash", str(clone / "install_device_check.sh"), answers=answers)

    def test_asks_when_it_is_started_by_hand(self):
        self.assertEqual(self.check("y\n").returncode, 0)
        result = self.check("n\nn\nn\n")  # neither address, and do not go on
        self.assertEqual(result.returncode, 1)
        self.stand_in("sudo", "exit 1")  # the touchpad does not answer
        silent = self.check("n\n")
        self.assertEqual((silent.returncode, silent.stderr), (1, ""))
        self.assertIn("The detection was not successful", silent.stdout)

    def test_install_sh_starts_it_only_with_somebody_to_answer(self):
        self.assertRegex((ROOT / "install.sh").read_text(), r'if \[ "\$INTERACTIVE" = "1" \][^\n]*; then\n +source install_device_check\.sh\n')


class HelpersTest(ScriptCase):
    def run_helpers(self, script):
        # sudo runs the command: the paths lead into the test's folder.
        head = (f'cd "{ROOT}"; source install_common.sh; INSTALL_DIR_PATH="{self.folder}/opt" LOGS_DIR_PATH="{self.folder}/log"; '
                f'source install_migrate.sh; LEGACY_INSTALL_DIR_PATH="{self.folder}/old"; sudo() {{ "$@"; }}; ')
        result = self.run_script("bash", "-c", head + script)
        self.assertEqual(result.stderr, "")
        return result.stdout

    def test_settings_of_the_original_driver_are_taken_over(self):
        for name, state in ((".config/asus-dialpad-driver", "2.7.0"), ("../old", "2.6.1")):
            (self.home / name).mkdir(parents=True)
            (self.home / name / "dialpad_dev").write_text(state)
        taken = self.home / ".config" / "asus-turnpad" / "dialpad_dev"
        self.assertIn(str(taken), self.run_helpers("migrate_legacy_config"))
        self.assertEqual(taken.read_text(), "2.7.0")
        taken.write_text("mine")
        self.assertEqual(self.run_helpers("migrate_legacy_config"), "")
        self.assertEqual(taken.read_text(), "mine")

    def test_layouts_of_the_original_driver_are_copied(self):
        kept = self.home / ".config" / "asus-turnpad" / "old-layouts"
        (self.folder / "old" / "layouts").mkdir(parents=True)
        (self.folder / "old" / "layouts" / "mylayout.py").write_text("# mine\n")
        self.assertIn(str(kept), self.run_helpers("keep_legacy_layouts"))
        self.assertEqual((kept / "mylayout.py").read_text(), "# mine\n")
        # Without room for the copy the old folder has to stay.
        shutil.rmtree(kept)
        kept.write_text("in the way")
        self.assertIn("failed", self.run_helpers("keep_legacy_layouts 2>/dev/null || echo failed"))

    def test_the_driver_waits_for_its_groups(self):
        # Only the functions: "no" to the question whether to install the services.
        start = 'ask() { return 1; }; source() { :; }; . ./install_service.sh >/dev/null; start_unit asus-turnpad.service'
        self.groups(joined=ALL_GROUPS, active="tester")
        self.assertIn("restart the computer", self.run_helpers(start))
        self.assertNotIn("systemctl --user restart asus-turnpad.service", self.called())
        self.groups(joined=ALL_GROUPS, active=ALL_GROUPS)
        self.assertIn("enabled and started", self.run_helpers(start))
        self.assertIn("systemctl --user restart asus-turnpad.service", self.called())

    def test_uninstaller_names_the_groups_that_remain(self):
        self.groups(joined="tester input", active="")
        self.assertIn("  sudo gpasswd -d tester input\n", self.run_helpers("explain_remaining_groups"))
        self.groups(joined="tester", active="")
        self.assertEqual(self.run_helpers("explain_remaining_groups"), "")


class PackageSetupTest(ScriptCase):
    def setUp(self):
        super().setUp()
        # An install.sh install on this computer must not stop the test.
        text = (ROOT / "packaging" / "asus-turnpad-setup").read_text()
        self.script = self.folder / "asus-turnpad-setup"
        # logind runs; the group input is only in /usr/lib/group, as on Fedora Silverblue.
        self.seat, self.group_file = self.folder / "seat0", self.folder / "group"
        self.seat.touch()
        self.group_file.write_text("root:x:0:\n")
        self.script.write_text(text.replace("/opt/asus-turnpad", f"{self.folder}/opt")
                               .replace("/run/systemd/seats/seat0", str(self.seat)).replace("/etc/group", str(self.group_file)))
        self.stand_in("getent", 'echo "input:x:104:"')

    def setup(self, *arguments, old_driver=False):
        # Every unit is active or enabled but the original driver's, unless asked for.
        self.stand_in("systemctl", "" if old_driver else 'case "$*" in *is-*asus_dialpad_driver*) exit 1 ;; esac')
        return self.run_script("bash", str(self.script), *arguments, XDG_CURRENT_DESKTOP="GNOME")

    def test_options(self):
        self.assertEqual((self.setup("--help").returncode, self.setup("--nonsense").returncode), (0, 2))
        self.assertEqual(self.called(), [])

    def test_starts_the_driver_only_with_its_groups(self):
        for active, started in (("tester", False), ("tester input", True)):
            with self.subTest(active=active):
                self.calls.unlink(missing_ok=True)
                self.groups(joined=ALL_GROUPS, active=active)
                result = self.setup()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual("systemctl --user restart asus-turnpad.service" in self.called(), started)
                self.assertEqual("Restart the computer" in result.stdout, not started)

    def joins(self):
        """The user is in no group; usermod adds them when the group input is in /etc/group."""
        self.groups(joined="tester", active="tester")
        self.stand_in("sudo", f"""case "$1" in
            tee) shift; tee "$@" ;;
            usermod) grep -q "^input:" "{self.group_file}" && echo "echo tester $4" | tr , " " > "{self.programs}/id" ;;
        esac; true""")

    def test_explains_the_group_input(self):
        self.joins()
        result = self.setup()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("sudo gpasswd -d tester input", result.stdout)
        self.assertIn("sudo usermod -a -G input tester", self.called())
        self.assertEqual(self.group_file.read_text(), "root:x:0:\ninput:x:104:\n")

    def test_joins_the_other_groups_only_without_logind(self):
        self.seat.unlink()
        self.joins()
        self.assertEqual(self.setup().returncode, 0)
        self.assertIn("sudo usermod -a -G input,i2c,uinput tester", self.called())

    def test_says_when_the_user_did_not_join(self):
        self.joins()
        self.stand_in("sudo")  # usermod succeeds without doing it
        result = self.setup()
        self.assertEqual(result.returncode, 1)
        self.assertIn("tester is still not in the group input", result.stdout)
        self.assertNotIn("Done", result.stdout)
        self.assertNotIn("systemctl --user enable asus-turnpad.service", self.called())

    def test_stops_beside_the_original_driver(self):
        result = self.setup(old_driver=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("systemctl --user disable --now asus_dialpad_driver@tester", result.stdout)
        self.assertNotIn("systemctl --user enable asus-turnpad.service", self.called())

    def test_moves_settings_from_before_the_rename(self):
        old, new = self.home / ".config" / "asus-dialpad", self.home / ".config" / "asus-turnpad"
        old.mkdir(parents=True)
        (old / "config.json").write_text("{}")
        self.assertIn("Moved settings", self.setup().stdout)
        self.assertTrue((new / "config.json").exists())
        old.mkdir()  # settings of both: the new ones stay
        self.assertNotIn("Moved settings", self.setup().stdout)


if __name__ == "__main__":
    unittest.main()
