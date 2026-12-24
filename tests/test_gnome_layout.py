"""Following the keyboard layout GNOME switches to, and the driver on after a lost bus."""

import os
import subprocess
import sys
import unittest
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


def schema_installed():
    source = Gio.SettingsSchemaSource.get_default()
    return source is not None and source.lookup(GNOME_SCHEMA, True) is not None


class WaylandLayoutTest(DriverTestCase):
    def setUp(self):
        super().setUp()
        self.loads, self.compiled = [], []
        self.replace(keymap, wl_load_keymap_state=lambda: self.loads.append(state.gnome_current_layout_index),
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


class X11LayoutTest(DriverTestCase):
    def test_setxkbmap_runs_once_per_change(self):
        ran = []
        self.replace(keymap.subprocess, call=lambda command: ran.append(command[1]))
        set_state(display=object(), display_var=":0")
        keymap.take_gnome_layout([PL, DE], [], 0)  # the X server started with it
        keymap.take_gnome_layout([PL, DE], [], 1)
        keymap.take_gnome_layout([PL, DE], [DE, PL], 1)
        keymap.take_gnome_layout([PL, DE], [PL, DE], 1)
        self.assertEqual(ran, ["de", "pl"])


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
