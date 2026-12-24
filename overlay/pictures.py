"""Picture files for the Cairo painters: skin backgrounds and icons."""

import struct

import cairo
import gi

from config.dial_spec import SPEC

try:
    gi.require_version("Rsvg", "2.0")
    from gi.repository import GLib, Rsvg
except (ImportError, ValueError):
    # Without librsvg's introspection data there are no SVG icons.
    Rsvg = None

IMAGE_PIXELS_MAX = SPEC["skins"]["IMAGE_PIXELS_MAX"]


def load_png(path):
    """The PNG as a Cairo surface, or None when it cannot be read or is too
    large: a small file can hold a picture that takes gigabytes."""
    try:
        with open(path, "rb") as file:
            width, height = struct.unpack(">II", file.read(24)[16:])
        return cairo.ImageSurface.create_from_png(path) if width * height <= IMAGE_PIXELS_MAX else None
    except (OSError, struct.error, cairo.Error, MemoryError):
        return None


class _SvgIcon:
    """Painted as a silhouette in the colour asked for, like a symbolic icon in GNOME Shell."""

    def __init__(self, handle):
        self._handle = handle

    def draw(self, cr, x, y, size, color):
        viewport = Rsvg.Rectangle()
        viewport.x, viewport.y, viewport.width, viewport.height = x, y, size, size
        cr.push_group()
        try:
            self._handle.render_document(cr, viewport)
        except GLib.Error:
            pass  # a damaged file: what it painted so far
        mask = cr.pop_group()
        cr.save()
        cr.set_source_rgba(*color)
        cr.mask(mask)
        cr.restore()


class _PngIcon:
    """Painted in its own colours, fitted into the square."""

    def __init__(self, image):
        self._image = image

    def draw(self, cr, x, y, size, color):
        width, height = self._image.get_width(), self._image.get_height()
        scale = size / max(width, height)
        cr.save()
        cr.translate(x + (size - width * scale) / 2, y + (size - height * scale) / 2)
        cr.scale(scale, scale)
        cr.set_source_surface(self._image, 0, 0)
        cr.paint_with_alpha(color[3] if len(color) > 3 else 1)
        cr.restore()


def load_icon(path):
    """An icon file with draw(cr, x, y, size, color), or None when it cannot be read."""
    if path.lower().endswith(".png"):
        image = load_png(path)
        return _PngIcon(image) if image else None
    if Rsvg is None or not path.lower().endswith(".svg"):
        return None
    try:
        return _SvgIcon(Rsvg.Handle.new_from_file(path))
    except Exception:  # GLib.Error, or a file librsvg gives no handle for
        return None
