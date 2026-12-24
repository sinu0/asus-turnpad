"""Switching a touchpad's pointer off and on, one way per desktop.

While a finger is on the dial the pointer must not follow it. switches_for()
gives the ways this desktop has, in the order to try them. Each one can tell
the present setting (read()), change it (write()) and say whether a change has
really arrived (holds()); all of them raise when the desktop does not answer.
The caller gives back what read() told before, so a touchpad the user has
switched off, or off with a mouse plugged in, stays that way.

niri and COSMIC cannot switch a touchpad while they run.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
from typing import Any

from config.identity import SLUG
from desktop import gnome_settings

log = logging.getLogger(SLUG)

# The input loop waits for these answers.
TIMEOUT_S = 1


def _output(command):
    return subprocess.check_output(command, stderr=subprocess.DEVNULL, timeout=TIMEOUT_S).decode()


class Switch:
    name = ""
    ON: Any = True
    OFF: Any = False

    def read(self):
        raise NotImplementedError

    def write(self, value) -> None:
        raise NotImplementedError

    def holds(self, value) -> bool:
        """Whether ``value`` is in force; may take longer than write()."""
        return self.read() == value


class GnomeSwitch(Switch):
    name = "gnome"
    ON, OFF = "enabled", "disabled"
    SCHEMA = "org.gnome.desktop.peripherals.touchpad"
    KEY = "send-events"

    def __init__(self, settings):
        self.settings = settings

    def read(self):
        return self.settings.get_string(self.KEY)

    def write(self, value):
        # Returns at once; dconf saves it in the background.
        if not self.settings.set_string(self.KEY, value):
            raise PermissionError(f"{self.KEY} is locked")

    def holds(self, value):
        # Until dconf has answered, reading gives the value that was only asked for.
        self.settings.sync()
        return self.read() == value


class KWinSwitch(Switch):
    name = "kwin"
    INTERFACE = "org.kde.KWin.InputDevice"

    def __init__(self, node):
        self.path = f"/org/kde/KWin/InputDevice/{node}"

    def _call(self, method, *arguments):
        from gi.repository import Gio, GLib

        from desktop.active_window import _session_connection

        signature = "(ss)" if method == "Get" else "(ssv)"
        return _session_connection().call_sync(
            "org.kde.KWin", self.path, "org.freedesktop.DBus.Properties", method,
            GLib.Variant(signature, (self.INTERFACE, "enabled", *arguments)), None,
            Gio.DBusCallFlags.NO_AUTO_START, TIMEOUT_S * 1000, None,
        ).unpack()

    def read(self):
        return self._call("Get")[0]

    def write(self, value):
        from gi.repository import GLib

        self._call("Set", GLib.Variant("b", value))


class SwaySwitch(Switch):
    name = "sway"
    ON, OFF = "enabled", "disabled"

    def __init__(self, touchpad_name):
        self.touchpad_name = touchpad_name

    def _input(self):
        inputs = json.loads(_output(["swaymsg", "-r", "-t", "get_inputs"]))
        return next(device for device in inputs if device["name"] == self.touchpad_name and "libinput" in device)

    def read(self):
        return self._input()["libinput"]["send_events"]

    def write(self, value):
        _output(["swaymsg", "input", self._input()["identifier"], "events", value])


class HyprlandSwitch(Switch):
    """Hyprland does not tell the present value of a device's setting: read() cannot
    see a touchpad the user switched off, and holds() knows what write() did."""

    name = "hyprland"

    def __init__(self, touchpad_name):
        # As Hyprland itself spells device names.
        self.device = (touchpad_name or "").lower().replace(" ", "-")
        self.written = None

    def read(self):
        return self.ON

    def write(self, value):
        enabled = str(value).lower()
        for command in (
            # With a configuration in Lua (since 0.55), and with the older kind.
            ["hyprctl", "eval", f'hl.device({{ name = "{self.device}", enabled = {enabled} }})'],
            ["hyprctl", "keyword", f"device[{self.device}]:enabled", enabled],
        ):
            # The exit status is 0 for errors too.
            answer = _output(command).strip()
            if answer == "ok":
                self.written = value
                return
        raise ValueError(answer)

    def holds(self, value):
        return self.written == value


class XinputSwitch(Switch):
    name = "xinput"

    def __init__(self, touchpad_name):
        self.touchpad_name = touchpad_name or ""

    def read(self):
        properties = _output(["xinput", "list-props", self.touchpad_name])
        return re.search(r"Device Enabled \(\d+\):\s*(\d)", properties).group(1) == "1"

    def write(self, value):
        _output(["xinput", "enable" if value else "disable", self.touchpad_name])


class SynclientSwitch(Switch):
    """The old synaptics driver of X11."""

    name = "synclient"
    ON, OFF = "0", "1"

    def read(self):
        return re.search(r"TouchpadOff\s*=\s*(\d)", _output(["synclient", "-l"])).group(1)

    def write(self, value):
        _output(["synclient", f"TouchpadOff={value}"])


def switches_for(session_type, touchpad_name, node, environ=None) -> list[Switch]:
    """The ways to switch this touchpad (``node`` is its "event5") on this desktop."""
    desktops = gnome_settings.current_desktops(environ)
    switches: list[Switch] = []
    if "KDE" in desktops:
        switches.append(KWinSwitch(node))
    elif "SWAY" in desktops:
        switches.append(SwaySwitch(touchpad_name))
    elif "HYPRLAND" in desktops:
        switches.append(HyprlandSwitch(touchpad_name))
    elif settings := gnome_settings.open_settings(GnomeSwitch.SCHEMA, environ):
        switches.append(GnomeSwitch(settings))
    if session_type == "x11":
        x11 = [XinputSwitch(touchpad_name), SynclientSwitch()]
        # Xfce, i3 and Cinnamon may have GNOME's schema, but do not read it.
        obeyed = desktops & {"KDE", *gnome_settings.READ_BY}
        switches = switches + x11 if obeyed else x11 + switches
    if not switches:
        log.info("This desktop cannot switch a touchpad off: only Touchpad mode holds the pointer still")
    return switches
