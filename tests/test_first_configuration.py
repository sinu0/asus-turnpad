"""The configuration of a first start (config.migrate)."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.migrate import layout_geometry, migrate_old_format  # noqa: E402
from config.schema import ActivationConfig, GestureConfig, _default_config  # noqa: E402

DIALPAD_DEV = """[main]
enabled = 0
activation_time = 0.4
top_right_icon_coactivator_key = Control
default_treshold = 60
slices_minimum_count = 6
disable_due_inactivity_time = 30
"""


class FirstConfigurationTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def test_new_users_get_the_designed_functions(self):
        for layout in ("proartp16", "asusvivobook16x", "zenbookpro14", "", "unknown"):
            with self.subTest(layout=layout):
                config = migrate_old_format(layout, self.directory)
                self.assertEqual(config.profiles, _default_config().profiles)
                self.assertEqual([segment.title for segment in config.profiles[0].segments],
                                 ["Volume", "Brightness", "Scroll", "Zoom", "Undo / Redo", "Media"])
                self.assertTrue(config.shortcuts_by_character)
                self.assertFalse(config.setup_done)
                self.assertEqual(config.device_name, layout)

    def test_the_dial_of_the_layout(self):
        config = migrate_old_format("asusvivobook16x", self.directory)
        self.assertEqual(config.geometry, layout_geometry("asusvivobook16x"))
        self.assertNotEqual(config.geometry, _default_config().geometry)

    def test_the_settings_of_the_original_driver(self):
        (self.directory / "dialpad_dev").write_text(DIALPAD_DEV)
        config = migrate_old_format("proartp16", self.directory)
        self.assertEqual(config.activation, ActivationConfig(activation_time=0.4, coactivator_keys=["Control"]))
        self.assertEqual(config.gesture, GestureConfig(
            default_threshold=60, slices_minimum_count=6, disable_inactivity_time=30))

    def test_unusable_values_of_the_original_driver_become_the_defaults(self):
        (self.directory / "dialpad_dev").write_text(
            "[main]\nactivation_time = soon\ndefault_treshold = -\ntop_right_icon_coactivator_key = %\n")
        config = migrate_old_format("proartp16", self.directory)
        self.assertEqual(config.activation, ActivationConfig(coactivator_keys=["%"]))
        self.assertEqual(config.gesture, GestureConfig())

    def test_a_broken_file_of_the_original_driver_does_not_stop_the_start(self):
        (self.directory / "dialpad_dev").write_text("no section\n")
        with self.assertLogs(level="WARNING"):
            config = migrate_old_format("proartp16", self.directory)
        self.assertEqual(config.activation, ActivationConfig())


if __name__ == "__main__":
    unittest.main()
