"""Runs a script that opens the settings app in a private session (tools/private_session.py)."""

import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "tools"))

from private_session import AVAILABLE, PrivateSession  # noqa: E402, F401


def start(script, *arguments):
    """Start tests/<script>; its finish() gives the exit status and what it wrote to stderr."""
    return PrivateSession([sys.executable, TESTS / script, *arguments], "3840x2160")


def complaints(errors):
    """What GTK and Python complained about on stderr."""
    found = [line.strip() for line in errors.splitlines()
             if any(sign in line for sign in ("Gtk-CRITICAL", "Gtk-WARNING", "Adwaita-CRITICAL", "GLib-GObject-CRITICAL"))]
    # A failing signal handler only prints its traceback.
    if "Traceback (most recent call last)" in errors:
        found.append(f"an exception in the app\n{errors[-2000:]}")
    return found
