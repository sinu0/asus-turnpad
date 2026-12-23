"""Saving in the settings app when config.json cannot be written (full disk, read-only home)."""

import errno
import importlib
import os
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

from config.schema import _default_config


@unittest.skipIf(app_main is None, "needs GTK 4 and Libadwaita")
class FailedSaveTest(unittest.TestCase):
    def setUp(self):
        self.app = app_main.Application()
        self.app.config = _default_config()
        self.app._adopt_screen_from_disk = lambda: False
        self.toasts, self.calls, self.spawned = [], [], []
        self.app._toast = self.toasts.append
        self.app._call_driver = lambda method, *_args, **_kwargs: self.calls.append(method)
        self.app._spawn = lambda argv, *_args: self.spawned.append(argv)
        full = OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        patcher = mock.patch.object(app_main, "save_config", side_effect=[full, None, None])
        self.save = patcher.start()
        self.addCleanup(patcher.stop)

    def test_says_why_and_tries_again(self):
        self.app._screen_sync.mark("brightness")
        self.app._save_config()
        self.assertEqual(len(self.toasts), 1)
        self.assertIn(os.strerror(errno.ENOSPC), self.toasts[0])
        self.assertEqual(self.calls, [])
        self.assertTrue(self.app._unsaved and self.app._screen_sync.dirty)
        self.app._save_config()
        self.assertEqual(self.calls, ["ReloadConfig"])
        self.assertFalse(self.app._unsaved or self.app._screen_sync.dirty)

    def test_driver_restarts_once_the_change_is_saved(self):
        self.app._restart_driver()
        self.assertEqual((len(self.toasts), self.spawned), (1, []))
        self.app._save_config()
        self.assertEqual((len(self.spawned), self.calls), (1, []))
        self.app._save_config()
        self.assertEqual((len(self.spawned), self.calls), (1, ["ReloadConfig"]))


if __name__ == "__main__":
    unittest.main()
