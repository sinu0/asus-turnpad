"""Whether the driver is on the session bus, and the banner that says so on every page."""

import threading

from gi.repository import Adw, Gio, GLib, GObject

from config.identity import APP_NAME, DBUS_NAME
from config_app.diagnostics_report import command_runner
from config_app.session_status import RESTART_ADVICE, SETUP_ADVICE, SETUP_COMMAND, in_input_group, is_set_up

# A restart takes the driver off the bus for a moment.
GRACE_MS = 3000
START, COPY = "Start", "Copy the command"


class DriverWatch:
    """``banner`` shows while no driver runs. Its button calls ``start()``, or copies the
    setup command while the one-time setup is missing; ``changed()`` runs whenever the
    driver comes or goes."""

    def __init__(self, start, changed):
        self.banner = Adw.Banner()
        self._describe(True)
        self.banner.connect("button-clicked", lambda banner: self._pressed(banner, start))
        self._changed = changed
        self._running = False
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

    def another_banner(self):
        """The same banner for a dialog, which covers the window's."""
        banner = Adw.Banner()
        for name in ("title", "button-label", "revealed"):
            self.banner.bind_property(name, banner, name, GObject.BindingFlags.SYNC_CREATE)
        banner.connect("button-clicked", lambda _banner: self.banner.emit("button-clicked"))
        return banner

    def _describe(self, set_up, failed=False):
        self._set_up = set_up
        advice = RESTART_ADVICE if failed else "Settings are saved and apply when it starts."
        self.banner.set_title(f"The {APP_NAME} driver {'did not start' if failed else 'is not running'}. "
                              + (advice if set_up else SETUP_ADVICE))
        self.banner.set_button_label(START if set_up else COPY)

    def _pressed(self, banner, start):
        if self._set_up:
            start()
        else:
            banner.get_clipboard().set(SETUP_COMMAND)
            banner.set_button_label("Copied")

    def _end_grace(self):
        if self._grace:
            GLib.source_remove(self._grace)
            self._grace = 0

    def _appeared(self, *_args):
        self._end_grace()
        self._running = True
        self.banner.set_revealed(False)
        self._changed()

    def _vanished(self, *_args):
        self._end_grace()
        self._running = False
        self._grace = GLib.timeout_add(GRACE_MS, self._show)
        self._changed()

    def _show(self):
        self._grace = 0
        self.look()
        return GLib.SOURCE_REMOVE

    def look(self, failed=None):
        """Show the banner with what to do. After a start in vain ``failed(text)`` says it too."""
        # Asks systemd: not in the main loop.
        threading.Thread(target=lambda: GLib.idle_add(self._reveal, self._is_set_up(), failed), daemon=True).start()

    @staticmethod
    def _is_set_up():
        return is_set_up(command_runner(), in_input_group())

    def _reveal(self, set_up, failed):
        if failed is not None or not self._running:
            self._describe(set_up, failed is not None)
            self.banner.set_revealed(not self._running)
        if failed is not None:
            failed(self.banner.get_title())
        return GLib.SOURCE_REMOVE
