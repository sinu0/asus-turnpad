"""What the settings app does behind its buttons, on an Application without a window."""

import copy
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
except (ImportError, ValueError):  # pragma: no cover
    app_main = None

from config.schema import Profile, Segment, _default_config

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

    def patch(self, owner, name, value):
        patcher = mock.patch.object(owner, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def close(self):
        """Close the app, which saves what waits, and return the file's last content."""
        self.app.do_shutdown()
        return self.saved[-1] if self.saved else None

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

    def test_removing_takes_the_very_function(self):
        twins = [Segment(title="A"), Segment(title="A")]
        profile = Profile(name="P", segments=list(twins))
        self.app._remove_segment(profile, twins[1])
        self.assertIs(profile.segments[0], twins[0])
        self.toasts[-1][1]()
        self.assertIs(profile.segments[1], twins[1])


if __name__ == "__main__":
    unittest.main()
