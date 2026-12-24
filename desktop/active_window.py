"""Which application has focus, one backend per desktop.

The driver asks ActiveWindow.query() for the focused window's WindowInfo to
pick the application profile. Each backend is a function that returns one or
raises; the first backend that answers wins.

Adding a desktop: write a function taking a Context, decorate it with
@backend(name, sessions) and keep it cheap; read a program's answer with
_output(), which waits at most TIMEOUT_S. A backend that fails rests 2 s, then
4, 8 ... up to MAX_REST_S after each further failure in a row: one hiccup does
not end the switching of profiles, and a missing tool costs one try in half a
minute, not two per second. On GNOME the Shell extension also pushes the
focused app over D-Bus (SetActiveWindow), which takes precedence over polling.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from typing import Any, Callable, NamedTuple

from config.identity import SLUG

log = logging.getLogger(SLUG)


class WindowInfo(NamedTuple):
    """What a desktop says about the focused window; None = it does not say."""

    app_id: str | None = None  # the Wayland app_id or the X11 window class
    binary: str | None = None  # the path of the program
    title: str | None = None


# The longest a backend may hold up the poll thread, and rest after failures.
TIMEOUT_S = 2
MAX_REST_S = 30


@dataclass
class Context:
    """What backends may need from the driver."""

    session_type: str | None
    # Returns the driver's current Xlib display (it is reopened when the
    # keyboard layout changes), or None.
    x11_display: Callable[[], Any] = lambda: None
    qdbus: str | None = field(default_factory=lambda: shutil.which("qdbus") or shutil.which("qdbus6") or shutil.which("qdbus-qt6"))


@dataclass
class Backend:
    name: str
    sessions: tuple[str, ...]
    query: Callable[[Context], WindowInfo]
    # False: asked again at the next poll (X11 errors are transient).
    rests: bool = True


BACKENDS: list[Backend] = []


def backend(name: str, sessions: tuple[str, ...], rests: bool = True):
    def register(function):
        BACKENDS.append(Backend(name, sessions, function, rests))
        return function

    return register


def binary_from_pid(pid):
    if not pid:
        return None
    try:
        return os.readlink(f"/proc/{pid}/exe")
    except OSError:  # the process is gone or belongs to another user
        return None


def _output(command):
    return subprocess.check_output(command, stderr=subprocess.DEVNULL, timeout=TIMEOUT_S).decode().strip()


# --- backends, tried in this order -----------------------------------------


@backend("x11", ("x11",), rests=False)
def x11(context: Context) -> WindowInfo:
    import Xlib.X

    display = context.x11_display()
    if display is None:
        return WindowInfo()
    root = display.screen().root
    window_id = root.get_full_property(display.intern_atom("_NET_ACTIVE_WINDOW"), Xlib.X.AnyPropertyType).value[0]
    window = display.create_resource_object("window", window_id)
    name = window.get_full_property(display.intern_atom("_NET_WM_NAME"), Xlib.X.AnyPropertyType)
    title = name.value.decode() if name else None
    pid = window.get_full_property(display.intern_atom("_NET_WM_PID"), Xlib.X.AnyPropertyType)
    window_class = window.get_wm_class()  # (instance, class)
    return WindowInfo(window_class[1] if window_class else None, binary_from_pid(pid.value[0]) if pid else None, title)


@backend("kde", ("wayland",))
def kde(context: Context) -> WindowInfo:
    if not context.qdbus:
        raise RuntimeError("qdbus not found")
    window_id = _output([context.qdbus, "org.kde.KWin", "/KWin", "org.kde.KWin.activeWindow"])
    path = f"/org/kde/KWin/Window/{window_id}"
    title = _output([context.qdbus, "org.kde.KWin", path, "org.kde.KWin.Window.caption"])
    pid = _output([context.qdbus, "org.kde.KWin", path, "org.kde.KWin.Window.pid"])
    return WindowInfo(binary=binary_from_pid(pid), title=title)


_session_bus = None


def _session_connection():
    """A session bus connection of our own, opened on first use.

    Not the shared Gio.bus_get_sync() one: that one ends the process when the
    session bus goes away.
    """
    global _session_bus
    from gi.repository import Gio

    if _session_bus is None or _session_bus.is_closed():
        _session_bus = Gio.DBusConnection.new_for_address_sync(
            Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None),
            Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
            | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
            None,
            None,
        )
    return _session_bus


@backend("gnome", ("wayland",))
def gnome(_context: Context) -> WindowInfo:
    from gi.repository import Gio, GLib

    reply = _session_connection().call_sync(
        "org.gnome.Shell", "/org/gnome/Shell", "org.freedesktop.DBus.Properties", "Get",
        GLib.Variant("(ss)", ("org.gnome.Shell", "focusWindow")), GLib.VariantType("(v)"),
        Gio.DBusCallFlags.NO_AUTO_START, TIMEOUT_S * 1000, None,
    )
    return WindowInfo(title=reply.unpack()[0].get("title"))


@backend("niri", ("wayland",))
def niri(_context: Context) -> WindowInfo:
    # null = no window has the focus (an empty workspace).
    window = json.loads(_output(["niri", "msg", "--json", "focused-window"])) or {}
    return WindowInfo(window.get("app_id"), binary_from_pid(window.get("pid")), window.get("title"))


@backend("sway", ("wayland",))
def sway(_context: Context) -> WindowInfo:
    def focused(node):
        if node.get("focused"):
            return node
        for child in node.get("nodes", []) + node.get("floating_nodes", []):
            found = focused(child)
            if found:
                return found
        return None

    node = focused(json.loads(_output(["swaymsg", "-t", "get_tree"])))
    if not node:
        return WindowInfo()
    # X11 windows have no app_id but a class.
    app_id = node.get("app_id") or node.get("window_properties", {}).get("class")
    return WindowInfo(app_id, binary_from_pid(node.get("pid")), node.get("name"))


@backend("hyprland", ("wayland",))
def hyprland(_context: Context) -> WindowInfo:
    window = json.loads(_output(["hyprctl", "activewindow", "-j"]))
    return WindowInfo(window.get("class"), binary_from_pid(window.get("pid")), window.get("title"))


class ActiveWindow:
    def __init__(self, context: Context, backends: list[Backend] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.context = context
        self.backends = list(BACKENDS if backends is None else backends)
        self.clock = clock
        # Failures in a row, and when a resting backend is asked again.
        self.failures = {item.name: 0 for item in self.backends}
        self.resting_until = {item.name: 0.0 for item in self.backends}

    def query(self) -> WindowInfo:
        # As before the split: X11 only with an open display, everything
        # else is treated as Wayland.
        x11 = self.context.session_type == "x11" and self.context.x11_display() is not None
        session = "x11" if x11 else "wayland"
        for item in self.backends:
            if session not in item.sessions:
                continue
            if self.clock() < self.resting_until[item.name]:
                continue
            try:
                info = item.query(self.context)
            except Exception as error:  # whatever a backend raises, the next one is asked
                self.failures[item.name] += 1
                if item.rests:
                    rest = min(2 ** self.failures[item.name], MAX_REST_S)
                    self.resting_until[item.name] = self.clock() + rest
                log.debug("%s window lookup failed (%d): %s", item.name, self.failures[item.name], error)
                continue
            self.failures[item.name] = 0
            if any(info):
                return info
        log.debug("No desktop backend reported the focused window.")
        return WindowInfo()
