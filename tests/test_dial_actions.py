"""What a turn or a tap does on the action thread: macro steps, programs and the shown value."""

import dataclasses
import subprocess
import time
import unittest

from libevdev import EV_KEY, EV_REL

import launch
from config.presets import volume, zoom_wheel
from config.schema import DialPadConfig, MacroStep, Profile, Segment, StepType
from driver import actions, dial, virtual_device
from driver.state import state
from tests.driver_case import DialCase, DriverTestCase

run_command = subprocess.Popen


class MacroStepTest(DriverTestCase):
    def setUp(self):
        super().setUp()
        self.keys, self.wheel = [], []
        self.replace(virtual_device, send_key_event=self.keys.append, hold_scroll_modifiers=lambda _keys: False,
                     send_wheel=lambda codes, notches, high: self.wheel.append((codes[0], notches, high)))

    def test_brightness_and_volume_go_the_way_they_say(self):
        for kind, up, down in ((StepType.BRIGHTNESS, EV_KEY.KEY_BRIGHTNESSUP, EV_KEY.KEY_BRIGHTNESSDOWN),
                               (StepType.VOLUME, EV_KEY.KEY_VOLUMEUP, EV_KEY.KEY_VOLUMEDOWN)):
            with self.subTest(kind=kind):
                self.keys.clear()
                actions.execute_config_macro([MacroStep(type=kind, direction="up", value=2),
                                              MacroStep(type=kind, direction="down", value=1)])
                self.assertEqual(self.keys, [up, up, down])

    def test_a_scroll_keeps_its_axis_direction_and_speed(self):
        def scroll(direction, multiplier=1, axis=None):
            actions.execute_config_macro([MacroStep(type=StepType.SCROLL, direction=direction, value=120, axis=axis)], multiplier)
            return self.wheel.pop()
        self.assertEqual(scroll("up"), (EV_REL.REL_WHEEL, 1, 120))
        self.assertEqual(scroll("down", 2), (EV_REL.REL_WHEEL, -2, -240))
        self.assertEqual(scroll("right", axis="horizontal"), (EV_REL.REL_HWHEEL, 1, 120))
        # Less than a notch is only told to applications that scroll smoothly.
        self.assertEqual(scroll("down", 0.5), (EV_REL.REL_WHEEL, 0, -60))


class LauncherTest(DriverTestCase):
    def test_only_the_last_program_of_a_launcher_is_not_waited_for(self):
        waits = []
        self.replace(launch, run=lambda argv, wait=launch.WAIT_SECONDS: waits.append((argv[-1], wait)))
        steps = [MacroStep(type=StepType.SHELL, script="first"), MacroStep(type=StepType.COMMAND, program="last", args=[])]
        entry = {"center": [{"macro": steps}], "clockwise": [{"macro": steps}]}
        actions.run_menu_action(entry, set(), "Start")
        self.assertEqual(waits, [("first", launch.WAIT_SECONDS), ("last", 0)])
        # Turning steps run one after the other: each may read what the one before wrote.
        waits.clear()
        actions.run_shortcut(entry, "clockwise", set())
        self.assertEqual([wait for _name, wait in waits], [launch.WAIT_SECONDS] * 2)

    def test_a_program_that_stays_open_does_not_hold_the_next_action(self):
        self.replace(subprocess, Popen=run_command)
        self.replace(launch.shutil, which=lambda _name: None)
        started = time.monotonic()
        actions.run_menu_action({"center": [{"macro": [MacroStep(type=StepType.SHELL, script="sleep 1.5")]}]}, set(), "Start")
        self.assertLess(time.monotonic() - started, 1)


class ShownValueTest(DialCase):
    """The value of a function comes from a command that can be missing or slow."""

    def setUp(self):
        super().setUp()
        query, send = actions.get_current_value, actions.send_function_value
        monitor = dataclasses.replace(volume(), title="Monitor", value_command="echo 55")
        self.load_dial(DialPadConfig(profiles=[Profile(name="Default", segments=[monitor, zoom_wheel()])]))
        self.replace(actions, get_current_value=query, send_function_value=send,
                     run_shortcut=lambda shortcuts, direction, *_args, **_kwargs: shortcuts[direction][0])
        self.replace(subprocess, Popen=run_command)
        self.focus(None)
        dial.enter_named_function("Monitor")
        self.entry = state.app_specific_shortcuts["Monitor"]
        self.sent.clear()

    def turn(self):
        actions.run_rotation_action(self.entry, "clockwise", set(), 1, "Monitor", True, self.entry)

    def values(self):
        return [(sent.get("value"), sent.get("unit")) for sent in self.sent]

    def test_the_value_shows_on_choosing_and_on_turning(self):
        self.queued.pop()()
        self.turn()
        self.assertEqual(self.values(), [("55", "%")] * 2)

    def test_a_missing_program_shows_no_value(self):
        self.entry["value"] = "turnpad-no-such-program 2>/dev/null | tr -d %"
        self.queued.pop()()
        self.assertEqual(self.sent, [])
        self.turn()
        self.assertEqual(self.sent, [{"input": "clockwise", "title": "Monitor"}])

    def test_a_late_value_does_not_replace_what_the_dial_shows_now(self):
        for leave in (dial.leave_function, lambda: dial.enter_named_function("Zoom")):
            with self.subTest(leave=leave):
                dial.enter_named_function("Monitor")
                leave()
                self.sent.clear()
                actions.send_function_value(self.entry, "Monitor")
                self.turn()
                self.assertEqual(self.sent, [])
        # Only highlighted in the menu again.
        dial.return_to_multifunction_menu()
        dial.highlight_menu_slice(0)
        self.sent.clear()
        actions.send_function_value(self.entry, "Monitor")
        self.assertEqual((state.title, self.sent), ("Monitor", []))

    def test_steps_that_waited_do_not_run_once_the_dial_is_off(self):
        ran = []
        self.replace(actions, run_shortcut=lambda *args, **_kwargs: ran.append(args))
        state.dialpad = False
        self.turn()
        self.assertEqual(ran, [])


class ReservedTitleTest(DialCase):
    """"Menu" is the overlay's word for nothing selected."""

    def test_a_function_or_group_named_menu_can_be_chosen(self):
        config = DialPadConfig(profiles=[Profile(name="Default", segments=[
            dataclasses.replace(volume(), title="Menu"),
            Segment(title="More", items=[dataclasses.replace(volume(), title="Menu")]),
        ])])
        self.load_dial(config)
        self.focus(None)
        dial.highlight_menu_slice(0)
        self.assertTrue(dial.select_multifunction_segment())
        self.assertTrue(state.center_activated)
        # Nor may a turn show it by that name.
        self.replace(actions, run_shortcut=lambda shortcuts, direction, *_args, **_kwargs: shortcuts[direction][0])
        actions.run_rotation_action(state.app_specific_shortcuts[state.title], "clockwise", set(), 1, state.title, True, {})
        self.assertNotIn("Menu", [sent.get("title") for sent in self.sent[-3:]])
        # By the name the user gave it, from Control and the SpaceMouse buttons.
        dial.return_to_multifunction_menu()
        self.assertTrue(dial.enter_named_function("Menu"))
        dial.open_group_list("More")
        self.assertTrue(dial.select_multifunction_segment())
        self.assertEqual((state.submenu, state.title.strip()), ("More", "Menu"))

    def test_a_group_named_menu_opens(self):
        self.load_dial(DialPadConfig(profiles=[Profile(name="Default", segments=[Segment(title="Menu", items=[volume()])])]))
        self.focus(None)
        self.assertTrue(dial.open_group_list("Menu"))
        self.assertEqual(state.title, "Volume")

    def test_a_single_function_named_menu_has_a_title(self):
        self.load_dial(DialPadConfig(profiles=[Profile(
            name="Default", mode="single", single_function="Menu", segments=[dataclasses.replace(volume(), title="Menu")])]))
        self.focus(None)
        self.assertEqual(state.title, "Menu ")


if __name__ == "__main__":
    unittest.main()
