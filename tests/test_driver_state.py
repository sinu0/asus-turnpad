"""Menu and function state of the driver, without touchpad hardware."""

import dataclasses
import os
import sys
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from libevdev import EV_ABS, EV_SYN, InputEvent  # noqa: E402

from config.legacy_adapter import shortcuts_from_config  # noqa: E402
from config.presets import brightness, mute, tracks, vertical_scroll, volume, zoom_wheel  # noqa: E402
from config.schema import DialPadConfig, Profile, Segment  # noqa: E402
from desktop.active_window import WindowInfo  # noqa: E402
from driver import (  # noqa: E402
    actions, config_sync, dial, loops, pointer_hold, profile, publish, remote, updates, virtual_device, window,
)
from driver.state import state  # noqa: E402
from tests.driver_case import DialCase, set_state  # noqa: E402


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


class MenuCase(DialCase):
    """Four applications' profiles: the default one, one with looks, one with a group and a single function."""

    def setUp(self):
        super().setUp()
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
        self.load_dial(config)


class DriverStateTest(MenuCase):
    def test_new_application_opens_its_menu_with_colours(self):
        self.focus("org.kde.krita.desktop")
        shown = last_state(self.sent)
        self.assertEqual(shown["title"], "Menu")
        self.assertEqual(shown["titles"][:2], ["Zoom", "Volume"])
        details = last_details(self.sent)
        self.assertEqual(details["profile"], "Krita")
        self.assertEqual(details["colors"][:2], ["#e7b98d", "#6cb6ff"])

    def test_dial_look_comes_from_profile_then_function(self):
        self.focus("org.kde.krita.desktop")
        profile_look = {"position": "custom", "custom_x": 0.9, "custom_y": 0.2}
        self.assertEqual(last_details(self.sent)["look"], profile_look)
        dial.enter_function("Zoom")
        self.assertEqual(last_details(self.sent)["look"], {**profile_look, "visibility": "pill"})
        dial.enter_function("Volume")
        self.assertEqual(last_details(self.sent)["look"], profile_look)
        # Another application's profile has no overrides: the defaults apply.
        self.focus("firefox.desktop")
        self.assertEqual(last_details(self.sent)["look"], {})

    def test_last_function_is_remembered_per_application(self):
        self.focus("org.kde.krita.desktop")
        dial.enter_function("Zoom")
        self.focus("firefox.desktop")
        self.assertEqual(last_state(self.sent)["title"], "Menu")
        self.assertFalse(state.center_activated)
        self.focus("org.kde.krita.desktop")
        self.assertTrue(state.center_activated)
        self.assertEqual(state.title, "Zoom")
        self.assertEqual(last_details(self.sent)["hints"]["cw"], "Zoom in")

    def test_returning_to_menu_forgets_the_function(self):
        self.focus("org.kde.krita.desktop")
        dial.enter_function("Zoom")
        dial.return_to_multifunction_menu()
        self.focus("firefox.desktop")
        self.focus("org.kde.krita.desktop")
        self.assertFalse(state.center_activated)

    def test_function_of_previous_application_is_not_kept(self):
        self.focus("org.kde.krita.desktop")
        dial.enter_function("Zoom")
        state.last_function_by_app.clear()
        self.focus("firefox.desktop")
        self.assertFalse(state.center_activated)
        self.assertIsNone(state.title)

    def test_single_function_profile_binds_the_dial(self):
        self.focus("mpv.desktop")
        self.assertFalse(state.multi_app_mode)
        self.assertEqual(state.title, "Volume")
        self.assertEqual(last_state(self.sent)["titles"], [])
        self.assertEqual(last_details(self.sent)["mode"], "single")
        self.assertEqual(profile.function_settings("Volume")["treshold"], 30)

    def test_config_reload_keeps_the_selected_function(self):
        self.focus("org.kde.krita.desktop")
        dial.enter_function("Zoom")
        self.sent.clear()
        self.focus("org.kde.krita.desktop", force=True)
        self.assertTrue(state.center_activated)
        self.assertEqual(state.title, "Zoom")
        self.assertNotIn("Menu", [payload.get("title") for payload in self.sent])

    def test_selecting_a_sector_enters_the_function(self):
        self.focus("org.kde.krita.desktop")
        state.title = "Zoom"
        self.assertTrue(dial.select_multifunction_segment())
        self.assertTrue(state.center_activated)
        self.assertTrue(profile.function_has_center_action("Zoom"))



class SubmenuTest(MenuCase):
    """A group opens a list of its functions beside the dial."""

    def open_group(self):
        self.focus("org.gnome.Nautilus.desktop")
        state.title = "Display"
        self.assertTrue(dial.select_multifunction_segment())

    def test_group_is_a_menu_sector_and_an_empty_group_is_not(self):
        self.focus("org.gnome.Nautilus.desktop")
        self.assertEqual(last_state(self.sent)["titles"][:2], ["Scroll", "Display"])
        self.assertNotIn("Empty", last_state(self.sent)["titles"])

    def test_choosing_a_group_opens_its_list(self):
        self.open_group()
        self.assertFalse(state.center_activated)
        self.assertEqual(state.submenu, "Display")
        # The highlighted function is the title; the menu stays the menu.
        shown = last_state(self.sent)
        self.assertEqual(shown["title"], "Brightness")
        self.assertEqual(shown["titles"][:2], ["Scroll", "Display"])
        submenu = last_details(self.sent)["submenu"]
        self.assertEqual(submenu["title"], "Display")
        self.assertEqual(submenu["index"], 1)
        self.assertEqual(submenu["items"], ["Brightness", "Mute", "Volume"])
        self.assertEqual(submenu["selected"], 0)
        self.assertEqual(len(submenu["colors"]), 3)
        self.assertEqual(last_details(self.sent)["look"], {"position": "top"})

    def test_turning_moves_the_highlight_and_stops_at_the_ends(self):
        self.open_group()
        move = dial.move_submenu_highlight
        self.assertFalse(move("counterclockwise"))
        self.assertTrue(move("clockwise"))
        self.assertTrue(move("clockwise"))
        self.assertFalse(move("clockwise"))
        self.assertEqual(state.title, "Volume")
        self.assertEqual(last_details(self.sent)["submenu"]["selected"], 2)

    def test_tap_chooses_a_function_and_hold_goes_back_one_level(self):
        self.open_group()
        dial.move_submenu_highlight("clockwise")
        dial.move_submenu_highlight("clockwise")
        self.assertTrue(dial.select_multifunction_segment())
        self.assertTrue(state.center_activated)
        self.assertEqual(state.title, "Volume")
        self.assertEqual(profile.function_settings("Volume")["treshold"], 30)
        self.assertTrue(profile.function_has_center_action("Volume"))
        details = last_details(self.sent)
        self.assertIsNone(details["submenu"])
        self.assertEqual(details["parent"], "Display")
        self.assertEqual(details["look"], {"position": "top"})

        dial.leave_function()
        self.assertFalse(state.center_activated)
        self.assertEqual(state.submenu, "Display")
        self.assertEqual(last_details(self.sent)["submenu"]["selected"], 2)

        dial.leave_function()
        self.assertIsNone(state.submenu)
        self.assertEqual(last_state(self.sent)["title"], "Menu")
        self.assertIsNone(last_details(self.sent)["submenu"])

    def test_launcher_in_a_list_runs_and_keeps_the_list(self):
        self.open_group()
        dial.move_submenu_highlight("clockwise")
        self.queued.clear()
        self.assertTrue(dial.select_multifunction_segment())
        self.assertEqual(len(self.queued), 1)
        self.assertFalse(state.center_activated)
        self.assertEqual(state.submenu, "Display")
        self.assertEqual(state.title, "Mute")

    def test_function_of_a_group_is_remembered(self):
        self.open_group()
        dial.select_multifunction_segment()
        self.assertEqual(state.last_function_by_app["org.gnome.Nautilus.desktop"], ("Display", "Brightness"))
        self.focus("firefox.desktop")
        self.assertIsNone(state.submenu)
        self.focus("org.gnome.Nautilus.desktop")
        self.assertTrue(state.center_activated)
        self.assertEqual(state.submenu, "Display")
        self.assertEqual(state.title, "Brightness")

    def test_config_reload_keeps_the_open_list(self):
        self.open_group()
        dial.move_submenu_highlight("clockwise")
        self.focus("org.gnome.Nautilus.desktop", force=True)
        self.assertEqual(state.submenu, "Display")
        self.assertEqual(state.title, "Mute")


class FocusedWindowTest(MenuCase):
    """The window poll, AT-SPI and the pushes from D-Bus: who names the application."""

    KRITA, FILES = "/usr/bin/org.kde.krita", "/usr/bin/org.gnome.nautilus"

    def setUp(self):
        super().setUp()
        self.replace(publish, publish_driver_state=lambda: None)

    def poll(self, *answers, loop=True):
        """check_window() for these (program path, title) answers; the input loop looks for
        updates after each one, unless it is another thread's turn (``loop``)."""
        answers = list(answers)

        def sleep(_seconds):
            state.stop_threads = not answers
            if loop and updates.driver_updates_pending():
                updates.process_pending_driver_updates(gesture_idle=not state.gesture_running)

        set_state(stop_threads=False)
        self.replace_everywhere(sleep=sleep)
        self.replace(window, get_active_window=lambda: WindowInfo(None, *answers.pop(0)))
        window.check_window()

    def activate(self, name):
        app = type("App", (), {"name": name})()
        source = type("Frame", (), {"name": "window of " + name, "getApplication": lambda _self: app})()
        window.on_window_activated(type("Event", (), {"detail1": 1, "source": source})())

    def test_an_idle_touchpad_gets_the_new_application_at_once(self):
        self.poll((self.KRITA, "a.kra"))
        self.assertEqual(state.app_name, "org.kde.krita.desktop")
        self.assertEqual(state.window_title, "a.kra")

    def test_a_change_during_a_gesture_waits_for_its_end(self):
        self.poll((self.KRITA, "a.kra"))
        updates.process_pending_driver_updates(gesture_idle=False)
        self.poll((self.FILES, "Home"))
        updates.process_pending_driver_updates(gesture_idle=False)
        self.assertEqual(state.app_name, "org.kde.krita.desktop")
        updates.process_pending_driver_updates()
        self.assertEqual(state.app_name, "org.gnome.Nautilus.desktop")
        # The poll's title stays a polled one: the next poll replaces it.
        self.assertEqual(state.window_title, "Home")
        self.assertIsNone(state.pushed_window_title)

    def test_focus_that_returns_during_a_gesture_changes_nothing(self):
        self.poll((self.KRITA, ""))
        updates.process_pending_driver_updates(gesture_idle=False)
        self.poll((self.FILES, ""), (self.KRITA, ""))
        updates.process_pending_driver_updates()
        self.assertEqual(state.app_name, "org.kde.krita.desktop")

    def test_the_loops_that_wake_by_themselves_apply_it(self):
        state.physical_dial_path = "/dev/hidraw1"
        self.poll((self.KRITA, ""), loop=False)
        self.assertIsNone(state.app_name)
        self.assertTrue(updates.driver_updates_pending())
        updates.process_pending_driver_updates()
        self.assertEqual(state.app_name, "org.kde.krita.desktop")
        self.assertFalse(updates.driver_updates_pending())

    def test_the_same_answer_again_does_not_wake_the_input_loop(self):
        waiting = []

        def taken():
            waiting.append(state.pending_active_application)
            state.pending_active_application = None

        self.replace(updates, driver_updates_pending=taken)
        # The title chooses the profile's context, so a new one counts.
        self.poll((self.KRITA, "a.kra"), (self.KRITA, "a.kra"), (self.KRITA, "b.kra"), (None, None))
        self.assertEqual(waiting, [self.KRITA, None, self.KRITA, ""])

    def test_a_reload_applies_where_no_application_is_known(self):
        config = DialPadConfig(profiles=[Profile(name="Default", segments=[zoom_wheel()])])
        state.pending_gui_config = (config, shortcuts_from_config(config), "abc")
        state.pending_config_reload = True
        self.replace(config_sync, apply_gui_settings=lambda: True)
        self.replace(virtual_device, enable_config_macro_capabilities=lambda **_kwargs: None)
        updates.process_pending_driver_updates()
        self.assertEqual(state.multi_app_mode_titles[0], "Zoom")

    def test_an_endless_application_id_is_cut(self):
        remote.on_dbus_active_window("x" * 10**6, "y" * 10**6)
        self.assertEqual((len(state.pending_active_application), len(state.pending_window_title)), (300, 300))

    def test_an_answer_without_an_application_replaces_no_change_that_waits(self):
        remote.on_dbus_active_application(self.KRITA)
        self.poll((None, None), loop=False)
        updates.process_pending_driver_updates()
        self.assertEqual(state.app_name, "org.kde.krita.desktop")

    def test_at_spi_only_counts_where_nothing_else_answers(self):
        self.poll((None, None))
        self.activate("Krita")
        self.assertEqual(state.pending_active_application, "krita")
        # The poll still knows nothing: AT-SPI's title and application stay.
        updates.process_pending_driver_updates()
        self.poll((None, None))
        self.assertEqual(state.window_title, "window of Krita")
        self.assertEqual(state.app_name, "org.kde.krita.desktop")
        # A backend answers after all (sway, niri): from now on it decides.
        self.poll((self.FILES, "Home"))
        self.activate("Krita")
        self.assertIsNone(state.pending_active_application)
        self.assertEqual(state.window_title, "Home")

    def test_a_push_ends_at_spi(self):
        for push in (("on_dbus_active_application", "org.gnome.Nautilus.desktop"),
                     ("on_dbus_active_window", "org.gnome.Nautilus.desktop", "Home")):
            with self.subTest(push=push[0]):
                set_state(focus_known=False, last_app=None)
                getattr(remote, push[0])(*push[1:])
                self.activate("Krita")
                self.assertEqual(state.pending_active_application, "org.gnome.nautilus.desktop")


class OwnerTest(MenuCase):
    """What switches or replaces the dial's state from outside runs on the input loop."""

    def setUp(self):
        super().setUp()
        self.ran = []
        self.clock = 1000.0
        set_state(last_event_time=900.0, disable_due_inactivity_time=60)
        self.replace(publish, publish_driver_state=lambda: None)
        self.replace_everywhere(time=lambda: self.clock)
        self.replace(dial, deactivate_dialpad=self.deactivate)
        self.replace(
            config_sync,
            load_all_config_values=lambda: self.ran.append("dialpad_dev"),
            apply_gui_settings=lambda: self.ran.append("config.json"),
        )

    def deactivate(self):
        self.ran.append("off")
        state.dialpad = False

    def test_an_unused_dial_goes_off_without_a_touch(self):
        state.last_event_time = 950.0
        self.assertFalse(updates.driver_updates_pending())
        self.clock = 1011.0
        self.assertTrue(updates.driver_updates_pending())
        updates.process_pending_driver_updates()
        self.assertEqual(self.ran, ["off"])
        self.assertFalse(updates.driver_updates_pending())

    def test_neither_a_gesture_nor_a_touch_just_now_loses_the_dial(self):
        updates.process_pending_driver_updates(gesture_idle=False)
        state.gesture_running = False
        state.last_event_time = self.clock  # the touch that starts with this frame
        updates.process_pending_driver_updates()
        set_state(last_event_time=900.0, disable_due_inactivity_time=0)  # never by itself
        updates.process_pending_driver_updates()
        self.assertEqual(self.ran, [])

    def test_a_changed_file_is_loaded_between_gestures(self):
        state.disable_due_inactivity_time = 0
        config_sync.check_config_values_changes()  # the watcher's thread
        updates.process_pending_driver_updates(gesture_idle=False)
        self.assertEqual(self.ran, [])
        self.assertTrue(updates.driver_updates_pending())
        updates.process_pending_driver_updates()
        self.assertEqual(self.ran, ["dialpad_dev", "config.json"])


class TouchCase(MenuCase):
    """listen_touchpad_events() with a scripted finger on a DialPad: ring around
    (500, 300), radius 200, centre button radius 50, icon in the top right corner."""

    def setUp(self):
        super().setUp()
        self.clock, self.frames, self.toggled = 1000.0, [], []
        set_state(
            min_x=0, max_x=1000, min_y=0, max_y=600, circle_center_x=500, circle_center_y=300, circle_diameter=400,
            center_button_diameter=100, top_right_icon_width=100, top_right_icon_height=100, angle_hysteresis=3,
            center_hold_time=0.5, d_t=SimpleNamespace(events=lambda: iter(self.frames.pop(0))), fd_t="touchpad",
        )
        self.replace_everywhere(time=lambda: self.clock)
        self.replace(loops, select=SimpleNamespace(select=self.select))
        self.replace(dial, toggle_top_right_icon=self.toggled.append)
        self.focus("org.kde.krita.desktop")

    def select(self, files, _write, _error, _seconds):
        self.clock += 0.1
        state.stop_threads = len(self.frames) <= 1
        return files, [], []

    def touch(self, *points):
        """One frame per point; None = the finger is up."""
        finger = -1
        for point in points:
            events = []
            if (point is None) != (finger == -1):
                finger = -1 if point is None else 7
                events.append(InputEvent(EV_ABS.ABS_MT_TRACKING_ID, finger))
            if point:
                events += [InputEvent(EV_ABS.ABS_MT_POSITION_X, point[0]), InputEvent(EV_ABS.ABS_MT_POSITION_Y, point[1])]
            self.frames.append([*events, InputEvent(EV_SYN.SYN_REPORT, 0)])
        state.stop_threads = False
        loops.listen_touchpad_events()


class TouchTest(TouchCase):
    def test_a_tap_on_a_sector_enters_its_function(self):
        self.touch((600, 200), (605, 205), None)
        self.assertEqual((state.title, state.center_activated), ("Zoom", True))
        self.assertIn({"touching": True}, self.sent)
        self.assertEqual(self.sent[-1], {"touching": False})

    def test_the_centre_chooses_the_highlighted_function(self):
        self.touch((600, 400), (500, 300), None)
        self.assertEqual((state.title, state.center_activated), ("Volume", True))

    def test_holding_the_centre_leaves_the_function(self):
        shown = []
        self.replace(updates, process_pending_driver_updates=lambda **_kwargs: shown.append(state.center_activated))
        self.touch((600, 200), None, *[(500, 300)] * 9, None)
        # The menu is back while the finger still rests on the centre, and lifting it chooses nothing.
        self.assertEqual(shown, [False] * 2 + [True] * 7 + [False] * 5)

    def test_the_corner_switches_the_dial_after_the_hold_time_only(self):
        state.activation_time = 0.35
        self.touch((950, 50), (951, 50), None)
        self.assertEqual(self.toggled, [])
        self.touch(*[(950, 50)] * 6, None)
        self.assertEqual(self.toggled, [True])
        # With the knob of a StudioBook the touchpad has neither corner nor ring.
        state.physical_dial_path = "/dev/hidraw1"
        self.sent.clear()
        self.touch(*[(950, 50)] * 6, (600, 200), None)
        self.assertEqual(self.toggled, [True])
        self.assertNotIn({"touching": True}, self.sent)

    def test_the_emulated_dial_can_do_without_the_corner(self):
        set_state(emulation=True, activation_time=0.35)
        self.touch(*[(950, 50)] * 6, None)
        self.assertEqual(self.toggled, [True])
        self.assertNotIn({"touching": True}, self.sent)  # a touch that starts there only switches
        state.emulation_corner = False
        self.touch(*[(950, 50)] * 6, None)
        self.assertEqual(self.toggled, [True])
        self.assertIn({"touching": True}, self.sent)


class TouchOwnerTest(TouchCase):
    """Which touches are the dial's: decided where and when they start."""

    def setUp(self):
        super().setUp()
        self.pointer = []
        self.replace(pointer_hold, hold=lambda: self.pointer.append("off"), release=lambda: self.pointer.append("on"))

    def at_frame(self, number, job):
        """Run ``job`` when the loop applies updates for the ``number``th time (from 0): once
        at the start of every frame, once more at the end of a touch."""
        apply, seen = updates.process_pending_driver_updates, []

        def process(**kwargs):
            if len(seen) == number:
                job()
            seen.append(number)
            apply(**kwargs)
        self.replace(updates, process_pending_driver_updates=process)

    def raw(self, *frames):
        """Frames of (code, value) events."""
        self.frames += [[*(InputEvent(*event) for event in frame), InputEvent(EV_SYN.SYN_REPORT, 0)] for frame in frames]
        state.stop_threads = False
        loops.listen_touchpad_events()

    def test_a_pointer_stroke_into_the_ring_chooses_nothing(self):
        self.touch((800, 300), (650, 250), (600, 200), None)
        self.assertEqual((state.title, state.center_activated, self.pointer), (None, False, []))
        self.assertNotIn({"touching": True}, self.sent)
        self.touch((600, 200), (605, 205), None)
        self.assertEqual((state.title, self.pointer), ("Zoom", ["off", "on"]))

    def test_the_same_column_as_the_touch_before_still_starts_outside(self):
        # The kernel leaves out a value that is the same as in the slot's last touch.
        self.raw(
            [(EV_ABS.ABS_MT_TRACKING_ID, 1), (EV_ABS.ABS_MT_POSITION_X, 600), (EV_ABS.ABS_MT_POSITION_Y, 580)],
            [(EV_ABS.ABS_MT_TRACKING_ID, -1)],
            [(EV_ABS.ABS_MT_TRACKING_ID, 2)],
            [(EV_ABS.ABS_MT_POSITION_Y, 200)],
            [(EV_ABS.ABS_MT_POSITION_X, 601)],
            [(EV_ABS.ABS_MT_TRACKING_ID, -1)],
        )
        self.assertEqual((state.center_activated, self.pointer), (False, []))

    def test_a_palm_chooses_nothing(self):
        def down(finger, x, y):
            return [(EV_ABS.ABS_MT_TRACKING_ID, finger), (EV_ABS.ABS_MT_TOOL_TYPE, 0),
                    (EV_ABS.ABS_MT_POSITION_X, x), (EV_ABS.ABS_MT_POSITION_Y, y)]
        lift = [(EV_ABS.ABS_MT_TRACKING_ID, -1)]
        # A finger that is called a palm, and a finger again before it lifts.
        palm = [[(EV_ABS.ABS_MT_TOOL_TYPE, 2)], [(EV_ABS.ABS_MT_TOOL_TYPE, 0)], lift]
        self.raw(down(1, 600, 200), *palm)
        self.assertEqual((state.title, state.center_activated, self.pointer), (None, False, ["off", "on"]))
        self.assertEqual(self.sent[-1], {"touching": False})
        # On the centre of a function, where a tap goes back to the menu.
        self.raw(down(1, 600, 200), lift, down(2, 500, 300), *palm)
        self.assertEqual((state.title, state.center_activated), ("Zoom", True))
        self.assertIn({"input": "center", "value": 0, "title": "Zoom"}, self.sent)

    def test_a_finger_that_is_down_when_the_dial_goes_on_stays_a_pointer(self):
        for emulation in (False, True):
            set_state(dialpad=False, emulation=emulation)
            self.at_frame(1, lambda: set_state(dialpad=True))
            self.touch((600, 200), (605, 205), None)
            self.assertEqual((state.dialpad, state.title, state.center_activated), (True, None, False))
            self.assertNotIn({"touching": True}, self.sent)

    def test_the_corners_touch_goes_on_as_the_dial(self):
        set_state(dialpad=False, activation_time=0.35)
        self.replace(dial, toggle_top_right_icon=lambda _on: set_state(dialpad=True))
        self.touch(*[(950, 50)] * 6, (600, 200), None)
        self.assertEqual((state.title, self.pointer), ("Zoom", ["off", "on"]))

    def test_a_calibration_takes_and_leaves_no_gesture_behind(self):
        traced = []

        def cancel():
            traced.extend(state.calibration.points)
            self.assertEqual(state.calibration.error, "")
            state.pending_calibration = "cancel"
        # The touch it interrupts ends in frame 1, so the updates of frame 5 are the seventh.
        self.at_frame(1, lambda: set_state(pending_calibration="start"))
        self.at_frame(6, cancel)
        chosen = []
        self.at_frame(9, lambda: chosen.append(state.title))
        self.touch((600, 200), (605, 205), (610, 210), None, (600, 200), (600, 210), (600, 215), None, (600, 200), None)
        self.assertEqual((traced, chosen), ([(600, 200)], [None]))
        # The gesture, the calibration that takes over from it and gives the pointer back, the next gesture.
        self.assertEqual(self.pointer, ["off", "off", "on", "off", "on"])
        self.assertEqual(state.title, "Zoom")

    def test_a_calibration_under_a_still_finger_chooses_nothing(self):
        # No frame comes between its start and the lift.
        self.at_frame(2, lambda: set_state(pending_calibration="start"))
        self.touch((600, 200), (605, 205), None)
        self.assertEqual((state.title, state.center_activated), (None, False))
        self.assertIsNotNone(state.calibration)


class PhysicalDialTest(MenuCase):
    """The knob of the StudioBook: no absolute angle, steps and presses."""

    def setUp(self):
        super().setUp()
        self.rotations, self.centre_actions, self.idle = [], [], []
        self.replace(actions, run_rotation_action=lambda *args: self.rotations.append(args))
        self.replace(actions, run_function_center_action=lambda *args: self.centre_actions.append(args))
        self.replace(profile, shortcut_has_scroll_action=lambda *_args: False)
        set_state(center_hold_time=0.5)
        self.replace(updates, process_pending_driver_updates=lambda gesture_idle=True: self.idle.append(gesture_idle))

    def knob(self, steps=0, gesture=None):
        """One report of the knob, with the actions it queues."""
        loops.physical_dial_event(steps, gesture)
        while self.queued:
            self.queued.pop(0)()

    def test_steps_walk_the_menu_and_skip_empty_sectors(self):
        self.focus("org.kde.krita.desktop")
        rotate = self.knob
        rotate(1)
        self.assertEqual(state.title, "Zoom")
        self.assertEqual(last_state(self.sent)["title"], "Zoom")
        rotate(1)
        self.assertEqual(state.title, "Volume")
        rotate(1)
        self.assertEqual(state.title, "Zoom")
        rotate(-2)
        self.assertEqual(state.title, "Zoom")

    def test_press_enters_turn_runs_hold_returns(self):
        self.focus("org.kde.krita.desktop")
        self.knob(1)
        self.knob(gesture="tap")
        self.assertTrue(state.center_activated)
        self.knob(-2)
        self.assertEqual([args[1] for args in self.rotations], ["counterclockwise"] * 2)
        self.assertEqual(self.rotations[0][4], "Zoom")
        self.knob(gesture="tap")
        self.assertEqual(len(self.centre_actions), 1)
        self.knob(gesture="hold")
        self.assertFalse(state.center_activated)
        self.assertEqual(last_state(self.sent)["title"], "Menu")

    def test_group_list_with_the_knob(self):
        self.focus("org.gnome.Nautilus.desktop")
        self.knob(2)
        self.assertEqual(state.title, "Display")
        self.knob(gesture="tap")
        self.assertEqual(state.submenu, "Display")
        self.knob(1)
        self.assertEqual(state.title, "Mute")
        self.knob(gesture="hold")
        self.assertIsNone(state.submenu)

    def test_a_press_acts_before_pending_updates_apply(self):
        # A focus change between press and release must not run the new application's action.
        self.focus("org.kde.krita.desktop")
        loops.physical_dial_event(0, None, True)
        loops.physical_dial_event(0, "tap")
        loops.physical_dial_event(1, None)
        self.assertEqual(self.idle, [False, False, True])

    def test_single_function_profile_turns_at_once(self):
        self.focus("mpv.desktop")
        self.knob(1)
        self.assertEqual(self.rotations[0][1], "clockwise")
        self.assertEqual(self.rotations[0][4], "Volume")


if __name__ == "__main__":
    unittest.main()
