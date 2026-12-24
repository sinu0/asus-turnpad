"""The keyboard layouts the desktop is set to, as XKB rule names (RMLVO).

On Wayland the driver normally reads the compositor's keymap through
pywayland. Without pywayland (it needs a compiler to install) it compiles a
keymap from these names instead: GNOME's input sources, else the system
layout from localectl (X11 Layout), else XKB_DEFAULT_* from the
environment, else "us". GNOME's sources keep their order, so a source's
index is its layout index, as the driver's GNOME layout switching expects.
"""

from __future__ import annotations

import logging
import os
import subprocess

from config.identity import SLUG
from desktop.gnome_settings import open_settings

log = logging.getLogger(SLUG)

GNOME_SCHEMA = "org.gnome.desktop.input-sources"
# XKB groups in one keymap; GNOME Shell splits longer lists the same way.
MAX_LAYOUTS = 4
FALLBACK = {"layout": "us"}
NAME_KEYS = ("rules", "model", "layout", "variant", "options")


def from_gnome(sources, options=()):
    """Names from GNOME's input sources [("xkb", "de+nodeadkeys"), ...] and its
    xkb-options; None without an xkb source. Input methods (ibus) keep their
    place with "us", so indices still match GNOME's."""
    if not any(kind == "xkb" for kind, _ in sources):
        return None
    layouts, variants = [], []
    for kind, source_id in sources[:MAX_LAYOUTS]:
        layout, _, variant = source_id.partition("+") if kind == "xkb" else ("us", "", "")
        layouts.append(layout)
        variants.append(variant)
    names = {"layout": ",".join(layouts)}
    if any(variants):
        names["variant"] = ",".join(variants)
    if options:
        names["options"] = ",".join(options)
    return names


def from_localectl(text):
    """Names from `localectl status` (X11 Layout/Model/Variant/Options)."""
    fields = {}
    for line in (text or "").splitlines():
        key, sep, value = line.partition(":")
        # systemd's words for an empty value.
        if sep and key.strip().startswith("X11 ") and value.strip() not in ("(unset)", "n/a"):
            fields[key.strip()[4:].lower()] = value.strip()
    if not fields.get("layout"):
        return None
    return {key: fields[key] for key in ("model", "layout", "variant", "options") if fields.get(key)}


def from_environment(environ):
    """Names from XKB_DEFAULT_RULES/MODEL/LAYOUT/VARIANT/OPTIONS."""
    if not environ.get("XKB_DEFAULT_LAYOUT"):
        return None
    return {key: environ[f"XKB_DEFAULT_{key.upper()}"] for key in NAME_KEYS if environ.get(f"XKB_DEFAULT_{key.upper()}")}


def _output(command):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=5, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return None


def gnome_names(environ=None):
    settings = open_settings(GNOME_SCHEMA, environ)
    if settings is None:
        return None
    return from_gnome(settings.get_value("sources").unpack(), settings.get_value("xkb-options").unpack())


def follow_gnome_sources(on_change):
    """Call ``on_change(sources, mru_sources, current)`` now and at every change of
    GNOME's input sources, on this thread, for ever. Returns at once on a desktop
    without them. ``mru_sources`` starts with the source in use; it is empty until
    the user switches for the first time."""
    from gi.repository import GLib

    # Changes arrive in the context the settings were opened in.
    context = GLib.MainContext.new()
    context.push_thread_default()
    settings = open_settings(GNOME_SCHEMA)
    if settings is None:
        return

    def report(*_change):
        try:
            on_change(*(settings.get_value(key).unpack() for key in ("sources", "mru-sources", "current")))
        except Exception:
            log.exception("Following GNOME's keyboard layout failed")

    settings.connect("changed", report)
    report()
    GLib.MainLoop.new(context, False).run()


def follow_kwin(on_change):
    """Call ``on_change(index)`` with the layout KWin uses, now and at every change, on
    this thread, for ever. KWin has this service only while several layouts are set."""
    from gi.repository import Gio, GLib

    from desktop.active_window import _session_connection

    name, path, interface = "org.kde.keyboard", "/Layouts", "org.kde.KeyboardLayouts"
    # Answers and changes arrive in the context they were asked for in.
    context = GLib.MainContext.new()
    context.push_thread_default()
    bus = _session_connection()

    def answered(_bus, result):
        try:
            on_change(bus.call_finish(result).unpack()[0])
        except Exception:
            log.exception("Following KWin's keyboard layout failed")

    def ask(*_change):
        bus.call(name, path, interface, "getLayout", None, None, Gio.DBusCallFlags.NO_AUTO_START, -1, None, answered)

    bus.signal_subscribe(name, interface, None, path, None, Gio.DBusSignalFlags.NONE, ask)
    Gio.bus_watch_name_on_connection(bus, name, Gio.BusNameWatcherFlags.NONE, ask, None)
    GLib.MainLoop.new(context, False).run()


def rule_names(environ=None):
    """(names, where they came from); names are keyword arguments for
    xkb.Context.keymap_new_from_names()."""
    environ = os.environ if environ is None else environ
    for source, read in (
        ("GNOME input sources", lambda: gnome_names(environ)),
        ("localectl", lambda: from_localectl(_output(["localectl", "status"]))),
        ("XKB_DEFAULT_* environment", lambda: from_environment(environ)),
    ):
        try:
            names = read()
        except Exception:
            log.debug("Reading the keyboard layout from %s failed", source, exc_info=True)
            names = None
        if names:
            return names, source
    return dict(FALLBACK), "default"
