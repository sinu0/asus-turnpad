"""The kernel's list of input devices, and which of them are real keyboards.

The driver looks for its mouse in it and follows Ctrl, Shift and Alt on the
keyboards; the settings app shows the devices and records macros.
"""

import re
import struct
from dataclasses import dataclass

# Parts of the names of the driver's own virtual devices.
OWN_DEVICE_WORDS = ("DialPad", "Turnpad")
# Words of the list's bitmasks are unsigned longs.
LONG_BITS = struct.calcsize("l") * 8
# evdev codes of the 26 letters: a keyboard has all of them.
LETTER_CODES = (*range(16, 26), *range(30, 39), *range(44, 51))


@dataclass(frozen=True)
class InputDevice:
    name: str
    node: str
    vendor: str = ""
    product: str = ""
    key_mask: str = ""
    rel_mask: str = ""
    phys: str = ""


def input_devices_text():
    """The kernel's list of input devices. A name can be cut in the middle of a character."""
    with open("/proc/bus/input/devices", encoding="utf-8", errors="replace") as devices:
        return devices.read()


def parse_input_devices(text):
    """The devices of /proc/bus/input/devices that have an event node."""
    devices = []
    for block in re.split(r"\n\s*\n", text or ""):
        name = vendor = product = phys = handlers = key_mask = rel_mask = ""
        for line in block.splitlines():
            if line.startswith("N: Name="):
                name = line.split("=", 1)[1].strip().strip('"')
            elif line.startswith("I: "):
                found = re.search(r"Vendor=([0-9a-fA-F]+) Product=([0-9a-fA-F]+)", line)
                if found:
                    vendor, product = found.group(1).lower(), found.group(2).lower()
            elif line.startswith("P: Phys="):
                phys = line.split("=", 1)[1].strip()
            elif line.startswith("H: Handlers="):
                handlers = line.split("=", 1)[1]
            elif line.startswith("B: KEY="):
                key_mask = line.split("=", 1)[1]
            elif line.startswith("B: REL="):
                rel_mask = line.split("=", 1)[1]
        node = re.search(r"\bevent\d+\b", handlers)
        if node and name:
            devices.append(InputDevice(name, node.group(0), vendor, product, key_mask, rel_mask, phys))
    return devices


def has_bit(mask_text, bit, word_bits=LONG_BITS):
    """Bit ``bit`` of a "B: KEY=" style mask: hex words, most significant first."""
    try:
        words = [int(word, 16) for word in mask_text.split()]
    except ValueError:
        return False
    index, offset = divmod(bit, word_bits)
    if index >= len(words):
        return False
    return bool(words[len(words) - 1 - index] >> offset & 1)


def own_device(name):
    """Whether it is one of the driver's own virtual devices."""
    return any(word in name for word in OWN_DEVICE_WORDS)


def keyboard_nodes(devices_text, word_bits=LONG_BITS):
    """{event node ("event3"): name} of the keyboards: they have every letter key
    and are not one of the driver's own devices."""
    return {
        device.node: device.name for device in parse_input_devices(devices_text)
        if not own_device(device.name) and all(has_bit(device.key_mask, code, word_bits) for code in LETTER_CODES)
    }
