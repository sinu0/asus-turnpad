"""The touchpad off while a finger is on the dial, and the user's setting back afterwards."""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from desktop.touchpad_events import Switch  # noqa: E402
from dial_gesture import CalibrationSession  # noqa: E402
from driver import calibration, pointer_hold, updates, worker  # noqa: E402
from driver.state import state  # noqa: E402
from tests.driver_case import DriverTestCase, set_state  # noqa: E402

STATE_DIR = pointer_hold.STATE_DIR  # tests use another one


class Touchpad(Switch):
    """A desktop's setting that outlives the driver, with failures on demand."""

    ON, OFF = "enabled", "disabled"

    def __init__(self, value, name="gnome"):
        self.name, self.value = name, value
        self.broken = self.lost = False
        self.writes = []

    def read(self):
        if self.broken:
            raise OSError("no answer")
        return self.value

    def write(self, value):
        if self.broken:
            raise OSError("no answer")
        self.writes.append(value)
        if not self.lost:
            self.value = value


class PointerCase(DriverTestCase):
    def setUp(self):
        super().setUp()
        self.clock, self.queued, self.timers = 100.0, [], []
        self.replace(worker, enqueue_action=lambda job, required=False: self.queued.append(job))
        self.replace(pointer_hold, monotonic=lambda: self.clock)
        case = self

        class Timer:
            def __init__(self, seconds, job):
                self.job = job
                case.timers.append(self)

            def start(self):
                pass

        self.replace(pointer_hold.threading, Timer=Timer)

    def start_driver(self, *touchpads):
        """A new process: what the old one knew is gone, the files and the desktop stay."""
        self.fresh_state()
        self.queued.clear()
        self.timers.clear()
        set_state(touchpad_switches=list(touchpads))

    def run_queue(self):
        while self.queued:
            self.queued.pop(0)()

    def touch(self):
        pointer_hold.hold()
        pointer_hold.release()
        self.run_queue()


class SettingTest(PointerCase):
    def test_the_users_own_setting_comes_back(self):
        for value in ("enabled", "disabled-on-external-mouse"):
            touchpad = Touchpad(value)
            self.start_driver(touchpad)
            pointer_hold.hold()
            self.assertEqual(touchpad.value, "disabled")
            pointer_hold.release()
            self.assertEqual(touchpad.value, value)

    def test_a_touchpad_the_user_switched_off_is_left_alone(self):
        touchpad = Touchpad("disabled")
        self.start_driver(touchpad)
        self.touch()
        self.assertEqual(touchpad.writes, [])
        self.start_driver(touchpad)
        pointer_hold.restore_at_start()
        self.assertEqual(touchpad.writes, [])

    def test_a_touch_before_the_setting_is_confirmed_keeps_it(self):
        touchpad = Touchpad("disabled-on-external-mouse")
        self.start_driver(touchpad)
        pointer_hold.hold()
        pointer_hold.release()
        pointer_hold.hold()
        self.run_queue()
        self.assertEqual(touchpad.value, "disabled")
        self.touch()
        self.assertEqual(touchpad.value, "disabled-on-external-mouse")
        self.assertIsNone(state.touchpad_before)


class CrashTest(PointerCase):
    def files(self):
        return os.listdir(pointer_hold.STATE_DIR)

    def test_the_next_start_gives_the_setting_back(self):
        touchpad = Touchpad("disabled-on-external-mouse")
        self.start_driver(touchpad)
        pointer_hold.hold()
        self.assertEqual(self.files(), ["touchpad-off-gnome.json"])
        self.start_driver(touchpad)
        pointer_hold.restore_at_start()
        self.run_queue()
        self.assertEqual(touchpad.value, "disabled-on-external-mouse")
        self.assertEqual(self.files(), [])

    def test_another_desktop_does_not_take_the_setting_for_its_own(self):
        gnome, kwin = Touchpad("enabled"), Touchpad("enabled", name="kwin")
        self.start_driver(gnome)
        pointer_hold.hold()
        self.start_driver(kwin)
        pointer_hold.restore_at_start()
        self.touch()
        self.start_driver(gnome)
        pointer_hold.restore_at_start()
        self.assertEqual(gnome.value, "enabled")

    def test_the_file_survives_a_reboot(self):
        self.assertEqual(STATE_DIR, os.path.join(
            os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "asus-turnpad"))

    def test_the_exit_does_not_need_the_action_thread(self):
        touchpad = Touchpad("enabled")
        self.start_driver(touchpad)
        pointer_hold.hold()
        pointer_hold.restore_at_exit()
        self.assertEqual((touchpad.value, self.files()), ("enabled", []))


class FailureTest(PointerCase):
    def test_a_setting_that_did_not_arrive_is_given_back_again(self):
        touchpad = Touchpad("enabled")
        self.start_driver(touchpad)
        pointer_hold.hold()
        touchpad.lost = True
        pointer_hold.release()
        self.run_queue()
        self.assertEqual(touchpad.value, "disabled")
        self.assertIsNotNone(state.touchpad_before)
        self.assertEqual(len(os.listdir(pointer_hold.STATE_DIR)), 1)

        touchpad.lost = False
        self.timers.pop().job()
        self.run_queue()
        self.assertEqual(touchpad.value, "enabled")
        self.assertEqual((self.timers, os.listdir(pointer_hold.STATE_DIR)), ([], []))

    def test_one_failure_does_not_end_the_switching(self):
        touchpad = Touchpad("enabled")
        self.start_driver(touchpad)
        touchpad.broken = True
        self.touch()
        touchpad.broken = False
        self.touch()  # it rests, the input loop does not wait for it at every touch
        self.assertEqual(touchpad.writes, [])
        self.clock += pointer_hold.RETRY_SECONDS
        self.touch()
        self.assertEqual(touchpad.writes, ["disabled", "enabled"])

    def test_the_next_way_is_asked_when_one_fails(self):
        first, second = Touchpad("enabled"), Touchpad("enabled", name="xinput")
        first.broken = True
        self.start_driver(first, second)
        self.touch()
        self.assertEqual(second.writes, ["disabled", "enabled"])


class CalibrationTest(PointerCase):
    """Guided calibration whose settings app went away."""

    def test_the_pointer_comes_back_without_a_touch(self):
        touchpad = Touchpad("enabled")
        self.start_driver(touchpad)
        self.replace_everywhere(time=lambda: self.clock)
        set_state(pending_calibration="start")
        self.assertTrue(updates.driver_updates_pending())
        updates.process_pending_driver_updates()
        self.assertEqual(touchpad.value, "disabled")
        self.assertFalse(updates.driver_updates_pending())

        self.clock += CalibrationSession.TIMEOUT_SECONDS + 1
        self.assertTrue(updates.driver_updates_pending())
        updates.process_pending_driver_updates()
        self.assertIsNone(state.calibration)
        self.assertEqual(touchpad.value, "enabled")

    def test_a_touch_after_the_time_ends_it_too(self):
        self.start_driver()
        self.replace_everywhere(time=lambda: self.clock)
        calibration.start_calibration()
        self.clock += CalibrationSession.TIMEOUT_SECONDS + 1
        calibration.calibration_frame(1, 1, True, False)
        self.assertIsNone(state.calibration)


if __name__ == "__main__":
    unittest.main()
