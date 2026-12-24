"""The driver's modules in tests: a fresh state, and nothing of this computer behind them."""

import logging
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import dialpad  # noqa: E402
from config.legacy_adapter import shortcuts_from_config  # noqa: E402
from driver import (  # noqa: E402
    actions, calibration, config_file, config_sync, dial, hardware, keymap, loops, pointer_hold, profile, publish, remote,
    sources, spacemouse, updates, virtual_device, window, worker,
)
from driver.state import state  # noqa: E402

MODULES = (dialpad, actions, calibration, config_file, config_sync, dial, hardware, keymap, loops, pointer_hold, profile, publish,
           remote, sources, spacemouse, updates, virtual_device, window, worker)


def set_state(**values):
    """Set fields of the driver's state; a name it does not have is a mistake in the test."""
    for name, value in values.items():
        getattr(state, name)
        setattr(state, name, value)


class DriverTestCase(unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.fresh_state()
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        # What a test does not replace must not reach the settings, the touchpad or the
        # running driver of this computer.
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        files = Path(directory.name)
        self.replace(config_sync, CONFIG_FILE=files / "config.json")
        self.replace(spacemouse, SPACENAV_RESTORE_FILE=str(files / "spacenav-restore.json"))
        self.replace(pointer_hold, STATE_DIR=str(files))
        self.replace(publish, SOCKET_PATH=str(files / "socket"))
        self.replace(subprocess, Popen=mock.Mock(side_effect=OSError("tests start no programs")))

    @staticmethod
    def fresh_state():
        """The state of a driver that has just started."""
        vars(state).clear()
        state.__init__()

    def replace(self, module, **fakes):
        """Stand-ins for names of a module until the test ends."""
        for name, fake in fakes.items():
            patcher = mock.patch.object(module, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def replace_everywhere(self, **fakes):
        """The same in every driver module that imported the name (time, sleep, ...)."""
        for name, fake in fakes.items():
            users = [module for module in MODULES if hasattr(module, name)]
            self.assertTrue(users, name)
            for module in users:
                self.replace(module, **{name: fake})


class DialCase(DriverTestCase):
    """A dial that is on: ``sent`` has what the overlay got, ``queued`` the jobs for the action thread."""

    def load_dial(self, config):
        self.sent, self.queued = [], []
        # The D-Bus overlay alone must receive the state.
        set_state(app_shortcuts=shortcuts_from_config(config), dialpad=True, dbus_service=object(),
                  xdg_session_type="wayland", disable_due_inactivity_time=0)
        self.replace(publish, send_to_socket=self.sent.append)
        self.replace(worker, enqueue_action=lambda job, required=False: self.queued.append(job))
        self.replace(actions, send_function_value=lambda *_args: None, run_menu_action=lambda *_args: None,
                     get_current_value=lambda _entry: None)

    def focus(self, app_id, **kwargs):
        window.window_was_changed(app_id, **kwargs)
