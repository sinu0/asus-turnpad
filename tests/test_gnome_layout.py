"""Following the keyboard layout GNOME or KWin switches to, and the driver on after a lost bus."""

import os
import shutil
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gi.repository import Gio  # noqa: E402

import backlight  # noqa: E402
from desktop import gnome_settings  # noqa: E402
from desktop.keyboard_layout import GNOME_SCHEMA  # noqa: E402
from driver import keymap  # noqa: E402
from driver.state import state  # noqa: E402
from tests.driver_case import DriverTestCase, set_state  # noqa: E402

PL, DE = ("xkb", "pl"), ("xkb", "de+nodeadkeys")

# Prints what follow_gnome_sources() reports; a second Gio.Settings plays GNOME.
FOLLOW = """
import sys, threading, time
from gi.repository import Gio, GLib
from desktop import keyboard_layout
seen = []
def changed(*values):
    print(*values, flush=True)
    seen.append(values)
threading.Thread(target=keyboard_layout.follow_gnome_sources, args=(changed,), daemon=True).start()
gnome = Gio.Settings.new(keyboard_layout.GNOME_SCHEMA)
def wait(count):
    end = time.monotonic() + 10
    while len(seen) < count and time.monotonic() < end:
        time.sleep(0.01)
wait(1)
gnome.set_value("sources", GLib.Variant("a(ss)", [("xkb", "pl"), ("xkb", "de")]))
wait(2)
gnome.set_value("mru-sources", GLib.Variant("a(ss)", [("xkb", "de"), ("xkb", "pl")]))
wait(3)
"""

# Prints what follow_kwin() reports while this process plays KWin, with a second
# layout added after the driver's start.
FOLLOW_KWIN = """
import threading, time
from gi.repository import Gio, GLib
from desktop import keyboard_layout
seen, now = [], [0]
node = Gio.DBusNodeInfo.new_for_xml('<node><interface name="org.kde.KeyboardLayouts"><method name="getLayout">'
    '<arg type="u" direction="out"/></method><signal name="layoutChanged"><arg type="u"/></signal></interface></node>')
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
threading.Thread(target=keyboard_layout.follow_kwin, args=(seen.append,), daemon=True).start()
def wait(count):
    end = time.monotonic() + 10
    while len(seen) < count and time.monotonic() < end:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.005)
time.sleep(0.3)
bus.register_object("/Layouts", node.interfaces[0], lambda *call: call[-1].return_value(GLib.Variant("(u)", tuple(now))), None, None)
Gio.bus_own_name_on_connection(bus, "org.kde.keyboard", Gio.BusNameOwnerFlags.NONE, None, None)
wait(1)
now[0] = 1
bus.emit_signal(None, "/Layouts", "org.kde.KeyboardLayouts", "layoutChanged", GLib.Variant("(u)", (1,)))
wait(2)
print(seen)
"""


def schema_installed():
    source = Gio.SettingsSchemaSource.get_default()
    return source is not None and source.lookup(GNOME_SCHEMA, True) is not None


class WaylandLayoutTest(DriverTestCase):
    def setUp(self):
        super().setUp()
        self.loads, self.compiled = [], []
        self.replace(keymap, wl_load_keymap_state=lambda: self.loads.append(state.layout_index),
                     load_keymap_from_rule_names=lambda: self.compiled.append(state.gnome_sources))
        self.replace(keymap.subprocess, call=lambda *_a, **_k: self.fail("no program is started on Wayland"))
        set_state(keyboard_state=object())

    def test_the_source_used_last_is_the_layout(self):
        keymap.take_gnome_layout([PL, DE], [], 0)
        self.assertEqual(self.loads, [])
        keymap.take_gnome_layout([PL, DE], [DE, PL], 0)
        keymap.take_gnome_layout([PL, DE], [DE, PL], 0)
        keymap.take_gnome_layout([PL, DE], [PL, DE], 0)
        self.assertEqual(self.loads, [1, 0])

    def test_other_sources_make_a_keymap_of_the_drivers_own_new(self):
        keymap.take_gnome_layout([PL], [], 0)
        keymap.take_gnome_layout([PL, DE], [], 0)
        self.assertEqual(self.compiled, [])  # the compositor sends its own
        state.keymap_from_names = True
        keymap.take_gnome_layout([DE], [], 0)
        self.assertEqual(self.compiled, [[DE]])

    def test_plasma_asks_kwin(self):
        followed = []
        self.replace(keymap.keyboard_layout, follow_kwin=followed.append, follow_gnome_sources=followed.append)
        for desktop, session, follower in (
            ("KDE", "wayland", keymap.use_layout), ("KDE", "x11", keymap.take_gnome_layout), ("GNOME", "wayland", keymap.take_gnome_layout),
        ):
            state.xdg_session_type = session
            with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": desktop}):
                keymap.follow_layout()
            self.assertEqual(followed.pop(), follower)


class X11LayoutTest(DriverTestCase):
    def test_a_new_layout_after_the_start_counts(self):
        codes = SimpleNamespace(MappingNotify=34, MappingKeyboard=1)
        loads, events = [], [SimpleNamespace(type=codes.MappingNotify, count=1, request=codes.MappingKeyboard)]

        def next_event():
            state.stop_threads = len(events) == 1
            return events.pop()

        self.replace(keymap, load_evdev_keys_for_x11=lambda: loads.append(True))
        set_state(keymap_loaded=True, display=SimpleNamespace(next_event=next_event, refresh_keyboard_mapping=lambda _event: None))
        with mock.patch.object(keymap, "Xlib", SimpleNamespace(X=codes), create=True):  # not there without python-xlib
            keymap.load_keymap_listener_x11()
        self.assertEqual(loads, [True])

    def test_setxkbmap_runs_once_per_change(self):
        ran = []
        self.replace(keymap.subprocess, call=lambda command: ran.append(command[1]))
        set_state(display=object(), display_var=":0")
        keymap.take_gnome_layout([PL, DE], [], 0)  # the X server started with it
        keymap.take_gnome_layout([PL, DE], [], 1)
        keymap.take_gnome_layout([PL, DE], [DE, PL], 1)
        keymap.take_gnome_layout([PL, DE], [PL, DE], 1)
        self.assertEqual(ran, ["de", "pl"])


class KWinTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("dbus-run-session"), "dbus-run-session is not installed")
    def test_the_layout_now_and_after_a_switch(self):
        done = subprocess.run(["dbus-run-session", "--", sys.executable, "-c", FOLLOW_KWIN], env={**os.environ, "PYTHONPATH": ROOT},
                              capture_output=True, text=True, timeout=40, check=True)
        self.assertEqual(done.stdout.splitlines()[-1], "[0, 1]")


class GnomeSettingsTest(unittest.TestCase):
    @unittest.skipUnless(schema_installed(), "gsettings-desktop-schemas is not installed")
    def test_changes_arrive_without_asking(self):
        environ = {**os.environ, "GSETTINGS_BACKEND": "memory", "XDG_CURRENT_DESKTOP": "GNOME", "PYTHONPATH": ROOT,
                   "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent"}
        done = subprocess.run([sys.executable, "-c", FOLLOW], env=environ, capture_output=True, text=True, timeout=40, check=True)
        self.assertEqual(done.stdout.splitlines()[-1], "[('xkb', 'pl'), ('xkb', 'de')] [('xkb', 'de'), ('xkb', 'pl')] 0")

    def test_the_end_of_a_bus_does_not_end_the_driver(self):
        # Both use GLib's shared connections, which end the process by default.
        for opened in (
            lambda: gnome_settings.open_settings(GNOME_SCHEMA, {"XDG_CURRENT_DESKTOP": "GNOME"}),
            backlight.KeyboardBacklight,
        ):
            connection = mock.Mock()
            connection.call_sync.return_value.unpack.return_value = (3,)
            with mock.patch.object(Gio, "bus_get_sync", return_value=connection), mock.patch.object(Gio.Settings, "new"), \
                    mock.patch.object(Gio.SettingsSchemaSource, "get_default"):
                opened()
            connection.set_exit_on_close.assert_called_once_with(False)


if __name__ == "__main__":
    unittest.main()
