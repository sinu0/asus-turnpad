"""Which keys the shortcut field of the action editor takes (config_app/function_dialogs.py)."""

import importlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    # Pins the GTK and Libadwaita versions.
    importlib.import_module("config_app.main")
    from gi.repository import Gdk

    from config_app.function_dialogs import FunctionDialogs
except (ImportError, ValueError):  # pragma: no cover
    FunctionDialogs = None

# evdev codes; the hardware keycode of a key event is 8 more.
LEFTCTRL, LEFTSHIFT, C, RIGHTCTRL, LEFTMETA = 29, 42, 46, 97, 125


@unittest.skipIf(FunctionDialogs is None, "needs GTK 4 and Libadwaita")
class ShortcutCaptureTest(unittest.TestCase):
    def test_a_modifier_alone_waits_for_the_key(self):
        for code in (LEFTCTRL, LEFTSHIFT, RIGHTCTRL, LEFTMETA):
            with self.subTest(code=code):
                self.assertEqual(FunctionDialogs._event_keys(0, code + 8, Gdk.ModifierType(0)), [])
        self.assertEqual(FunctionDialogs._event_keys(0, C + 8, Gdk.ModifierType.CONTROL_MASK), ["KEY_LEFTCTRL", "KEY_C"])

    def test_meta_is_no_laptop_hotkey(self):
        self.assertFalse(FunctionDialogs._is_laptop_hotkey("KEY_LEFTMETA"))
        self.assertFalse(FunctionDialogs._is_laptop_hotkey("KEY_F12"))
        self.assertTrue(FunctionDialogs._is_laptop_hotkey("KEY_VOLUMEUP"))


if __name__ == "__main__":
    unittest.main()
