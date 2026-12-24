"""Whether the driver is on the session bus, and the banner that says so on every page."""

from gi.repository import Adw, Gio, GLib

from config.identity import APP_NAME, DBUS_NAME

# A restart takes the driver off the bus for a moment.
GRACE_MS = 3000


class DriverWatch:
    """``banner`` shows while no driver runs and its button calls ``start()``;
    ``changed()`` runs whenever the driver comes or goes."""

    def __init__(self, start, changed):
        self.banner = Adw.Banner(
            title=f"The {APP_NAME} driver is not running. Settings are saved and apply when it starts.",
            button_label="Start",
        )
        self.banner.connect("button-clicked", lambda _banner: start())
        self._changed = changed
        self._watch = 0
        self._grace = 0

    def start(self):
        self._watch = Gio.bus_watch_name(
            Gio.BusType.SESSION, DBUS_NAME, Gio.BusNameWatcherFlags.NONE, self._appeared, self._vanished,
        )

    def stop(self):
        self._end_grace()
        if self._watch:
            Gio.bus_unwatch_name(self._watch)
            self._watch = 0

    def _end_grace(self):
        if self._grace:
            GLib.source_remove(self._grace)
            self._grace = 0

    def _appeared(self, *_args):
        self._end_grace()
        self.banner.set_revealed(False)
        self._changed()

    def _vanished(self, *_args):
        self._end_grace()
        self._grace = GLib.timeout_add(GRACE_MS, self._show)
        self._changed()

    def _show(self):
        self._grace = 0
        self.banner.set_revealed(True)
        return GLib.SOURCE_REMOVE
