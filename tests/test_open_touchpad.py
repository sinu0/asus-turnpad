"""Finding and opening the touchpad at the driver's start."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import layout_detect
from driver.state import state
from tests.driver_case import DriverTestCase, dialpad, hardware, set_state

ELAN = """I: Bus=0018 Vendor=04f3 Product=3187 Version=0100
N: Name="ELAN0672:00 04F3:3187 Touchpad"
S: Sysfs=/devices/pci0000:00/0000:00:15.0/i2c_designware.0/i2c-7/i2c-ELAN0672:00/0018:04F3:3187.0001/input/input12
H: Handlers=mouse2 event7

"""


class FindTouchpadTest(DriverTestCase):
    """ELAN makes touchpads for everybody; only ASUS prints a dial on them."""

    def setUp(self):
        super().setUp()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.dmi = Path(directory.name)
        self.layouts = []
        self.replace(layout_detect, DMI=self.dmi, find_layout=lambda _layouts: self.layouts[0] if self.layouts else None)
        self.replace(hardware, input_devices_text=lambda: ELAN, sleep=lambda _seconds: None, log=mock.Mock())

    def find(self, vendor, spacemouse_alone=False):
        (self.dmi / "sys_vendor").write_text(vendor + "\n")
        state.touchpad = None
        hardware.find_touchpad(spacemouse_alone)
        return state.touchpad

    def test_an_asus_laptop_has_a_dialpad_listed_or_not(self):
        self.assertEqual(self.find("ASUSTeK COMPUTER INC."), "7")
        self.layouts.append("proartp16")
        self.assertEqual(self.find("System manufacturer"), "7")

    def test_another_make_is_told_what_to_do(self):
        with self.assertRaises(SystemExit):
            self.find("LENOVO")
        told = hardware.log.error.call_args.args
        self.assertIn("not an ASUS laptop", told[0])
        self.assertEqual(told[1], "ELAN0672:00 04F3:3187 Touchpad")

    def test_another_make_keeps_the_other_modes(self):
        state.emulation = True
        self.assertEqual(self.find("LENOVO"), "7")
        state.emulation = False
        self.assertIsNone(self.find("LENOVO", spacemouse_alone=True))
        self.assertTrue(state.spacemouse_mode)

    def test_an_unlisted_laptop_is_told_to_calibrate(self):
        self.replace(dialpad, log=mock.Mock())
        dialpad.load_layout("auto")
        self.assertEqual(state.model, layout_detect.FALLBACK)
        self.assertIn("Calibration", dialpad.log.warning.call_args.args[0])
        dialpad.log.reset_mock()
        state.emulation = True  # no ring to measure
        dialpad.load_layout("auto")
        self.layouts.append("zenbookpro14")
        state.emulation = False
        dialpad.load_layout("auto")
        dialpad.log.warning.assert_not_called()
        self.assertEqual(state.model, "zenbookpro14")


class HidrawTest(DriverTestCase):
    """The DialPad's commands: hidraw first, I2C when that fails."""

    def test_one_hiccup_does_not_end_the_use_of_hidraw(self):
        answers = [None, OSError(121, "Remote I/O error"), None]

        def ioctl(*_args):
            answer = answers.pop(0)
            if answer:
                raise answer
        used = []
        self.replace(hardware, fcntl=mock.Mock(ioctl=ioctl), send_value_to_touchpad_via_i2c=lambda _value: used.append("i2c"))
        with tempfile.NamedTemporaryFile() as node:
            state.hidraw_path = node.name
            for _ in range(3):
                hardware.send_value_to_touchpad("0x01")
            self.assertEqual((used, state.hidraw_path), (["i2c"], node.name))
            # One that never worked is given up: a missing permission does not mend itself.
            answers.append(PermissionError())
            state.hidraw_worked = False
            hardware.send_value_to_touchpad("0x01")
            self.assertIsNone(state.hidraw_path)


class OpenTouchpadTest(DriverTestCase):
    def test_says_what_permission_is_missing(self):
        set_state(touchpad=7)
        self.replace(hardware, log=mock.Mock())
        with mock.patch("builtins.open", side_effect=PermissionError), self.assertRaises(PermissionError):
            hardware.open_touchpad()
        self.assertIn("group input", hardware.log.error.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
