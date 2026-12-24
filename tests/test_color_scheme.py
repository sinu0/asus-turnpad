"""desktop/color_scheme.py against a fake portal on a private session bus."""

import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

try:
    from gi.repository import Gio, GLib

    from desktop import color_scheme
except (ImportError, ValueError):
    Gio = None

DBUS_DAEMON = shutil.which("dbus-daemon")

# Without service directories, so that the real portal is never started here.
BUS_CONFIG = """<busconfig><type>session</type><listen>unix:tmpdir=/tmp</listen><policy context="default">
<allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>"""
PORTAL_XML = """<node><interface name="org.freedesktop.portal.Settings">
<method name="ReadOne"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
</interface></node>"""


@unittest.skipIf(Gio is None or DBUS_DAEMON is None, "needs PyGObject and dbus-daemon")
class LatePortalTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        config = Path(directory.name) / "bus.conf"
        config.write_text(BUS_CONFIG)
        daemon = subprocess.Popen([DBUS_DAEMON, f"--config-file={config}", "--nofork", "--print-address"],
                                  stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (daemon.terminate(), daemon.wait(5), daemon.stdout.close()))
        self.address = daemon.stdout.readline().strip()

    def connect(self):
        bus = Gio.DBusConnection.new_for_address_sync(
            self.address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
            None, None)
        self.addCleanup(bus.close_sync, None)
        return bus

    def wait_for(self, condition):
        deadline = time.monotonic() + 5
        while not condition() and time.monotonic() < deadline:
            GLib.MainContext.default().iteration(False) or time.sleep(0.005)
        self.assertTrue(condition())

    def test_a_portal_that_starts_and_answers_late_is_still_followed(self):
        with mock.patch.object(Gio, "bus_get_sync", lambda *_args, bus=self.connect(): bus), \
                mock.patch.object(color_scheme.ColorScheme, "_watch_gsettings"):
            scheme = color_scheme.ColorScheme()
        changes = []
        scheme.on_changed(lambda: changes.append(scheme.prefers_dark()))
        self.assertFalse(scheme.prefers_dark())

        portal, asked = self.connect(), []
        portal.register_object(color_scheme.PORTAL_PATH, Gio.DBusNodeInfo.new_for_xml(PORTAL_XML).interfaces[0],
                               lambda *args: asked.append(args[-1]), None, None)
        portal.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                         GLib.Variant("(su)", (color_scheme.PORTAL_NAME, 4)), None, Gio.DBusCallFlags.NONE, 2000, None)
        self.wait_for(lambda: asked)
        self.assertEqual(changes, [])  # nobody waits for the answer
        asked[0].return_value(GLib.Variant("(v)", (GLib.Variant("u", color_scheme.PREFER_DARK),)))
        self.wait_for(lambda: changes)

        for value in (color_scheme.PREFER_DARK, 2):
            portal.emit_signal(None, color_scheme.PORTAL_PATH, color_scheme.PORTAL_INTERFACE, "SettingChanged",
                               GLib.Variant("(ssv)", (color_scheme.NAMESPACE, color_scheme.KEY, GLib.Variant("u", value))))
        self.wait_for(lambda: len(changes) == 2)
        self.assertEqual(changes, [True, False])


if __name__ == "__main__":
    unittest.main()
