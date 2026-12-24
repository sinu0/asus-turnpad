"""Menu and function state of the driver, without touchpad hardware.

``dialpad.py`` opens devices at import time, so the pure state functions are
extracted from its syntax tree and executed against recorded side effects.
"""

import ast
import dataclasses
import os
import json
import sys
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import app_link  # noqa: E402
import launch  # noqa: E402
from config.legacy_adapter import META_KEY, shortcuts_for_context, shortcuts_from_config  # noqa: E402
from config.presets import brightness, mute, tracks, vertical_scroll, volume, zoom_wheel  # noqa: E402
from config.schema import DialPadConfig, Profile, Segment  # noqa: E402

STATE_FUNCTIONS = {
    "reset_center",
    "profile_meta",
    "single_function_settings",
    "profile_float",
    "function_settings",
    "menu_colors",
    "overlay_look",
    "send_details",
    "send_function_details",
    "show_multifunction_menu",
    "group_settings",
    "is_group",
    "submenu_titles",
    "function_entry",
    "show_submenu",
    "open_submenu",
    "move_submenu_highlight",
    "leave_function",
    "enter_function",
    "show_single_function",
    "remembered_function",
    "show_initial_function_state",
    "return_to_multifunction_menu",
    "select_multifunction_segment",
    "function_has_center_action",
    "release_center",
    "show_menu_after_gesture",
    "queue_rotation_action",
    "rotate_selected_function",
    "rotate_menu_highlight",
    "highlight_menu_slice",
    "go_back",
    "tap_center",
    "open_group_list",
    "enter_named_function",
    "spacemouse_binding",
    "run_spacemouse_action",
    "spacemouse_effective_buttons",
    "spacemouse_layer_maps",
    "spacemouse_bound_buttons",
    "spacemouse_source",
    "control_button_action",
    "apply_control",
    "on_dbus_control",
    "driver_state",
    "publish_driver_state",
    "process_pending_driver_updates",
    "spacemouse_action_keys",
    "turn_selected_function",
    "rotate_dial",
    "shortcuts_for_modifiers",
    "modifier_names",
    "is_multifunction",
    "pad_to_minimum",
    "window_was_changed",
    "select_profile_context",
    "function_memory_key",
    "app_notice_state",
    "set_app_notice",
    "suggest_profile",
    "on_dbus_active_window",
    "on_dbus_active_application",
    "on_dbus_app_commands",
    "on_app_link_change",
    "on_app_link_result",
    "run_app_command",
    "send_profile_offer",
    "open_add_profile",
    "get_appropriate_app_name_and_shortcuts",
    "profile_matches_window",
    "profile_exists_for_window",
    "overlay_enabled",
    "driver_updates_pending",
    "dial_is_idle",
    "check_config_values_changes",
    "apply_polled_window",
    "check_window",
    "on_window_activated",
    "_extract_app_info",
    "physical_dial_event",
    "physical_dial_state",
}


def load_driver_state(shortcuts):
    with open(os.path.join(ROOT, "dialpad.py"), encoding="utf-8") as source:
        tree = ast.parse(source.read())
    functions = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in STATE_FUNCTIONS
    ]
    module = ast.Module(body=functions, type_ignores=[])
    sent, queued = [], []
    namespace = {
        "META_KEY": META_KEY,
        "GENERIC_DESKTOP_ID_WORDS": {"studio", "desktop", "app", "editor", "client", "player", "viewer"},
        "app_shortcuts": shortcuts,
        "app_specific_shortcuts": {},
        "app_name": None,
        "context_name": "",
        "SENT": app_link.SENT,
        "NO_CLIENT": app_link.NO_CLIENT,
        "UNKNOWN_COMMAND": app_link.UNKNOWN_COMMAND,
        "BUSY": app_link.BUSY,
        "APP_ID": "io.github.sinu0.AsusTurnpad",
        "__file__": os.path.join(ROOT, "dialpad.py"),
        "launch": launch,
        "json": json,
        "os": os,
        "sys": sys,
        "threading": threading,
        "pushed_window_title": None,
        "app_link": None,
        "app_notice": {"id": 0, "text": "", "until": 0.0},
        "APP_NOTICE_SECONDS": 6,
        "SUGGESTION_SECONDS": 20,
        "suggestion_shown": ("", 0.0),
        "suggester": None,
        "gui_config": None,
        "monotonic": time.monotonic,
        "shortcuts_for_context": shortcuts_for_context,
        "window_binary": None,
        "window_title": None,
        "focus_known": False,
        "gesture_running": False,
        "last_app": None,
        "mouse_mode": False,
        "spacemouse_mode": False,
        "physical_dial_path": None,
        "xdg_session_type": "wayland",
        "multi_app_mode": None,
        "multi_app_mode_titles": None,
        "multi_app_mode_icons": None,
        "slices_minimum_count": 4,
        "socket_enabled": False,
        # The D-Bus overlay alone must receive the state.
        "dbus_service": object(),
        "dialpad": True,
        "active_modifiers": set(),
        "last_function_by_app": {},
        "submenu": None,
        "submenu_index": 0,
        "send_to_socket": sent.append,
        "enqueue_action": queued.append,
        "send_function_value": lambda *_args: None,
        "run_menu_action": lambda *_args: None,
        "get_current_value": lambda _entry: None,
        "stop_threads": False,
        "time": time.time,
        "last_event_time": 0,
        "disable_due_inactivity_time": 0,
        "pending_file_reload": False,
        "log": type("Log", (), {"info": staticmethod(lambda *a, **k: None),
                                "exception": staticmethod(lambda *a, **k: None),
                                "debug": staticmethod(lambda *a, **k: None)})(),
    }
    exec(compile(module, "dialpad.py", "exec"), namespace)
    return namespace, sent, queued


def last_state(sent):
    for payload in reversed(sent):
        if "title" in payload:
            return payload
    return None


def last_details(sent):
    merged = {}
    for payload in sent:
        merged.update(payload.get("details", {}))
    return merged


class DriverStateTest(unittest.TestCase):
    def setUp(self):
        config = DialPadConfig(profiles=[
            Profile(name="Default", segments=[volume(), vertical_scroll(), tracks()]),
            Profile(
                name="Krita",
                app_id="org.kde.krita.desktop",
                segments=[dataclasses.replace(zoom_wheel(), overlay={"visibility": "pill"}), volume()],
                overlay={"position": "custom", "custom_x": 0.9, "custom_y": 0.2},
            ),
            Profile(
                name="Files",
                app_id="org.gnome.Nautilus.desktop",
                segments=[
                    vertical_scroll(),
                    Segment(
                        title="Display", color="#f4c95d", overlay={"position": "top"},
                        items=[brightness(), Segment(title="Off", enabled=False), mute(), volume()],
                    ),
                    Segment(title="Empty", items=[]),
                ],
            ),
            Profile(
                name="Player",
                app_id="mpv.desktop",
                mode="single",
                single_function="Volume",
                segments=[Segment(title="Hidden", enabled=False), volume()],
            ),
        ])
        self.driver, self.sent, self.queued = load_driver_state(shortcuts_from_config(config))

    def focus(self, app_id, **kwargs):
        self.driver["window_was_changed"](app_id, **kwargs)

    def test_new_application_opens_its_menu_with_colours(self):
        self.focus("org.kde.krita.desktop")
        state = last_state(self.sent)
        self.assertEqual(state["title"], "Menu")
        self.assertEqual(state["titles"][:2], ["Zoom", "Volume"])
        details = last_details(self.sent)
        self.assertEqual(details["profile"], "Krita")
        self.assertEqual(details["colors"][:2], ["#e7b98d", "#6cb6ff"])

    def test_dial_look_comes_from_profile_then_function(self):
        self.focus("org.kde.krita.desktop")
        profile_look = {"position": "custom", "custom_x": 0.9, "custom_y": 0.2}
        self.assertEqual(last_details(self.sent)["look"], profile_look)
        self.driver["enter_function"]("Zoom")
        self.assertEqual(last_details(self.sent)["look"], {**profile_look, "visibility": "pill"})
        self.driver["enter_function"]("Volume")
        self.assertEqual(last_details(self.sent)["look"], profile_look)
        # Another application's profile has no overrides: the defaults apply.
        self.focus("firefox.desktop")
        self.assertEqual(last_details(self.sent)["look"], {})

    def test_last_function_is_remembered_per_application(self):
        self.focus("org.kde.krita.desktop")
        self.driver["enter_function"]("Zoom")
        self.focus("firefox.desktop")
        self.assertEqual(last_state(self.sent)["title"], "Menu")
        self.assertFalse(self.driver["center_activated"])
        self.focus("org.kde.krita.desktop")
        self.assertTrue(self.driver["center_activated"])
        self.assertEqual(self.driver["title"], "Zoom")
        self.assertEqual(last_details(self.sent)["hints"]["cw"], "Zoom in")

    def test_returning_to_menu_forgets_the_function(self):
        self.focus("org.kde.krita.desktop")
        self.driver["enter_function"]("Zoom")
        self.driver["return_to_multifunction_menu"]()
        self.focus("firefox.desktop")
        self.focus("org.kde.krita.desktop")
        self.assertFalse(self.driver["center_activated"])

    def test_function_of_previous_application_is_not_kept(self):
        self.focus("org.kde.krita.desktop")
        self.driver["enter_function"]("Zoom")
        self.driver["last_function_by_app"].clear()
        self.focus("firefox.desktop")
        self.assertFalse(self.driver["center_activated"])
        self.assertIsNone(self.driver["title"])

    def test_single_function_profile_binds_the_dial(self):
        self.focus("mpv.desktop")
        self.assertFalse(self.driver["multi_app_mode"])
        self.assertEqual(self.driver["title"], "Volume")
        self.assertEqual(last_state(self.sent)["titles"], [])
        self.assertEqual(last_details(self.sent)["mode"], "single")
        self.assertEqual(self.driver["function_settings"]("Volume")["treshold"], 30)

    def test_config_reload_keeps_the_selected_function(self):
        self.focus("org.kde.krita.desktop")
        self.driver["enter_function"]("Zoom")
        self.sent.clear()
        self.focus("org.kde.krita.desktop", force=True)
        self.assertTrue(self.driver["center_activated"])
        self.assertEqual(self.driver["title"], "Zoom")
        self.assertNotIn("Menu", [payload.get("title") for payload in self.sent])

    def test_selecting_a_sector_enters_the_function(self):
        self.focus("org.kde.krita.desktop")
        self.driver["title"] = "Zoom"
        self.assertTrue(self.driver["select_multifunction_segment"]())
        self.assertTrue(self.driver["center_activated"])
        self.assertTrue(self.driver["function_has_center_action"]("Zoom"))



class SubmenuTest(unittest.TestCase):
    """A group opens a list of its functions beside the dial."""

    setUp = DriverStateTest.setUp
    focus = DriverStateTest.focus

    def open_group(self):
        self.focus("org.gnome.Nautilus.desktop")
        self.driver["title"] = "Display"
        self.assertTrue(self.driver["select_multifunction_segment"]())

    def test_group_is_a_menu_sector_and_an_empty_group_is_not(self):
        self.focus("org.gnome.Nautilus.desktop")
        self.assertEqual(last_state(self.sent)["titles"][:2], ["Scroll", "Display"])
        self.assertNotIn("Empty", last_state(self.sent)["titles"])

    def test_choosing_a_group_opens_its_list(self):
        self.open_group()
        self.assertFalse(self.driver["center_activated"])
        self.assertEqual(self.driver["submenu"], "Display")
        # The highlighted function is the title; the menu stays the menu.
        state = last_state(self.sent)
        self.assertEqual(state["title"], "Brightness")
        self.assertEqual(state["titles"][:2], ["Scroll", "Display"])
        submenu = last_details(self.sent)["submenu"]
        self.assertEqual(submenu["title"], "Display")
        self.assertEqual(submenu["index"], 1)
        self.assertEqual(submenu["items"], ["Brightness", "Mute", "Volume"])
        self.assertEqual(submenu["selected"], 0)
        self.assertEqual(len(submenu["colors"]), 3)
        self.assertEqual(last_details(self.sent)["look"], {"position": "top"})

    def test_turning_moves_the_highlight_and_stops_at_the_ends(self):
        self.open_group()
        move = self.driver["move_submenu_highlight"]
        self.assertFalse(move("counterclockwise"))
        self.assertTrue(move("clockwise"))
        self.assertTrue(move("clockwise"))
        self.assertFalse(move("clockwise"))
        self.assertEqual(self.driver["title"], "Volume")
        self.assertEqual(last_details(self.sent)["submenu"]["selected"], 2)

    def test_tap_chooses_a_function_and_hold_goes_back_one_level(self):
        self.open_group()
        self.driver["move_submenu_highlight"]("clockwise")
        self.driver["move_submenu_highlight"]("clockwise")
        self.assertTrue(self.driver["select_multifunction_segment"]())
        self.assertTrue(self.driver["center_activated"])
        self.assertEqual(self.driver["title"], "Volume")
        self.assertEqual(self.driver["function_settings"]("Volume")["treshold"], 30)
        self.assertTrue(self.driver["function_has_center_action"]("Volume"))
        details = last_details(self.sent)
        self.assertIsNone(details["submenu"])
        self.assertEqual(details["parent"], "Display")
        self.assertEqual(details["look"], {"position": "top"})

        self.driver["leave_function"]()
        self.assertFalse(self.driver["center_activated"])
        self.assertEqual(self.driver["submenu"], "Display")
        self.assertEqual(last_details(self.sent)["submenu"]["selected"], 2)

        self.driver["leave_function"]()
        self.assertIsNone(self.driver["submenu"])
        self.assertEqual(last_state(self.sent)["title"], "Menu")
        self.assertIsNone(last_details(self.sent)["submenu"])

    def test_launcher_in_a_list_runs_and_keeps_the_list(self):
        self.open_group()
        self.driver["move_submenu_highlight"]("clockwise")
        self.queued.clear()
        self.assertTrue(self.driver["select_multifunction_segment"]())
        self.assertEqual(len(self.queued), 1)
        self.assertFalse(self.driver["center_activated"])
        self.assertEqual(self.driver["submenu"], "Display")
        self.assertEqual(self.driver["title"], "Mute")

    def test_function_of_a_group_is_remembered(self):
        self.open_group()
        self.driver["select_multifunction_segment"]()
        self.assertEqual(self.driver["last_function_by_app"]["org.gnome.Nautilus.desktop"], ("Display", "Brightness"))
        self.focus("firefox.desktop")
        self.assertIsNone(self.driver["submenu"])
        self.focus("org.gnome.Nautilus.desktop")
        self.assertTrue(self.driver["center_activated"])
        self.assertEqual(self.driver["submenu"], "Display")
        self.assertEqual(self.driver["title"], "Brightness")

    def test_config_reload_keeps_the_open_list(self):
        self.open_group()
        self.driver["move_submenu_highlight"]("clockwise")
        self.focus("org.gnome.Nautilus.desktop", force=True)
        self.assertEqual(self.driver["submenu"], "Display")
        self.assertEqual(self.driver["title"], "Mute")


class FocusedWindowTest(unittest.TestCase):
    """The window poll, AT-SPI and the pushes from D-Bus: who names the application."""

    setUp_state = DriverStateTest.setUp
    KRITA, FILES = "/usr/bin/org.kde.krita", "/usr/bin/org.gnome.nautilus"

    def setUp(self):
        self.setUp_state()
        self.driver.update(
            driver_state_lock=threading.RLock(), config_status={"pending": False},
            pending_active_application=None, pending_config_reload=False, pending_gui_config=None,
            pending_calibration=None, pending_controls=[], pending_window_title=None,
            pending_window_title_set=False, pending_context_refresh=False,
            publish_driver_state=lambda: None,
        )

    def poll(self, *answers, loop=True):
        """check_window() for these (binary, title) answers; the input loop looks for
        updates after each one, unless it is another thread's turn (``loop``)."""
        answers = list(answers)

        def sleep(_seconds):
            self.driver["stop_threads"] = not answers
            if loop and self.driver["driver_updates_pending"]():
                self.driver["process_pending_driver_updates"](gesture_idle=not self.driver["gesture_running"])

        self.driver.update(stop_threads=False, sleep=sleep, get_active_window_title=lambda: answers.pop(0))
        self.driver["check_window"]()

    def activate(self, name):
        app = type("App", (), {"name": name})()
        source = type("Frame", (), {"name": "window of " + name, "getApplication": lambda _self: app})()
        self.driver["on_window_activated"](type("Event", (), {"detail1": 1, "source": source})())

    def test_an_idle_touchpad_gets_the_new_application_at_once(self):
        self.poll((self.KRITA, "a.kra"))
        self.assertEqual(self.driver["app_name"], "org.kde.krita.desktop")
        self.assertEqual(self.driver["window_title"], "a.kra")

    def test_a_change_during_a_gesture_waits_for_its_end(self):
        self.poll((self.KRITA, "a.kra"))
        self.driver["process_pending_driver_updates"](gesture_idle=False)
        self.poll((self.FILES, "Home"))
        self.driver["process_pending_driver_updates"](gesture_idle=False)
        self.assertEqual(self.driver["app_name"], "org.kde.krita.desktop")
        self.driver["process_pending_driver_updates"]()
        self.assertEqual(self.driver["app_name"], "org.gnome.Nautilus.desktop")
        # The poll's title stays a polled one: the next poll replaces it.
        self.assertEqual(self.driver["window_title"], "Home")
        self.assertIsNone(self.driver["pushed_window_title"])

    def test_focus_that_returns_during_a_gesture_changes_nothing(self):
        self.poll((self.KRITA, ""))
        self.driver["process_pending_driver_updates"](gesture_idle=False)
        self.poll((self.FILES, ""), (self.KRITA, ""))
        self.driver["process_pending_driver_updates"]()
        self.assertEqual(self.driver["app_name"], "org.kde.krita.desktop")

    def test_the_loops_that_wake_by_themselves_apply_it(self):
        self.driver["physical_dial_path"] = "/dev/hidraw1"
        self.poll((self.KRITA, ""), loop=False)
        self.assertIsNone(self.driver["app_name"])
        self.assertTrue(self.driver["driver_updates_pending"]())
        self.driver["process_pending_driver_updates"]()
        self.assertEqual(self.driver["app_name"], "org.kde.krita.desktop")
        self.assertFalse(self.driver["driver_updates_pending"]())

    def test_an_answer_without_an_application_replaces_no_change_that_waits(self):
        self.driver["on_dbus_active_application"](self.KRITA)
        self.poll((None, None), loop=False)
        self.driver["process_pending_driver_updates"]()
        self.assertEqual(self.driver["app_name"], "org.kde.krita.desktop")

    def test_at_spi_only_counts_where_nothing_else_answers(self):
        self.poll((None, None))
        self.activate("Krita")
        self.assertEqual(self.driver["pending_active_application"], "krita")
        # The poll still knows nothing: AT-SPI's title and application stay.
        self.driver["process_pending_driver_updates"]()
        self.poll((None, None))
        self.assertEqual(self.driver["window_title"], "window of Krita")
        self.assertEqual(self.driver["app_name"], "org.kde.krita.desktop")
        # A backend answers after all (sway, niri): from now on it decides.
        self.poll((self.FILES, "Home"))
        self.activate("Krita")
        self.assertIsNone(self.driver["pending_active_application"])
        self.assertEqual(self.driver["window_title"], "Home")

    def test_a_push_ends_at_spi(self):
        for push in (("on_dbus_active_application", "org.gnome.Nautilus.desktop"),
                     ("on_dbus_active_window", "org.gnome.Nautilus.desktop", "Home")):
            with self.subTest(push=push[0]):
                self.driver.update(focus_known=False, last_app=None)
                self.driver[push[0]](*push[1:])
                self.activate("Krita")
                self.assertEqual(self.driver["pending_active_application"], "org.gnome.nautilus.desktop")


class OwnerTest(unittest.TestCase):
    """What switches or replaces the dial's state from outside runs on the input loop."""

    setUp_state = DriverStateTest.setUp

    def setUp(self):
        self.setUp_state()
        self.ran = []
        self.clock = 1000.0
        self.driver.update(
            driver_state_lock=threading.RLock(), config_status={"pending": False},
            pending_active_application=None, pending_config_reload=False, pending_gui_config=None,
            pending_calibration=None, pending_controls=[], pending_window_title=None,
            pending_window_title_set=False, pending_context_refresh=False,
            publish_driver_state=lambda: None, time=lambda: self.clock, last_event_time=900.0,
            disable_due_inactivity_time=60, deactivate_dialpad=self.deactivate,
            load_all_config_values=lambda: self.ran.append("dialpad_dev"),
            apply_gui_settings=lambda: self.ran.append("config.json"),
        )

    def deactivate(self):
        self.ran.append("off")
        self.driver["dialpad"] = False

    def test_an_unused_dial_goes_off_without_a_touch(self):
        self.driver["last_event_time"] = 950.0
        self.assertFalse(self.driver["driver_updates_pending"]())
        self.clock = 1011.0
        self.assertTrue(self.driver["driver_updates_pending"]())
        self.driver["process_pending_driver_updates"]()
        self.assertEqual(self.ran, ["off"])
        self.assertFalse(self.driver["driver_updates_pending"]())

    def test_neither_a_gesture_nor_a_touch_just_now_loses_the_dial(self):
        self.driver["process_pending_driver_updates"](gesture_idle=False)
        self.driver["gesture_running"] = False
        self.driver["last_event_time"] = self.clock  # the touch that starts with this frame
        self.driver["process_pending_driver_updates"]()
        self.driver.update(last_event_time=900.0, disable_due_inactivity_time=0)  # never by itself
        self.driver["process_pending_driver_updates"]()
        self.assertEqual(self.ran, [])

    def test_a_changed_file_is_loaded_between_gestures(self):
        self.driver["disable_due_inactivity_time"] = 0
        self.driver["check_config_values_changes"]()  # the watcher's thread
        self.driver["process_pending_driver_updates"](gesture_idle=False)
        self.assertEqual(self.ran, [])
        self.assertTrue(self.driver["driver_updates_pending"]())
        self.driver["process_pending_driver_updates"]()
        self.assertEqual(self.ran, ["dialpad_dev", "config.json"])


class PhysicalDialTest(unittest.TestCase):
    """The knob of the StudioBook: no absolute angle, steps and presses."""

    setUp_state = DriverStateTest.setUp
    focus = DriverStateTest.focus

    def setUp(self):
        self.setUp_state()
        self.rotations, self.centre_actions, self.idle = [], [], []
        self.driver["run_rotation_action"] = lambda *args: self.rotations.append(args)
        self.driver["run_function_center_action"] = lambda *args: self.centre_actions.append(args)
        self.driver.update(
            shortcut_has_scroll_action=lambda *_args: False, time=time.time, center_hold_time=0.5,
            process_pending_driver_updates=lambda gesture_idle=True: self.idle.append(gesture_idle),
        )

    def knob(self, steps=0, gesture=None):
        """One report of the knob, with the actions it queues."""
        self.driver["physical_dial_event"](steps, gesture)
        while self.queued:
            self.queued.pop(0)()

    def test_steps_walk_the_menu_and_skip_empty_sectors(self):
        self.focus("org.kde.krita.desktop")
        rotate = self.knob
        rotate(1)
        self.assertEqual(self.driver["title"], "Zoom")
        self.assertEqual(last_state(self.sent)["title"], "Zoom")
        rotate(1)
        self.assertEqual(self.driver["title"], "Volume")
        rotate(1)
        self.assertEqual(self.driver["title"], "Zoom")
        rotate(-2)
        self.assertEqual(self.driver["title"], "Zoom")

    def test_press_enters_turn_runs_hold_returns(self):
        self.focus("org.kde.krita.desktop")
        self.knob(1)
        self.knob(gesture="tap")
        self.assertTrue(self.driver["center_activated"])
        self.knob(-2)
        self.assertEqual([args[1] for args in self.rotations], ["counterclockwise"] * 2)
        self.assertEqual(self.rotations[0][4], "Zoom")
        self.knob(gesture="tap")
        self.assertEqual(len(self.centre_actions), 1)
        self.knob(gesture="hold")
        self.assertFalse(self.driver["center_activated"])
        self.assertEqual(last_state(self.sent)["title"], "Menu")

    def test_group_list_with_the_knob(self):
        self.focus("org.gnome.Nautilus.desktop")
        self.knob(2)
        self.assertEqual(self.driver["title"], "Display")
        self.knob(gesture="tap")
        self.assertEqual(self.driver["submenu"], "Display")
        self.knob(1)
        self.assertEqual(self.driver["title"], "Mute")
        self.knob(gesture="hold")
        self.assertIsNone(self.driver["submenu"])

    def test_a_press_acts_before_pending_updates_apply(self):
        # A focus change between press and release must not run the new application's action.
        self.focus("org.kde.krita.desktop")
        self.driver["physical_dial_event"](0, None, True)
        self.driver["physical_dial_event"](0, "tap")
        self.driver["physical_dial_event"](1, None)
        self.assertEqual(self.idle, [False, False, True])

    def test_single_function_profile_turns_at_once(self):
        self.focus("mpv.desktop")
        self.knob(1)
        self.assertEqual(self.rotations[0][1], "clockwise")
        self.assertEqual(self.rotations[0][4], "Volume")


if __name__ == "__main__":
    unittest.main()
