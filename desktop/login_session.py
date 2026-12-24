"""Whether the user is at this session: not while it is locked or another user's
session is in front.

logind (org.freedesktop.login1, system bus) knows both: ``Active`` and
``LockedHint``. Some lock programs (swaylock) do not set the hint, and without
logind the user always counts as present.
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable

from config.identity import SLUG

log = logging.getLogger(SLUG)

SERVICE = "org.freedesktop.login1"
# The driver is a service of the user's, outside the session: logind names the
# user's graphical session.
USER_PATH = "/org/freedesktop/login1/user/self"
USER_INTERFACE = "org.freedesktop.login1.User"
SESSION_INTERFACE = "org.freedesktop.login1.Session"
PROPERTIES = "org.freedesktop.DBus.Properties"
TIMEOUT_MS = 500


def system_connection():
    """A system bus connection of our own: the shared Gio.bus_get_sync() one
    ends the process when the bus goes away."""
    from gi.repository import Gio

    return Gio.DBusConnection.new_for_address_sync(
        Gio.dbus_address_get_for_bus_sync(Gio.BusType.SYSTEM, None),
        Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
        None, None,
    )


class LoginSession:
    """Calls ``on_change(away)`` when the user leaves the session or is back, at
    once when it is left already. Changes arrive in the default GLib main context."""

    def __init__(self, on_change: Callable[[bool], None], connection_factory=system_connection):
        self.away = False
        self._on_change = on_change
        # Changes arrive on another thread, also during the first look.
        self._lock = threading.Lock()
        try:
            from gi.repository import Gio

            self._bus = connection_factory()
            # Of every object of logind: after the next login the user's session is another one.
            self._bus.signal_subscribe(
                SERVICE, PROPERTIES, "PropertiesChanged", None, None, Gio.DBusSignalFlags.NONE, lambda *_signal: self._look(),
            )
        except Exception as error:
            log.info("The lock screen and other users' sessions are not followed: %s", error)
            return
        self._look()

    def _get(self, path: str, interface: str, name: str) -> Any:
        from gi.repository import Gio, GLib

        return self._bus.call_sync(
            SERVICE, path, PROPERTIES, "Get", GLib.Variant("(ss)", (interface, name)),
            GLib.VariantType("(v)"), Gio.DBusCallFlags.NONE, TIMEOUT_MS, None,
        ).unpack()[0]

    def _look(self) -> None:
        with self._lock:
            try:
                session = self._get(USER_PATH, USER_INTERFACE, "Display")[1]
                away = self._get(session, SESSION_INTERFACE, "LockedHint") or not self._get(session, SESSION_INTERFACE, "Active")
            except Exception as error:
                log.debug("logind tells no session of the user: %s", error)
                away = False
            if away != self.away:
                self.away = away
                self._on_change(away)
