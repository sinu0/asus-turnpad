"""Saving in the settings app when config.json cannot be written (full disk, read-only
home), and restarting the driver after a save."""

import errno
import importlib
import json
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

from config import schema
from config.schema import _default_config, _encoder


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

    def test_closing_asks_before_a_change_is_lost(self):
        asked = []
        self.app._window = mock.Mock(**{"get_visible_dialog.return_value": None})
        self.app._ask_about_failed_save = lambda: asked.append(self.app._save_error)
        self.assertFalse(self.app._on_close_request(None))
        self.app._schedule_save()
        self.assertTrue(self.app._on_close_request(None))
        self.assertIn(os.strerror(errno.ENOSPC), asked[0])
        # There is room again: the next attempt saves and closes.
        self.assertFalse(self.app._on_close_request(None))
        self.assertEqual((len(asked), self.calls), (1, ["ReloadConfig"]))

    def test_a_restart_that_waits_is_not_lost_either(self):
        self.app._window = mock.Mock(**{"get_visible_dialog.return_value": None})
        self.app._ask_about_failed_save = lambda: None
        self.app._restart_driver_soon()
        self.assertTrue(self.app._on_close_request(None))
        self.assertFalse(self.app._on_close_request(None))
        self.assertEqual((len(self.spawned), self.calls), (1, []))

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


@unittest.skipIf(app_main is None, "needs GTK 4 and Libadwaita")
class StartTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        file = Path(directory.name) / "config.json"
        for module in (app_main, schema):
            for name, value in (("CONFIG_FILE", file), ("CONFIG_DIR", file.parent)):
                if hasattr(module, name):
                    patcher = mock.patch.object(module, name, value)
                    patcher.start()
                    self.addCleanup(patcher.stop)
        self.data = {**_encoder(_default_config()), "setup_done": True}
        self.file = file
        self.app = app_main.Application()

    def start(self):
        self.file.write_text(json.dumps(self.data))
        self.app.do_activate()

    def test_an_error_in_the_window_is_shown(self):
        window, problems = mock.Mock(), []

        def build():
            self.app._window = window
            raise UnicodeEncodeError("utf-8", "\ud83d", 0, 1, "surrogates not allowed")

        self.app._build_window, self.app._show_config_problem = build, problems.append
        with mock.patch("traceback.print_exc") as printed:
            self.start()
        self.assertIn("UnicodeEncodeError", problems[0])
        window.destroy.assert_called_once_with()
        printed.assert_called_once_with()
        # As before the start: "Start with defaults" tries again.
        self.assertEqual((self.app._window, self.app.config), (None, None))

    def test_settings_of_a_newer_version_are_told(self):
        window = mock.Mock()
        for name in ("_watch_config_file", "_watch_driver", "_refresh_diagnostics"):
            setattr(self.app, name, lambda: None)
        self.app._build_window = lambda: window
        with mock.patch.object(app_main.Adw, "AlertDialog") as dialog:
            self.start()
            dialog.assert_not_called()
            self.data["version"] = schema.CONFIG_VERSION + 1
            self.start()
        self.assertIn("not save", dialog.call_args.kwargs["body"])
        dialog.return_value.present.assert_called_once_with(window)


if __name__ == "__main__":
    unittest.main()
