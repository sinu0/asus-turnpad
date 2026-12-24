"""The diagnostic report for a GitHub issue, as text (GTK-free, unit tested).

The Driver page's "Copy diagnostic report" copies it; without the settings app:

    python3 <program dir>/config_app/diagnostics_report.py

Nothing is ever sent: people read the text and paste it themselves. So it says
"unknown" where something is missing instead of failing, and leaves out who and
what is not the driver's business: the user's name, host, home, addresses,
serial numbers, names of Bluetooth devices (people name them after themselves),
applications, profiles, functions, window titles and keys. ``build_report()``
takes under 3 s even when the programs it asks hang; call it in a thread.
"""

import ctypes
import importlib
import ipaddress
import json
import os
import platform
import pwd
import re
import socket
import subprocess
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import physical_dial
from config.identity import (
    DBUS_INTERFACE, DBUS_NAME, DBUS_PATH, DRIVER_SERVICE, INSTALL_DIR, OVERLAY_SERVICE, PACKAGE_DIR, SCREEN_SERVICE, SLUG,
)
from config.schema import CONFIG_FILE, ConfigError, config_from_text
from keyboards import LONG_BITS, has_bit, parse_input_devices
from layout_detect import is_touchpad

# Run as a program there is no package, whose __init__ needs GTK: the report
# must also work where the settings app does not start.
hw = importlib.import_module("config_app.hardware" if __package__ else "hardware")
session = importlib.import_module("config_app.session_status" if __package__ else "session_status")

UNKNOWN = "unknown"
BUDGET_S = 2.5
LOG_LINES = 30
BLUETOOTH = "0005"

# GetStatus() without the application, profile, function and list names.
STATUS_KEYS = (
    "enabled", "session_type", "layout", "mode", "touchpad", "touchpad_max_x", "touchpad_max_y", "emulation",
    "mouse", "mouse_device", "spacemouse", "spacemouse_device", "calibrating",
    "config_revision", "config_pending", "config_error",
)
MODE_NAMES = {hw.MODE_DIALPAD: "DialPad mode", hw.MODE_TOUCHPAD: "Touchpad mode", hw.MODE_MOUSE: "Mouse-only mode"}
# XDG_CURRENT_DESKTOP -> the program that tells the desktop's version.
DESKTOP_PROGRAMS = {"gnome": "gnome-shell", "kde": "plasmashell", "hyprland": "Hyprland", "sway": "sway", "niri": "niri"}

# --- The driver's log -------------------------------------------------------------------
# At INFO the driver also logs every function, key and application, so only
# messages that start like these are shown; warnings and errors always are,
# without the values HIDDEN_VALUES names. tests/test_diagnostics_report.py
# checks that the driver still says all of them.
SAFE_INFO = (
    "Accessibility bus not reachable", "App link listening", "Applied configuration", "Can not open", "Clean up",
    "Detecting touchpad", "DialPad backlight", "DialPad emulation", "DialPad socket",
    "Emulated dial", "Exiting", "Guided calibration", "Keyboard backlight", "Keyboard layout", "KWin script",
    "Layout detected", "Listening to", "Loaded GUI configuration", "Mouse dial", "No keyboard",
    "No XDG_RUNTIME_DIR", "No touchpad", "Physical ASUS Dial", "Set keyboard", "Set touchpad", "SpaceMouse",
    "The Wayland compositor", "The last run left", "The lock screen", "The session is", "The user is back",
    "Touchpad min-max", "Virtual device", "Wayland session",
    "X11 detected", "dial-debug: ", "hidraw (", "pywayland",
)
HIDDEN_VALUES = tuple((re.compile(pattern), shown) for pattern, shown in (
    (r"""\b(submenu|function|title)=(?:'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*")""", r"\1=<hidden>"),
    (r"(?s)^Could not start .*", "Could not start <hidden>"),
    (r"(?s)^.* (exited with status)", r"<hidden> \1"),
    (r"^App link: .* (sent a line|sent an unusable catalog|does not read)", r"App link: <hidden> \1"),
    (r"^Control command .* failed", "Control command <hidden> failed"),
    # The driver's dictionaries are keyed by titles and applications.
    (r"(?m)^KeyError: .*", "KeyError: <hidden>"),
    (r"(?s)^'.*'$", "<hidden>"),  # the same as config_error
    # Why config.json is unusable: the place (profile › function › …) and the value.
    (r"(?s)(unreadable value: ).*(?= is not a valid| where an object belongs)", r"\1<hidden>"),
    (r"(?s)(unreadable value: ).* › ", r"\1<hidden> › "),
    # systemd names programs that outlive the driver.
    (r"\b(process \d+) \(.*\)", r"\1 (<hidden>)"),
))
PROBLEMS = {"2": "CRITICAL", "3": "ERROR", "4": "WARNING"}
# The driver's lines on stderr (logging.basicConfig in dialpad.py); without
# python-systemd they are its only log.
STDERR_LINE = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} (DEBUG|INFO|WARNING|ERROR|CRITICAL)(?: |$)")
# Other stderr text is shown only where Python or GLib speaks about the driver:
# programs the dial runs write to the same stderr.
OWN_OUTPUT = re.compile(
    r"""Traceback \(most|Exception (?:in thread|ignored)|Fatal Python error|\S*python[\d.]*: |  File "|"""
    r"""\(\S+:\d+\): \S+-(?:WARNING|CRITICAL|ERROR)"""
)


def without_hidden(message):
    for pattern, shown in HIDDEN_VALUES:
        message = pattern.sub(shown, message)
    return message


def _starts_own_output(line):
    return OWN_OUTPUT.match(line) and not line.startswith(" ")


def _pieces(lines):
    """``lines`` cut where a traceback or the like begins, as stderr is read too."""
    pieces = []
    for line in lines:
        if not pieces or _starts_own_output(line):
            pieces.append([])
        pieces[-1].append(line)
    return pieces


def _text_lines(message):
    return [line.rstrip() for line in message.splitlines() if line.strip()]


def _messages(entries):
    """(entry, level, lines) of every message. The journal has one entry per
    line of stderr, so lines without a level are put behind the one they
    continue; what the driver also sent to the journal itself is taken once."""
    logged = {
        (entry.get("_PID"), tuple(piece))
        for entry in entries if "LOGGER" in entry for piece in _pieces(_text_lines(entry["MESSAGE"]))
    }
    messages, current = [], {}
    for entry in entries:
        lines, pid = _text_lines(entry["MESSAGE"]), entry.get("_PID")
        if "LOGGER" in entry or entry.get("SYSLOG_IDENTIFIER") == "systemd":
            messages.append((entry, PROBLEMS.get(str(entry.get("PRIORITY")), "INFO"), lines))
            continue
        for line in lines:
            level = STDERR_LINE.match(line)
            if level or pid not in current or _starts_own_output(line):
                current[pid] = []
                messages.append((entry, level.group(1) if level else "STDERR", current[pid]))
            current[pid].append(line[level.end():] if level else line)
    for entry, level, lines in messages:
        if "LOGGER" not in entry:
            pid = entry.get("_PID")
            copied = next((count for count in range(len(lines), 0, -1) if (pid, tuple(lines[:count])) in logged), 0)
            if copied:
                level, lines = "STDERR", lines[copied:]
        if lines:
            yield entry, level, lines


def _shown(entry, level, message):
    if entry.get("SYSLOG_IDENTIFIER") == "systemd":
        return True
    if level == "STDERR":
        return OWN_OUTPUT.match(message)
    if level in PROBLEMS.values():
        # Not the driver's copy of /proc/bus/input/devices: it has serial
        # numbers, and the report has its own list.
        return message and not re.match(r"[A-Z]: \w+=", message)
    return message.startswith(SAFE_INFO)


def log_lines(journal):
    """The end of the driver's log from ``journalctl -o json`` output."""
    entries = []
    for line in journal.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        message = entry.get("MESSAGE")
        if isinstance(message, list):  # journalctl's form of text with control characters
            message = bytes(message).decode("utf-8", "replace")
        if isinstance(message, str):
            entries.append({**entry, "MESSAGE": message})
    shown_lines, left_out = [], 0
    for entry, level, lines in _messages(entries):
        # INFO messages have one line; what follows on stderr may be another program's.
        message = "\n".join(lines[:1] if level == "INFO" else lines)
        if not _shown(entry, level, message):
            left_out += 1
            continue
        message = without_hidden(message)
        when = datetime.fromtimestamp(int(entry.get("__REALTIME_TIMESTAMP") or 0) / 1e6).strftime("%m-%d %H:%M:%S")
        shown_lines += f"{when} {level} {message}".splitlines()
    shown_lines = shown_lines[-LOG_LINES:] or [UNKNOWN]
    if left_out:
        shown_lines.append(f"({left_out} messages about applications, functions, keys, devices and other programs left out)")
    return shown_lines


# --- Anonymising ------------------------------------------------------------------------

def private_words():
    """{word: what the report shows instead} for this user and computer."""
    try:
        account = pwd.getpwuid(os.getuid())
        login, real_name = account.pw_name, account.pw_gecos.split(",")[0]
    except KeyError:
        login, real_name = os.environ.get("USER", ""), ""
    words = {word: "<name>" for word in re.findall(r"[^\W\d_]{3,}", real_name)}
    host = socket.gethostname()
    words.update({host: "<host>", host.split(".")[0]: "<host>", login: "<user>"})
    return words


def _hide_ip(match):
    try:
        ipaddress.ip_address(match.group(0))
    except ValueError:
        return match.group(0)
    return "<ip>"


def anonymise(text, words, home=None):
    """``text`` without the home directory, addresses and ``words`` ({word: label})."""
    home = str(home or Path.home())
    if len(home) > 1:
        text = re.sub(re.escape(home) + r"(?![\w.-])", "~", text)
    text = re.sub(r"/home/[^/\s\"']+", "/home/<user>", text)
    text = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "<email>", text)
    text = re.sub(r"(?i)(?<![^\W_])(?:[0-9a-f]{2}[:_-]){5,7}[0-9a-f]{2}(?![^\W_])", "<mac>", text)
    text = re.sub(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?![\w]|\.\d)", _hide_ip, text)
    text = re.sub(r"(?i)(?<![\w:])[0-9a-f]*:[0-9a-f]*:[0-9a-f:.]*[0-9a-f:](?![\w:])", _hide_ip, text)
    labels = {word.lower(): label for word, label in words.items() if len(word) > 1}
    if labels:
        longest_first = "|".join(re.escape(word) for word in sorted(labels, key=len, reverse=True))
        # Whole words only ("_" ends one too), and not the labels put in above.
        text = re.sub(
            rf"(?i)(?<![^\W_])(?<!<)(?:{longest_first})(?![^\W_])",
            lambda match: labels.get(match.group(0).lower(), "<hidden>"), text,
        )
    return text


# --- What the report asks the computer ------------------------------------------------------

def command_runner(budget=BUDGET_S):
    """run(*command) -> its output, "" when it is missing, fails or hangs; all
    commands together take ``budget`` seconds at most."""
    end = time.monotonic() + budget

    def run(*command):
        try:
            result = subprocess.run(
                command, capture_output=True, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                timeout=max(0.01, min(1.0, end - time.monotonic())),
            )
        except (OSError, subprocess.SubprocessError):
            return ""
        return result.stdout.strip() if result.returncode == 0 else ""

    return run


def library_version(library, prefix):
    """Version of a GTK library by its C functions: also right when PyGObject or
    a typelib is what is broken."""
    try:
        loaded = ctypes.CDLL(library)
        return ".".join(str(getattr(loaded, f"{prefix}_get_{part}_version")()) for part in ("major", "minor", "micro"))
    except (OSError, AttributeError):
        return UNKNOWN


def program_version(run, root=PROJECT_ROOT):
    noted = hw._read(root / "VERSION")  # written by install.sh
    if noted:
        return noted.splitlines()[0]
    if (root / ".git").exists():
        return run("git", "-C", str(root), "describe", "--tags", "--always", "--dirty") or UNKNOWN
    if str(root) == PACKAGE_DIR:
        packages = (run(*command, SLUG) for command in (("pacman", "-Q"), ("dpkg-query", "-W"), ("rpm", "-q")))
        return " ".join(next(filter(None, packages), UNKNOWN).split())
    try:  # installed without git or by an older install.sh: the day helps to find the commit
        return f"{UNKNOWN}, installed {datetime.fromtimestamp((root / 'dialpad.py').stat().st_mtime):%Y-%m-%d}"
    except OSError:
        return UNKNOWN


def driver_status(run):
    """GetStatus() of the running driver, {} without one."""
    return session.bus_answer(run, DBUS_NAME, DBUS_PATH, DBUS_INTERFACE, "GetStatus") or {}


def desktop_version(run, desktop):
    program = next((DESKTOP_PROGRAMS[name] for name in desktop.lower().split(":") if name in DESKTOP_PROGRAMS), None)
    return ((program and run(program, "--version")) or UNKNOWN).splitlines()[0]


def service_lines(run):
    units = (DRIVER_SERVICE, OVERLAY_SERVICE, SCREEN_SERVICE)
    fields = ("LoadState", "ActiveState", "SubState", "UnitFileState", "Result", "NRestarts")
    shown = {}
    for block in run("systemctl", "--user", "show", *units, "--property=Id," + ",".join(fields)).split("\n\n"):
        values = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        shown[values.get("Id")] = ", ".join(f"{key} {values[key]}" for key in fields if values.get(key))
    return [f"{unit}: {shown.get(unit) or UNKNOWN}" for unit in units]


def settings_lines(config_text):
    """The modes config.json asks for (what a driver that does not run would do)
    and the measured dial, which is what a new laptop model needs."""
    if not config_text:
        return [f"Mode in the settings: {UNKNOWN} (no config.json)"]
    try:
        config = config_from_text(config_text)
    except ConfigError as error:
        return [f"Mode in the settings: {UNKNOWN} (config.json: {without_hidden(str(error))})"]
    mode = MODE_NAMES[hw.current_main_mode(config)] + (" + SpaceMouse mode" if config.spacemouse.enabled else "")
    geometry = ", ".join(f"{key} {value}" for key, value in asdict(config.geometry).items())
    return [f"Mode in the settings: {mode}", f"Geometry in the settings: {geometry} (layout {config.device_name or UNKNOWN})"]


def _buses(devices_text):
    return [(name, bus) for bus, name in re.findall(r'^I: Bus=(\w+).*\nN: Name="(.*)"', devices_text, re.M)]


def pointer_lines(devices_text):
    """Touchpads and mice; keyboards are left out."""
    buses = dict(_buses(devices_text))
    lines = [
        f"{device.name} · bus {buses.get(device.name, UNKNOWN)} {device.vendor}:{device.product}"
        for device in parse_input_devices(devices_text)
        if is_touchpad(device.name) or all(has_bit(device.rel_mask, bit, LONG_BITS) for bit in (hw.REL_X, hw.REL_Y))
    ]
    return list(dict.fromkeys(lines)) or [UNKNOWN]


def hidraw_lines(nodes):
    lines = []
    for node, name, hid_id in nodes:
        bus, vendor, product = (hid_id.split(":") + [""] * 3)[:3]
        lines.append(f"{os.path.basename(node)}: {name or UNKNOWN} · bus {bus or UNKNOWN} {vendor[-4:]}:{product[-4:]}")
    return lines or [UNKNOWN]


def _os_release():
    try:
        return platform.freedesktop_os_release()
    except OSError:
        return {}


# --- The report ------------------------------------------------------------------------------

def build_report(
    run=None,
    status=None,
    found=None,
    devices_text=None,
    hidraw=None,
    config_text=None,
    environ=None,
    os_release=None,
    library_version=library_version,
    words=None,
    home=None,
    root=PROJECT_ROOT,
):
    """The report as plain text. Every source can be given: ``run`` (see
    ``command_runner()``), ``status`` = the driver's GetStatus(), ``found`` =
    hardware.Detected, ``devices_text`` = /proc/bus/input/devices, ``hidraw`` =
    physical_dial.hidraw_nodes(), ``config_text`` = config.json, ``words`` =
    private_words(); the default is this computer."""
    run = run or command_runner()
    environ = os.environ if environ is None else environ
    if devices_text is None:
        devices_text = hw.input_devices_text()
    if hidraw is None:
        hidraw = physical_dial.hidraw_nodes()
    if config_text is None:
        config_text = hw._read(CONFIG_FILE)
    if status is None:
        status = driver_status(run)
    found = found or hw.detect(devices_text, environ=environ, status=status)
    distribution = (_os_release() if os_release is None else os_release).get("PRETTY_NAME") or UNKNOWN
    desktop = environ.get("XDG_CURRENT_DESKTOP", "")

    sections = (
        ("Program", lambda: [
            f"Version: {program_version(run, root)}",
            f"Directory: {root if str(root) in (INSTALL_DIR, PACKAGE_DIR) else 'a clone'}",
            f"Python {platform.python_version()}, GTK {library_version('libgtk-4.so.1', 'gtk')}, "
            f"Libadwaita {library_version('libadwaita-1.so.0', 'adw')}",
        ]),
        ("Computer", lambda: [
            f"Laptop: {found.vendor or UNKNOWN} · {found.product or UNKNOWN}",
            f"System: {distribution}, kernel {os.uname().release}",
            f"Session: {environ.get('XDG_SESSION_TYPE') or UNKNOWN}, {desktop or UNKNOWN}",
            f"Desktop version: {desktop_version(run, desktop)}",
        ]),
        ("Services", lambda: service_lines(run) + [f"On-screen dial: {session.dial_state(run, environ)}"]),
        ("Driver", lambda: settings_lines(config_text) + (
            [f"{key}: {without_hidden(str(status[key]))}" for key in STATUS_KEYS if key in status] or ["GetStatus: no answer"])),
        ("Hardware", lambda: [f"{finding.title}: {finding.detail}" for finding in hw.findings(found)]),
        ("Pointer devices", lambda: pointer_lines(devices_text)),
        ("hidraw", lambda: hidraw_lines(hidraw)),
        ("Log", lambda: log_lines(run(
            "journalctl", "--user", "--unit", DRIVER_SERVICE, "--lines=2000", "--output=json", "--no-pager",
            "--output-fields=MESSAGE,PRIORITY,LOGGER,SYSLOG_IDENTIFIER,_PID",
        ))),
    )
    text = "Turnpad diagnostic report\n"
    for title, lines in sections:
        try:
            shown = lines()
        except Exception as error:  # a report with a gap beats none
            shown = [f"{UNKNOWN} ({type(error).__name__})"]
        text += f"\n{title}\n" + "".join(f"  {line}\n" for line in shown)

    # A host called "zenbook" or "fedora" gives nobody away, and hiding the
    # word would hide the laptop's model or the distribution.
    public = set(re.findall(r"\w+", f"{found.vendor} {found.product} {distribution} {SLUG} localhost root".lower()))
    words = {word: label for word, label in (private_words() if words is None else words).items() if word.lower() not in public}
    bluetooth = [name for name, bus in _buses(devices_text) if bus == BLUETOOTH]
    bluetooth += [name for _node, name, hid_id in hidraw if hid_id.startswith(BLUETOOTH)]
    for name in bluetooth:
        words.update({name: "<Bluetooth device>", " ".join(name.split()): "<Bluetooth device>"})
    return anonymise(text, words, home)


if __name__ == "__main__":
    print(build_report())
