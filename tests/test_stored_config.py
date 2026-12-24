"""Noticing what another program changes in config.json."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config.schema import ConfigError, _default_config, _encoder
from config_app import stored_config


class StoredConfigTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name) / "config.json"
        patcher = mock.patch.object(stored_config, "CONFIG_FILE", self.file)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.config = _default_config()
        self.write()
        self.stored = stored_config.StoredConfig()

    def write(self):
        self.file.write_text(json.dumps(_encoder(self.config)))

    def test_only_changes_outside_the_screen_section_count(self):
        self.assertIsNone(self.stored.outside_change(), "a file that was never read counts as changed")
        self.stored.remember()
        self.assertIsNone(self.stored.outside_change())
        self.config.screen.brightness = 12
        self.write()
        self.assertIsNone(self.stored.outside_change())
        self.config.profiles[0].name = "Theirs"
        self.write()
        self.assertEqual(self.stored.outside_change().profiles[0].name, "Theirs")
        self.stored.remember()
        self.assertIsNone(self.stored.outside_change())

    def test_missing_and_broken_files(self):
        self.stored.remember()
        self.file.write_text("{ half")
        self.assertRaises(ConfigError, self.stored.outside_change)
        self.file.unlink()
        self.assertIsNone(self.stored.outside_change())


if __name__ == "__main__":
    unittest.main()
