"""What cleanup() leaves alone when the driver ends."""

import os
import signal
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import dialpad  # noqa: E402
from driver import publish  # noqa: E402
from tests.driver_case import DriverTestCase  # noqa: E402


class CleanupTest(DriverTestCase):
    def test_the_x11_window_keeps_its_socket(self):
        # The window makes it once, at its start, and lives on when the driver restarts.
        for number in (signal.SIGTERM, signal.SIGUSR1):
            self.addCleanup(signal.signal, number, signal.getsignal(number))
        with open(publish.SOCKET_PATH, "w"):
            pass
        dialpad.cleanup()
        self.assertTrue(os.path.exists(publish.SOCKET_PATH))


if __name__ == "__main__":
    unittest.main()
