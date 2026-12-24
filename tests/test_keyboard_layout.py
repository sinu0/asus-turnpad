"""Keyboard layout names for the keymap the driver compiles without pywayland."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from desktop import keyboard_layout


class KeyboardLayoutTest(unittest.TestCase):
    def test_gnome_sources(self):
        self.assertEqual(keyboard_layout.from_gnome([("xkb", "pl"), ("xkb", "us")], []),
                         {"layout": "pl,us"})
        self.assertEqual(
            keyboard_layout.from_gnome([("xkb", "de+nodeadkeys"), ("ibus", "anthy"), ("xkb", "us")],
                                       ["ctrl:nocaps", "compose:ralt"]),
            {"layout": "de,us,us", "variant": "nodeadkeys,,", "options": "ctrl:nocaps,compose:ralt"})

    def test_gnome_without_xkb_sources(self):
        self.assertIsNone(keyboard_layout.from_gnome([]))
        self.assertIsNone(keyboard_layout.from_gnome([("ibus", "anthy")]))

    def test_gnome_keeps_at_most_four_layouts(self):
        sources = [("xkb", name) for name in ("us", "pl", "de", "fr", "cz")]
        self.assertEqual(keyboard_layout.from_gnome(sources), {"layout": "us,pl,de,fr"})

    def test_localectl(self):
        text = """System Locale: LANG=pl_PL.UTF-8
    VC Keymap: pl2
   X11 Layout: pl,us
    X11 Model: pc105
  X11 Variant: ,dvorak
  X11 Options: grp:alt_shift_toggle
"""
        self.assertEqual(keyboard_layout.from_localectl(text),
                         {"model": "pc105", "layout": "pl,us", "variant": ",dvorak", "options": "grp:alt_shift_toggle"})
        self.assertIsNone(keyboard_layout.from_localectl("System Locale: LANG=C.UTF-8\n    VC Keymap: (unset)\n"))
        self.assertIsNone(keyboard_layout.from_localectl(None))
        for nothing in ("(unset)", "n/a"):
            self.assertIsNone(keyboard_layout.from_localectl(f"    X11 Layout: {nothing}\n"))

    def test_environment(self):
        self.assertEqual(keyboard_layout.from_environment({"XKB_DEFAULT_LAYOUT": "fr", "XKB_DEFAULT_VARIANT": "bepo"}),
                         {"layout": "fr", "variant": "bepo"})
        self.assertIsNone(keyboard_layout.from_environment({"XKB_DEFAULT_VARIANT": "bepo"}))

    def test_order_and_fallback(self):
        outputs = {"localectl": None}
        gnome = {"sources": [("xkb", "pl")], "xkb-options": []}
        settings = SimpleNamespace(get_value=lambda key: SimpleNamespace(unpack=lambda: gnome[key]))
        used = {"XDG_CURRENT_DESKTOP": "GNOME"}

        # The settings are there on every desktop; Plasma does not read them.
        with mock.patch.object(keyboard_layout, "_output", lambda command: outputs[command[0]]), \
                mock.patch.object(keyboard_layout, "open_settings", lambda _schema, environ: settings if environ == used else None):
            self.assertEqual(keyboard_layout.rule_names({}), ({"layout": "us"}, "default"))
            self.assertEqual(keyboard_layout.rule_names({"XKB_DEFAULT_LAYOUT": "fr"})[0], {"layout": "fr"})
            outputs["localectl"] = "   X11 Layout: cz\n"
            self.assertEqual(keyboard_layout.rule_names({"XKB_DEFAULT_LAYOUT": "fr"}), ({"layout": "cz"}, "localectl"))
            self.assertEqual(keyboard_layout.rule_names(used)[0]["layout"], "pl")

    def test_names_compile(self):
        try:
            import xkb
        except OSError:
            self.skipTest("libxkbcommon is not installed")
        names = keyboard_layout.from_gnome([("xkb", "de+nodeadkeys"), ("ibus", "anthy"), ("xkb", "pl")],
                                           ["ctrl:nocaps"])
        keymap = xkb.Context(no_environment_names=True).keymap_new_from_names(**names)
        self.assertEqual(keymap.num_layouts(), 3)
        self.assertEqual(keymap.layout_get_name(2), "Polish")


if __name__ == "__main__":
    unittest.main()
