import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.key_characters import CHARACTERS, KEYS  # noqa: E402
from config.labels import KNOWN_KEYS, icon_for_title, keys_to_text, order_keys, parse_keys  # noqa: E402


class ParseKeysTest(unittest.TestCase):
    def test_reads_typed_shortcuts(self):
        self.assertEqual(parse_keys("F12"), (["KEY_F12"], []))
        self.assertEqual(parse_keys("Ctrl+F12"), (["KEY_LEFTCTRL", "KEY_F12"], []))
        self.assertEqual(parse_keys("ctrl shift z"), (["KEY_LEFTCTRL", "KEY_LEFTSHIFT", "KEY_Z"], []))
        self.assertEqual(parse_keys("Ctrl + ["), (["KEY_LEFTCTRL", "KEY_LEFTBRACE"], []))
        self.assertEqual(parse_keys("KEY_LEFTALT KEY_LEFT"), (["KEY_LEFTALT", "KEY_LEFT"], []))

    def test_reads_the_plus_key(self):
        zoom_in = ["KEY_LEFTCTRL", "KEY_EQUAL"]
        for text, keys in (
            ("Ctrl++", zoom_in), ("Ctrl +", zoom_in), ("Ctrl + + ", zoom_in), ("Ctrl+Plus", zoom_in),
            ("+", zoom_in[1:]), ("Ctrl+", zoom_in[:1]), ("Ctrl+-", ["KEY_LEFTCTRL", "KEY_MINUS"]),
        ):
            with self.subTest(text=text):
                self.assertEqual(parse_keys(text), (keys, []))

    def test_puts_modifiers_first(self):
        self.assertEqual(parse_keys("F12+Ctrl")[0], ["KEY_LEFTCTRL", "KEY_F12"])
        self.assertEqual(order_keys(["KEY_Z", "KEY_LEFTSHIFT", "KEY_Z"]), ["KEY_LEFTSHIFT", "KEY_Z"])

    def test_reports_unknown_words(self):
        self.assertEqual(parse_keys("Hyper+Q"), (["KEY_Q"], ["Hyper"]))
        self.assertEqual(parse_keys("F99")[1], ["F99"])

    def test_text_reads_back(self):
        keys = ["KEY_LEFTCTRL", "KEY_LEFTMETA", "KEY_PAGEUP", "KEY_LEFTBRACE", "KEY_BACKSLASH",
                "KEY_LEFT", "KEY_EQUAL", "KEY_HOME", "KEY_SYSRQ", "KEY_F12"]
        self.assertEqual(parse_keys(keys_to_text(keys)), (keys, []))
        self.assertEqual(keys_to_text(["KEY_LEFTCTRL", "KEY_F12"]), "Ctrl+F12")
        # Old configurations store raw evdev codes.
        self.assertEqual(keys_to_text(["29", "KEY_Z"]), "Ctrl+Z")


class IconRulesTest(unittest.TestCase):
    # tests/test_overlay_look.py compares every rule with the Shell's dial.
    def test_first_rule_wins(self):
        self.assertEqual(icon_for_title("Lock screen"), "system-lock-screen-symbolic")
        self.assertEqual(icon_for_title("Mute volume"), "audio-volume-muted-symbolic")
        self.assertEqual(icon_for_title("Something else"), "input-dialpad-symbolic")


class KeyCharactersTest(unittest.TestCase):
    def test_every_name_is_a_known_key_with_its_own_character(self):
        self.assertLessEqual(set(CHARACTERS), KNOWN_KEYS)
        self.assertEqual(len(KEYS), len(CHARACTERS))


if __name__ == "__main__":
    unittest.main()
