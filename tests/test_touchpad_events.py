"""Switching the touchpad off per desktop, with stand-ins for its programs and settings."""

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from desktop import gnome_settings, touchpad_events

TOUCHPAD = "ASCF1A00:00 2808:0220 Touchpad"


class FakeSettings:
    def __init__(self, value="enabled"):
        self.value = self.saved = value
        self.hangs = False

    def get_string(self, _key):
        return self.value

    def set_string(self, _key, value):
        self.value = value
        if not self.hangs:
            self.saved = value
        return True

    def sync(self):
        # dconf drops a change it could not save.
        self.value = self.saved


class SwitchesTest(unittest.TestCase):
    def names(self, desktop, session_type="wayland", settings=True):
        with mock.patch.object(gnome_settings, "open_settings", self.open_settings(settings)):
            found = touchpad_events.switches_for(session_type, TOUCHPAD, "event5", {"XDG_CURRENT_DESKTOP": desktop})
        return [switch.name for switch in found]

    def open_settings(self, there):
        def opened(_schema, environ):
            return FakeSettings() if there and not gnome_settings.current_desktops(environ) & gnome_settings.NOT_READ_BY else None
        return opened

    def test_only_what_the_desktop_reads(self):
        self.assertEqual(self.names("ubuntu:GNOME"), ["gnome"])
        self.assertEqual(self.names("Budgie"), ["gnome"])
        self.assertEqual(self.names("KDE"), ["kwin"])
        self.assertEqual(self.names("sway"), ["sway"])
        self.assertEqual(self.names("Hyprland"), ["hyprland"])
        self.assertEqual(self.names("niri"), [])
        self.assertEqual(self.names("COSMIC"), [])

    def test_x11_programs_only_on_x11(self):
        self.assertEqual(self.names("XFCE", "x11", settings=False), ["xinput", "synclient"])
        self.assertEqual(self.names("", "wayland", settings=False), [])

    def test_x11_programs_first_where_nobody_reads_gnomes_settings(self):
        for desktop in ("XFCE", "X-Cinnamon", "i3", ""):
            self.assertEqual(self.names(desktop, "x11"), ["xinput", "synclient", "gnome"])
        self.assertEqual(self.names("GNOME", "x11"), ["gnome", "xinput", "synclient"])

    def test_gnome_settings_are_not_opened_where_nothing_reads_them(self):
        for desktop in ("KDE", "sway", "Hyprland", "niri", "pop:COSMIC"):
            self.assertIsNone(gnome_settings.open_settings("org.gnome.desktop.input-sources", {"XDG_CURRENT_DESKTOP": desktop}))


class ProgramTest(unittest.TestCase):
    def setUp(self):
        self.ran, self.answers = [], {}
        patcher = mock.patch.object(touchpad_events, "_output", self.output)
        patcher.start()
        self.addCleanup(patcher.stop)

    def output(self, command):
        self.ran.append(command)
        return self.answers.get(command[0], "")

    def test_sway(self):
        self.answers["swaymsg"] = json.dumps([
            {"name": TOUCHPAD, "identifier": "10248:544:keyboard"},
            {"name": TOUCHPAD, "identifier": "10248:544:touchpad", "libinput": {"send_events": "disabled_on_external_mouse"}},
        ])
        switch = touchpad_events.SwaySwitch(TOUCHPAD)
        self.assertEqual(switch.read(), "disabled_on_external_mouse")
        switch.write("disabled")
        self.assertEqual(self.ran[-1], ["swaymsg", "input", "10248:544:touchpad", "events", "disabled"])

    def test_hyprland_tells_errors_in_its_answer_only(self):
        switch = touchpad_events.HyprlandSwitch(TOUCHPAD)
        self.answers["hyprctl"] = "ok\n"
        switch.write(False)
        self.assertEqual(self.ran, [["hyprctl", "eval", 'hl.device({ name = "ascf1a00:00-2808:0220-touchpad", enabled = false })']])
        self.assertTrue(switch.holds(False))
        self.answers["hyprctl"] = "eval is only supported with the lua config manager"
        self.assertRaises(ValueError, switch.write, True)
        self.assertEqual(self.ran[-1], ["hyprctl", "keyword", "device[ascf1a00:00-2808:0220-touchpad]:enabled", "true"])
        self.assertFalse(switch.holds(True))  # so the driver tries again

    def test_x11(self):
        self.answers["xinput"] = "\tDevice Enabled (187):\t1\n"
        xinput = touchpad_events.XinputSwitch(TOUCHPAD)
        self.assertIs(xinput.read(), True)
        xinput.write(False)
        self.assertEqual(self.ran[-1], ["xinput", "disable", TOUCHPAD])
        self.answers["synclient"] = "    TapButton1 = 1\n    TouchpadOff             = 1\n"
        self.assertEqual(touchpad_events.SynclientSwitch().read(), touchpad_events.SynclientSwitch.OFF)


class KWinSwitchTest(unittest.TestCase):
    def test_the_device_property_is_read_and_set(self):
        from gi.repository import GLib

        from desktop import active_window

        calls = []

        class Bus:
            def call_sync(self, name, path, interface, method, parameters, *_rest):
                calls.append((name, path, interface, method, parameters.unpack()))
                return GLib.Variant("(v)", (GLib.Variant("b", True),)) if method == "Get" else GLib.Variant("()", ())

        with mock.patch.object(active_window, "_session_connection", Bus):
            switch = touchpad_events.KWinSwitch("event5")
            self.assertIs(switch.read(), True)
            switch.write(False)
        device = ("org.kde.KWin", "/org/kde/KWin/InputDevice/event5", "org.freedesktop.DBus.Properties")
        self.assertEqual(calls, [
            (*device, "Get", ("org.kde.KWin.InputDevice", "enabled")),
            (*device, "Set", ("org.kde.KWin.InputDevice", "enabled", False)),
        ])


class GnomeSwitchTest(unittest.TestCase):
    def test_a_change_dconf_did_not_save_does_not_hold(self):
        settings = FakeSettings("disabled")
        switch = touchpad_events.GnomeSwitch(settings)
        settings.hangs = True
        switch.write("enabled")
        self.assertEqual(switch.read(), "enabled")
        self.assertFalse(switch.holds("enabled"))
        settings.hangs = False
        switch.write("enabled")
        self.assertTrue(switch.holds("enabled"))


if __name__ == "__main__":
    unittest.main()
