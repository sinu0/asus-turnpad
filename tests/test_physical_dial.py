"""The physical ASUS Dial: finding its hidraw node, its reports, tap and hold."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import physical_dial  # noqa: E402

STUDIOBOOK = "ProArt StudioBook H5600QM_H5600QM"


def fake_hidraw(sysfs, node, uevent):
    os.makedirs(os.path.join(sysfs, node, "device"))
    with open(os.path.join(sysfs, node, "device", "uevent"), "w", encoding="utf-8") as file:
        file.write(uevent)


class FindTest(unittest.TestCase):
    def test_finds_the_knob_by_name_whatever_its_number(self):
        with tempfile.TemporaryDirectory() as sysfs:
            fake_hidraw(sysfs, "hidraw0", "DRIVER=hid-multitouch\nHID_ID=0018:000004F3:000031AF\nHID_NAME=ASUE1900:00 04F3:31AF\n")
            fake_hidraw(sysfs, "hidraw3", "DRIVER=hid-generic\nHID_ID=0018:00000B05:00000220\nHID_NAME=ASUS2020:00 0B05:0220\n")
            self.assertEqual(physical_dial.find_hidraw(sysfs, STUDIOBOOK), "/dev/hidraw3")
            self.assertEqual(physical_dial.hidraw_nodes(sysfs)[0][1], "ASUE1900:00 04F3:31AF")

    def test_finds_the_knob_by_id_when_named_otherwise(self):
        with tempfile.TemporaryDirectory() as sysfs:
            fake_hidraw(sysfs, "hidraw1", "HID_ID=0018:00000B05:00000220\nHID_NAME=Other\n")
            self.assertEqual(physical_dial.find_hidraw(sysfs, STUDIOBOOK), "/dev/hidraw1")

    def test_a_dialpad_laptop_with_the_same_device_has_no_knob(self):
        # Seen on the PX13: taking it for a knob would switch its DialPad off.
        with tempfile.TemporaryDirectory() as sysfs:
            fake_hidraw(sysfs, "hidraw5", "HID_ID=0018:00000B05:00000220\nHID_NAME=ASUS2020:00 0B05:0220\n")
            self.assertIsNone(physical_dial.find_hidraw(sysfs, "ProArt PX13 HN7306WV_HN7306WV"))
            self.assertEqual(physical_dial.find_hidraw(sysfs, "ProArt Studiobook H7604JI_H7604JI"), "/dev/hidraw5")

    def test_no_knob(self):
        with tempfile.TemporaryDirectory() as sysfs:
            fake_hidraw(sysfs, "hidraw0", "HID_NAME=ASUE1900:00 04F3:31AF\n")
            self.assertIsNone(physical_dial.find_hidraw(sysfs, STUDIOBOOK))


class ReportTest(unittest.TestCase):
    def test_reports(self):
        self.assertEqual(physical_dial.parse_report(bytes([1, 0, 0x01, 0])), (1, False))
        self.assertEqual(physical_dial.parse_report(bytes([1, 0, 0xff, 0])), (-1, False))
        self.assertEqual(physical_dial.parse_report(bytes([1, 0, 0xfe, 0])), (-2, False))
        self.assertEqual(physical_dial.parse_report(bytes([1, 1, 0, 0])), (0, True))
        self.assertIsNone(physical_dial.parse_report(bytes([1, 0, 1])))

    def test_h5600_reports(self):
        # From the H5600 in sinu0/asus-turnpad#5: the rotation fills bytes 2-3 (ff ff = -1)
        self.assertEqual(physical_dial.parse_report(bytes.fromhex("01000100")), (1, False))
        self.assertEqual(physical_dial.parse_report(bytes.fromhex("0100ffff")), (-1, False))
        self.assertEqual(physical_dial.parse_report(bytes.fromhex("01010000")), (0, True))
        self.assertEqual(physical_dial.parse_report(bytes.fromhex("01000000")), (0, False))


class ButtonTest(unittest.TestCase):
    def test_short_press_is_a_tap(self):
        button = physical_dial.DialButton()
        self.assertIsNone(button.update(True, 0.0))
        self.assertIsNone(button.poll(0.2, 0.5))
        self.assertEqual(button.update(False, 0.3), "tap")
        self.assertIsNone(button.update(False, 0.4))

    def test_holding_fires_once_and_is_no_tap(self):
        button = physical_dial.DialButton()
        button.update(True, 0.0)
        self.assertEqual(button.poll(0.5, 0.5), "hold")
        self.assertIsNone(button.poll(0.9, 0.5))
        self.assertIsNone(button.update(False, 1.0))


if __name__ == "__main__":
    unittest.main()
