import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from desktop import active_window
from desktop.active_window import ActiveWindow, Backend, Context, WindowInfo

try:
    from gi.repository import GLib
except ImportError:
    GLib = None

DBUS_DAEMON = shutil.which("dbus-daemon")

# A stand-in for GNOME Shell exporting the property the backend reads.
FAKE_SHELL = r"""
from gi.repository import Gio, GLib

info = Gio.DBusNodeInfo.new_for_xml('''<node><interface name="org.gnome.Shell">
  <property name="focusWindow" type="a{sv}" access="read"/>
</interface></node>''').interfaces[0]
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
bus.register_object(
    "/org/gnome/Shell", info, None,
    lambda *_args: GLib.Variant("a{sv}", {"title": GLib.Variant("s", "Doc - Krita")}), None,
)
bus.call_sync(
    "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
    GLib.Variant("(su)", ("org.gnome.Shell", 4)), None, Gio.DBusCallFlags.NONE, -1, None,
)
print("ready", flush=True)
GLib.MainLoop().run()
"""

KRITA = WindowInfo("krita", "/usr/bin/krita", "Krita")
NOTHING = WindowInfo()


class ActiveWindowTest(unittest.TestCase):
    def setUp(self):
        self.now = 100.0

    def detector(self, session, *backends, display=None):
        return ActiveWindow(Context(session, x11_display=lambda: display, qdbus=None), list(backends),
                            clock=lambda: self.now)

    def test_first_answer_wins_in_order(self):
        calls = []

        def empty(_context):
            calls.append("empty")
            return WindowInfo()

        def found(_context):
            calls.append("found")
            return KRITA

        detector = self.detector("wayland", Backend("a", ("wayland",), empty), Backend("b", ("wayland",), found))
        self.assertEqual(detector.query(), KRITA)
        self.assertEqual(calls, ["empty", "found"])

    def test_failing_backend_rests_longer_each_time_and_comes_back(self):
        calls = []
        works = False

        def flaky(_context):
            calls.append(self.now)
            if not works:
                raise FileNotFoundError("tool missing")
            return KRITA

        detector = self.detector("wayland", Backend("flaky", ("wayland",), flaky))
        for _ in range(240):  # two minutes of polls
            self.assertEqual(detector.query(), NOTHING)
            self.now += 0.5
        self.assertEqual([call - 100 for call in calls], [0, 2, 6, 14, 30, 60, 90])
        works = True
        self.assertEqual(detector.query(), KRITA)
        works = False  # one hiccup after an answer costs two seconds again
        self.assertEqual(detector.query(), NOTHING)
        works = True
        self.assertEqual(detector.query(), NOTHING)
        self.now += 2
        self.assertEqual(detector.query(), KRITA)

    def test_x11_errors_do_not_rest(self):
        answers = [ValueError("BadWindow"), KRITA]
        x11 = Backend("x11", ("x11",), mock.Mock(side_effect=answers), rests=False)
        detector = self.detector("x11", x11, display=object())
        self.assertEqual(detector.query(), NOTHING)
        self.assertEqual(detector.query(), KRITA)

    def test_a_hanging_tool_is_given_up(self):
        with mock.patch.object(active_window, "TIMEOUT_S", 0.1), self.assertRaises(subprocess.TimeoutExpired):
            active_window._output(["sleep", "10"])

    def test_niri_without_a_focused_window_is_no_failure(self):
        answers = ["null", '{"pid": 0, "title": "Krita"}']
        detector = self.detector("wayland", Backend("niri", ("wayland",), active_window.niri))
        with mock.patch.object(active_window, "_output", lambda _command: answers.pop(0)):
            self.assertEqual(detector.query(), NOTHING)
            self.assertEqual(detector.query(), WindowInfo(title="Krita"))

    def test_the_compositors_name_the_application(self):
        with mock.patch.object(active_window, "binary_from_pid", lambda pid: f"/proc/{pid}" if pid else None):
            for backend, answer, expected in (
                (active_window.niri, {"app_id": "org.gnome.Meld", "pid": 7, "title": "a : b"}, ("org.gnome.Meld", "/proc/7", "a : b")),
                (active_window.hyprland, {"class": "Google-chrome", "pid": 7, "title": "Tab"}, ("Google-chrome", "/proc/7", "Tab")),
                (active_window.hyprland, {}, NOTHING),
                (active_window.sway, self.tree({"app_id": "foot", "pid": 7, "name": "~"}), ("foot", "/proc/7", "~")),
                # An X11 window on sway.
                (active_window.sway, self.tree({"app_id": None, "window_properties": {"class": "resolve"}, "pid": 7, "name": "Edit"}),
                 ("resolve", "/proc/7", "Edit")),
                (active_window.sway, {"nodes": [{"name": "nothing has the focus"}]}, NOTHING),
            ):
                with self.subTest(backend=backend.__name__, answer=answer), \
                        mock.patch.object(active_window, "_output", lambda _command: json.dumps(answer)):
                    self.assertEqual(backend(Context("wayland", qdbus=None)), expected)

    @staticmethod
    def tree(window):
        """swaymsg's tree with ``window`` in focus."""
        return {"name": "root", "nodes": [{"name": "1", "nodes": [], "floating_nodes": [{**window, "focused": True}]}]}

    @unittest.skipUnless(importlib.util.find_spec("Xlib"), "needs python-xlib")
    def test_x11_names_the_window_class(self):
        properties = {"_NET_ACTIVE_WINDOW": [99], "_NET_WM_NAME": "Inbox".encode(), "_NET_WM_PID": [os.getpid()]}
        window = mock.Mock()
        window.get_full_property = lambda name, _type: mock.Mock(value=properties[name])
        window.get_wm_class.return_value = ("google-chrome", "Google-chrome")
        display = mock.Mock(intern_atom=lambda name: name, create_resource_object=lambda _kind, _id: window)
        display.screen.return_value.root = window
        binary = os.path.realpath(sys.executable)
        context = Context("x11", x11_display=lambda: display, qdbus=None)
        self.assertEqual(active_window.x11(context), ("Google-chrome", binary, "Inbox"))
        window.get_wm_class.return_value = None
        self.assertEqual(active_window.x11(context), (None, binary, "Inbox"))

    def test_x11_needs_an_open_display(self):
        x11 = Backend("x11", ("x11",), lambda _context: WindowInfo("x-window"), rests=False)
        wayland = Backend("w", ("wayland",), lambda _context: WindowInfo("wayland-window"))
        self.assertEqual(self.detector("x11", x11, wayland, display=object()).query().app_id, "x-window")
        # Without a display the driver used to try the Wayland tools.
        self.assertEqual(self.detector("x11", x11, wayland).query().app_id, "wayland-window")
        self.assertEqual(self.detector(None, x11, wayland).query().app_id, "wayland-window")

    def test_registered_backends(self):
        from desktop.active_window import BACKENDS

        self.assertEqual([item.name for item in BACKENDS], ["x11", "kde", "gnome", "niri", "sway", "hyprland"])
        self.assertEqual([item.name for item in BACKENDS if not item.rests], ["x11"])


@unittest.skipIf(GLib is None or DBUS_DAEMON is None, "needs PyGObject and dbus-daemon")
class GnomeBackendTest(unittest.TestCase):
    """The gnome backend against a fake Shell on a private session bus."""

    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.daemon = subprocess.Popen(
            [DBUS_DAEMON, "--session", "--nofork", "--print-address"],
            stdout=subprocess.PIPE, text=True,
        )
        self.address = self.daemon.stdout.readline().strip()
        self.assertTrue(self.address, "dbus-daemon printed no address")
        # Only for this test: the backend must never see the real session bus.
        environment = mock.patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS=self.address)
        environment.start()
        self.addCleanup(environment.stop)
        self.shell = None
        active_window._session_bus = None

    def tearDown(self):
        if active_window._session_bus is not None:
            active_window._session_bus.close_sync(None)
            active_window._session_bus = None
        if self.shell is not None:
            self.shell.terminate()
            self.shell.wait(5)
            self.shell.stdout.close()
        self.daemon.terminate()
        self.daemon.wait(5)
        self.daemon.stdout.close()
        self.home.cleanup()

    def start_shell(self):
        env = dict(os.environ, HOME=self.home.name, PYTHONWARNINGS="ignore::DeprecationWarning")
        self.shell = subprocess.Popen(
            [sys.executable, "-c", FAKE_SHELL], env=env, stdout=subprocess.PIPE, text=True,
        )
        self.assertEqual(self.shell.stdout.readline().strip(), "ready")

    def detector(self):
        return ActiveWindow(Context("wayland", qdbus=None), [Backend("gnome", ("wayland",), active_window.gnome)])

    def test_reads_the_focused_window_title(self):
        self.start_shell()
        self.assertEqual(active_window.gnome(Context("wayland", qdbus=None)), WindowInfo(title="Doc - Krita"))
        self.assertEqual(self.detector().query(), WindowInfo(title="Doc - Krita"))

    def test_without_shell_the_backend_fails(self):
        with self.assertRaises(GLib.Error):
            active_window.gnome(Context("wayland", qdbus=None))
        detector = self.detector()
        self.assertEqual(detector.query(), NOTHING)
        self.assertEqual(detector.failures["gnome"], 1)


if __name__ == "__main__":
    unittest.main()
