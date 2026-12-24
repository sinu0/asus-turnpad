"""GNOME's settings (GSettings) for the driver, without starting `gsettings`.

Budgie and Pantheon read the same keys. The compositors of NOT_READ_BY do not,
although the schemas are usually installed there too: what is in them is left
over from another desktop, and writing to them changes nothing.
"""

from __future__ import annotations

import os

READ_BY = {"GNOME", "UNITY", "BUDGIE", "PANTHEON"}
NOT_READ_BY = {"KDE", "SWAY", "HYPRLAND", "NIRI", "COSMIC"}


def current_desktops(environ=None) -> set[str]:
    """The names in XDG_CURRENT_DESKTOP (a colon-separated list), in capitals."""
    environ = os.environ if environ is None else environ
    return set(environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")) - {""}


def open_settings(schema: str, environ=None):
    """The Gio.Settings of ``schema``; None where the desktop does not use it.

    Its "changed" signal runs in the thread-default main context of the caller.
    """
    if current_desktops(environ) & NOT_READ_BY:
        return None
    try:
        from gi.repository import Gio, GLib
    except ImportError:
        return None
    source = Gio.SettingsSchemaSource.get_default()
    # Without the schema Gio.Settings ends the process.
    if source is None or source.lookup(schema, True) is None:
        return None
    try:
        # dconf uses the shared connection, which by default ends the process
        # when the session bus goes away.
        Gio.bus_get_sync(Gio.BusType.SESSION, None).set_exit_on_close(False)
    except GLib.Error:
        pass
    return Gio.Settings.new(schema)
