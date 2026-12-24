"""Start, stop and applying a configuration: dialpad.main() with the devices left out."""

import contextlib
import json
import os
import signal
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import dialpad
from config.schema import ActivationConfig, DialPadConfig, GestureConfig, TouchGeometry, _encoder
from driver import (
    calibration, config_file, config_sync, dial, hardware, keymap, loops, pointer_hold, publish, remote, sources, spacemouse,
    updates, virtual_device, window,
)
from driver.state import state
from tests.driver_case import DriverTestCase, set_state

CONFIG = DialPadConfig(
    geometry=TouchGeometry(width=11, height=12, circle_diameter=400, center_button_diameter=90, center_x=510, center_y=320),
    activation=ActivationConfig(activation_time=0.7, coactivator_keys=["Shift"]),
    gesture=GestureConfig(hysteresis=5, center_hold_time=0.8, default_threshold=45, disable_inactivity_time=33),
)


class LayoutTest(DriverTestCase):
    def test_an_unknown_layout_names_the_known_ones_from_any_directory(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.chdir(directory):
            with mock.patch.object(dialpad, "log") as log, self.assertRaises(SystemExit):
                dialpad.load_layout("missing")
        self.assertIn("proartp16", log.error.call_args.args[0])


class MainTest(DriverTestCase):
    """The driver from main() on; ``listen`` stands for the touch loop."""

    def setUp(self):
        super().setUp()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.settings = self.directory / "dialpad_dev"
        (self.directory / "config.json").write_text(json.dumps(_encoder(CONFIG)))
        self.replace(config_sync, CONFIG_FILE=self.directory / "config.json")
        self.switches, self.commands = [], []
        switch = SimpleNamespace(name="test", ON="on", OFF="off", read=lambda: "on", write=self.switches.append, holds=lambda _value: True)
        nothing = lambda *_args, **_kwargs: None  # noqa: E731
        self.replace(
            dialpad, setup_logging=nothing, newest_xauth_file=lambda: None, KeyboardBacklight=nothing,
            ActiveWindow=nothing, switches_for=lambda *_args: [switch], start_thread=nothing, signal=SimpleNamespace(signal=nothing, SIGTERM=signal.SIGTERM, SIGUSR1=signal.SIGUSR1),
            DirectoryWatcher=lambda *_args: SimpleNamespace(start=nothing, close=nothing),
            sys=SimpleNamespace(argv=["dialpad.py", "proartp16", str(self.directory)], exit=dialpad.sys.exit),
        )
        self.replace(hardware, choose_modes=nothing, find_touchpad=nothing, open_touchpad_bus=nothing, open_touchpad=nothing,
                     send_value_to_touchpad=self.commands.append)
        self.replace(keymap, connect_display=nothing, load_keymap_from_rule_names=nothing,
                     wait_for_keymap=nothing, load_evdev_keys_for_coactivator_modifiers=nothing)
        self.replace(virtual_device, describe_virtual_device=nothing, create_virtual_device=nothing)
        self.replace(remote, init_dbus=nothing, start_app_link=nothing, follow_login_session=nothing)
        self.replace(publish, init_socket=nothing)
        self.replace(spacemouse, restore_spacenav_at_start=nothing)
        self.replace(window, connect_pyatspi=nothing)

    def run_driver(self, listen):
        self.replace(loops, listen_touchpad_events=listen)
        with mock.patch.dict(os.environ, {"XDG_SESSION_TYPE": "wayland"}), self.assertRaises(SystemExit) as ended:
            dialpad.main()
        return ended.exception.code

    def test_the_configuration_applies_at_the_start(self):
        self.settings.write_text("[main]\nenabled = 0\nactivation_time = 3\n")
        seen = {}
        self.run_driver(lambda: seen.update(vars(state)))
        self.assertEqual({name: seen[name] for name in (
            "circle_diameter", "center_button_diameter", "circle_center_x", "circle_center_y", "top_right_icon_width",
            "top_right_icon_height", "activation_time", "coactivator_keys", "angle_hysteresis", "center_hold_time",
            "default_treshold", "disable_due_inactivity_time",
        )}, {
            "circle_diameter": 400, "center_button_diameter": 90, "circle_center_x": 510, "circle_center_y": 320,
            "top_right_icon_width": 11, "top_right_icon_height": 12, "activation_time": 0.7, "coactivator_keys": ["Shift"],
            "angle_hysteresis": 5, "center_hold_time": 0.8, "default_treshold": 45, "disable_due_inactivity_time": 33,
        })
        self.assertTrue(seen["app_shortcuts"]["none"])

    def test_a_stopped_service_is_a_success_and_leaves_the_touchpad_on(self):
        def finger_on_the_dial():
            dial.activate_dialpad()
            pointer_hold.hold()
            dialpad.stop_on_sigterm(None, None)
        self.assertEqual(self.run_driver(finger_on_the_dial), 0)
        self.assertEqual(self.switches, ["off", "on"])
        self.assertEqual(self.commands[-2:], ["0x61", "0x00"])  # the light is off
        # On when it was stopped: the next start switches it on again.
        self.assertIn("enabled = 1", self.settings.read_text())
        self.fresh_state()
        started = []
        self.run_driver(lambda: started.append(state.dialpad))
        self.assertEqual(started, [True])

    def test_a_failure_ends_with_1_so_that_systemd_starts_it_again(self):
        def broken():
            dial.activate_dialpad()
            pointer_hold.hold()
            raise RuntimeError("broken")
        self.assertEqual(self.run_driver(broken), 1)
        self.assertEqual(self.switches, ["off", "on"])
        self.assertIn("enabled = 0", self.settings.read_text())
        # The touchpad went away and the loop returned; a lost display (SIGUSR1).
        self.assertEqual(self.run_driver(lambda: None), 1)
        self.assertEqual(self.run_driver(lambda: dialpad.stop_on_keymap_loss(None, None)), 1)


    def test_a_start_that_fails_gives_the_touchpad_back_first(self):
        def fails(*_args):
            raise SystemExit(1)
        for module, step in ((hardware, "find_touchpad"), (keymap, "connect_display"), (hardware, "open_touchpad_bus"),
                             (virtual_device, "create_virtual_device")):
            with self.subTest(step=step), mock.patch.object(module, step, fails):
                self.fresh_state()
                self.switches.clear()
                note = pointer_hold.restore_file(SimpleNamespace(name="test"))
                note.save({"value": "on"})  # a killed run
                self.assertEqual(self.run_driver(lambda: None), 1)
                self.assertEqual(self.switches, ["on"])
                self.assertIsNone(note.load())


class SettingsFileTest(DriverTestCase):
    """dialpad_dev is read again when someone else wrote it."""

    def setUp(self):
        super().setUp()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "dialpad_dev"
        self.path.write_text("[main]\nenabled = 0\n")
        set_state(config_file_path=str(self.path))
        config_file.read_config_file()

    def changed(self, name="dialpad_dev"):
        return config_file.config_dir_event(name)

    def test_only_what_the_driver_did_not_write_itself_counts(self):
        self.assertFalse(self.changed())
        config_file.config_set("enabled", True)
        self.assertFalse(self.changed())
        self.assertFalse(self.changed("config.json"))
        self.path.write_text("[main]\nenabled = 0\ndefault_treshold = 60\n")
        self.assertTrue(self.changed())
        config_file.read_config_file()
        self.assertFalse(self.changed())


    def test_values_somebody_wrote_by_hand(self):
        self.replace(keymap, load_evdev_keys_for_coactivator_modifiers=lambda _keys: None)
        toggled = []
        self.replace(dial, toggle_top_right_icon=lambda on: toggled.append(on) or set_state(dialpad=not on))
        self.path.write_text("[main]\nenabled = true\nactivation_time = soon\ndefault_treshold = 4.5\n")
        for _change in range(2):
            config_sync.load_all_config_values()
        self.assertEqual((state.dialpad, toggled), (True, [False]))
        self.assertEqual((state.activation_time, state.default_treshold), (1.0, 90))


class MonotonicTimeTest(unittest.TestCase):
    def test_a_clock_that_is_set_back_changes_nothing(self):
        # These times are compared with each other across the modules.
        for module in (calibration, dial, loops, remote, sources, spacemouse, updates):
            with self.subTest(module=module.__name__):
                self.assertIs(module.time, time.monotonic)


if __name__ == "__main__":
    unittest.main()
