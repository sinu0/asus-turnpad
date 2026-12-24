"""Waiting in the scripts that use the settings app: generators, each yield lets the main loop run."""

import time

from gi.repository import Adw

# A slow computer gets this long; the check then says what is missing.
PATIENCE_SECONDS = 5


def until(ready):
    end = time.monotonic() + PATIENCE_SECONDS
    while not ready() and time.monotonic() < end:
        yield


def settled():
    """Time for GTK to lay the rows out and scroll to the focus."""
    for _tick in range(6):
        yield


def opened(dialog):
    """Libadwaita 1.5 does not close a dialog before it is up, which is when it gives out
    the focus. A question has the focus at once."""
    yield from until(dialog.get_focus)
    if isinstance(dialog, Adw.AlertDialog):
        yield from settled()


def close(dialog):
    yield from opened(dialog)
    dialog.force_close()
    yield from until(lambda: dialog.get_parent() is None)
