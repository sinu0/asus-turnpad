"""What the user's session says about Turnpad's parts (GTK-free). ``run`` is
diagnostics_report.command_runner(): the output of a command, "" when it fails."""

import grp
import json
import os
import pwd
from pathlib import Path

from config.identity import DRIVER_SERVICE, GNOME_EXTENSION_UUID, OVERLAY_SERVICE, PACKAGE_DIR, SLUG

# Packages leave the groups and services of a user to a command; install.sh does it all.
PACKAGED = str(Path(__file__).resolve().parents[1]) == PACKAGE_DIR
SETUP_COMMAND = f"{SLUG}-setup" if PACKAGED else "bash install.sh"
SETUP_ADVICE = (f"Run {SETUP_COMMAND} in a terminal once, then restart the computer." if PACKAGED else
                f"Run {SETUP_COMMAND} again in the folder you downloaded, then restart the computer.")
RESTART_ADVICE = "Restart the computer. If that does not help, the diagnostic report on the Driver page says more."

# The PySide window of X11 sessions, installed by install.sh only.
LEGACY_DIAL_SERVICE = f"{SLUG}-ui.service"

# ExtensionState of GNOME Shell (js/misc/extensionUtils.js).
ACTIVE, ERROR, OUT_OF_DATE = 1, 3, 4


def bus_answer(run, *call):
    """The a{sv} a D-Bus method returns, as a dict; None without an answer.
    ``call``: name, path, interface, method, signature, arguments."""
    reply = run("busctl", "--user", "--json=short", "--auto-start=no", "--timeout=1", "call", *call)
    try:
        return {key: value["data"] for key, value in json.loads(reply)["data"][0].items()}
    except (ValueError, LookupError, TypeError, AttributeError):
        return None


def _extension_state(run):
    info = bus_answer(
        run, "org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell.Extensions",
        "GetExtensionInfo", "s", GNOME_EXTENSION_UUID,
    )
    if info is None:
        return "Unknown: GNOME Shell does not answer"
    if not info:
        return "GNOME Shell has not loaded the extension yet: log out and in"
    state = info.get("state")
    if state == ACTIVE:
        return "Running in GNOME Shell"
    if state == ERROR:
        return f"The GNOME extension failed: {info.get('error') or 'no reason given'}"
    if state == OUT_OF_DATE:
        return "The GNOME extension does not support this version of GNOME: update Turnpad"
    if info.get("enabled"):
        return "The GNOME extension is on but does not run: the screen is locked, or all extensions are switched off"
    return "The GNOME extension is switched off: switch it on in the Extensions app"


def _unit(run, unit):
    lines = run("systemctl", "--user", "show", "--property=LoadState,ActiveState,UnitFileState", unit).splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line)


def in_input_group():
    """Whether the user is a member by now; the session may not know it yet."""
    try:
        user = pwd.getpwuid(os.getuid())
        return grp.getgrnam("input").gr_gid in os.getgrouplist(user.pw_name, user.pw_gid)
    except KeyError:
        return False


def is_set_up(run, in_group):
    """Whether the one-time setup was done: the user may read the devices and the service
    is enabled. Without an answer of systemd only the group counts."""
    return in_group and _unit(run, DRIVER_SERVICE).get("UnitFileState", "enabled").startswith("enabled")


def _service_state(run, unit):
    values = _unit(run, unit)
    if values.get("ActiveState") == "active":
        return "Running"
    if values.get("LoadState") == "not-found":
        return "Not installed: it needs the gtk4-layer-shell package" if unit == OVERLAY_SERVICE else "Not installed"
    return f"Not running: {unit} is {values.get('ActiveState') or 'unknown'}"


def dial_state(run, environ):
    """Whether the on-screen dial runs, in words: each kind of session has its own program for it."""
    if "GNOME" in environ.get("XDG_CURRENT_DESKTOP", "").split(":"):
        return _extension_state(run)
    return _service_state(run, LEGACY_DIAL_SERVICE if environ.get("XDG_SESSION_TYPE") == "x11" else OVERLAY_SERVICE)
