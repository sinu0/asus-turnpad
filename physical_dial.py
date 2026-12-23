"""The physical ASUS Dial (the knob of the ProArt StudioBook models), read
from its hidraw node. Pure: no hardware imports, unit tested.

The device and its reports follow openwheel / asus-dial-driver (MIT,
https://github.com/FrancisChung/asus-dial-driver), checked on the H7604JI:
an I2C HID device named ASUS2020 (0018:0B05:0220) sending 4-byte reports
``report id, button (1 down / 0 up), rotation (0x01 = +1, 0xff = -1), 0``.
The H5600 sends the same reports with the rotation's sign in byte 3 too
(``01 00 ff ff`` = -1), so only byte 2 is read.

The device alone does not mean a knob: the ProArt PX13, whose dial is the
DialPad on the touchpad, has the same ASUS2020 (0018:0B05:0220). Every known
laptop with the knob is a StudioBook, so the product name decides.
"""

import glob
import os

HID_NAME = "ASUS2020"
HID_ID = "0018:00000B05:00000220"
SYSFS_HIDRAW = "/sys/class/hidraw"
PRODUCT_NAME = "/sys/devices/virtual/dmi/id/product_name"
KNOB_LAPTOPS = "studiobook"
REPORT_SIZE = 4


def hidraw_nodes(sysfs=SYSFS_HIDRAW):
    """[(node, HID_NAME, HID_ID)] of every hidraw device, for finding and logging."""
    nodes = []
    for path in sorted(glob.glob(os.path.join(sysfs, "hidraw*"))):
        fields = {}
        try:
            with open(os.path.join(path, "device", "uevent"), encoding="utf-8", errors="replace") as uevent:
                for line in uevent:
                    key, _, value = line.strip().partition("=")
                    fields[key] = value
        except OSError:
            pass
        nodes.append(("/dev/" + os.path.basename(path), fields.get("HID_NAME", ""), fields.get("HID_ID", "")))
    return nodes


def find_hidraw(sysfs=SYSFS_HIDRAW, product=None):
    """/dev/hidrawN of the dial, or None (hidraw numbers change between boots).
    ``product`` is the laptop's name, this computer's by default."""
    if product is None:
        try:
            with open(PRODUCT_NAME, encoding="utf-8", errors="replace") as file:
                product = file.read()
        except OSError:
            product = ""
    if KNOB_LAPTOPS not in product.lower():
        return None
    for node, name, hid_id in hidraw_nodes(sysfs):
        if HID_NAME in name or hid_id.upper() == HID_ID:
            return node
    return None


def parse_report(data):
    """(rotation steps, button down) of one report; None if it is not one.

    The rotation byte is read as signed, so a fast turn reporting 2 or -2
    steps at once is not lost.
    """
    if len(data) != REPORT_SIZE:
        return None
    rotation = data[2] - 256 if data[2] > 127 else data[2]
    return rotation, data[1] == 1


class DialButton:
    """Press of the knob: a short press is a tap, holding it fires "hold"
    while still pressed (like holding the DialPad's centre)."""

    def __init__(self):
        self.down_since = None
        self.hold_fired = False

    def update(self, down, now):
        """Feed the button state of a report; "tap" on a short release."""
        if down and self.down_since is None:
            self.down_since = now
            self.hold_fired = False
        elif not down and self.down_since is not None:
            tapped = not self.hold_fired
            self.down_since = None
            return "tap" if tapped else None
        return None

    def poll(self, now, hold_time):
        """"hold" once when the knob has been pressed for hold_time."""
        if self.down_since is not None and not self.hold_fired and now - self.down_since >= hold_time:
            self.hold_fired = True
            return "hold"
        return None
