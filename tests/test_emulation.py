"""DialPad emulation on touchpads without a DialPad: geometry, touchpad
detection, configuration and the driver's switching, without hardware."""

import math
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import layout_detect  # noqa: E402
from config.schema import DialPadConfig, EmulationConfig, _decoder, _encoder  # noqa: E402
from dial_gesture import EMULATED_CORNER_MM, emulated_dial  # noqa: E402
from driver import config_file, dial, hardware, publish, remote, updates, worker  # noqa: E402
from driver.state import state  # noqa: E402
from spacenav_client import RestoreFile  # noqa: E402
from tests.driver_case import DriverTestCase, set_state  # noqa: E402


class EmulatedGeometryTest(unittest.TestCase):
    def test_ring_is_centred_and_reaches_every_corner(self):
        dial = emulated_dial(0, 1200, 0, 800, 30)
        self.assertEqual((dial["circle_center_x"], dial["circle_center_y"]), (600, 400))
        radius = dial["circle_diameter"] / 2
        for x, y in ((0, 0), (1200, 0), (0, 800), (1200, 800)):
            self.assertLessEqual(math.hypot(x - 600, y - 400), radius + 1)
        self.assertEqual(dial["center_button_diameter"], 240)
        self.assertEqual(dial["x_scale"], 1.0)

    def test_offset_ranges(self):
        dial = emulated_dial(1472, 5772, 1408, 4806, 30)
        self.assertEqual((dial["circle_center_x"], dial["circle_center_y"]), (3622, 3107))

    def test_centre_size_is_limited(self):
        self.assertEqual(emulated_dial(0, 1000, 0, 1000, 1)["center_button_diameter"], 100)
        self.assertEqual(emulated_dial(0, 1000, 0, 1000, 95)["center_button_diameter"], 600)

    def test_corner_in_millimetres_with_resolution(self):
        dial = emulated_dial(0, 4000, 0, 2400, 30, resolution_x=40, resolution_y=40)
        self.assertEqual(dial["top_right_icon_width"], EMULATED_CORNER_MM * 40)
        self.assertEqual(dial["top_right_icon_height"], EMULATED_CORNER_MM * 40)

    def test_corner_without_resolution_stays_small(self):
        dial = emulated_dial(0, 1000, 0, 600, 30)
        self.assertGreater(dial["top_right_icon_width"], 0)
        self.assertLessEqual(dial["top_right_icon_width"], 1000 / 3)
        self.assertLessEqual(dial["top_right_icon_height"], 600 / 3)

    def test_axes_with_different_resolutions(self):
        # 100 mm x 60 mm with 20 and 40 units per millimetre.
        dial = emulated_dial(0, 2000, 0, 2400, 50, resolution_x=20, resolution_y=40)
        self.assertEqual(dial["x_scale"], 2.0)
        # The shorter side is the 60 mm height, in y units.
        self.assertEqual(dial["center_button_diameter"], 1200)


class TouchpadDetectionTest(unittest.TestCase):
    def test_touchpads_of_other_makes(self):
        for name in (
            'N: Name="SynPS/2 Synaptics TouchPad"',
            'N: Name="ELAN0712:00 04F3:30FD Touchpad"',
            'N: Name="Apple Inc. Magic Trackpad 2"',
        ):
            with self.subTest(name=name):
                self.assertTrue(layout_detect.is_touchpad(name))

    def test_other_devices(self):
        for name in ('N: Name="ELAN0712:00 04F3:30FD Mouse"', 'N: Name="AT Translated Set 2 keyboard"', None):
            with self.subTest(name=name):
                self.assertFalse(layout_detect.is_touchpad(name))


class EmulationConfigTest(unittest.TestCase):
    def test_default_is_off(self):
        self.assertEqual(DialPadConfig().emulation, EmulationConfig(enabled=False, corner=True, center_size=30))

    def test_round_trip(self):
        config = DialPadConfig()
        config.emulation = EmulationConfig(enabled=True, corner=False, center_size=45)
        decoded = _decoder(_encoder(config), DialPadConfig)
        self.assertEqual(decoded.emulation, config.emulation)

    def test_old_files_and_bad_values(self):
        data = _encoder(DialPadConfig())
        del data["emulation"]
        self.assertEqual(_decoder(data, DialPadConfig).emulation, EmulationConfig())
        data["emulation"] = {"enabled": 1, "center_size": 500}
        self.assertEqual(_decoder(data, DialPadConfig).emulation, EmulationConfig(enabled=True, center_size=60))


class FakeTouchpad:
    def __init__(self):
        self.calls = []

    def grab(self):
        self.calls.append("grab")

    def ungrab(self):
        self.calls.append("ungrab")


class DriverSwitchingTest(DriverTestCase):
    def load_switching(self, emulation):
        """A driver that has just started; what it sent to the touchpad, queued, and did to its send events."""
        self.fresh_state()
        sent, queued, send_events = [], [], []
        set_state(emulation=emulation, last_event_time=5.0, d_t=FakeTouchpad())
        self.replace_everywhere(time=lambda: 1000.0)
        self.replace(config_file, config_set=lambda *a, **k: None)
        self.replace(dial, show_initial_function_state=lambda: None)
        self.replace(publish, overlay_enabled=lambda: False, send_to_socket=lambda payload: None)
        self.replace(
            hardware,
            send_value_to_touchpad_via_hidraw=lambda value: sent.append(value) or True,
            send_value_to_touchpad_via_i2c=lambda value: sent.append(value) or True,
            set_touchpad_prop_send_events=send_events.append,
        )
        self.replace(worker, enqueue_action=lambda job, required=False: queued.append(job))
        return sent, queued, send_events

    def run_queue(self, queued):
        while queued:
            queued.pop(0)()

    def test_emulation_takes_the_touchpad_without_hardware_commands(self):
        sent, queued, send_events = self.load_switching(emulation=True)
        dial.activate_dialpad()
        self.run_queue(queued)
        self.assertTrue(state.dialpad)
        self.assertEqual(state.d_t.calls, ["grab"])
        self.assertEqual(send_events, [0])

        dial.deactivate_dialpad()
        self.run_queue(queued)
        self.assertFalse(state.dialpad)
        self.assertEqual(state.d_t.calls, ["grab", "ungrab"])
        self.assertEqual(send_events, [0, 1])
        self.assertEqual(sent, [])

    def test_late_jobs_follow_the_dial_as_it_is(self):
        _sent, queued, send_events = self.load_switching(emulation=True)
        dial.activate_dialpad()
        dial.deactivate_dialpad()
        self.run_queue(queued)
        self.assertEqual(send_events, [1, 1])  # the touchpad never ends switched off

    def test_the_job_that_switches_the_touchpad_is_never_dropped(self):
        self.load_switching(emulation=True)
        required = {}
        self.replace(worker, enqueue_action=lambda job, required=False, seen=required: seen.update({job: required}))
        hardware.set_emulated_dial_owns_touchpad(False)
        self.assertEqual(required, {hardware.sync_emulated_send_events: True})

    def test_inactivity_counts_from_switching_on(self):
        self.load_switching(emulation=False)
        dial.activate_dialpad()
        self.assertEqual(state.last_event_time, 1000.0)

    def test_a_stopped_service_keeps_the_dial_enabled_for_the_next_start(self):
        self.load_switching(emulation=False)
        saved = []
        self.replace(config_file, config_set=lambda key, value: saved.append(value))
        dial.activate_dialpad()
        dial.deactivate_dialpad(stay_enabled=True)
        self.assertEqual(saved, [True])
        dial.deactivate_dialpad()
        self.assertEqual(saved, [True, False])

    def test_dialpad_hardware_is_switched_as_before(self):
        sent, queued, send_events = self.load_switching(emulation=False)
        dial.activate_dialpad()
        dial.deactivate_dialpad()
        self.run_queue(queued)
        self.assertEqual(sent, ["0x60", "0x01", "0x61", "0x00"])
        self.assertEqual(state.d_t.calls, [])
        self.assertEqual(send_events, [])

    def test_toggle_over_dbus_is_left_to_the_input_loop(self):
        _sent, queued, _send_events = self.load_switching(emulation=True)
        for dial_is_on in (True, False):
            self.assertTrue(remote.on_dbus_toggle())
            self.assertEqual((state.dialpad, queued), (not dial_is_on, []))  # no action before it can hold it up
            self.assertTrue(updates.driver_updates_pending())
            updates.process_pending_driver_updates()
            self.assertEqual(state.dialpad, dial_is_on)
            self.run_queue(queued)

    def test_no_calibration_for_the_emulated_dial(self):
        self.load_switching(emulation=True)
        self.assertFalse(remote.on_dbus_start_calibration())
        self.assertIsNone(state.pending_calibration)
        self.load_switching(emulation=False)
        self.assertTrue(remote.on_dbus_start_calibration())


class TouchpadSwitchTest(DriverTestCase):
    """Who switched the touchpad off, and which program is asked."""

    def setUp(self):
        super().setUp()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = os.path.join(directory.name, "touchpad-off.json")
        self.asked = []

    def start_driver(self, kde=False):
        def program(name):
            return lambda value: self.asked.append((name, value)) or True

        self.fresh_state()
        set_state(touchpad_off_file=RestoreFile(self.path))
        self.replace(
            hardware,
            kwin_script=type("KWin", (), {"is_kde": staticmethod(lambda: kde)}),
            gsettingsSetTouchpadSendEvents=program("gsettings"),
            qdbusSetTouchpadEnabled=program("kwin"),
        )

    def test_a_killed_run_is_undone_at_the_next_start(self):
        self.start_driver()
        hardware.set_touchpad_prop_send_events(0)
        self.assertTrue(state.touchpad_switched_off)
        self.start_driver()
        hardware.restore_touchpad_at_start()
        self.assertEqual(self.asked, [("gsettings", 0), ("gsettings", 1)])
        self.assertFalse(os.path.exists(self.path))

    def test_a_touchpad_the_user_switched_off_stays_off(self):
        self.start_driver()
        hardware.set_touchpad_prop_send_events(0)
        hardware.set_touchpad_prop_send_events(1)
        self.assertFalse(state.touchpad_switched_off)
        self.asked.clear()
        self.start_driver()
        hardware.restore_touchpad_at_start()
        self.assertEqual(self.asked, [])

    def test_kwin_is_asked_on_kde(self):
        # gsettings would succeed there too, and change nothing.
        self.start_driver(kde=True)
        hardware.set_touchpad_prop_send_events(0)
        self.assertEqual(self.asked, [("kwin", 0)])


if __name__ == "__main__":
    unittest.main()
