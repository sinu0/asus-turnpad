"""Shortcuts by character: which keys the driver presses in other keyboard layouts."""

import os
import sys
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("XKB_LOG_LEVEL", "critical")

import xkb  # noqa: E402
from config.schema import MacroStep, SpaceMouseAction, StepType, _default_config  # noqa: E402
from driver import actions, characters, keymap, publish, spacemouse, virtual_device, worker  # noqa: E402
from driver.state import state  # noqa: E402
from tests.driver_case import DriverTestCase, set_state  # noqa: E402


def table(layout, active=0):
    compiled = xkb.Context(no_environment_names=True).keymap_new_from_names(layout=layout)
    return characters.table_from_keymap(compiled, active)


class FakeDevice:
    def __init__(self):
        self.enabled, self.sent = [], []

    def enable(self, key):
        self.enabled.append(key.name)

    def send_events(self, events):
        self.sent += [(event.code.name, event.value) for event in events if event.code.name.startswith("KEY_")]


class CharacterTest(DriverTestCase):
    def setUp(self):
        super().setUp()
        self.device = FakeDevice()
        set_state(dev=self.device, udev=self.device, gui_config=_default_config())
        self.replace(virtual_device, reset_udev_device=lambda: None)

    def use(self, layout, active=0):
        compiled = xkb.Context(no_environment_names=True).keymap_new_from_names(layout=layout)
        set_state(keyboard_state=compiled.state_new(), gnome_current_layout_index=active)
        keymap.wl_load_keymap_state()

    def pressed(self, *names):
        return [key.name for key in virtual_device.resolve_evdev_keys([f"KEY_{name}" for name in names])]

    def test_letters_follow_the_layout(self):
        for layout, undo, select_all in (
            ("us", "KEY_Z", "KEY_A"), ("pl", "KEY_Z", "KEY_A"), ("de", "KEY_Y", "KEY_A"), ("fr", "KEY_W", "KEY_Q"),
        ):
            with self.subTest(layout=layout):
                self.use(layout)
                self.assertEqual(self.pressed("LEFTCTRL", "Z"), ["KEY_LEFTCTRL", undo])
                self.assertEqual(self.pressed("LEFTCTRL", "A"), ["KEY_LEFTCTRL", select_all])

    def test_a_character_brings_the_modifiers_it_needs(self):
        self.use("fr")
        self.assertEqual(self.pressed("LEFTCTRL", "0"), ["KEY_LEFTCTRL", "KEY_LEFTSHIFT", "KEY_0"])
        self.use("de")
        self.assertEqual(self.pressed("LEFTCTRL", "LEFTBRACE"), ["KEY_LEFTCTRL", "KEY_RIGHTALT", "KEY_8"])

    def test_shift_with_punctuation(self):
        self.use("de")
        # Shift + 7 as recorded on this keyboard stays that.
        self.assertEqual(self.pressed("LEFTSHIFT", "7"), ["KEY_LEFTSHIFT", "KEY_7"])
        # "=" needs Shift here, so Ctrl+Shift+= is the Ctrl++ of a US keyboard.
        self.assertEqual(self.pressed("LEFTCTRL", "LEFTSHIFT", "EQUAL"), ["KEY_LEFTCTRL", "KEY_RIGHTBRACE"])

    def test_scripts_without_latin_letters_use_the_latin_layout_as_toolkits_do(self):
        for layout, active, undo in (("ru", 0, "KEY_Z"), ("us,ru", 1, "KEY_Z"), ("ru,de", 0, "KEY_Y"), ("de,ru", 1, "KEY_Y")):
            with self.subTest(layout=layout):
                self.use(layout, active)
                self.assertEqual(self.pressed("LEFTCTRL", "Z"), ["KEY_LEFTCTRL", undo])

    def test_the_layout_gnome_switched_to_counts(self):
        self.use("us,de", 1)
        self.assertEqual(self.pressed("Z"), ["KEY_Y"])
        self.use("us,de", 0)
        self.assertEqual(self.pressed("Z"), ["KEY_Z"])

    def test_keys_without_a_character_and_older_configurations_keep_the_position(self):
        self.use("fr")
        self.assertEqual(self.pressed("LEFTALT", "F4"), ["KEY_LEFTALT", "KEY_F4"])
        state.gui_config.shortcuts_by_character = False
        self.assertEqual(self.pressed("LEFTCTRL", "Z"), ["KEY_LEFTCTRL", "KEY_Z"])

    def test_a_layout_lacking_the_character_keeps_the_position(self):
        self.use("de")
        self.assertNotIn("`", state.character_keys)
        self.assertEqual(self.pressed("LEFTCTRL", "GRAVE"), ["KEY_LEFTCTRL", "KEY_GRAVE"])

    def test_the_virtual_keyboard_gets_the_keys_of_every_keymap(self):
        state.app_shortcuts = {"none": {"Undo": {"macro": [MacroStep(StepType.KEYSTROKE, keys=["KEY_LEFTCTRL", "KEY_Z"])]}}}
        self.use("fr")
        self.assertIn("KEY_W", self.device.enabled)
        self.use("de")
        self.assertIn("KEY_Y", self.device.enabled)

    def test_macros_and_scroll_modifiers_press_them(self):
        self.use("fr")
        actions.execute_config_macro([MacroStep(StepType.KEYSTROKE, keys=["KEY_LEFTCTRL", "KEY_Z"])])
        self.assertEqual(self.device.sent[:2], [("KEY_LEFTCTRL", 1), ("KEY_W", 1)])
        self.device.sent.clear()
        self.replace(actions, sleep=lambda _seconds: None)
        actions.execute_config_macro([MacroStep(StepType.SCROLL, direction="up", value=120, modifiers=["KEY_A"])])
        self.assertEqual(self.device.sent, [("KEY_Q", 1)])

    def test_a_held_key_comes_up_after_the_layout_changed(self):
        self.replace(worker, enqueue_action=lambda job, required=False: job())
        source = SimpleNamespace(held_counts={}, button_keys={}, held_keys=[])
        source.want_keys = lambda: spacemouse.SpaceMouseSource.want_keys(source)
        action = SpaceMouseAction("key_hold", keys=["KEY_Z"])
        self.use("de")
        spacemouse.SpaceMouseSource.hold_key(source, 5, action, True)
        self.assertEqual(publish.driver_state()["keys_held"], ["KEY_Z"])
        self.use("us")
        spacemouse.SpaceMouseSource.hold_key(source, 5, action, False)
        self.assertEqual(self.device.sent, [("KEY_Y", 1), ("KEY_Y", 0)])


class X11TableTest(unittest.TestCase):
    """The keysym lists a German X server gives (checked with Xvfb)."""

    def test_german(self):
        listed = {
            ord("z"): [(29, 0), (29, 2)], ord("7"): [(16, 0), (16, 2)], ord("="): [(19, 1), (19, 3)],
            ord("["): [(17, 4), (17, 6)], characters.ISO_LEVEL3_SHIFT: [(92, 0), (108, 0)],
        }
        display = SimpleNamespace(keysym_to_keycodes=lambda keysym: listed.get(keysym, []))
        found = {character: [key.name for key in keys] for character, keys in characters.table_from_x11(display).items()}
        self.assertEqual(found, {
            "z": ["KEY_Y"], "7": ["KEY_7"], "=": ["KEY_LEFTSHIFT", "KEY_0"], "[": ["KEY_RIGHTALT", "KEY_8"],
        })


class TableTest(unittest.TestCase):
    def test_no_key_a_keyboard_does_not_have(self):
        # xkeyboard-config also has "$" and "(" on keys above 127, which nobody has.
        self.assertEqual([key.name for key in table("de")["$"]], ["KEY_LEFTSHIFT", "KEY_4"])

    def test_shift_is_taken_before_altgr(self):
        self.assertEqual([key.name for key in table("cz")["!"]], ["KEY_LEFTSHIFT", "KEY_APOSTROPHE"])


if __name__ == "__main__":
    unittest.main()
