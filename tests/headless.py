"""Runs a script that opens the settings app in a headless mutter of its own, on its
own D-Bus session, so no window shows up and no driver of the desktop is reached."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
AVAILABLE = all(shutil.which(tool) for tool in ("mutter", "dbus-run-session"))


def start(script, *arguments, directory, name):
    """Start tests/<script>; ``directory`` is a temporary folder and ``name`` unique in this process."""
    # GSettings defaults, not the desktop's fonts and settings.
    environment = {**os.environ, "GTK_A11Y": "none", "NO_AT_BRIDGE": "1", "GSETTINGS_BACKEND": "memory"}
    if not os.path.isdir(environment.get("XDG_RUNTIME_DIR", "")):
        # A container or cron job has none; mutter puts its socket there.
        environment["XDG_RUNTIME_DIR"] = os.path.join(directory, "run")
        os.makedirs(environment["XDG_RUNTIME_DIR"], 0o700, exist_ok=True)
    return subprocess.Popen(
        ["dbus-run-session", "--", "mutter", "--headless", "--wayland", "--no-x11",
         "--virtual-monitor", "3840x2160", "--wayland-display", f"turnpad-{os.getpid()}-{name}",
         "--", sys.executable, str(TESTS / script), *map(str, arguments)],
        env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
    )


def complaints(errors):
    """What GTK and Python complained about on stderr."""
    found = [line.strip() for line in errors.splitlines()
             if any(sign in line for sign in ("Gtk-CRITICAL", "Gtk-WARNING", "Adwaita-CRITICAL", "GLib-GObject-CRITICAL"))]
    # A failing signal handler only prints its traceback.
    if "Traceback (most recent call last)" in errors:
        found.append(f"an exception in the app\n{errors[-2000:]}")
    return found
