"""Reading and replacing config.json: links, access rights, newer files, bad steps."""

import dataclasses
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import schema  # noqa: E402
from config.schema import (  # noqa: E402
    CONFIG_VERSION,
    ConfigError,
    DialPadConfig,
    _default_config,
    _encoder,
    config_from_text,
    config_lock,
    merge_portable,
    save_config,
    save_screen,
)
from screen import service  # noqa: E402


# Every name config.json can hold in version 3.
NAMES = {
    "ActivationConfig": "activation_time coactivator_keys",
    "BacklightConfig": "follow_keyboard level",
    "DialPadConfig": "activation backlight device_name emulation geometry gesture mouse overlay profiles screen "
                     "setup_done shortcuts_by_character spacemouse",
    "EmulationConfig": "center_size corner enabled",
    "GestureConfig": "center_hold_time default_threshold disable_inactivity_time hysteresis slices_minimum_count",
    "MacroStep": "args axis command direction duration keys modifiers program script title type value",
    "ModifierActions": "macro_ccw macro_center macro_cw treshold",
    "MouseConfig": "device enabled motion motion_radius toggle_key",
    "OverlayConfig": "accent custom_x custom_y fade_opacity follow_system_style hide_delay_ms pointer_gap pointer_side "
                     "position progress_above_degrees scale show_hints show_pointer skin skin_light visibility",
    "Profile": "app_id contexts mode name overlay remember_last screen scroll_speed segments sensitivity "
               "single_function spacemouse_buttons spacemouse_layers spacemouse_motion",
    "ProfileContext": "app_modes name screen segments spacemouse_buttons spacemouse_layers title",
    "ScreenConfig": "brightness clock_24h dim_after_s dim_brightness enabled follow_dial off_after_s pages "
                    "press_feedback show_long start_page text_size theme wake_on_motion",
    "Segment": "color enabled icon_url items macro_ccw macro_center macro_cw overlay title treshold unit "
               "value_command with_modifier",
    "SpaceMouseAction": "command function group keys layer layer_mode macro modifier motion slot type",
    "SpaceMouseButton": "hold label press",
    "SpaceMouseConfig": "axis_max buttons enabled hide_buttons hold_ms layers motion mute_others push_axis "
                        "push_invert socket tilt_axes tilt_invert twist_axis twist_invert twist_speed",
    "TouchGeometry": "center_button_diameter center_x center_y circle_diameter height width",
    "step types": "app brightness command delay keystroke media scroll shell volume",
    "SpaceMouse actions": "app back dial function group key_hold layer macro modifier motion none select",
}


class VersionTest(unittest.TestCase):
    def test_a_new_name_raises_the_version(self):
        names = {
            name: " ".join(sorted(item.name for item in dataclasses.fields(cls)))
            for name, cls in vars(schema).items() if isinstance(cls, type) and dataclasses.is_dataclass(cls)
        }
        names["step types"] = " ".join(sorted(item.value for item in schema.StepType))
        names["SpaceMouse actions"] = " ".join(sorted(schema.SPACEMOUSE_ACTION_TYPES))
        self.maxDiff = None
        self.assertEqual((CONFIG_VERSION, names), (3, NAMES), (
            "an older Turnpad would drop a new name by saving the file: raise CONFIG_VERSION "
            "(once per release), then correct NAMES and the number here"))


class ConfigFileCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.file = self.directory / "config" / "config.json"
        self.file.parent.mkdir()
        for name, value in (("CONFIG_DIR", self.file.parent), ("CONFIG_FILE", self.file)):
            patcher = patch(f"config.schema.{name}", value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def mode(self):
        return stat.S_IMODE(self.file.stat().st_mode)


class ReplaceTest(ConfigFileCase):
    def test_a_new_file_is_private_and_an_old_one_keeps_its_rights(self):
        save_config(_default_config())
        self.assertEqual(self.mode(), 0o600)
        self.file.chmod(0o640)
        save_config(_default_config())
        self.assertEqual(self.mode(), 0o640)

    def test_a_linked_file_stays_a_link(self):
        real = self.directory / "dotfiles.json"
        real.write_text(json.dumps(_encoder(_default_config())))
        self.file.symlink_to("../dotfiles.json")
        inode = self.file.lstat().st_ino
        save_config(DialPadConfig(device_name="changed"))
        self.assertEqual(os.readlink(self.file), "../dotfiles.json")
        self.assertEqual(config_from_text(real.read_text()).device_name, "changed")
        # A new link: the programs that watch the folder see the change.
        self.assertNotEqual(self.file.lstat().st_ino, inode)
        self.assertEqual(sorted(path.name for path in self.directory.rglob("*")), ["config", "config.json", "dotfiles.json"])


class OlderFileTest(ConfigFileCase):
    def test_version_2_loads_and_is_saved_as_the_present_one(self):
        data = _encoder(_default_config())
        del data["shortcuts_by_character"]
        data.update(version=2, setup_done=True)
        config = config_from_text(json.dumps(data))
        self.assertFalse(config.shortcuts_by_character)
        self.file.write_text(json.dumps(data))
        save_config(config)
        self.assertEqual(json.loads(self.file.read_text()), {**data, "version": 3, "shortcuts_by_character": False})


class BrokenTextTest(ConfigFileCase):
    def test_half_a_character_is_replaced(self):
        data = _encoder(_default_config())
        data["profiles"][0]["name"] = "Cut \ud83d"
        config = config_from_text(json.dumps(data))
        self.assertEqual(config.profiles[0].name, "Cut ?")
        save_config(config)
        config.profiles[0].name.encode()

    def test_a_whole_character_stays(self):
        self.assertEqual(schema.without_broken_text(json.loads('["\\ud83d\\ude00", 1.5, null]')), ["\U0001f600", 1.5, None])


class NewerFileTest(ConfigFileCase):
    def setUp(self):
        super().setUp()
        data = _encoder(_default_config())
        data.update(version=CONFIG_VERSION + 1, future={"kept": True})
        data["screen"]["future_field"] = 1
        self.file.write_text(json.dumps(data))

    def test_an_older_program_does_not_replace_it(self):
        before = self.file.read_text()
        self.assertTrue(schema.config_is_newer())
        with self.assertRaisesRegex(OSError, "newer version"):
            save_config(config_from_text(before))
        self.assertEqual(self.file.read_text(), before)

    def test_the_screen_settings_leave_the_rest_alone(self):
        before = json.loads(self.file.read_text())
        self.assertTrue(service.save_screen_fields({"brightness": 55}))
        after = json.loads(self.file.read_text())
        self.assertEqual(after["screen"].pop("brightness"), 55)
        del before["screen"]["brightness"]
        self.assertEqual(after, before)

    def test_a_file_without_a_screen_section(self):
        self.file.write_text('{"screen": null}')
        save_screen({"brightness": 5})
        self.assertEqual(json.loads(self.file.read_text()), {"screen": {"brightness": 5}})


class LockTest(ConfigFileCase):
    def test_the_screen_waits_until_the_window_has_saved(self):
        save_config(_default_config())
        saving = threading.Thread(target=save_screen, args=({"brightness": 5},))
        with config_lock():
            config = config_from_text(self.file.read_text())
            saving.start()
            saving.join(0.1)
            self.assertTrue(saving.is_alive())
            config.overlay.scale = 1.5
            save_config(config)
        saving.join(5)
        stored = config_from_text(self.file.read_text())
        self.assertEqual((stored.overlay.scale, stored.screen.brightness), (1.5, 5))

    def test_without_a_folder(self):
        with patch("config.schema.CONFIG_DIR", self.directory / "missing"), config_lock():
            pass


class UnusableStepTest(unittest.TestCase):
    def setUp(self):
        self.data = _encoder(_default_config())

    def refused(self):
        with self.assertRaises(ConfigError) as caught:
            config_from_text(json.dumps(self.data))
        return str(caught.exception)

    def test_the_message_names_the_profile_and_the_function(self):
        self.data["profiles"][0]["segments"][3]["macro_cw"][0]["type"] = "haptic"
        self.assertIn("Default › Zoom › 'haptic' is not a valid", self.refused())

    def test_a_missing_value_is_placed_too(self):
        function = {"title": "Zoom", "macro_cw": [{}]}
        self.data["profiles"].append({"name": "Photos", "segments": [function]})
        self.assertIn("Photos › Zoom › missing 'type'", self.refused())
        del function["title"]
        self.assertIn("Photos › missing 'title'", self.refused())

    def test_groups_nested_without_end(self):
        group = {"title": "Group"}
        for _level in range(2000):
            group = {"title": "Group", "items": [group]}
        self.data["profiles"][0]["segments"] = [group]
        with self.assertRaises(ConfigError):
            merge_portable(_default_config(), self.data)
        # Whether json reads this depth depends on the Python version.
        with patch("config.schema.json.loads", return_value=self.data), self.assertRaises(ConfigError):
            config_from_text("")


if __name__ == "__main__":
    unittest.main()
