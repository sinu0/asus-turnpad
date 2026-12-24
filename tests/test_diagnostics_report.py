"""The diagnostic report (config_app/diagnostics_report.py): what it tells, what
it must never tell, and that nothing missing stops it. No hardware, no services."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import identity  # noqa: E402
from config.schema import _default_config, _encoder  # noqa: E402
from config_app import diagnostics_report as report  # noqa: E402
from config_app import hardware as hw  # noqa: E402

DEVICES = '''I: Bus=0018 Vendor=2808 Product=0220 Version=0100
N: Name="ASCF1A00:00 2808:0220 Touchpad"
U: Uniq=
H: Handlers=mouse3 event7

I: Bus=0005 Vendor=046d Product=b023 Version=0011
N: Name="Basia's  MX Master"
P: Phys=d0:39:57:11:22:33
U: Uniq=ee:0c:aa:bb:cc:dd
H: Handlers=mouse4 event9
B: REL=1943

I: Bus=0003 Vendor=046d Product=c31c Version=0110
N: Name="Logitech Keyboard K120"
U: Uniq=SERIAL12345
H: Handlers=kbd event4
B: REL=0

'''
HIDRAW = [
    ("/dev/hidraw0", "ASCF1A00:00 2808:0220", "0018:00002808:00000220"),
    ("/dev/hidraw1", "Zosia headset", "0005:0000046D:0000B023"),
]
STATUS = {
    "enabled": True, "session_type": "wayland", "layout": "proartp16", "touchpad": "ASCF1A00:00 2808:0220 Touchpad",
    "touchpad_max_x": 4010, "application": "org.secret.App", "profile": "SecretProfile",
    "selected_function": "SecretFunction", "submenu": "SecretGroup", "mouse_device": "Basia's  MX Master",
}
WORDS = {"jkowal": "<user>", "Kowalska": "<name>", "px13-lap": "<host>", "asus": "<user>"}


def entry(message, priority=6, **fields):
    return json.dumps({"MESSAGE": message, "PRIORITY": str(priority), "LOGGER": "asus-turnpad",
                       "__REALTIME_TIMESTAMP": "1766500000000000", **fields})


JOURNAL = "\n".join((
    entry("Started Turnpad driver (ASUS DialPad).", SYSLOG_IDENTIFIER="systemd", LOGGER=None),
    entry("Unit process 77 (secret-app) remains running", SYSLOG_IDENTIFIER="systemd", LOGGER=None),
    entry("Loaded GUI configuration from /home/jkowal/.config/asus-turnpad/config.json"),
    entry("Selected DialPad function SecretFunction; hold the center to return to the menu"),
    entry("Offering the ready profile SecretPack for org.secret.App"),
    entry("Sent key (KEY_S, 1)"),
    entry("Profile context: SecretContext"),
    entry("dial-debug: steps=1 gesture=None before: mode=multi submenu='SecretGroup' function=\"Secret's\" title=None enabled=True"),
    entry('N: Name="Basia\'s  MX Master"', 3),
    entry("U: Uniq=SERIAL12345", 3),
    entry("Can't find touchpad (code: 0)", 3),
    entry("Could not start secret-app: [Errno 2] No such file or directory: 'secret-app'", 3),
    entry("bash -c secret-app\nsecret exited with status 1", 3),
    entry("App link: SecretApp sent an unusable catalog, ignored", 4),
    entry("Control command 'function=SecretFunction' failed\nTraceback (most recent call last):\n"
          "  File \"/usr/share/asus-turnpad/dialpad.py\", line 5, in run\nKeyError: 'SecretFunction'", 3),
    entry("Lost the bus of jkowal@px13-lap.example.org at 192.168.7.21 and fe80::1c2:3 from EE:0C:AA:BB:CC:DD (dev_EE_0C_AA_BB_CC_DD), Kowalska", 4),
    json.dumps({"MESSAGE": "secret output of a program", "PRIORITY": "6"}),
    "not json",
))


def run(*command):
    program = command[0]
    if program == "journalctl":
        return JOURNAL
    if program == "systemctl":
        return "Id=asus-turnpad.service\nLoadState=loaded\nActiveState=failed\nNRestarts=20"
    return {"gnome-shell": "GNOME Shell 51.1", "pacman": "asus-turnpad-git r317.a95196b-1"}.get(program, "")


def build(**changes):
    values = dict(
        run=run, status=STATUS, devices_text=DEVICES, hidraw=HIDRAW, config_text="",
        found=hw.Detected(product="ProArt PX13", vendor="ASUSTeK", layout="proartp16", dialpad="ASCF1A00:00 2808:0220 Touchpad",
                          mice=tuple(hw.list_mice(DEVICES, 64))),
        environ={"XDG_SESSION_TYPE": "wayland", "XDG_CURRENT_DESKTOP": "ubuntu:GNOME"},
        os_release={"PRETTY_NAME": "Arch Linux"}, library_version=lambda library, prefix: "4.24.1",
        words=WORDS, home="/home/jkowal", root=Path(identity.PACKAGE_DIR),
    )
    return report.build_report(**{**values, **changes})


class ReportTest(unittest.TestCase):
    def test_says_what_helps(self):
        text = build()
        for wanted in (
            "Version: asus-turnpad-git r317.a95196b-1", "Laptop: ASUSTeK · ProArt PX13", "System: Arch Linux", "GTK 4.24.1",
            "Desktop version: GNOME Shell 51.1", "asus-turnpad.service: LoadState loaded, ActiveState failed, NRestarts 20",
            "asus-turnpad-overlay.service: unknown", "touchpad_max_x: 4010",
            "ASCF1A00:00 2808:0220 Touchpad · bus 0018 2808:0220", "<Bluetooth device> · bus 0005 046d:b023",
            "hidraw0: ASCF1A00:00 2808:0220 · bus 0018 2808:0220",
            "INFO Started Turnpad driver", "Loaded GUI configuration from ~/.config/asus-turnpad/config.json",
            "ERROR Can't find touchpad (code: 0)", "ERROR Could not start <hidden>", "<hidden> exited with status 1",
            "submenu=<hidden> function=<hidden> title=None", 'File "/usr/share/asus-turnpad/dialpad.py", line 5',
            "KeyError: <hidden>", "at <ip> and <ip> from <mac> (dev_<mac>), <name>",
        ):
            with self.subTest(wanted=wanted):
                self.assertIn(wanted, text)

    def test_never_says_who_or_what(self):
        text = build().lower()
        for private in ("secret", "jkowal", "kowalska", "px13-lap", "basia", "zosia", "serial12345", "192.168", "fe80",
                        "ee:0c", "ee_0c", "example.org", "key_s", "k120", "/home/"):
            with self.subTest(private=private):
                self.assertNotIn(private, text)

    def test_common_words_as_names_keep_the_report_readable(self):
        # The user "asus" (WORDS): the word is part of what the report is about.
        self.assertIn("asus-turnpad.service", build())

    def test_nothing_there(self):
        text = build(run=lambda *command: "", status={}, found=hw.Detected(), devices_text="", hidraw=[], environ={},
                     os_release={}, library_version=lambda library, prefix: report.UNKNOWN, root=Path("/nowhere"))
        for wanted in ("Version: unknown", "Laptop: unknown · unknown", "System: unknown", "Session: unknown, unknown",
                       "GetStatus: no answer", "Mode in the settings: unknown", "asus-turnpad-screen.service: unknown"):
            with self.subTest(wanted=wanted):
                self.assertIn(wanted, text)
        self.assertTrue(text.endswith("\nLog\n  unknown\n"), text)

    def test_a_section_that_fails_leaves_the_others(self):
        def broken(*command):
            if command[0] == "systemctl":
                raise RuntimeError("secret")
            return run(*command)

        text = build(run=broken)
        self.assertIn("Services\n  unknown (RuntimeError)\n", text)
        self.assertIn("Can't find touchpad", text)

    def test_last_lines_of_the_log(self):
        lines = report.log_lines("\n".join(entry(f"Listening to {number}") for number in range(100)))
        self.assertEqual(len(lines), report.LOG_LINES)
        self.assertTrue(lines[-1].endswith("INFO Listening to 99"))

    def test_modes_of_a_driver_that_does_not_run(self):
        config = _default_config()
        config.mouse.enabled = config.spacemouse.enabled = True
        config.device_name, config.profiles[0].name = "proartp16", "SecretProfile"
        text = build(config_text=json.dumps(config, default=_encoder))
        self.assertIn("Mode in the settings: Mouse-only mode + SpaceMouse mode\n", text)
        self.assertRegex(text, r"Geometry in the settings: .*circle_diameter \d+.* \(layout proartp16\)")
        self.assertNotIn("Secret", text)
        self.assertIn("Mode in the settings: unknown (config.json: not valid JSON", build(config_text="{"))

    def test_driver_status_reads_busctl(self):
        reply = '{"type":"a{sv}","data":[{"enabled":{"type":"b","data":true},"layout":{"type":"s","data":"x"}}]}'
        self.assertEqual(report.driver_status(lambda *command: reply), {"enabled": True, "layout": "x"})
        self.assertEqual(report.driver_status(lambda *command: "[]"), {})


class CommandTest(unittest.TestCase):
    def test_hanging_and_missing_programs_cost_the_budget_at_most(self):
        ask = report.command_runner(0.3)
        start = time.monotonic()
        self.assertEqual([ask("sleep", "9"), ask("sleep", "9"), ask("no-such-program"), ask("false")], [""] * 4)
        self.assertLess(time.monotonic() - start, 2)

    def test_runs_without_gtk_and_without_any_program(self):
        with tempfile.TemporaryDirectory() as home:
            (Path(home) / "gi.py").write_text("raise ImportError('no PyGObject')\n")
            result = subprocess.run(
                [sys.executable, str(ROOT / "config_app" / "diagnostics_report.py")], capture_output=True, text=True, timeout=20,
                cwd=home, env={"PATH": home, "HOME": home, "PYTHONPATH": home, "PYTHONDONTWRITEBYTECODE": "1", "LC_ALL": "C.UTF-8"},
            )
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertIn("GetStatus: no answer", result.stdout)


class TwinsTest(unittest.TestCase):
    def test_the_driver_still_logs_these_messages(self):
        # A message that was reworded would silently vanish from the report,
        # or show the value that a rule hides.
        folders = [path for path in ROOT.iterdir() if path.is_dir() and path.name[0] != "." and path.name not in ("tests", "config_app")]
        sources = "\n".join(path.read_text() for path in [*ROOT.glob("*.py"), *(file for folder in folders for file in folder.rglob("*.py"))])
        messages = report.SAFE_INFO + (
            "Could not start %s", "%s exited with status %s", "Control command %r failed",
            "App link: %s sent a line", "App link: %s sent an unusable catalog", "App link: %s does not read",
            "submenu=%r function=%r title=%r",
        )
        for message in messages:
            with self.subTest(message=message):
                self.assertTrue(message in sources)

    def test_issue_templates_name_the_command_of_both_installs(self):
        folder = ROOT / ".github" / "ISSUE_TEMPLATE"
        for name in ("bug-report.yml", "desktop-support.yml", "layout-request.yml"):
            text = (folder / name).read_text()
            for directory in (identity.PACKAGE_DIR, identity.INSTALL_DIR):
                with self.subTest(template=name, directory=directory):
                    self.assertIn(f"python3 {directory}/config_app/diagnostics_report.py", text)


if __name__ == "__main__":
    unittest.main()
