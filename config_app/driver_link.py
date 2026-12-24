"""Talking to the driver: its D-Bus methods, restarting its service and the layout it runs with."""

from pathlib import Path

from gi.repository import Gio, GLib

from config.identity import DBUS_INTERFACE, DBUS_NAME, DBUS_PATH, DRIVER_SERVICE
from config_app.app_part import AppPart
from config_app.session_status import SETUP_ADVICE
from layout_detect import detect_layout

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# A unit past its start limit only starts again after reset-failed. A driver that dies
# at once still counts as started, so it is looked at a moment later. One process for
# all, so it also ends well when the window closes meanwhile.
RESTART_SCRIPT = """
systemctl --user reset-failed "$0"
systemctl --user restart "$0" && sleep 2 && exec systemctl --user is-active --quiet "$0"
"""


class DriverLink(AppPart):
    """Mixin of the settings app's Application (main.py), which holds the state and saves."""

    def _get_session_bus(self):
        if self._session_bus is not None:
            return self._session_bus
        try:
            self._session_bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error:
            return None
        return self._session_bus

    def _call_driver(self, method, reply="(b)", callback=None):
        connection = self._get_session_bus()
        if connection is None:
            if callback is not None:
                callback(None, None)
            return
        connection.call(
            DBUS_NAME,
            DBUS_PATH,
            DBUS_INTERFACE,
            method,
            None,
            GLib.VariantType.new(reply),
            Gio.DBusCallFlags.NONE,
            3000,
            None,
            callback,
        )

    def _on_reload_reply(self, connection, result, *_user_data, success=None, unreachable=None):
        """Tell why when the driver refused the saved file (it keeps its settings)."""
        try:
            (accepted,) = connection.call_finish(result).unpack()
        except (GLib.Error, AttributeError):
            # No driver on the bus: it reads the file when it starts.
            if unreachable:
                self._toast(unreachable)
            return
        if accepted:
            if success:
                self._toast(success)
            self._refresh_diagnostics()
            return

        def refused(status_connection, status_result, *_args):
            try:
                status = status_connection.call_finish(status_result).unpack()[0]
                error = str(self._unpack_dbus_value(status.get("config_error")) or "")
            except (GLib.Error, AttributeError, IndexError):
                error = ""
            self._toast(f"The driver kept its previous settings: {error}" if error
                        else "The driver kept its previous settings")
            self._refresh_diagnostics()

        self._call_driver("GetStatus", "(a{sv})", refused)

    def _detect_layout(self):
        """Return the layout the installed driver runs with (geometry differs per model)."""
        connection = self._get_session_bus()
        if connection is not None:
            try:
                reply = connection.call_sync(
                    DBUS_NAME, DBUS_PATH, DBUS_INTERFACE, "GetStatus", None,
                    GLib.VariantType.new("(a{sv})"), Gio.DBusCallFlags.NONE, 1500, None,
                )
                layout = reply.unpack()[0].get("layout")
                if layout:
                    return str(layout)
            except GLib.Error:
                pass
        # The service passes the layout as the first argument of dialpad.py.
        for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                args = cmdline.read_bytes().split(b"\0")
            except OSError:
                continue
            for index, arg in enumerate(args[:-1]):
                if arg.endswith(b"dialpad.py") and args[index + 1] not in (b"", b"auto"):
                    return args[index + 1].decode(errors="ignore")
        return detect_layout(PROJECT_ROOT / "layouts")

    def _spawn(self, argv, failed, finished=None):
        """Run a program without waiting; ``finished(ok)`` when it ends."""
        try:
            process = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            self._toast(failed)
            return

        def done(process, result):
            try:
                ok = process.wait_check_finish(result)
            except GLib.Error:
                ok = False
            if finished is not None:
                finished(ok)

        process.wait_check_async(None, done)

    def _restart_driver_soon(self):
        """Restart the driver for a setting it reads at start, once the changes stop."""
        if self._restart_source:
            GLib.source_remove(self._restart_source)

        def restart():
            self._restart_source = 0
            self._restart_driver()
            return GLib.SOURCE_REMOVE

        self._restart_source = GLib.timeout_add(900, restart)

    def _restart_driver(self):
        self._restart_due = not self._store_config()
        if self._restart_due:
            return
        failed = f"The driver did not start. {SETUP_ADVICE}"

        def finished(ok):
            if ok or self._driver_watch is None:
                self._toast("Driver restarted" if ok else failed)
            else:
                self._driver_watch.look(self._toast)
            self._refresh_diagnostics()

        self._spawn(["sh", "-c", RESTART_SCRIPT, DRIVER_SERVICE], failed, finished)

    def _reload_driver(self):
        if not self._store_config():
            return

        def done(connection, result):
            self._on_reload_reply(
                connection, result,
                success="The driver takes the configuration", unreachable="Driver is not reachable over D-Bus",
            )

        self._call_driver("ReloadConfig", callback=done)

    @staticmethod
    def _unpack_dbus_value(value):
        return value.unpack() if isinstance(value, GLib.Variant) else value
