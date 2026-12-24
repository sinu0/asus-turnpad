"""What the settings app does behind its buttons, on an Application without a window."""

import copy
import dataclasses
import importlib
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    # config_app exports main(); this is the module.
    app_main = importlib.import_module("config_app.main")
    from config_app import how_to, page_profiles
except (ImportError, ValueError):  # pragma: no cover
    app_main = None

from config.migrate import layout_geometry
from config.profile_share import named_by_character
from config.presets import pack_for_app
from config.schema import (
    MacroStep,
    MouseConfig,
    Profile,
    Segment,
    SpaceMouseAction,
    SpaceMouseButton,
    StepType,
    _default_config,
)

MEASURED = {"circle_diameter": 999, "center_button_diameter": 333, "center_x": 3000, "center_y": 700}


@unittest.skipIf(app_main is None, "needs GTK 4 and Libadwaita")
class HandlerTest(unittest.TestCase):
    def setUp(self):
        self.app = app_main.Application()
        self.app.config = _default_config()
        self.toasts, self.calls = [], []
        self.app._toast = lambda text, undo=None: self.toasts.append((text, undo))
        self.app._call_driver = lambda method, *_args, **_kwargs: self.calls.append(method)
        self.saved = []
        self.patch(app_main, "save_config", lambda config: self.saved.append(copy.deepcopy(config)))
        # The user's own config.json stays out of it.
        self.patch(app_main.sp, "read_screen", lambda _path: None)
        self.patch(app_main.Adw.Application, "do_shutdown", lambda _app: None)
        # The user's own app.json too.
        self.app_settings = []
        self.patch(app_main.hw, "save_app_settings", lambda settings: self.app_settings.append(dict(settings)))

    def patch(self, owner, name, value):
        patcher = mock.patch.object(owner, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def close(self):
        """Close the app, which saves what waits, and return the file's last content."""
        self.app.do_shutdown()
        return self.saved[-1] if self.saved else None

    def test_the_guide_says_what_switches_the_dial_on_here(self):
        config = self.app.config
        config.activation.activation_time = 0.5
        self.assertIn("for 0.5 seconds", how_to.guide("dialpad", config)[1][0][1])
        config.activation.activation_time = 1.0
        self.assertTrue(how_to.guide("touchpad", config)[1][0][1].endswith("for 1 second"))
        devices = 'N: Name="Plain Mouse"\nH: Handlers=mouse1 event3\nB: KEY=70000 0 0 0 0\nB: REL=903\n'
        self.patch(how_to.hw, "input_devices_text", lambda: devices)
        for device, key, expected in (
            ("Plain", "KEY_F13", how_to.BY_SHORTCUT), ("", "KEY_F13", "First choose a button"),
            ("", "BTN_MIDDLE", "Press the toggle key"), ("Not here", "KEY_F13", "Press the toggle key"),
        ):
            with self.subTest(device=device, key=key):
                config.mouse = MouseConfig(device=device, toggle_key=key)
                self.assertIn(expected, how_to.guide("mouse", config)[1][0][1])

    def test_the_guide_names_the_buttons_of_the_spacemouse(self):
        config = self.app.config
        for device, dial, back in (
            ("", "Press Menu on", "Press Esc on"), ("3Dconnexion SpaceMouse Pro", "Press Menu on", "Press Esc on"),
            # Not in spacemouse_devices.py: only its first button is bound.
            ("3Dconnexion SpaceMouse Compact", "Press the first button on", "Hold the cap down"),
        ):
            with self.subTest(device=device):
                steps = how_to.guide("spacemouse", config, device)[1]
                self.assertIn(dial, steps[0][1])
                self.assertIn(back, steps[3][1])
        config.spacemouse.buttons = {"12": SpaceMouseButton(press=SpaceMouseAction("dial"))}
        self.assertIn("Press 1 on", how_to.guide("spacemouse", config)[1][0][1])
        config.spacemouse.buttons = {"12": SpaceMouseButton(press=SpaceMouseAction("select"))}
        self.assertIn("First give a button", how_to.guide("spacemouse", config)[1][0][1])

    def test_ready_functions_say_when_letters_are_elsewhere(self):
        profile = Profile(name="Krita", app_id="org.kde.krita.desktop")
        self.app._changed = lambda: None
        self.patch(page_profiles, "layout_key", lambda name: {"KEY_Z": "KEY_Y"}.get(name, name))
        for by_character in (True, False):
            self.app.config.shortcuts_by_character = by_character
            with mock.patch.object(app_main.Adw, "AlertDialog") as note:
                self.app._apply_pack(profile, pack_for_app(profile.app_id))
            said = "Letters follow the keyboard layout" in str(note.call_args)
            self.assertEqual(said, not by_character)

    def test_undo_of_imported_settings_keeps_what_changed_since(self):
        self.app._rebuild_all_pages = lambda: None
        mine = self.app.config
        mine.profiles.append(Profile(name="Shared", app_id="shared.desktop"))
        imported = copy.deepcopy(mine)
        imported.overlay.scale, imported.overlay.show_hints = 1.5, not mine.overlay.show_hints
        imported.profiles.append(Profile(name="Theirs", app_id="theirs.desktop"))
        before = copy.deepcopy(mine)
        self.app._apply_settings(copy.deepcopy(imported))
        self.assertEqual(self.app.config, imported)
        self.toasts.pop()[1]()
        self.assertEqual(self.app.config, before)
        # Now with changes before the Undo.
        self.app._apply_settings(copy.deepcopy(imported))
        self.app.config.overlay.scale = 1.2
        self.app.config.geometry.center_x = 77
        self.app.config.profiles[1].name = "Shared, renamed"
        self.app.config.profiles.append(Profile(name="New"))
        self.toasts.pop()[1]()
        config = self.app.config
        self.assertEqual([profile.name for profile in config.profiles], ["Default", "Shared, renamed", "New"])
        self.assertEqual((config.overlay.scale, config.geometry.center_x), (1.2, 77))
        self.assertEqual(config.overlay.show_hints, before.overlay.show_hints)

    def test_a_waiting_change_is_saved_on_closing(self):
        self.app._set_config("overlay", "scale", 1.5)
        self.assertEqual(self.saved, [])
        self.assertEqual(self.close().overlay.scale, 1.5)
        self.assertEqual(self.calls, ["ReloadConfig"])

    def test_closing_without_a_change_saves_nothing(self):
        self.assertIsNone(self.close())

    def test_the_setup_assistant_does_not_come_back(self):
        self.assertFalse(self.app.config.setup_done)
        self.app._dismiss_setup()
        # Nobody has said whether a ring is printed: opened by hand, it asks.
        self.assertIsNone(app_main.hw.ring_answer(self.app.config, self.app_settings[-1]))
        self.assertTrue(self.close().setup_done)

    def test_what_another_program_saved_of_the_screen_stays(self):
        stored = copy.deepcopy(self.app.config.screen)
        stored.brightness = 17
        app_main.sp.read_screen = lambda _path: stored
        for name in ("_fill_screen_look", "_fill_screen_pages", "_fill_screen_app", "_queue_screen_preview"):
            setattr(self.app, name, lambda: None)
        self.app._set_config("overlay", "scale", 1.5)
        self.assertEqual(self.close().screen.brightness, 17)

    def measure(self):
        self.app._show_calibration_buttons = lambda _which: None
        self.app._calibration_row = mock.Mock()
        self.app.config.device_name = "before"
        geometry = copy.copy(self.app.config.geometry)
        self.app._apply_calibration(MEASURED, "measured")
        return geometry

    def test_a_kept_calibration_is_saved(self):
        self.measure()
        self.app._finish_calibration_review(keep=True)
        config = self.close()
        self.assertEqual((config.geometry.circle_diameter, config.device_name), (999, "measured"))

    def test_a_reverted_calibration_is_undone(self):
        geometry = self.measure()
        self.app._finish_calibration_review(keep=False)
        config = self.close()
        self.assertEqual((config.geometry, config.device_name), (geometry, "before"))

    def test_a_calibration_without_an_answer_is_undone_on_closing(self):
        geometry = self.measure()
        config = self.close()
        self.assertEqual((config.geometry, config.device_name), (geometry, "before"))

    def test_a_new_layout_of_the_laptop_table_replaces_only_a_default_ring(self):
        old, new = layout_geometry("proartp16"), layout_geometry("proartp16-3014")
        measured = dataclasses.replace(old, circle_diameter=901)
        self.app._detect_layout = lambda: "proartp16-3014"
        for listed, saved, expected in (
            ("proartp16-3014", old, ("proartp16-3014", new)),
            ("proartp16-3014", measured, ("proartp16", measured)),
            ("", old, ("proartp16", old)),  # not in the table: the driver's layout is a guess
        ):
            with self.subTest(listed=listed, ring=saved.circle_diameter):
                self.app._found = app_main.hw.Detected(layout=listed)
                self.app.config.geometry, self.app.config.device_name = copy.copy(saved), "proartp16"
                self.app._adopt_layout()
                self.assertEqual((self.app.config.device_name, self.app.config.geometry), expected)

    def test_edits_go_to_the_profile_of_the_configuration(self):
        # An import brings profiles that are equal to those shown before.
        self.app._selected_profile = self.app.config.profiles[0]
        self.app.config.profiles = copy.deepcopy(self.app.config.profiles)
        self.assertIs(self.app._current_profile(), self.app.config.profiles[0])

    def test_titles_are_unique_in_their_list(self):
        group = Segment(title="Tools", items=[Segment(title="Pen")])
        first = Segment(title="Volume")
        profile = Profile(name="P", segments=[first, Segment(title="Volume 2"), group])
        unique = self.app._unique_title
        self.assertEqual(unique(profile, "Volume"), "Volume 3")
        self.assertEqual(unique(profile, "Volume", ignore=first), "Volume")
        self.assertEqual(unique(profile, "Pen"), "Pen")
        self.assertEqual(unique(profile, "Pen", group=group), "Pen 2")

    def test_undo_of_an_import_keeps_what_was_done_since(self):
        profiles, later = self.app.config.profiles, Profile(name="Later")
        self.app._refresh_all = lambda: None
        self.app._replace_profiles([Profile(name="Imported")], "Imported")
        profiles.append(later)
        self.toasts[-1][1]()
        self.assertEqual([profile.name for profile in profiles], [*(item.name for item in _default_config().profiles), "Later"])
        # Other settings were imported since.
        self.app.config = _default_config()
        self.toasts[-1][1]()
        self.assertEqual(self.app.config.profiles, _default_config().profiles)

    def test_an_import_says_when_letters_mean_another_key(self):
        def undo(key):
            return [Profile(name="P", segments=[Segment(
                title="Undo", macro_cw=[MacroStep(StepType.KEYSTROKE, keys=["KEY_LEFTCTRL", key])])])]

        # A German keyboard: Y and Z changed places.
        layout = {"KEY_Z": "KEY_Y", "KEY_Y": "KEY_Z"}
        self.patch(page_profiles, "layout_key", lambda name: layout.get(name, name))
        exported = []
        self.patch(page_profiles.files, "export_text", lambda _app, _title, _name, text, _done: exported.append(text))
        for ours in (True, False):
            self.app.config.shortcuts_by_character = ours
            self.app.config.profiles = undo("KEY_Z")
            self.app._export_profiles()
            self.assertIs(named_by_character(exported[-1]), ours)
            for theirs in (True, False):
                with self.subTest(theirs=theirs, ours=ours):
                    self.assertEqual("keyboard" in self.app._import_text(undo("KEY_Z"), theirs), theirs != ours)
        # Off, but the keys used are the same both ways.
        self.assertNotIn("keyboard", self.app._import_text(undo("KEY_S"), True))
        self.app.config.profiles = undo("KEY_S")
        self.app._export_profiles()
        self.assertTrue(named_by_character(exported[-1]))

    def test_removing_takes_the_very_function(self):
        twins = [Segment(title="A"), Segment(title="A")]
        profile = Profile(name="P", segments=list(twins))
        self.app._remove_segment(profile, twins[1])
        self.assertIs(profile.segments[0], twins[0])
        self.toasts[-1][1]()
        self.assertIs(profile.segments[1], twins[1])


if __name__ == "__main__":
    unittest.main()
