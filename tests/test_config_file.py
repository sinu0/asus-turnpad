"""Reading and replacing config.json: links, access rights, newer files, bad steps."""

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


class NewerFileTest(ConfigFileCase):
    def setUp(self):
        super().setUp()
        data = _encoder(_default_config())
        data.update(version=CONFIG_VERSION + 1, future={"kept": True})
        data["screen"]["future_field"] = 1
        self.file.write_text(json.dumps(data))

    def test_an_older_program_does_not_replace_it(self):
        before = self.file.read_text()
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
        del self.data["profiles"][1]["segments"][0]["macro_cw"][0]["type"]
        self.assertIn("Darktable › Zoom › missing 'type'", self.refused())
        del self.data["profiles"][1]["segments"][0]["title"]
        self.assertIn("Darktable › missing 'title'", self.refused())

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
