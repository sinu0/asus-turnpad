"""Configuration reloads, the virtual device and held keyboard keys, without hardware.

Like test_driver_state.py, the functions are taken from ``dialpad.py``'s
syntax tree (the module opens devices at import time) and run against fakes.
"""

import ast
import glob
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from config.legacy_adapter import shortcuts_from_config  # noqa: E402
from config.schema import (  # noqa: E402
    DialPadConfig,
    MacroStep,
    ModifierActions,
    Profile,
    Segment,
    StepType,
    _default_config,
    _encoder,
    config_from_text,
)
from keyboards import keyboard_nodes  # noqa: E402

QUIET_LOG = SimpleNamespace(**{level: (lambda *a, **k: None) for level in ("info", "debug", "warning", "error", "exception")})


def driver_functions(names, namespace):
    """Run the named top-level functions of dialpad.py in namespace."""
    with open(os.path.join(ROOT, "dialpad.py"), encoding="utf-8") as source:
        tree = ast.parse(source.read())
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    missing = set(names) - {node.name for node in functions}
    assert not missing, f"dialpad.py lost {missing}"
    namespace.setdefault("log", QUIET_LOG)
    exec(compile(ast.Module(body=functions, type_ignores=[]), "dialpad.py", "exec"), namespace)
    return namespace


class EventCode:
    """Stands in for a libevdev EventCode (hashable, with a name)."""

    def __init__(self, name):
        self.name = name


def key(name):
    return EventCode(name)


def volume_with_ctrl():
    return Segment(
        title="Volume",
        macro_cw=[MacroStep(type=StepType.VOLUME, direction="up", value=1, title="Louder")],
        macro_center=[MacroStep(type=StepType.MEDIA, keys=["KEY_MUTE"], title="Mute")],
        with_modifier={"Ctrl": ModifierActions(
            macro_center=[MacroStep(type=StepType.SHELL, script="pavucontrol", title="Mixer")],
        )},
    )


class HeldKeyTest(unittest.TestCase):
    """A function runs its variant while Ctrl, Shift or Alt is held."""

    def setUp(self):
        self.ran = []
        self.driver = driver_functions(
            {"modifier_names", "shortcuts_for_modifiers", "emulate_shortcuts", "function_has_center_action",
             "function_entry", "group_settings"},
            {
                "StepType": StepType,
                # The menu, no group's list open.
                "submenu": None,
                "multi_app_mode": True,
                "execute_config_macro": lambda steps, _multiplier: self.ran.append(steps[0].title),
                "send_key_event": lambda code, value=None: self.ran.append(code),
                "execute_command": self.ran.append,
                "active_modifiers": set(),
            },
        )
        config = DialPadConfig(profiles=[Profile(name="Default", segments=[volume_with_ctrl()])])
        self.volume = shortcuts_from_config(config)["none"]["Volume"]

    def tap(self, *held):
        self.driver["emulate_shortcuts"](self.volume, "center", 0, {key(name) for name in held})

    def test_held_key_picks_the_variant(self):
        self.tap()
        self.tap("KEY_LEFTCTRL")
        self.tap("KEY_RIGHTCTRL")
        self.assertEqual(self.ran, ["Mute", "Mixer", "Mixer"])

    def test_without_a_variant_the_usual_action_runs(self):
        self.tap("KEY_LEFTSHIFT")
        self.driver["emulate_shortcuts"](self.volume, "clockwise", 1, {key("KEY_LEFTCTRL")})
        self.assertEqual(self.ran, ["Mute", "Louder"])

    def test_held_key_uses_its_own_rotation_step(self):
        thresholds = []

        class Rotation:
            start_angle = 0.0

            def progress(self, _threshold):
                return 0

            def update(self, _angle, _now, threshold):
                thresholds.append(threshold)

        scroll = Segment(
            title="Scroll", treshold=30,
            macro_cw=[MacroStep(type=StepType.SCROLL, direction="clockwise", value=120)],
            with_modifier={"Ctrl": ModifierActions(treshold=90)},
        )
        profile = Profile(name="Default", sensitivity=2.0, segments=[scroll, volume_with_ctrl()])
        shortcuts = shortcuts_from_config(DialPadConfig(profiles=[profile]))["none"]
        driver = driver_functions(
            {"modifier_names", "shortcuts_for_modifiers", "function_entry", "group_settings", "function_settings",
             "profile_meta", "profile_float", "shortcut_has_scroll_action", "turn_selected_function"},
            {
                "StepType": StepType, "MacroStep": MacroStep, "META_KEY": "_meta", "submenu": None, "multi_app_mode": True,
                "center_activated": True, "app_specific_shortcuts": shortcuts, "default_treshold": 60,
                "SCROLL_TRIGGER_DEGREES": 15, "socket_send_progress_above_treshold": 999,
                "overlay_enabled": lambda: False, "time": lambda: 0.0,
            },
        )
        for title, held in (("Scroll", None), ("Scroll", "KEY_RIGHTCTRL"), ("Scroll", "KEY_LEFTSHIFT"),
                            ("Volume", "KEY_LEFTCTRL")):
            driver.update(title=title, active_modifiers={key(held)} if held else set())
            driver["turn_selected_function"](Rotation(), 0.0)
        # A scroll's usual step is at most 15°; the sensitivity divides every step.
        self.assertEqual(thresholds, [7.5, 45, 7.5, 30])

    def test_layout_files_name_one_evdev_code(self):
        # Python layouts give "modifier" as a single libevdev code.
        layout = {"center": [
            {"key": "KEY_F14", "modifier": key("KEY_LEFTSHIFT")},
            {"key": "KEY_F13"},
        ]}
        self.driver["emulate_shortcuts"](layout, "center", 0, {key("KEY_LEFTSHIFT")})
        self.driver["emulate_shortcuts"](layout, "center", 0, set())
        self.assertEqual(self.ran, ["KEY_F14", "KEY_F13"])

    def test_tap_with_only_a_variant_goes_back_to_the_menu(self):
        self.driver["app_specific_shortcuts"] = {"Mixer": {"center": [self.volume["center"][1]]}}
        self.assertFalse(self.driver["function_has_center_action"]("Mixer"))
        self.driver["active_modifiers"] = {key("KEY_LEFTCTRL")}
        self.assertTrue(self.driver["function_has_center_action"]("Mixer"))


class ReloadTest(unittest.TestCase):
    """ReloadConfig checks the file at once and applies it between gestures."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name) / "config.json"
        self.focused = []
        self.broken_settings = None
        self.driver = driver_functions(
            {
                "on_dbus_reload_config", "process_pending_driver_updates", "read_gui_config",
                "set_config_status", "load_gui_shortcuts", "apply_gui_config",
            },
            {
                "hashlib": hashlib,
                "driver_state_lock": threading.RLock(),
                "pending_active_application": None,
                "pending_config_reload": False,
                "pending_file_reload": False,
                "dial_is_idle": lambda: False,
                "pending_gui_config": None,
                "pending_window_title": None,
                "pending_window_title_set": False,
                "pushed_window_title": None,
                "pending_context_refresh": False,
                "pending_calibration": None,
                "pending_controls": [],
                "apply_control": lambda command: None,
                "publish_driver_state": lambda: None,
                "config_status": {"revision": "", "error": "", "pending": False},
                "CONFIG_APP_AVAILABLE": True,
                "CONFIG_FILE": self.file,
                "config_from_text": config_from_text,
                "shortcuts_from_config": shortcuts_from_config,
                "legacy_app_shortcuts": {"none": {"center": []}},
                "gui_config": None,
                "app_shortcuts": None,
                "window_binary": "org.gnome.Nautilus.desktop",
                "apply_gui_settings": self.apply_gui_settings,
                "enable_config_macro_capabilities": lambda reset_udev=False: None,
                "window_was_changed": lambda app, force=False: self.focused.append((app, force)),
            },
        )

    def apply_gui_settings(self):
        if self.driver["gui_config"] is not None and self.driver["gui_config"] is self.broken_settings:
            raise ValueError("geometry out of range")

    def write(self, profile_name):
        config = _default_config()
        config.profiles[0].name = profile_name
        text = json.dumps(_encoder(config))
        self.file.write_text(text)
        return hashlib.sha256(text.encode()).hexdigest()[:12]

    def running(self):
        config = self.driver["gui_config"]
        return config.profiles[0].name if config else None

    def test_waits_for_the_finger_to_lift(self):
        revision = self.write("New")
        self.assertTrue(self.driver["on_dbus_reload_config"]())
        self.assertTrue(self.driver["config_status"]["pending"])
        self.driver["process_pending_driver_updates"](gesture_idle=False)
        self.assertIsNone(self.running())
        self.assertEqual(self.focused, [])

        self.driver["process_pending_driver_updates"]()
        self.assertEqual(self.running(), "New")
        self.assertEqual(self.driver["config_status"], {"revision": revision, "error": "", "pending": False})
        self.assertEqual(self.focused, [("org.gnome.Nautilus.desktop", True)])

    def test_focus_change_during_a_gesture_waits_too(self):
        self.driver["pending_active_application"] = "org.kde.krita.desktop"
        self.driver["process_pending_driver_updates"](gesture_idle=False)
        self.assertEqual(self.focused, [])
        self.driver["process_pending_driver_updates"]()
        self.assertEqual(self.focused, [("org.kde.krita.desktop", False)])

    def test_unusable_file_keeps_the_running_configuration(self):
        revision = self.write("Good")
        self.driver["load_gui_shortcuts"]()
        self.file.write_text('{"version": 2,')
        self.assertFalse(self.driver["on_dbus_reload_config"]())
        self.driver["process_pending_driver_updates"]()
        self.assertEqual(self.running(), "Good")
        status = self.driver["config_status"]
        self.assertEqual(status["revision"], revision)
        self.assertIn("not valid JSON", status["error"])

        # The next good file clears the error.
        self.write("Fixed")
        self.assertTrue(self.driver["on_dbus_reload_config"]())
        self.assertEqual(self.driver["config_status"]["error"], "")

    def test_configuration_that_fails_to_apply_is_rolled_back(self):
        revision = self.write("Good")
        self.driver["load_gui_shortcuts"]()
        good_shortcuts = self.driver["app_shortcuts"]
        self.write("Bad")
        self.assertTrue(self.driver["on_dbus_reload_config"]())
        self.broken_settings = self.driver["pending_gui_config"][0]
        self.driver["process_pending_driver_updates"]()
        self.assertEqual(self.running(), "Good")
        self.assertIs(self.driver["app_shortcuts"], good_shortcuts)
        self.assertEqual(self.driver["config_status"],
                         {"revision": revision, "error": "geometry out of range", "pending": False})
        self.assertEqual(self.focused, [])

    def test_unusable_file_at_start_uses_the_layout(self):
        self.file.write_text("[]")
        self.assertFalse(self.driver["load_gui_shortcuts"]())
        self.assertEqual(self.driver["app_shortcuts"], {"none": {"center": []}})
        self.assertIn("no JSON object", self.driver["config_status"]["error"])


class FakeUinput:
    def __init__(self):
        self._uinput_device = "handle"
        self.destroyed = []

    def _uinput_destroy(self, handle):
        self.destroyed.append(handle)


class FakeDevice:
    def __init__(self, name):
        self.devnode = self.syspath = name
        self._uinput = FakeUinput()
        self.events = []

    def send_events(self, events):
        if self._uinput is None:
            raise RuntimeError("sent to a removed device")
        self.events.extend(events)


class KeyCodes:
    """EV_KEY: every KEY_ name is a code."""

    def __getattr__(self, name):
        if not name.startswith("KEY_"):
            raise AttributeError(name)
        return name[4:]


class VirtualDeviceTest(unittest.TestCase):
    """New keys replace the virtual device without leaving keys or devices behind."""

    def setUp(self):
        self.old, self.new = FakeDevice("old"), FakeDevice("new")
        self.driver = driver_functions(
            {"set_keys_held", "reset_udev_device", "close_virtual_device", "enable_config_macro_capabilities"},
            {
                "dev": SimpleNamespace(create_uinput_device=lambda: self.new),
                "udev": self.old,
                "sleep": lambda _seconds: None,
                "uinput_lock": threading.RLock(),
                "uinput_rebuild_lock": threading.Lock(),
                "scroll_modifier_lock": threading.Lock(),
                "scroll_modifiers_held": ["KEY_LEFTCTRL"],
                "spacemouse_applied_keys": [],
                "InputEvent": lambda code, value: (code, value),
                "EV_SYN": SimpleNamespace(SYN_REPORT="SYN"),
                "EV_KEY": KeyCodes(),
                "EV_REL": SimpleNamespace(),
                "MacroStep": MacroStep,
                "StepType": StepType,
                "enabled_evdev_keys": [],
                "enable_key": lambda *_args, **_kwargs: None,
                "modifiers": set(),
            },
        )

    def test_held_zoom_key_is_released_on_the_old_device(self):
        self.driver["reset_udev_device"]()
        self.assertEqual(self.old.events, [("KEY_LEFTCTRL", 0), ("SYN", 0)])
        self.assertIs(self.driver["udev"], self.new)
        self.assertEqual(self.driver["scroll_modifiers_held"], [])

    def test_keys_held_by_spacemouse_buttons_go_down_on_the_new_device(self):
        self.driver["spacemouse_applied_keys"].extend(["KEY_Z"])
        self.driver["reset_udev_device"]()
        self.assertIn(("KEY_Z", 1), self.new.events)
        self.assertNotIn(("KEY_Z", 1), self.old.events)

    def test_a_key_after_a_zoom_step_does_not_get_its_ctrl(self):
        self.driver["spacemouse_held_keys"] = set()
        driver_functions({"release_scroll_modifiers", "send_key_event", "_send_key_event"}, self.driver)
        self.driver["send_key_event"]("KEY_W")
        self.assertEqual(
            [event for event in self.old.events if event[0] != "SYN"],
            [("KEY_LEFTCTRL", 0), ("KEY_W", 1), ("KEY_W", 0)],
        )
        # The next zoom step presses Ctrl again.
        self.assertEqual(self.driver["scroll_modifiers_held"], [])

    def test_old_device_is_removed_at_once(self):
        uinput = self.old._uinput
        self.driver["reset_udev_device"]()
        self.assertEqual(uinput.destroyed, ["handle"])
        self.assertIsNone(self.old._uinput)
        self.driver["set_keys_held"](["KEY_A"], True)
        self.assertEqual(self.new.events, [("KEY_A", 1), ("SYN", 0)])

    def test_keys_of_variants_are_followed_on_the_keyboard(self):
        config = DialPadConfig(profiles=[Profile(name="Default", segments=[volume_with_ctrl()])])
        self.driver["app_shortcuts"] = shortcuts_from_config(config)
        self.driver["enable_config_macro_capabilities"]()
        self.assertEqual(self.driver["modifiers"], {"LEFTCTRL", "RIGHTCTRL"})


def keyboard_block(node, name, letters="feffffdfffefffff fffffffffffffffe"):
    return f'N: Name="{name}"\nH: Handlers=sysrq kbd {node} leds\nB: KEY=402000000 3803078f800d001 {letters}\n\n'


class KeyboardListenerTest(unittest.TestCase):
    """Held keys on every keyboard: they stay right after lost events, and none
    stays held when its keyboard, or the driver, is gone."""

    def test_only_real_keyboards_count(self):
        listed = (keyboard_block("event3", "AT Translated Set 2 keyboard") + keyboard_block("event9", "ASCF1A00:00 2808:0220 DialPad")
                  + keyboard_block("event5", "USB Receiver", "0 0") + keyboard_block("event21", "Anne's Keyboard"))
        self.assertEqual(keyboard_nodes(listed, word_bits=64),
                         {"event3": "AT Translated Set 2 keyboard", "event21": "Anne's Keyboard"})
        self.assertEqual(keyboard_nodes("", word_bits=64), {})

    def test_every_keyboard_is_followed_also_one_that_comes_later(self):
        class Dropped(Exception):
            pass

        ctrl, shift, letter = key("KEY_LEFTCTRL"), key("KEY_LEFTSHIFT"), key("KEY_A")
        syncs, held, closed, clock = [], [], [], [0.0]

        def event(code, value):
            return SimpleNamespace(type="EV_KEY", code=code, value=value)

        class Keyboard:
            """events() gives one scripted batch per call, then the queue is empty."""

            def __init__(self, name):
                self.batches = scripts[name]

            def events(self):
                for item in self.batches.pop(0) if self.batches else []:
                    if isinstance(item, Exception):
                        raise item
                    yield item

            def sync(self, force=False):
                syncs.append(force)
                yield event(ctrl, 0)
                yield event(shift, 1)

        class File(str):
            def __enter__(self):
                return self

            def __exit__(self, *_error):
                pass

            def read(self):
                return "".join(keyboard_block(node, node) for node in present)

            def fileno(self):
                return 0

            def close(self):
                closed.append(str(self))

        built_in, bluetooth = "/dev/input/event3", "/dev/input/event21"
        present = ["event3"]
        scripts = {
            built_in: [[event(ctrl, 1), Dropped()], [event(letter, 1)], [OSError(19, "No such device")]],
            bluetooth: [[event(ctrl, 1)], [event(ctrl, 0)]],
        }

        def step(ready=(), plug=None):
            def run():
                if plug:
                    present.append(plug)
                return ready
            return run

        steps = [
            step([built_in]), step(plug="event21"), step([bluetooth]), step([built_in]), step([bluetooth]), step(),
        ]

        def wait(files, _write, _error, seconds):
            held.append({code.name for code in driver["active_modifiers"]})
            clock[0] += seconds
            ready = steps.pop(0)()
            driver["stop_threads"] = not steps
            return [file for file in files if file in ready], [], []

        driver = driver_functions({"listen_keyboard_events", "open_new_keyboards", "follow_keyboard"}, {
            "active_modifiers": frozenset(), "modifiers": {ctrl}, "coactivator_modifiers": {shift},
            "stop_threads": False, "EV_KEY": "EV_KEY", "Device": Keyboard, "open": lambda path, _mode: File(path),
            "device": SimpleNamespace(EventsDroppedException=Dropped), "os": SimpleNamespace(set_blocking=lambda *_args: None),
            "keyboard_nodes": lambda text: keyboard_nodes(text, word_bits=64), "monotonic": lambda: clock[0],
            "select": SimpleNamespace(select=wait), "KEYBOARD_SEARCH_SECONDS": 2,
        })
        driver["listen_keyboard_events"]()
        self.assertEqual(syncs, [False])
        self.assertEqual(held, [
            set(),
            {"KEY_LEFTSHIFT"},                  # the sync after lost events; a letter is not followed
            {"KEY_LEFTSHIFT"},                  # another keyboard is plugged in
            {"KEY_LEFTSHIFT", "KEY_LEFTCTRL"},  # and has Ctrl held
            {"KEY_LEFTCTRL"},                   # the first one is unplugged
            set(),
        ])
        self.assertEqual(closed, [built_in])
        self.assertEqual(driver["active_modifiers"], frozenset())


class TouchLoopTest(unittest.TestCase):
    """listen_touchpad_events() with nobody touching: updates still apply."""

    def test_updates_do_not_wait_for_a_touch(self):
        calls = []

        class Dropped(Exception):
            pass

        def batches():
            yield Dropped()
            yield None
            yield OSError(19, "No such device")

        class Touchpad:
            batch = batches()

            def has(self, _code):
                return True

            def events(self):
                calls.append("events")
                problem = next(self.batch)
                if problem:
                    raise problem
                return iter(())

            def sync(self):
                calls.append("sync")
                return iter(())

        waits = [[], ["touchpad"], ["touchpad"]]

        def wait(files, _write, _error, _seconds):
            calls.append("select")
            return waits.pop(0), [], []

        driver = driver_functions({"listen_touchpad_events"}, {
            "d_t": Touchpad(), "fd_t": "touchpad", "EV_KEY": SimpleNamespace(BTN_TOUCH=1), "stop_threads": False,
            "RotationTracker": lambda *_args: SimpleNamespace(reset=lambda: None), "angle_hysteresis": 3,
            "select": SimpleNamespace(select=wait), "INPUT_POLL_SECONDS": 0.05, "physical_dial_path": None,
            "device": SimpleNamespace(EventsDroppedException=Dropped), "driver_updates_pending": lambda: True,
            "process_pending_driver_updates": lambda gesture_idle: calls.append(("updates", gesture_idle)),
        })
        driver["listen_touchpad_events"]()
        self.assertEqual(calls, [
            "select", ("updates", True),
            # After lost events libevdev may hold some select() does not know of.
            "select", "events", "sync", "events",
            "select", "events",  # the touchpad is gone: the loop ends
        ])


class ValueCommandTest(unittest.TestCase):
    def test_a_command_that_hangs_is_given_up_with_what_it_started(self):
        driver = driver_functions({"get_current_value"}, {
            "subprocess": subprocess, "os": os, "signal": signal, "VALUE_COMMAND_SECONDS": 0.2,
        })
        self.assertEqual(driver["get_current_value"]({"value": "echo 40; true"}), "40")
        self.assertIsNone(driver["get_current_value"]({"value": "echo 40; false"}))
        with tempfile.TemporaryDirectory() as directory:
            pid_file = os.path.join(directory, "pid")
            started = time.monotonic()
            self.assertIsNone(driver["get_current_value"]({"value": f"sleep 5 & echo $! > {pid_file}; wait"}))
            self.assertLess(time.monotonic() - started, 3)
            child = int(Path(pid_file).read_text())
        with self.assertRaises(ProcessLookupError):
            for _ in range(100):
                os.kill(child, 0)
                time.sleep(0.02)


class XauthFileTest(unittest.TestCase):
    def test_only_files_of_the_user_count(self):
        with tempfile.TemporaryDirectory() as directory:
            older, newer = (os.path.join(directory, name) for name in ("xauth_z", "xauth_a"))
            for age, path in ((100, older), (50, newer)):
                Path(path).touch()
                os.utime(path, (age, 1000 - age))
            owners = {}

            def lstat(path):
                return SimpleNamespace(st_uid=owners.get(path, 1000), st_mtime=os.stat(path).st_mtime)

            driver = driver_functions({"newest_xauth_file"}, {
                "glob": glob, "os": SimpleNamespace(lstat=lstat, getuid=lambda: 1000),
            })
            newest = lambda: driver["newest_xauth_file"](directory + "/xauth_*")  # noqa: E731
            self.assertEqual(newest(), newer)
            owners[newer] = 1001  # planted by someone else
            self.assertEqual(newest(), older)
            owners[older] = 0
            self.assertIsNone(newest())


class ConfigLockTest(unittest.TestCase):
    def test_a_failure_gives_the_lock_back(self):
        lock = threading.Lock()

        def broken(*_args):
            raise ValueError("bad number")

        driver = driver_functions({"config_set", "load_all_config_values"}, {
            "config_lock": lock, "config": SimpleNamespace(set=broken), "CONFIG_SECTION": "main",
            "parse_value_to_config": str, "read_config_file": broken,
        })
        for call in (lambda: driver["config_set"]("enabled", True), driver["load_all_config_values"]):
            with self.assertRaises(ValueError):
                call()
            self.assertFalse(lock.locked())


if __name__ == "__main__":
    unittest.main()
