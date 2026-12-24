"""The D-Bus Control commands and the DriverState snapshot of the driver, without hardware.

The pieces around them (the toggle, the config, the input sources) are small fakes.
"""

import json
import os
import sys
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from config.legacy_adapter import META_KEY  # noqa: E402
from config.presets import tracks, vertical_scroll, volume, zoom_wheel  # noqa: E402
from config.schema import (  # noqa: E402
    DialPadConfig, Profile, Segment, SpaceMouseAction, SpaceMouseButton, SpaceMouseConfig,
)
from driver import dial, publish, remote, spacemouse, updates, window  # noqa: E402
from driver.state import state  # noqa: E402
from spacemouse_dial import LayerState  # noqa: E402
from tests.driver_case import DialCase, set_state  # noqa: E402


class Key:
    """An evdev key as the driver holds it: only the name matters here."""

    def __init__(self, name):
        self.name = name


class Source:
    name = "spacemouse"
    connected = True
    device_name = "SpacePilot PRO"

    def __init__(self):
        self.layers = LayerState()
        self.motion_shown = {"sensitivity": 1.0, "rotation": True, "translation": True}


class DriverCase(DialCase):
    """The driver with Krita's profile in focus and the dial off."""

    def setUp(self):
        super().setUp()
        buttons = {
            "0": SpaceMouseButton(press=SpaceMouseAction("dial")),
            "1": SpaceMouseButton(press=SpaceMouseAction("select")),
            "2": SpaceMouseButton(press=SpaceMouseAction("modifier", modifier="Ctrl")),
            "3": SpaceMouseButton(press=SpaceMouseAction("key_hold", keys=["KEY_Z"])),
            "4": SpaceMouseButton(press=SpaceMouseAction("none")),
            "5": SpaceMouseButton(hold=SpaceMouseAction("dial")),
            "6": SpaceMouseButton(press=SpaceMouseAction("function", slot=1)),
            "7": SpaceMouseButton(press=SpaceMouseAction("back")),
        }
        self.config = DialPadConfig(
            spacemouse=SpaceMouseConfig(buttons=buttons),
            profiles=[
                Profile(name="Default", segments=[volume(), vertical_scroll(), tracks()]),
                Profile(
                    name="Krita", app_id="org.kde.krita.desktop",
                    segments=[zoom_wheel(), volume(), Segment(title="Brush", items=[volume(), tracks()])],
                ),
            ],
        )
        self.load_dial(self.config)
        self.clock = [5000.0]
        self.toggles = []
        self.states = []

        def toggle(current):
            self.toggles.append(current)
            state.dialpad = not current

        class Service:
            @staticmethod
            def emit_driver_state(shown):
                # A snapshot is computed and handed over under one lock.
                states.append((shown, publish_lock.locked()))

        states = self.states
        publish_lock = state.driver_state_publish_lock
        set_state(dialpad=False, gui_config=self.config, dbus_service=Service,
                  config_status={"revision": "abc123", "error": "", "pending": False})
        self.replace(dial, toggle_top_right_icon=toggle)
        self.replace(remote, PENDING_CONTROLS_MAX=4)
        self.replace_everywhere(time=lambda: self.clock[0])
        window.window_was_changed("org.kde.krita.desktop")

    def control(self, command):
        return remote.on_dbus_control(command)

    def process(self, **kwargs):
        updates.process_pending_driver_updates(**kwargs)


class ControlTest(DriverCase):

    def test_understood_commands_are_queued_not_run(self):
        for command in ("toggle", "rotate:1", "function:0", "group", "button:1", "function=Zoom"):
            self.assertTrue(self.control(command), command)
        self.assertEqual(len(state.pending_controls), 4)  # the oldest were dropped
        self.assertEqual(self.toggles, [])

    def test_mute_is_a_lease_granted_at_once_not_a_queued_command(self):
        lease = state.spacemouse_mute
        self.assertTrue(self.control("mute:3000"))
        self.assertEqual(state.pending_controls, [])  # no waiting for a gesture or the loop
        self.assertTrue(lease.active(self.clock[0]))
        self.assertTrue(lease.active(self.clock[0] + 2.9))
        self.assertFalse(lease.active(self.clock[0] + 3.1))
        self.assertTrue(self.control("mute:3000"))
        self.assertTrue(self.control("mute:0"))
        self.assertFalse(lease.active(self.clock[0]))
        self.assertEqual(self.toggles, [])

    def test_mute_out_of_range_is_refused_and_changes_nothing(self):
        lease = state.spacemouse_mute
        for command in ("mute", "mute:5001", "mute:-1", "mute=1000", "mute:x"):
            self.assertFalse(self.control(command), command)
        self.assertFalse(lease.active(self.clock[0]))

    def test_mute_does_not_push_out_the_commands_waiting(self):
        for _ in range(4):
            self.control("rotate:1")
        self.control("mute:1000")
        self.assertEqual(len(state.pending_controls), 4)

    def test_unknown_commands_are_refused(self):
        for command in ("", "dance", "rotate:99", "function:-1", None):
            self.assertFalse(self.control(command), command)
        self.assertEqual(state.pending_controls, [])

    def test_button_needs_a_press_action_a_command_can_run(self):
        self.assertTrue(self.control("button:0"))
        self.assertTrue(self.control("button:6"))
        # Modifiers and held keys are the loop's business, none leaves the button
        # alone, a hold-only button or an unbound one has no press.
        for index in (2, 3, 4, 5, 40):
            self.assertFalse(self.control("button:%d" % index), index)

    def test_a_button_only_the_active_layer_binds(self):
        layers = {"Fn": {"40": SpaceMouseButton(press=SpaceMouseAction("back"))}}
        state.app_specific_shortcuts[META_KEY]["spacemouse_layers"] = layers
        self.replace(spacemouse, active_layer=lambda: "Fn")
        self.assertTrue(self.control("button:40"))

    def test_commands_wait_for_the_loop_and_for_an_idle_gesture(self):
        self.control("dial-on")
        self.process(gesture_idle=False)
        self.assertEqual(self.toggles, [])
        self.assertEqual(len(state.pending_controls), 1)
        self.process()
        self.assertEqual(self.toggles, [False])
        self.assertEqual(state.pending_controls, [])

    def test_dial_on_off_and_toggle(self):
        self.control("dial-off")
        self.control("dial-on")
        self.control("dial-on")
        self.control("toggle")
        self.control("dial-off")
        self.process()
        # off (already off: nothing), on, on (already on: nothing), toggle off, off (nothing)
        self.assertEqual(self.toggles, [False, True])
        self.assertFalse(state.dialpad)

    def test_rotate_walks_the_menu_and_needs_the_dial_on(self):
        dial.show_initial_function_state()
        before = state.title
        self.control("rotate:1")
        self.process()
        self.assertEqual(state.title, before)
        state.dialpad = True
        self.control("rotate:2")
        self.process()
        first = state.title
        self.control("rotate:-1")
        self.process()
        titles = [entry for entry in state.multi_app_mode_titles if entry]
        self.assertEqual((first, state.title), (titles[1], titles[0]))

    def test_function_slot_switches_the_dial_on_and_enters_the_function(self):
        self.control("function:1")
        self.process()
        self.assertEqual(self.toggles, [False])
        self.assertTrue(state.center_activated)
        self.assertEqual(state.title, "Volume")

    def test_function_by_title_and_back(self):
        state.dialpad = True
        self.control("function=Zoom")
        self.process()
        self.assertEqual((state.center_activated, state.title), (True, "Zoom"))
        self.control("back")
        self.process()
        self.assertFalse(state.center_activated)

    def test_group_opens_the_first_list_or_a_named_one(self):
        self.control("group=Brush")
        self.process()
        self.assertEqual(state.submenu, "Brush")
        self.assertEqual(self.toggles, [False])
        self.control("back")
        self.control("group")
        self.process()
        self.assertEqual(state.submenu, "Brush")

    def test_select_taps_the_highlighted_function(self):
        state.dialpad = True
        dial.show_initial_function_state()
        state.title = "Zoom"
        self.control("select")
        self.process()
        self.assertTrue(state.center_activated)

    def test_button_runs_the_press_action(self):
        self.control("button:6")
        self.process()
        self.assertEqual(state.title, "Volume")
        self.assertTrue(state.center_activated)

    def test_profile_binding_replaces_the_global_one(self):
        shortcuts = state.app_specific_shortcuts
        shortcuts[META_KEY]["spacemouse_buttons"] = {"1": SpaceMouseButton(press=SpaceMouseAction("none"))}
        self.assertFalse(self.control("button:1"))

    def test_nothing_runs_behind_the_lock_screen(self):
        ran = []
        self.replace(spacemouse, run_spacemouse_action=ran.append)
        for name in ("tap_center", "go_back", "rotate_dial", "enter_named_function", "open_group_list"):
            self.replace(dial, **{name: lambda *_args, **_kwargs: ran.append(True)})
        set_state(session_away=True, dialpad=True)
        for command in ("button:1", "select", "back", "function:1", "toggle"):
            self.assertTrue(self.control(command), command)
            self.process()
        self.assertEqual((ran, self.toggles), ([], []))
        self.control("dial-off")
        self.process()
        self.assertEqual(self.toggles, [True])
        state.session_away = False
        self.control("button:1")
        self.process()
        self.assertEqual(len(ran), 1)

    def test_a_dial_used_from_another_program_does_not_go_off(self):
        self.replace(dial, rotate_dial=lambda _direction: None)
        set_state(dialpad=True, last_event_time=self.clock[0], disable_due_inactivity_time=120)
        for _ in range(3):
            self.clock[0] += 100
            self.control("rotate:1")
            self.process()
            self.assertFalse(updates.dial_is_idle())

    def test_a_failing_command_does_not_stop_the_others(self):
        calls = []

        def broken(_current):
            calls.append("broken")
            raise RuntimeError("no touchpad")

        self.replace(dial, toggle_top_right_icon=broken)
        self.control("toggle")
        self.control("rotate:1")
        self.process()
        self.assertEqual(calls, ["broken"])
        self.assertEqual(state.pending_controls, [])


class DriverStateTest(DriverCase):
    def snapshot(self):
        return publish.driver_state()

    def test_keys_and_idle_values(self):
        self.assertEqual(self.snapshot(), {
            "profile": "Krita", "app": "org.kde.krita.desktop", "dial": False, "mode": "multi", "group": "", "function": "",
            "modifiers": [], "keys_held": [], "spacemouse": False, "spacemouse_device": "",
            "layer": "", "motion": {"sensitivity": 1.0, "rotation": True, "translation": True},
            "config_revision": "abc123",
            "app_link": False, "app_context": {}, "context": "", "suggest": "", "notice": {},
        })
        json.dumps(self.snapshot())

    def test_follows_dial_group_and_function(self):
        state.dialpad = True
        dial.open_submenu("Brush")
        shown = self.snapshot()
        self.assertEqual((shown["app"], shown["dial"], shown["group"], shown["function"]),
                         ("org.kde.krita.desktop", True, "Brush", ""))
        dial.select_multifunction_segment()
        shown = self.snapshot()
        self.assertEqual((shown["group"], shown["function"]), ("Brush", "Volume"))

    def test_modifiers_are_named_and_other_keys_listed(self):
        state.spacemouse_applied_keys.extend([Key("KEY_LEFTCTRL"), Key("KEY_Z"), Key("KEY_RIGHTALT")])
        shown = self.snapshot()
        # Both sides of a modifier count only through the key the button holds.
        self.assertEqual(shown["modifiers"], ["Ctrl"])
        self.assertEqual(shown["keys_held"], ["KEY_Z", "KEY_RIGHTALT"])

    def test_spacemouse_connection(self):
        source = Source()
        state.input_sources.append(source)
        self.assertEqual(
            (self.snapshot()["spacemouse"], self.snapshot()["spacemouse_device"]), (True, "SpacePilot PRO"),
        )
        source.connected = False
        self.assertFalse(self.snapshot()["spacemouse"])

    def test_layer_and_motion_of_the_spacemouse(self):
        source = Source()
        state.input_sources.append(source)
        source.layers.activate(7, "Shift layer", "toggle")
        source.motion_shown = {"sensitivity": 1.5, "rotation": False, "translation": True}
        shown = self.snapshot()
        self.assertEqual(shown["layer"], "Shift layer")
        self.assertEqual(shown["motion"], {"sensitivity": 1.5, "rotation": False, "translation": True})
        json.dumps(shown)
        source.connected = False
        self.assertEqual(self.snapshot()["layer"], "")

    def test_publish_hands_the_snapshot_to_the_service(self):
        publish.publish_driver_state()
        self.assertEqual(self.states, [(self.snapshot(), True)])  # handed over under the publish lock
        self.assertFalse(state.driver_state_publish_lock.locked())
        state.dbus_service = None
        publish.publish_driver_state()
        self.assertEqual(len(self.states), 1)

    def test_an_older_snapshot_is_never_emitted_after_a_newer_one(self):
        computed, release = [], threading.Event()
        counter = iter(range(10))

        def slow_state():
            number = next(counter)
            computed.append(number)
            if number == 0:
                release.wait(5)  # the first publisher stalls after computing its snapshot
            return {"n": number}

        self.replace(publish, driver_state=slow_state)
        self.states.clear()
        first = threading.Thread(target=publish.publish_driver_state)
        first.start()
        while not computed:
            time.sleep(0.005)
        second = threading.Thread(target=publish.publish_driver_state)
        second.start()
        time.sleep(0.1)
        self.assertEqual(computed, [0])  # the second one waits for the lock before it computes
        release.set()
        first.join(5)
        second.join(5)
        self.assertEqual([shown["n"] for shown, _locked in self.states], [0, 1])

    def test_processing_updates_publishes(self):
        self.states.clear()
        self.process()
        self.assertEqual(len(self.states), 1)


if __name__ == "__main__":
    unittest.main()
