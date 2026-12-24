"""overlay/pictures.py: skin backgrounds and icon files; dial.js refuses the same oversized pictures."""

import shutil
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

try:
    import cairo

    from overlay import gtk_icons, pictures
    from screen import icons as screen_icons
except (ImportError, ValueError):
    cairo = None

from dial_cases import run_gjs  # noqa: E402

RED = (255, 0, 0)
SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><rect width="16" height="16"/></svg>'


def png(path, width, height, color=RED):
    """A small file with a picture in one colour (a palette of one, a bit per pixel)."""
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

    rows = bytes((width + 7) // 8 + 1) * height
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 1, 3, 0, 0, 0))
                     + chunk(b"PLTE", bytes(color)) + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))
    return str(path)


SCRIPT = """
import Cairo from 'cairo';
import GLib from 'gi://GLib';
import { paintBackground, resolveSkin } from '%s';
const { directory, output } = JSON.parse(new TextDecoder().decode(GLib.file_get_contents(ARGV[0])[1]));
for (const image of ['small.png', 'huge.png', 'none.png']) {
    const skin = resolveSkin({ glass: { background: { image }, __dir: directory } }, 'glass');
    const surface = new Cairo.ImageSurface(Cairo.Format.ARGB32, 360, 360);
    const cr = new Cairo.Context(surface);
    paintBackground(cr, { skin, appearance: { scale: 1 } });
    surface.writeToPNG(`${output}/js-${image}`);
    cr.$dispose();
}
print('true');
"""


@unittest.skipUnless(cairo is not None, "needs pycairo, GTK and librsvg")
class PicturesTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="turnpad-pictures-")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def pixel(self, draw):
        """The middle of a 20 x 20 icon, as (blue, green, red, alpha)."""
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 20, 20)
        draw(cairo.Context(surface))
        surface.flush()
        start = 10 * surface.get_stride() + 10 * 4
        return tuple(surface.get_data()[start:start + 4])

    def test_png_size_limit(self):
        path = png(self.folder / "a.png", 100, 50)
        with mock.patch.object(pictures, "IMAGE_PIXELS_MAX", 5000):
            self.assertEqual(pictures.load_png(path).get_width(), 100)
        with mock.patch.object(pictures, "IMAGE_PIXELS_MAX", 4999):
            self.assertIsNone(pictures.load_png(path))
        # Photos the settings app stores: the shorter side is 720.
        self.assertGreater(pictures.IMAGE_PIXELS_MAX, 720 * 720 * 20)

    def test_broken_files_give_nothing(self):
        for name, content in (("a.png", b""), ("b.png", b"\x89PNG\r\n\x1a\n" + bytes(40)), ("c.svg", b"no"), ("d.txt", b"")):
            path = self.folder / name
            path.write_bytes(content)
            with self.subTest(name=name):
                self.assertIsNone(pictures.load_icon(str(path)))
        self.assertIsNone(pictures.load_icon(str(self.folder / "missing.png")))

    def test_icons_of_both_dials(self):
        red = png(self.folder / "red.PNG", 64, 64)
        symbolic, coloured = self.folder / "black-symbolic.svg", self.folder / "blue.SVG"
        symbolic.write_text(SVG)
        coloured.write_text(SVG.replace("<rect", '<rect fill="#00f"'))
        for module in (gtk_icons, screen_icons):
            with self.subTest(module=module.__name__):
                # A symbolic icon takes the dial's colour, any other keeps
                # its own and is never see-through, as in GNOME Shell.
                self.assertEqual(self.pixel(lambda cr: module.draw_icon(cr, red, 0, 0, 20, (1, 1, 1, 0.5))), (0, 0, 255, 255))
                if pictures.Rsvg is not None:
                    self.assertEqual(self.pixel(lambda cr: module.draw_icon(cr, str(symbolic), 0, 0, 20, (0, 1, 0))),
                                     (0, 255, 0, 255))
                    self.assertEqual(self.pixel(lambda cr: module.draw_icon(cr, str(coloured), 0, 0, 20, (0, 1, 0, 0.5))),
                                     (255, 0, 0, 255))

    def test_a_wide_picture_keeps_its_shape(self):
        icon = pictures.load_icon(png(self.folder / "wide.png", 40, 4))
        self.assertEqual(self.pixel(lambda cr: icon.draw(cr, 0, 0, 20, (1, 1, 1, 1)))[3], 255)
        self.assertEqual(self.pixel(lambda cr: icon.draw(cr, 0, 6, 20, (1, 1, 1, 1)))[3], 0)

    @unittest.skipUnless(shutil.which("gjs"), "gjs is not installed")
    def test_the_shell_refuses_a_huge_background(self):
        png(self.folder / "small.png", 40, 40)
        png(self.folder / "huge.png", 5000, 4000)
        self.assertGreater(5000 * 4000, pictures.IMAGE_PIXELS_MAX)
        dial = (ROOT / "gnome" / "extension" / "dial.js").as_uri()
        run_gjs(SCRIPT % dial, {"directory": str(self.folder), "output": str(self.folder)})
        small, huge, none = ((self.folder / f"js-{name}.png").read_bytes() for name in ("small", "huge", "none"))
        self.assertEqual(huge, none)
        self.assertNotEqual(small, none)


if __name__ == "__main__":
    unittest.main()
