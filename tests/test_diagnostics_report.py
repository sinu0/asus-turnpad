"""The diagnostic report (config_app/diagnostics_report.py): what it tells, what
it must never tell, and that nothing missing stops it. No hardware, no services."""

import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import identity  # noqa: E402
from config.schema import ConfigError, _default_config, _encoder, config_from_text  # noqa: E402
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
    fields = {"MESSAGE": message, "PRIORITY": str(priority), "LOGGER": "asus-turnpad", "_PID": "7",
              "__REALTIME_TIMESTAMP": "1766500000000000", **fields}
    return json.dumps({key: value for key, value in fields.items() if value is not None})


def stderr(text, pid="7"):
    """What the service writes to stderr: one entry per line, all priority 6."""
    return [entry(line, LOGGER=None, _PID=pid, SYSLOG_IDENTIFIER="python3") for line in text.splitlines() if line]


def log(*entries):
    """log_lines() without the times."""
    return [line[15:] if line[:1].isdigit() else line for line in report.log_lines("\n".join(entries))]


STAMP = "2026-12-24 00:26:31,643"
CRASH = """Traceback (most recent call last):
  File "/usr/share/asus-turnpad/dialpad.py", line 9, in <module>
    import libevdev
ModuleNotFoundError: No module named 'libevdev'"""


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
            "asus-turnpad-overlay.service: unknown", "On-screen dial: Unknown: GNOME Shell does not answer", "touchpad_max_x: 4010",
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

    def test_an_unusable_config_names_no_profile(self):
        for value in ("future", "Call › Alice", {"Secret": "Alice"}, "Bob's \"Alice\"", None):
            data = _encoder(_default_config())
            data["profiles"][0].update(name="Tax › Fraud's\nApp")
            data["profiles"][0]["segments"][0].update(title="Call Bob", macro_cw=[{"type": value}])
            if not isinstance(value, str):  # no step at all, a step without a type
                data["profiles"][0]["segments"][0]["macro_cw"] = [str(value) if value else {}]
            config_text = json.dumps(data)
            with self.assertRaises(ConfigError) as caught:
                config_from_text(config_text)
            error = str(caught.exception)
            self.assertIn("Fraud", error)
            journal = "\n".join((
                entry(f"Failed to load config.json, using the default functions: {error}", 3),
                entry(f"config.json not applied, keeping the running configuration: {error}", 4),
                *stderr(f"Traceback (most recent call last):\nconfig.schema.ConfigError: {error}"),
            ))
            text = build(config_text=config_text, status={"enabled": True, "config_error": error},
                         run=lambda *argv: journal if argv[0] == "journalctl" else run(*argv))
            with self.subTest(value=value):
                self.assertGreaterEqual(text.count("unreadable value: <hidden>"), 4)
                for private in ("Tax", "Fraud", "Bob", "Alice", "Secret", "future"):
                    self.assertNotIn(private, text)
        # The driver's dictionaries are keyed by titles: a KeyError is one as text.
        self.assertIn("config_error: <hidden>\n", build(status={"config_error": str(KeyError("Call Bob"))}))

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

    def test_a_crash_before_logging_is_shown(self):
        # Also when it follows a line that is left out.
        used = f"{STAMP} INFO Selected DialPad function SecretFunction; hold the center"
        self.assertEqual(log(*stderr(CRASH)), ["STDERR " + CRASH.splitlines()[0], *CRASH.splitlines()[1:]])
        lines = log(*stderr(f"{used}\nException in thread dialpad-actions (run):\n{CRASH}"))
        self.assertEqual(lines[0], "STDERR Exception in thread dialpad-actions (run):")
        self.assertIn("ModuleNotFoundError: No module named 'libevdev'", lines)
        self.assertNotIn("Secret", "\n".join(lines))

    def test_stderr_of_a_driver_without_python_systemd(self):
        lines = log(*stderr("\n".join((
            f"{STAMP} INFO Listening to touchpad events...",
            "secret output of a program",
            f"{STAMP} INFO Selected DialPad function SecretFunction; hold the center",
            f"{STAMP} INFO SecretApp: secret.command failed: first line",
            "secret second line",
            f"{STAMP} ERROR Could not start secret-app: [Errno 2]",
            f"{STAMP} ERROR Control command 'function=SecretFunction' failed",
            "Traceback (most recent call last):", '  File "/x.py", line 5, in run', "KeyError: 'SecretFunction'",
            f"{STAMP} ERROR U: Uniq=SECRET12345",
            f"{STAMP} ERROR ",
            "(dialpad.py:77): GLib-GIO-CRITICAL **: 00:26:31.700: g_dbus: assertion failed",
        ))), *stderr("sh: line 1: secret-script: command not found", pid="8"))
        self.assertEqual(lines, [
            "INFO Listening to touchpad events...", "ERROR Could not start <hidden>", "ERROR Control command <hidden> failed",
            "STDERR Traceback (most recent call last):", '  File "/x.py", line 5, in run', "KeyError: <hidden>",
            "STDERR (dialpad.py:77): GLib-GIO-CRITICAL **: 00:26:31.700: g_dbus: assertion failed",
            "(5 messages about applications, functions, keys, devices and other programs left out)",
        ])

    def test_lines_in_the_journal_and_on_stderr_are_shown_once(self):
        failed = f"Failed to publish the driver state\n{CRASH}"
        lines = log(
            *stderr(f"{STAMP} INFO Listening to touchpad events..."), entry("Listening to touchpad events..."),
            entry(failed, 3), *stderr(f"{STAMP} ERROR {failed}"),
            # Only on stderr: a logger without the journal handler, and an uncaught error right behind a copy.
            *stderr(f"{STAMP} ERROR GetStatus provider failed\n{CRASH.replace('9', '10')}"),
            # Another run of the driver, without python-systemd.
            *stderr(f"{STAMP} INFO Listening to touchpad events...", pid="9"),
        )
        crash = CRASH.splitlines()
        self.assertEqual(lines, [
            "INFO Listening to touchpad events...", "ERROR Failed to publish the driver state", *crash,
            "ERROR GetStatus provider failed", "STDERR " + crash[0], crash[1].replace("9", "10"), *crash[2:],
            "INFO Listening to touchpad events...",
        ])

    def test_version_noted_by_the_installer(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "dialpad.py").touch()
            self.assertRegex(report.program_version(run, root), r"^unknown, installed \d{4}-\d\d-\d\d$")
            (root / "VERSION").write_text("\n")
            self.assertIn("installed", report.program_version(run, root))
            (root / "VERSION").write_text("v1.0-3-gabc1234\n")
            self.assertEqual(report.program_version(run, root), "v1.0-3-gabc1234")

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
            "submenu=%r function=%r title=%r", "format='%(asctime)s %(levelname)s %(message)s'",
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
