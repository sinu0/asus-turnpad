"""The mouse as the driver reads it: its event nodes, lost events, and when it is grabbed."""

import logging
import types
import unittest

from libevdev import EV_KEY, EV_REL, InputEvent, device

from config.schema import MouseConfig
from driver import dial, loops, publish, sources, updates
from driver.state import state
from mouse_dial import MouseNodes, find_mouse, same_device
from tests.driver_case import DriverTestCase, set_state

F13 = EV_KEY.KEY_F13
LEFT = EV_KEY.BTN_LEFT

# A wired gaming mouse: remapped buttons arrive on its keyboard part.
SPLIT_MOUSE = '''N: Name="AT Translated Set 2 keyboard"
P: Phys=isa0060/serio0/input0
H: Handlers=sysrq kbd event3
B: KEY=402000000 3803078f800d001 feffffdfffefffff fffffffffffffffe

N: Name="Logitech G502 HERO Gaming Mouse"
P: Phys=usb-0000:00:14.0-5/input0
H: Handlers=mouse0 event5
B: KEY=ffff0000 0 0 0 0
B: REL=1943

N: Name="Logitech G502 HERO Gaming Mouse Keyboard"
P: Phys=usb-0000:00:14.0-5/input1
H: Handlers=sysrq kbd event6
B: KEY=1000000000007 ff9f207ac14057ff febeffdfffefffff fffffffffffffffe
'''


class SplitMouseTest(unittest.TestCase):
    def test_the_key_of_the_keyboard_part_belongs_to_the_mouse(self):
        for name in ("", "Logitech G502 HERO Gaming Mouse"):
            self.assertEqual(find_mouse(SPLIT_MOUSE, name, F13.value), MouseNodes("event5", "event6"))
        self.assertEqual(find_mouse(SPLIT_MOUSE, "", EV_KEY.BTN_SIDE.value), MouseNodes("event5", "event5"))

    def test_another_keyboard_is_not_a_part_of_it(self):
        elsewhere = SPLIT_MOUSE.replace("14.0-5/input1", "14.0-6/input1")
        self.assertIsNone(find_mouse(elsewhere, "", F13.value))
        self.assertEqual(find_mouse(elsewhere, "G502", F13.value), MouseNodes("event5", None))

    def test_devices_behind_one_receiver_are_told_apart(self):
        self.assertTrue(same_device("usb-0000:0b:00.3-2/input1:1", "usb-0000:0b:00.3-2/input2:1"))
        self.assertFalse(same_device("usb-0000:0b:00.3-2/input1:1", "usb-0000:0b:00.3-2/input2:2"))
        self.assertFalse(same_device("", ""))


class FakeNode:
    """An evdev node that gives the events a test puts in; ``dropped`` ones only through sync()."""

    def __init__(self, name, desktop):
        self.name = name
        self.fd = types.SimpleNamespace(close=lambda: desktop.append(f"{name} closed"))
        self.desktop = desktop  # what the desktop gets from this node
        self.grabbed = False
        self.pending, self.dropped = [], []

    def grab(self):
        self.grabbed = True

    def ungrab(self):
        self.grabbed = False

    def give(self, events):
        self.pending.extend(events)
        if not self.grabbed:
            self.desktop.extend((event.code.name, event.value) for event in events)

    def events(self):
        pending, self.pending = self.pending, []
        yield from pending
        if self.dropped:
            raise device.EventsDroppedException()

    def sync(self):
        dropped, self.dropped = self.dropped, []
        yield from dropped


class MouseSourceTest(DriverTestCase):
    """listen_input_sources() with one scripted step per pass."""

    def setUp(self):
        super().setUp()
        self.clock, self.steps, self.turns, self.desktop = 1000.0, [], [], []
        self.nodes = {name: FakeNode(name, self.desktop) for name in ("event5", "event6")}
        self.mouse = self.nodes["event5"]
        set_state(gui_config=types.SimpleNamespace(mouse=MouseConfig(device="Mouse")), mouse_mode=True)
        self.replace_everywhere(time=lambda: self.clock, sleep=lambda seconds: self.select([], None, None, seconds))
        self.replace(loops, select=types.SimpleNamespace(select=self.select))
        self.replace(sources, configured_mouse=lambda _code: MouseNodes("event5", "event5"), open_event_node=self.nodes.get)
        self.replace(updates, process_pending_driver_updates=lambda gesture_idle=True: None)
        self.replace(publish, overlay_enabled=lambda: False)
        self.replace(dial, rotate_dial=self.turns.append,
                     toggle_top_right_icon=lambda current: set_state(dialpad=not current))

    def select(self, handles, _write, _error, timeout):
        self.clock += timeout
        if not self.steps:
            state.stop_threads = True
            return [], [], []
        self.steps.pop(0)()
        return [node.fd for node in self.nodes.values() if node.fd in handles and (node.pending or node.dropped)], [], []

    def run_steps(self, *steps):
        self.steps = list(steps)
        loops.listen_input_sources()

    def send(self, *events, node="event5"):
        return lambda: self.nodes[node].give([InputEvent(code, value) for code, value in events])

    def grabbed_after(self, *steps):
        self.run_steps(*steps)
        return self.mouse.grabbed

    def test_a_key_release_lost_in_an_overflow_still_lets_the_mouse_be_grabbed(self):
        def overflow():
            self.mouse.give([InputEvent(F13, 1)])
            self.mouse.dropped = [InputEvent(F13, 0)]

        self.assertTrue(self.grabbed_after(overflow))
        self.assertTrue(state.dialpad)

    def test_a_drag_ends_on_the_desktop_before_the_mouse_is_grabbed(self):
        while_dragging = []
        self.assertTrue(self.grabbed_after(
            self.send((LEFT, 1)),
            self.send((F13, 1), (F13, 0)),
            lambda: while_dragging.extend([state.dialpad, self.mouse.grabbed]),
            self.send((LEFT, 0)),
        ))
        self.assertEqual(while_dragging, [True, False])
        self.assertEqual(self.desktop[-1], ("BTN_LEFT", 0))

    def test_the_key_comes_from_the_keyboard_part_which_stays_with_the_desktop(self):
        self.replace(sources, configured_mouse=lambda _code: MouseNodes("event5", "event6"))
        self.run_steps(
            self.send((EV_KEY.KEY_A, 1), node="event6"),
            self.send((F13, 1), (F13, 0), node="event6"),
            self.send((EV_REL.REL_WHEEL, -1)),
        )
        self.assertTrue(state.dialpad)
        self.assertEqual(self.turns, ["clockwise"])
        self.assertTrue(self.mouse.grabbed)
        self.assertFalse(self.nodes["event6"].grabbed)
        sources.close_mouse()
        self.assertEqual(self.desktop[-1], "event6 closed")
        self.assertIsNone(state.mouse_key_device)

    def test_a_mouse_without_the_key_turns_a_dial_switched_on_another_way(self):
        self.replace(sources, configured_mouse=lambda _code: MouseNodes("event5", None))
        self.run_steps(*[lambda: None] * 50, lambda: set_state(dialpad=True), self.send((EV_REL.REL_WHEEL, 1)))
        self.assertEqual(self.turns, ["counterclockwise"])

    def test_the_part_with_the_key_may_appear_a_moment_later(self):
        found = [MouseNodes("event5", None), MouseNodes("event5", "event6")]
        self.replace(sources, configured_mouse=lambda _code: found.pop(0))
        self.run_steps(*[lambda: None] * 50)
        self.assertIs(state.mouse_key_device, self.nodes["event6"])

    def test_a_mouse_without_permission_is_logged_once(self):
        def refuse(_node):
            raise PermissionError("Permission denied")

        nodes = MouseNodes("event5", "event5")
        self.replace(sources, open_event_node=refuse)
        logging.disable(logging.NOTSET)
        with self.assertLogs("asus-turnpad", level="WARNING") as logged:
            self.assertFalse(sources.open_mouse(nodes))
            self.assertFalse(sources.open_mouse(nodes))
        self.assertEqual(len(logged.output), 1)
        self.replace(sources, open_event_node=self.nodes.get)
        self.assertTrue(sources.open_mouse(nodes))
        self.assertEqual(state.mouse_open_error, "")


if __name__ == "__main__":
    unittest.main()
