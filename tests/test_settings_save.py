"""Saving in the settings app when config.json cannot be written (full disk, read-only
home), and restarting the driver after a save."""

import errno
import importlib
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    # config_app exports main(); this is the module.
    app_main = importlib.import_module("config_app.main")
    from gi.repository import GLib

    from config_app import driver_link
except (ImportError, ValueError):  # pragma: no cover
    app_main = None

from config.schema import _default_config


@unittest.skipIf(app_main is None, "needs GTK 4 and Libadwaita")
class FailedSaveTest(unittest.TestCase):
    def setUp(self):
        self.app = app_main.Application()
        self.app.config = _default_config()
        self.app._adopt_screen_from_disk = lambda: False
        self.app._stored = mock.Mock(**{"outside_change.return_value": None})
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

    def test_driver_restarts_after_the_window_has_closed(self):
        # No main loop runs here, as after closing. The PATH has nothing but a
        # stand-in for systemctl.
        self.save.side_effect = None
        del self.app._spawn
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "log"
            Path(directory, "sh").symlink_to("/bin/sh")
            systemctl = Path(directory) / "systemctl"
            systemctl.write_text(f'#!/bin/sh\necho "$*" >> "{log}"\nexit 1\n')
            systemctl.chmod(0o755)
            with mock.patch.dict(os.environ, PATH=directory), \
                    mock.patch.object(driver_link, "DRIVER_SERVICE", "turnpad-test.service"):
                self.app._restart_driver()
                end = time.monotonic() + 5
                while time.monotonic() < end and "restart" not in (log.read_text() if log.exists() else "").split():
                    time.sleep(0.02)
            self.assertEqual(log.read_text().splitlines(), [
                "--user reset-failed turnpad-test.service", "--user restart turnpad-test.service"])

    def test_a_driver_that_dies_at_once_is_not_restarted(self):
        self.save.side_effect = None
        del self.app._spawn
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "sh").symlink_to("/bin/sh")
            for name, body in (("sleep", "exit 0"), ("systemctl", '[ "$2" != is-active ]')):
                Path(directory, name).write_text(f"#!/bin/sh\n{body}\n")
                Path(directory, name).chmod(0o755)
            loop = GLib.MainLoop()
            self.app._refresh_diagnostics = loop.quit
            with mock.patch.dict(os.environ, PATH=directory):
                self.app._restart_driver()
                GLib.timeout_add(5000, loop.quit)
                loop.run()
        self.assertEqual(len(self.toasts), 1)
        self.assertIn("did not start", self.toasts[0])


if __name__ == "__main__":
    unittest.main()
