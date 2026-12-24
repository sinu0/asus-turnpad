#!/usr/bin/python3
"""The command asus-turnpad: the driver from a terminal or a keyboard shortcut.

    asus-turnpad toggle    switch the dial on or off
    asus-turnpad status    what the driver is doing
"""

import sys

from gi.repository import Gio, GLib

from config.identity import DBUS_INTERFACE, DBUS_NAME, DBUS_PATH, SLUG

METHODS = {"toggle": "Toggle", "status": "GetStatus"}


def call_driver(method):
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    reply = bus.call_sync(DBUS_NAME, DBUS_PATH, DBUS_INTERFACE, method, None, None, Gio.DBusCallFlags.NO_AUTO_START, 5000)
    return reply.unpack()[0]


def main(arguments):
    if arguments in (["-h"], ["--help"]):
        print(__doc__.strip())
        return 0
    if len(arguments) != 1 or arguments[0] not in METHODS:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        answer = call_driver(METHODS[arguments[0]])
    except GLib.Error as error:
        print(f"The driver does not answer (systemctl --user status {SLUG}): {error.message}", file=sys.stderr)
        return 1
    if arguments[0] == "status":
        for name, value in sorted(answer.items()):
            print(f"{name}: {value}")
        return 0
    return 0 if answer else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
