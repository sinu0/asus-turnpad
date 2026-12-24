"""Which files make the driver read its settings again, and the clock its input loops use."""

import time
import unittest

from driver import config_file, remote, sources, spacemouse, updates
from driver.state import state
from tests.driver_case import DriverTestCase


class ConfigDirEventTest(DriverTestCase):
    def test_only_the_drivers_own_file_counts(self):
        self.assertTrue(config_file.config_dir_event("dialpad_dev"))
        for name in ("spacenav-restore.json", "spacenav-restore.json.tmp", "suggested.json", "screen-game.json", "config.json"):
            self.assertFalse(config_file.config_dir_event(name), name)

    def test_the_drivers_own_save_does_not_count(self):
        with state.config_lock:
            self.assertFalse(config_file.config_dir_event("dialpad_dev"))


class ClockTest(unittest.TestCase):
    def test_a_clock_that_is_set_back_does_not_stop_the_input_loops(self):
        for module in (sources, spacemouse, updates, remote):
            self.assertIs(module.time, time.monotonic, module.__name__)


if __name__ == "__main__":
    unittest.main()
