"""Icons for overlay.painter, looked up in the GTK icon theme."""

import time

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")

from gi.repository import Gdk, Gtk  # noqa: E402

from overlay import pictures  # noqa: E402

# A missing icon is looked for again after this long (a theme being upgraded).
MISS_S = 60

_icons = {}
_misses = {}


def _path(name):
    """The file of an icon: a theme name or an absolute path."""
    if name.startswith("/"):
        return name
    display = Gdk.Display.get_default()
    if display is None:
        return None
    paintable = Gtk.IconTheme.get_for_display(display).lookup_icon(name, None, 32, 1, Gtk.TextDirection.LTR, 0)
    file = paintable.get_file() if paintable is not None else None
    return file.get_path() if file is not None else None


def _icon(name):
    if name in _icons:
        return _icons[name]
    if time.monotonic() < _misses.get(name, 0):
        return None
    path = _path(name)
    icon = pictures.load_icon(path) if path else None
    if icon is None:
        _misses[name] = time.monotonic() + MISS_S
    else:
        _icons[name] = icon
    return icon


def draw_icon(cr, name, x, y, size, color):
    """Paint an icon (theme name or absolute path), an SVG recoloured like
    GNOME Shell does with symbolic icons."""
    icon = _icon(name)
    if icon is not None:
        icon.draw(cr, x, y, size, color)
