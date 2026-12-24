"""Configuration reloads, the virtual device and held keyboard keys, without hardware."""

import hashlib
import json
import logging
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import dialpad  # noqa: E402
import layout_detect  # noqa: E402
from config.legacy_adapter import shortcuts_from_config  # noqa: E402
from config.migrate import layout_geometry  # noqa: E402
from config.schema import (  # noqa: E402
    DialPadConfig,
    MacroStep,
    ModifierActions,
    Profile,
    Segment,
    StepType,
    _default_config,
    _encoder,
)
from driver import (  # noqa: E402
    actions, config_file, config_sync, dial, keymap, loops, profile, publish, remote, updates, virtual_device, window,
)
from driver.state import state  # noqa: E402
from desktop import xauthority  # noqa: E402
from keyboards import keyboard_nodes  # noqa: E402
from tests.driver_case import DriverTestCase, set_state  # noqa: E402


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


class HeldKeyTest(DriverTestCase):
    """A function runs its variant while Ctrl, Shift or Alt is held."""

    def setUp(self):
        super().setUp()
        self.ran = []
        # The menu, no group's list open.
        set_state(multi_app_mode=True)
        self.replace(actions, execute_config_macro=lambda steps, *_options: self.ran.append(steps[0].title))
        config = DialPadConfig(profiles=[Profile(name="Default", segments=[volume_with_ctrl()])])
        self.volume = shortcuts_from_config(config)["none"]["Volume"]

    def tap(self, *held):
        actions.run_shortcut(self.volume, "center", {key(name) for name in held})

    def test_held_key_picks_the_variant(self):
        self.tap()
        self.tap("KEY_LEFTCTRL")
        self.tap("KEY_RIGHTCTRL")
        self.assertEqual(self.ran, ["Mute", "Mixer", "Mixer"])

    def test_without_a_variant_the_usual_action_runs(self):
        self.tap("KEY_LEFTSHIFT")
        actions.run_shortcut(self.volume, "clockwise", {key("KEY_LEFTCTRL")})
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
        default = Profile(name="Default", sensitivity=2.0, segments=[scroll, volume_with_ctrl()])
        shortcuts = shortcuts_from_config(DialPadConfig(profiles=[default]))["none"]
        set_state(center_activated=True, app_specific_shortcuts=shortcuts, default_treshold=60,
                  socket_send_progress_above_treshold=999)
        self.replace(publish, overlay_enabled=lambda: False)
        self.replace_everywhere(time=lambda: 0.0)
        for title, held in (("Scroll", None), ("Scroll", "KEY_RIGHTCTRL"), ("Scroll", "KEY_LEFTSHIFT"),
                            ("Volume", "KEY_LEFTCTRL")):
            set_state(title=title, active_modifiers={key(held)} if held else set())
            dial.turn_selected_function(Rotation(), 0.0)
        # A scroll's usual step is at most 15°; the sensitivity divides every step.
        self.assertEqual(thresholds, [7.5, 45, 7.5, 30])

    def test_tap_with_only_a_variant_goes_back_to_the_menu(self):
        state.app_specific_shortcuts = {"Mixer": {"center": [self.volume["center"][1]]}}
        self.assertFalse(profile.function_has_center_action("Mixer"))
        state.active_modifiers = {key("KEY_LEFTCTRL")}
        self.assertTrue(profile.function_has_center_action("Mixer"))


class ReloadTest(DriverTestCase):
    """ReloadConfig checks the file at once and applies it between gestures."""

    def setUp(self):
        super().setUp()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name) / "config.json"
        self.focused = []
        self.broken_settings = None
        set_state(window_binary="org.gnome.Nautilus.desktop")
        self.replace(config_sync, CONFIG_FILE=self.file, apply_gui_settings=self.apply_gui_settings)
        self.replace(updates, dial_is_idle=lambda: False)
        self.replace(publish, publish_driver_state=lambda: None)
        self.replace(virtual_device, enable_config_macro_capabilities=lambda reset_udev=False: None)
        self.replace(window, window_was_changed=lambda app, force=False: self.focused.append((app, force)))

    def apply_gui_settings(self):
        if state.gui_config is not None and state.gui_config is self.broken_settings:
            raise ValueError("geometry out of range")

    def write(self, profile_name):
        config = _default_config()
        config.profiles[0].name = profile_name
        text = json.dumps(_encoder(config))
        self.file.write_text(text)
        return hashlib.sha256(text.encode()).hexdigest()[:12]

    def running(self):
        config = state.gui_config
        return config.profiles[0].name if config else None

    def test_waits_for_the_finger_to_lift(self):
        revision = self.write("New")
        self.assertTrue(remote.on_dbus_reload_config())
        self.assertTrue(state.config_status["pending"])
        updates.process_pending_driver_updates(gesture_idle=False)
        self.assertIsNone(self.running())
        self.assertEqual(self.focused, [])

        updates.process_pending_driver_updates()
        self.assertEqual(self.running(), "New")
        self.assertEqual(state.config_status, {"revision": revision, "error": "", "pending": False})
        self.assertEqual(self.focused, [("org.gnome.Nautilus.desktop", True)])

    def test_focus_change_during_a_gesture_waits_too(self):
        state.pending_active_application = "org.kde.krita.desktop"
        updates.process_pending_driver_updates(gesture_idle=False)
        self.assertEqual(self.focused, [])
        updates.process_pending_driver_updates()
        self.assertEqual(self.focused, [("org.kde.krita.desktop", False)])

    def test_unusable_file_keeps_the_running_configuration(self):
        revision = self.write("Good")
        config_sync.load_gui_shortcuts()
        self.file.write_text('{"version": 2,')
        self.assertFalse(remote.on_dbus_reload_config())
        updates.process_pending_driver_updates()
        self.assertEqual(self.running(), "Good")
        status = state.config_status
        self.assertEqual(status["revision"], revision)
        self.assertIn("not valid JSON", status["error"])

        # The next good file clears the error.
        self.write("Fixed")
        self.assertTrue(remote.on_dbus_reload_config())
        self.assertEqual(state.config_status["error"], "")

    def test_configuration_that_fails_to_apply_is_rolled_back(self):
        revision = self.write("Good")
        config_sync.load_gui_shortcuts()
        good_shortcuts = state.app_shortcuts
        self.write("Bad")
        self.assertTrue(remote.on_dbus_reload_config())
        self.broken_settings = state.pending_gui_config[0]
        updates.process_pending_driver_updates()
        self.assertEqual(self.running(), "Good")
        self.assertIs(state.app_shortcuts, good_shortcuts)
        self.assertEqual(state.config_status,
                         {"revision": revision, "error": "geometry out of range", "pending": False})
        self.assertEqual(self.focused, [])

    def test_unusable_file_at_start_uses_the_default_functions(self):
        self.file.write_text("[]")
        self.assertFalse(config_sync.load_gui_shortcuts())
        self.assertIn("Undo / Redo", state.app_shortcuts["none"])
        self.assertIn("no JSON object", state.config_status["error"])

    def test_one_unusable_function_at_start_keeps_the_mode_and_the_ring(self):
        config = _default_config()
        config.mouse.enabled = True
        config.geometry.center_x = 555
        written = _encoder(config)
        written["profiles"][0]["segments"][0]["macro_cw"] = [{"type": "from-a-newer-version"}]
        self.file.write_text(json.dumps(written))
        self.assertFalse(config_sync.load_gui_shortcuts())
        self.assertIn("from-a-newer-version", state.config_status["error"])
        self.assertIn("Undo / Redo", state.app_shortcuts["none"])
        self.assertEqual((state.gui_config.mouse.enabled, state.gui_config.geometry.center_x), (True, 555))

    def test_without_a_file_the_default_functions_run(self):
        self.assertFalse(config_sync.load_gui_shortcuts())
        self.assertEqual(state.app_shortcuts, shortcuts_from_config(_default_config()))
        self.assertIsNone(state.gui_config)  # the geometry stays the layout's


class GeometryTest(DriverTestCase):
    """A config.json made with another layout than the driver runs."""

    def ring(self, **values):
        config = DialPadConfig(device_name="asusvivobook16x", geometry=layout_geometry("asusvivobook16x"))
        for name, value in values.items():
            setattr(config.geometry, name, value)
        set_state(model="zenbookpro14", gui_config=config, circle_diameter=919, circle_center_x=586)
        config_sync.apply_gui_settings()
        return state.circle_diameter, state.circle_center_x

    def test_the_values_of_the_other_layout_file_are_not_used(self):
        self.assertEqual(self.ring(), (919, 586))

    def test_the_saved_ring_stays_when_the_table_no_longer_lists_the_laptop(self):
        self.replace(layout_detect, find_layout=lambda _layouts: None)
        dialpad.load_layout("auto")
        model = state.model
        config = DialPadConfig(device_name="asusvivobook16x", geometry=layout_geometry("asusvivobook16x"))
        set_state(gui_config=config)
        config_sync.apply_gui_settings()
        self.assertEqual((model, state.circle_diameter), (layout_detect.FALLBACK, config.geometry.circle_diameter))

    def test_a_measured_ring_stays_when_the_laptop_table_changes(self):
        self.assertEqual(self.ring(circle_diameter=1322, center_x=801), (1322, 801))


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


class VirtualDeviceTest(DriverTestCase):
    """New keys replace the virtual device without leaving keys or devices behind."""

    def setUp(self):
        super().setUp()
        self.old, self.new = FakeDevice("old"), FakeDevice("new")
        set_state(dev=SimpleNamespace(create_uinput_device=lambda: self.new), udev=self.old,
                  scroll_modifiers_held=["KEY_LEFTCTRL"])
        self.replace_everywhere(sleep=lambda _seconds: None)
        self.replace(
            virtual_device,
            InputEvent=lambda code, value: (code, value),
            EV_SYN=SimpleNamespace(SYN_REPORT="SYN"), EV_KEY=KeyCodes(), EV_REL=SimpleNamespace(),
            enable_key=lambda *_args, **_kwargs: None,
        )

    def test_held_zoom_key_is_released_on_the_old_device(self):
        virtual_device.reset_udev_device()
        self.assertEqual(self.old.events, [("KEY_LEFTCTRL", 0), ("SYN", 0)])
        self.assertIs(state.udev, self.new)
        self.assertEqual(state.scroll_modifiers_held, [])

    def test_keys_held_by_spacemouse_buttons_go_down_on_the_new_device(self):
        state.spacemouse_applied_keys.extend(["KEY_Z"])
        virtual_device.reset_udev_device()
        self.assertIn(("KEY_Z", 1), self.new.events)
        self.assertNotIn(("KEY_Z", 1), self.old.events)

    def test_a_key_after_a_zoom_step_does_not_get_its_ctrl(self):
        virtual_device.send_key_event("KEY_W")
        self.assertEqual(
            [event for event in self.old.events if event[0] != "SYN"],
            [("KEY_LEFTCTRL", 0), ("KEY_W", 1), ("KEY_W", 0)],
        )
        # The next zoom step presses Ctrl again.
        self.assertEqual(state.scroll_modifiers_held, [])

    def test_a_shortcut_leaves_the_keys_of_spacemouse_buttons_down(self):
        set_state(scroll_modifiers_held=[], spacemouse_applied_keys=["KEY_LEFTCTRL"])
        virtual_device.send_key_event(["KEY_LEFTCTRL", "KEY_Z"])
        self.assertEqual([event for event in self.old.events if event[0] != "SYN"], [("KEY_Z", 1), ("KEY_Z", 0)])

    def test_old_device_is_removed_at_once(self):
        uinput = self.old._uinput
        virtual_device.reset_udev_device()
        self.assertEqual(uinput.destroyed, ["handle"])
        self.assertIsNone(self.old._uinput)
        virtual_device.set_keys_held(["KEY_A"], True)
        self.assertEqual(self.new.events, [("KEY_A", 1), ("SYN", 0)])

    def test_keys_of_variants_are_followed_on_the_keyboard(self):
        config = DialPadConfig(profiles=[Profile(name="Default", segments=[volume_with_ctrl()])])
        state.app_shortcuts = shortcuts_from_config(config)
        virtual_device.enable_config_macro_capabilities()
        self.assertEqual(state.modifiers, {"LEFTCTRL", "RIGHTCTRL"})


def keyboard_block(node, name, letters="feffffdfffefffff fffffffffffffffe"):
    return f'N: Name="{name}"\nH: Handlers=sysrq kbd {node} leds\nB: KEY=402000000 3803078f800d001 {letters}\n\n'


class KeyboardListenerTest(DriverTestCase):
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
            held.append({code.name for code in state.active_modifiers})
            clock[0] += seconds
            ready = steps.pop(0)()
            state.stop_threads = not steps
            return [file for file in files if file in ready], [], []

        set_state(modifiers={ctrl}, coactivator_modifiers={shift})
        self.replace_everywhere(monotonic=lambda: clock[0])
        self.replace(
            keymap,
            EV_KEY="EV_KEY", Device=Keyboard, device=SimpleNamespace(EventsDroppedException=Dropped),
            os=SimpleNamespace(set_blocking=lambda *_args: None), select=SimpleNamespace(select=wait),
            input_devices_text=lambda: "".join(keyboard_block(node, node) for node in present),
            keyboard_nodes=lambda text: keyboard_nodes(text, word_bits=64), KEYBOARD_SEARCH_SECONDS=2,
        )
        with mock.patch.object(keymap, "open", lambda path, _mode: File(path), create=True):
            keymap.listen_keyboard_events()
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
        self.assertEqual(state.active_modifiers, frozenset())


class TouchLoopTest(DriverTestCase):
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

        set_state(d_t=Touchpad(), fd_t="touchpad")
        self.replace(loops, select=SimpleNamespace(select=wait), device=SimpleNamespace(EventsDroppedException=Dropped))
        self.replace(updates, driver_updates_pending=lambda: True,
                     process_pending_driver_updates=lambda gesture_idle: calls.append(("updates", gesture_idle)))
        loops.listen_touchpad_events()
        self.assertEqual(calls, [
            "select", ("updates", True),
            # After lost events libevdev may hold some select() does not know of.
            # The frame after them looks at the fingers again.
            "select", "events", "sync", "events", ("updates", True),
            "select", "events",  # the touchpad is gone: the loop ends
        ])


def still_runs(pid):
    """Not gone and not a zombie, which stays listed in a container without an init."""
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except (FileNotFoundError, ProcessLookupError):
        return False


class ValueCommandTest(unittest.TestCase):
    @mock.patch.object(actions, "VALUE_COMMAND_SECONDS", 0.2)
    def test_a_command_that_hangs_is_given_up_with_what_it_started(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.assertEqual(actions.get_current_value({"value": "echo 40; true"}), "40")
        self.assertIsNone(actions.get_current_value({"value": "echo 40; false"}))
        with tempfile.TemporaryDirectory() as directory:
            pid_file = os.path.join(directory, "pid")
            started = time.monotonic()
            self.assertIsNone(actions.get_current_value({"value": f"sleep 5 & echo $! > {pid_file}; wait"}))
            self.assertLess(time.monotonic() - started, 3)
            child = int(Path(pid_file).read_text())
        deadline = time.monotonic() + 2
        while still_runs(child) and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertFalse(still_runs(child))


class LoggingTest(DriverTestCase):
    """Every module's messages once: in the journal as a service, on stderr by hand."""

    def handlers(self, with_systemd, service):
        class JournalHandler(logging.Handler):
            pass

        stderr = os.fstat(2)
        # A terminal started by the desktop may have inherited the variable.
        stream = f"{stderr.st_dev}:{stderr.st_ino}" if service else "8:12345"
        root = logging.RootLogger(logging.WARNING)
        modules = {"systemd.journal": SimpleNamespace(JournalHandler=JournalHandler) if with_systemd else None}
        with mock.patch.object(logging, "root", root), mock.patch.dict(sys.modules, modules), \
                mock.patch.dict(os.environ, {"JOURNAL_STREAM": stream, "LOG": "DEBUG"}):
            dialpad.setup_logging()
        self.assertEqual(root.level, logging.DEBUG)
        return [type(handler).__name__ for handler in root.handlers]

    def test_messages_arrive_once_and_from_all_modules(self):
        self.assertEqual(self.handlers(with_systemd=True, service=True), ["JournalHandler"])
        self.assertEqual(self.handlers(with_systemd=False, service=True), ["StreamHandler"])
        self.assertEqual(self.handlers(with_systemd=True, service=False), ["StreamHandler", "JournalHandler"])
        self.assertEqual(self.handlers(with_systemd=False, service=False), ["StreamHandler"])


class XauthFileTest(DriverTestCase):
    def test_only_files_of_the_user_count(self):
        with tempfile.TemporaryDirectory() as directory:
            older, newer = (os.path.join(directory, name) for name in ("xauth_z", "xauth_a"))
            for age, path in ((100, older), (50, newer)):
                Path(path).touch()
                os.utime(path, (age, 1000 - age))
            owners = {}

            def lstat(path):
                return SimpleNamespace(st_uid=owners.get(path, 1000), st_mtime=os.stat(path).st_mtime)

            self.replace(xauthority, os=SimpleNamespace(lstat=lstat, getuid=lambda: 1000))
            newest = lambda: xauthority.newest_xauth_file(directory + "/xauth_*")  # noqa: E731
            self.assertEqual(newest(), newer)
            owners[newer] = 1001  # planted by someone else
            self.assertEqual(newest(), older)
            owners[older] = 0
            self.assertIsNone(newest())


class ConfigLockTest(DriverTestCase):
    def test_a_failure_gives_the_lock_back(self):
        def broken(*_args):
            raise ValueError("bad number")

        state.config = SimpleNamespace(set=broken)
        self.replace(config_file, read_config_file=broken)
        for call in (lambda: config_file.config_set("enabled", True), config_sync.load_all_config_values):
            with self.assertRaises(ValueError):
                call()
            self.assertFalse(state.config_lock.locked())


if __name__ == "__main__":
    unittest.main()
