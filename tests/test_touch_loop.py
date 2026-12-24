"""What the touch loop does beside the dial: the pointer, waiting updates, the
co-activator, lost events, and the way out of the menu without choosing."""

import unittest
from types import SimpleNamespace

from libevdev import EV_ABS, EV_SYN, InputEvent, device

from driver import actions, keymap, pointer_hold, updates
from driver.state import state
from tests.driver_case import set_state
from tests.test_driver_state import TouchCase


# A tap that enters the function of the second sector (the loop starts in the menu).
ENTER_VOLUME = ((600, 400), None)


class TouchLoopTest(TouchCase):
    def setUp(self):
        super().setUp()
        self.pointer_switches = []
        self.replace(pointer_hold, hold=lambda: self.pointer_switches.append("off"), release=lambda: self.pointer_switches.append("on"))

    def test_the_pointer_is_off_only_while_the_finger_is_on_the_dial(self):
        self.touch((600, 200), (605, 205), None)
        self.assertEqual(self.pointer_switches, ["off", "on"])

    def test_waiting_changes_apply_when_the_finger_lifts(self):
        applied = []
        self.replace(updates, process_pending_driver_updates=lambda gesture_idle=True: applied.append(gesture_idle))
        self.touch((600, 200), (605, 205), (610, 210), None)
        # Before each frame, then once more at the end of the gesture.
        self.assertEqual(applied, [True, False, False, False, True])

    def test_the_corner_switches_on_only_with_the_co_activator(self):
        held = []
        self.replace(keymap, are_modifier_keys_pressed=lambda keys: held == keys)
        set_state(dialpad=False, activation_time=0.25, coactivator_keys=["Shift"])
        corner = [(950, 50)] * 5
        self.touch(*corner, None)
        self.assertEqual(self.toggled, [])
        held.append("Shift")
        self.touch(*corner, None)
        self.assertEqual(self.toggled, [False])
        # Switching off needs no key.
        held.clear()
        state.dialpad = True
        self.touch(*corner, None)
        self.assertEqual(self.toggled, [False, True])

    def steps(self, *points):
        turned = []
        self.replace(actions, queue_rotation_action=lambda _shortcuts, direction, *_rest: turned.append(direction))
        self.touch(*ENTER_VOLUME, *points, None)
        self.assertEqual((state.title, state.center_activated), ("Volume", True))
        return turned

    def test_crossing_the_centre_is_no_turn(self):
        across = [(500, 150)] * 4 + [(500, 300)] + [(500, 450)] * 4
        self.assertEqual(self.steps(*across), [])

    def test_a_landing_finger_settles_before_it_turns(self):
        # The first frames of a touch jump while the fingertip flattens.
        landing = [(500, 150), (650, 300)] + [(650, 300)] * 3
        self.assertEqual(self.steps(*landing, None, *landing), [])
        self.assertEqual(self.steps(*[(500, 150)] * 4, (650, 300)), ["clockwise"])

    def test_leaving_the_dial_before_lifting_chooses_nothing(self):
        self.touch((600, 200), (650, 100), (700, 60), None)
        self.assertEqual((state.title, state.center_activated), (None, False))
        self.assertEqual([sent["title"] for sent in self.sent if "title" in sent], ["Menu", "Zoom", "Menu", "Menu"])

    def test_a_sloppy_lift_at_the_edge_still_chooses(self):
        # 200 is the ring's radius: 1.1 of it, straight up.
        self.touch((500, 150), (500, 80), None)
        self.assertEqual((state.title, state.center_activated), ("Zoom", True))

    def test_a_finger_that_comes_back_highlights_again(self):
        self.touch((600, 200), (700, 60), (600, 200), None)
        self.assertEqual((state.title, state.center_activated), ("Zoom", True))

    def test_leaving_the_dial_keeps_a_function_and_an_open_list(self):
        self.touch(*ENTER_VOLUME, (600, 200), (700, 60), None)
        self.assertEqual((state.title, state.center_activated), ("Volume", True))
        self.focus("org.gnome.Nautilus.desktop")
        self.touch((600, 400), None, (600, 200), (700, 60), None)
        self.assertEqual((state.submenu, state.title), ("Display", "Brightness"))

    def test_a_lift_among_lost_events_ends_the_touch(self):
        lift = [InputEvent(EV_ABS.ABS_MT_TRACKING_ID, -1), InputEvent(EV_SYN.SYN_REPORT, 0)]

        def events():
            frame = self.frames.pop(0)
            if frame == "lost":
                raise device.EventsDroppedException
            yield from frame

        set_state(d_t=SimpleNamespace(events=events, sync=lambda: iter(lift)))
        landing = [InputEvent(EV_ABS.ABS_MT_TRACKING_ID, 7), InputEvent(EV_ABS.ABS_MT_POSITION_X, 600),
                   InputEvent(EV_ABS.ABS_MT_POSITION_Y, 200), InputEvent(EV_SYN.SYN_REPORT, 0)]
        self.frames += [landing, "lost", [], []]
        self.touch()
        self.assertEqual(self.pointer_switches, ["off", "on"])
        self.assertEqual(self.sent[-1], {"touching": False})
        self.assertFalse(state.gesture_running)


if __name__ == "__main__":
    unittest.main()
