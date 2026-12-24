"""The driver and the X11 window's socket: cleanup() leaves it, a window that hangs holds nothing up."""

import os
import signal
import socket
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import dialpad  # noqa: E402
from driver import publish  # noqa: E402
from driver.state import state  # noqa: E402
from tests.driver_case import DriverTestCase, set_state  # noqa: E402


class X11WindowSocketTest(DriverTestCase):
    def test_the_x11_window_keeps_its_socket(self):
        # The window makes it once, at its start, and lives on when the driver restarts.
        for number in (signal.SIGTERM, signal.SIGUSR1):
            self.addCleanup(signal.signal, number, signal.getsignal(number))
        with open(publish.SOCKET_PATH, "w"):
            pass
        dialpad.cleanup()
        self.assertTrue(os.path.exists(publish.SOCKET_PATH))

    def test_a_window_that_hangs_does_not_stop_the_driver(self):
        window = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.addCleanup(window.close)
        window.bind(publish.SOCKET_PATH)
        publish.init_socket()
        self.addCleanup(state.sock.close)
        set_state(socket_enabled=True)
        # Longer than any queue; a blocking socket would wait here for ever.
        signal.signal(signal.SIGALRM, lambda *_args: self.fail("the driver waits for the window"))
        self.addCleanup(signal.signal, signal.SIGALRM, signal.SIG_DFL)
        self.addCleanup(signal.alarm, 0)
        signal.alarm(5)
        for value in range(2000):
            publish.send_to_socket({"value": value})


if __name__ == "__main__":
    unittest.main()
