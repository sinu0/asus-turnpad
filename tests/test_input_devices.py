"""The kernel's device list: a name cut in the middle of a character must not stop anything."""

import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import keyboards


class InputDevicesTest(unittest.TestCase):
    def test_a_name_that_is_not_utf8_is_read(self):
        listed = 'N: Name="Клавиатура'.encode()[:-1] + b'"\nH: Handlers=event7\n'
        with mock.patch.object(keyboards, "open", lambda _path, **how: io.TextIOWrapper(io.BytesIO(listed), **how), create=True):
            text = keyboards.input_devices_text()
        self.assertIn("\N{REPLACEMENT CHARACTER}", text)
        self.assertIn("event7", text)

    def test_nobody_else_opens_the_list(self):
        root = Path(__file__).resolve().parents[1]
        for path in sorted((root / "driver").glob("*.py")):
            self.assertNotIn("/proc/bus/input/devices", path.read_text(), path.name)


if __name__ == "__main__":
    unittest.main()
