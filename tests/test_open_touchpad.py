"""Opening the touchpad at the driver's start."""

import unittest
from unittest import mock

from tests.driver_case import DriverTestCase, hardware, set_state


class OpenTouchpadTest(DriverTestCase):
    def test_says_what_permission_is_missing(self):
        set_state(touchpad=7)
        self.replace(hardware, log=mock.Mock())
        with mock.patch("builtins.open", side_effect=PermissionError), self.assertRaises(PermissionError):
            hardware.open_touchpad()
        self.assertIn("group input", hardware.log.error.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
