"""The desktop's light/dark preference, on any desktop.

Reads org.freedesktop.appearance color-scheme from the XDG desktop portal
(GNOME, KDE, COSMIC, wlroots desktops with xdg-desktop-portal-gtk…) and
falls back to GNOME's gsettings until a portal answers. The GNOME Shell
extension has its own copy using gsettings, as it runs inside the Shell.
"""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

PORTAL_NAME = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
PORTAL_INTERFACE = "org.freedesktop.portal.Settings"
NAMESPACE = "org.freedesktop.appearance"
KEY = "color-scheme"
GNOME_SCHEMA = "org.gnome.desktop.interface"

# Portal values: 0 no preference, 1 prefer dark, 2 prefer light.
PREFER_DARK = 1


class ColorScheme:
    """prefers_dark() now, and on_changed callbacks when it flips."""

    def __init__(self):
        self._bus = None
        self._portal_value = None
        self._gsettings = None
        self._callbacks: list[Callable[[], None]] = []
        self._watch_gsettings()
        try:
            self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error:
            return
        self._bus.signal_subscribe(
            PORTAL_NAME, PORTAL_INTERFACE, "SettingChanged", PORTAL_PATH, None,
            Gio.DBusSignalFlags.NONE, self._on_portal_changed,
        )
        # At login the portal may start after us and take long to answer: it is
        # asked when it is on the bus, and gsettings answers until it has.
        Gio.bus_watch_name_on_connection(
            self._bus, PORTAL_NAME, Gio.BusNameWatcherFlags.AUTO_START, self._ask_portal, None,
        )

    def prefers_dark(self) -> bool:
        if self._portal_value is not None:
            return self._portal_value == PREFER_DARK
        if self._gsettings is not None:
            return self._gsettings.get_string(KEY) == "prefer-dark"
        return False

    def on_changed(self, callback: Callable[[], None]) -> None:
        self._callbacks.append(callback)

    def _notify(self):
        for callback in self._callbacks:
            callback()

    def _ask_portal(self, connection, _name, _owner):
        connection.call(
            PORTAL_NAME, PORTAL_PATH, PORTAL_INTERFACE, "ReadOne",
            GLib.Variant("(ss)", (NAMESPACE, KEY)), GLib.VariantType("(v)"),
            Gio.DBusCallFlags.NONE, GLib.MAXINT32, None, self._on_portal_answer,  # no time limit
        )

    def _on_portal_answer(self, connection, result):
        try:
            self._set_portal_value(int(connection.call_finish(result).unpack()[0]))
        except (GLib.Error, TypeError, ValueError):
            pass  # an older portal, or one without this setting

    def _on_portal_changed(self, _connection, _sender, _path, _interface, _signal, parameters):
        namespace, key, value = parameters.unpack()
        if namespace == NAMESPACE and key == KEY:
            self._set_portal_value(int(value))

    def _set_portal_value(self, value: int):
        before = self.prefers_dark()
        self._portal_value = value
        if self.prefers_dark() != before:
            self._notify()

    def _watch_gsettings(self):
        source = Gio.SettingsSchemaSource.get_default()
        if source is None or source.lookup(GNOME_SCHEMA, True) is None:
            return
        self._gsettings = Gio.Settings.new(GNOME_SCHEMA)
        self._gsettings.connect(f"changed::{KEY}", self._on_gsettings_changed)

    def _on_gsettings_changed(self, *_args):
        if self._portal_value is None:  # else the portal reports the same change
            self._notify()
