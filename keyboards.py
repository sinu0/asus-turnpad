"""The kernel's list of input devices, and which of them are real keyboards.

The driver follows Ctrl, Shift and Alt on them, the settings app records
macros from them.
"""

import re

from mouse_dial import LONG_BITS, has_bit

# Parts of the names of the driver's own virtual devices.
OWN_DEVICE_WORDS = ("DialPad", "Turnpad")
# evdev codes of the 26 letters: a keyboard has all of them.
LETTER_CODES = (*range(16, 26), *range(30, 39), *range(44, 51))


def input_devices_text():
    """The kernel's list of input devices. A name can be cut in the middle of a character."""
    with open("/proc/bus/input/devices", encoding="utf-8", errors="replace") as devices:
        return devices.read()


def keyboard_nodes(devices_text, word_bits=LONG_BITS):
    """{event node ("event3"): name} of the keyboards: they have every letter key
    and are not one of the driver's own devices."""
    found = {}
    for block in re.split(r"\n\s*\n", devices_text):
        name, handlers, key_mask = "", "", ""
        for line in block.splitlines():
            if line.startswith("N: Name="):
                name = line.split("=", 1)[1].strip().strip('"')
            elif line.startswith("H: Handlers="):
                handlers = line.split("=", 1)[1]
            elif line.startswith("B: KEY="):
                key_mask = line.split("=", 1)[1]
        node = re.search(r"\bevent\d+\b", handlers)
        if node and not any(word in name for word in OWN_DEVICE_WORDS) and all(
            has_bit(key_mask, code, word_bits) for code in LETTER_CODES
        ):
            found[node.group(0)] = name
    return found
