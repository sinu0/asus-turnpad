#!/usr/bin/env python3
"""Types evdev key codes through a virtual keyboard with a US keymap.

wtype gives its virtual keyboard a keymap of its own, with key codes it
numbers itself. A compositor nested in another one (cosmic-comp in sway,
see tests/layer_shell_check.py) reads the raw codes with its own keymap, so
wtype's keys arrive there as other keys. This keyboard sends real evdev
codes with a US keymap, which every layer reads the same. Needs
python-pywayland; the protocol (tests/virtual-keyboard-unstable-v1.xml)
comes from wlroots.

    python3 tests/virtual_keyboard.py CODE [CODE ...]
"""

import os
import sys
import time
from pathlib import Path

from virtual_pointer import bindings

PROTOCOL = str(Path(__file__).resolve().parent / "virtual-keyboard-unstable-v1.xml")
KEYMAP_FORMAT_XKB_V1 = 1
KEYMAP = b"""xkb_keymap {
    xkb_keycodes { include "evdev" };
    xkb_types { include "complete" };
    xkb_compatibility { include "complete" };
    xkb_symbols { include "pc+us" };
};
\0"""


def main() -> int:
    codes = [int(value) for value in sys.argv[1:]]
    sys.path.insert(0, bindings(PROTOCOL))
    from pywayland.client import Display
    from protocols.virtual_keyboard_unstable_v1 import ZwpVirtualKeyboardManagerV1
    from protocols.wayland import WlSeat

    display = Display()
    display.connect()
    found = {}

    def global_added(registry, name, interface, version):
        if interface == ZwpVirtualKeyboardManagerV1.name:
            found["manager"] = registry.bind(name, ZwpVirtualKeyboardManagerV1, 1)
        elif interface == WlSeat.name:
            found["seat"] = registry.bind(name, WlSeat, 1)

    registry = display.get_registry()
    registry.dispatcher["global"] = global_added
    display.roundtrip()
    keyboard = found["manager"].create_virtual_keyboard(found["seat"])
    fd = os.memfd_create("turnpad-keymap")
    os.write(fd, KEYMAP)
    keyboard.keymap(KEYMAP_FORMAT_XKB_V1, fd, len(KEYMAP))
    os.close(fd)
    display.roundtrip()
    # The seat gets a keyboard and gives focus; then press and release.
    time.sleep(0.5)
    stamp = int(time.monotonic() * 1000) & 0xFFFFFFFF
    for code in codes:
        for state in (1, 0):
            stamp += 50
            keyboard.key(stamp, code, state)
            display.roundtrip()
            time.sleep(0.05)
    time.sleep(0.3)
    keyboard.destroy()
    display.roundtrip()
    display.disconnect()
    return 0


if __name__ == "__main__":
    sys.exit(main())
