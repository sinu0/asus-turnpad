"""What the user's session says about Turnpad's parts (GTK-free). ``run`` is
diagnostics_report.command_runner(): the output of a command, "" when it fails."""

import json

from config.identity import GNOME_EXTENSION_UUID, OVERLAY_SERVICE, SLUG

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


def _service_state(run, unit):
    lines = run("systemctl", "--user", "show", "--property=LoadState,ActiveState", unit).splitlines()
    values = dict(line.split("=", 1) for line in lines if "=" in line)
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
