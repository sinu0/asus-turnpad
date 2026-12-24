"""Which keys the shortcut field of the action editor takes (config_app/key_names.py)."""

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

    from config_app import key_names
except (ImportError, ValueError):  # pragma: no cover
    key_names = None

# evdev codes; the hardware keycode of a key event is 8 more.
LEFTCTRL, LEFTSHIFT, C, RIGHTCTRL, LEFTMETA = 29, 42, 46, 97, 125


@unittest.skipIf(key_names is None, "needs GTK 4 and Libadwaita")
class ShortcutCaptureTest(unittest.TestCase):
    def test_a_modifier_alone_waits_for_the_key(self):
        for code in (LEFTCTRL, LEFTSHIFT, RIGHTCTRL, LEFTMETA):
            with self.subTest(code=code):
                self.assertEqual(key_names.event_keys(0, code + 8, Gdk.ModifierType(0)), [])
        self.assertEqual(key_names.event_keys(0, C + 8, Gdk.ModifierType.CONTROL_MASK), ["KEY_LEFTCTRL", "KEY_C"])

    def test_meta_is_no_laptop_hotkey(self):
        self.assertFalse(key_names.is_laptop_hotkey("KEY_LEFTMETA"))
        self.assertFalse(key_names.is_laptop_hotkey("KEY_F12"))
        self.assertTrue(key_names.is_laptop_hotkey("KEY_VOLUMEUP"))

    def test_a_key_is_stored_under_its_character(self):
        german = "abcdefghijklmnopqrstuvwxyz0123456789,.-+#ß´^<".__contains__
        for layout, name, plain, shifted, typed, expected in (
            ("us", "KEY_Y", "y", "y", german, "KEY_Y"),
            ("de", "KEY_Y", "z", "z", german, "KEY_Z"),
            ("de", "KEY_Z", "y", "y", german, "KEY_Y"),
            ("de", "KEY_SLASH", "-", "_", german, "KEY_MINUS"),
            ("fr", "KEY_Q", "a", "a", german, "KEY_A"),
            ("fr", "KEY_1", "&", "1", german, "KEY_1"),
            ("de", "KEY_F12", "", "", german, "KEY_F12"),
            # Cyrillic: the driver takes the position of a character the layout lacks.
            ("ru", "KEY_C", "с", "с", lambda _character: False, "KEY_C"),
            # No key name stands for "ß", and KEY_MINUS would press the "-" key.
            ("de", "KEY_MINUS", "ß", "?", german, None),
        ):
            with self.subTest(layout=layout, key=name):
                self.assertEqual(key_names.character_key(name, plain, shifted, typed), expected)

    def test_the_captured_key_is_named_by_the_layout(self):
        names = {"KEY_C": "KEY_J"}
        ctrl = Gdk.ModifierType.CONTROL_MASK
        self.assertEqual(key_names.event_keys(0, C + 8, ctrl, names.get), ["KEY_LEFTCTRL", "KEY_J"])
        self.assertIsNone(key_names.event_keys(0, C + 9, ctrl, names.get))


if __name__ == "__main__":
    unittest.main()
