"""The dial's texts: letters of every script, the desktop's text size, readable colours."""

import shutil
import subprocess
import sys
import unittest
from itertools import combinations
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

try:
    import cairo

    from overlay import look, painter, text
except (ImportError, ValueError):
    cairo = None

from dial_cases import CASES, COLORS, MENU, NO_TITLES, case_view, signal  # noqa: E402

LONG = "Something with quite a long name"


def context():
    return cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 400, 420))


def has_font(language):
    return bool(shutil.which("fc-list")) and bool(
        subprocess.run(["fc-list", f":lang={language}"], capture_output=True).stdout.strip())


def painted_texts(paint, *args):
    """(text, colour, ink box) of every line a painter draws."""
    lines = []
    show = text.Line.show

    def recorded(line, cr, x, baseline):
        left, width, height = line.ink
        top = baseline - line._layout.get_baseline() / 1024 + line._layout.get_extents()[0].y / 1024
        lines.append((line._layout.get_text(), cr.get_source().get_rgba(), (x + left, top, x + left + width, top + height)))
        show(line, cr, x, baseline)

    with mock.patch.object(text.Line, "show", recorded):
        paint(context(), *args)
    return lines


@unittest.skipUnless(cairo is not None, "needs pycairo and Pango")
class DialTextTest(unittest.TestCase):
    def test_other_scripts_have_letters(self):
        for language, sample in (("he", "בהירות"), ("th", "ระดับเสียง"), ("ja", "音量を調整"), ("zh-cn", "音量"),
                                 ("hi", "ध्वनि"), ("ar", "صوت"), ("und-zsye", "🎨")):
            with self.subTest(language=language):
                if not has_font(language):
                    continue
                self.assertEqual(text.Line(sample, 16, True)._layout.get_unknown_glyphs_count(), 0)

    def test_latin_text_is_as_heavy_as_cairo_draws_it(self):
        # Cairo's "normal" is Pango's medium; Pango's normal is a sixth thinner.
        def ink(draw):
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 40)
            draw(cairo.Context(surface))
            surface.flush()
            return sum(bytes(surface.get_data())[3::4])

        def with_cairo(cr):
            cr.select_font_face(text.FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
            cr.set_font_size(13)
            cr.move_to(5, 25)
            cr.show_text("Undo / Redo")

        expected = ink(with_cairo)
        self.assertAlmostEqual(ink(lambda cr: text.Line("Undo / Redo", 13).show(cr, 5, 25)), expected, delta=expected * 0.05)

    def test_text_is_the_same_at_every_pixel_density(self):
        # A compositor's surface has a device scale, dial.js on GNOME at 200 % draws twice as large.
        def painted(device_scale, drawing_scale):
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 300, 60)
            surface.set_device_scale(device_scale, device_scale)
            cr = cairo.Context(surface)
            cr.scale(drawing_scale, drawing_scale)
            text.draw(cr, "Undo / Redo", 75, 15, 18, (1, 1, 1, 1), 140)
            surface.flush()
            return bytes(surface.get_data())

        self.assertEqual(painted(2, 1), painted(1, 2))

    def views(self):
        cases = [
            *CASES,
            {"name": "long menu", "overlay": {}, "signal": signal(LONG, [LONG, *MENU, "Eighth"]),
             "details": {"profile": LONG, "colors": COLORS}},
            {"name": "long function", "overlay": {}, "signal": signal(LONG, NO_TITLES, value=100, unit="%"),
             "details": {"profile": LONG, "colors": COLORS, "hints": {"ccw": LONG, "cw": LONG, "center": LONG}}},
            {"name": "long names", "overlay": {}, "signal": signal("Brightness", NO_TITLES),
             "details": {"profile": LONG, "colors": COLORS, "hints": {"ccw": LONG, "cw": LONG, "center": LONG}}},
            {"name": "long profile", "overlay": {}, "signal": signal("Menu"), "details": {"profile": LONG}},
        ]
        for case in cases:
            for factor in (1, 1.25, 2):
                view = case_view(case)
                view["appearance"]["scale"] = 1
                view["textScale"] = factor
                yield f"{case['name']} at {factor}", view

    def test_texts_stay_on_the_dial_and_apart(self):
        radius = painter.CENTER_R
        for name, view in self.views():
            lines = painted_texts(painter.paint_content, view)
            with self.subTest(name):
                self.assertTrue(lines)
                for string, _color, (left, top, right, bottom) in lines:
                    if top > look.DIAL_D:  # the bar with the hints
                        self.assertLessEqual(bottom, look.DIAL_D + 2 + 40, string)
                        self.assertGreaterEqual(left, look.DIAL_R - painter.HINT_W / 2, string)
                        self.assertLessEqual(right, look.DIAL_R + painter.HINT_W / 2, string)
                        continue
                    for x, y in ((left, top), (right, top), (left, bottom), (right, bottom)):
                        self.assertLess(((x - look.DIAL_R) ** 2 + (y - look.DIAL_R) ** 2) ** 0.5, radius, string)
                self.assert_apart(lines)

    def test_list_texts_stay_in_the_list_and_apart(self):
        submenu = {"title": LONG, "index": 1, "items": [LONG] * 12, "selected": 5}
        case = {"name": "list", "overlay": {}, "signal": signal(LONG), "details": {"submenu": submenu}}
        for view in (case_view(CASES[6]), case_view(case)):
            for factor in (1, 1.25):
                view["textScale"] = factor
                lines = painted_texts(painter.paint_live_submenu, view, "right", 1)
                with self.subTest(factor=factor):
                    self.assertIn(painter.LIST_FOOTER, [string for string, _color, _box in lines])
                    for string, _color, (left, _top, right, _bottom) in lines:
                        self.assertGreater(left, look.LIST_MARGIN + 4, string)
                        self.assertLess(right, look.LIST_MARGIN + look.LIST_W - 4, string)
                    self.assert_apart(lines)

    def assert_apart(self, lines):
        for (one, _c, a), (other, _d, b) in combinations(lines, 2):
            self.assertFalse(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3], f"{one!r} over {other!r}")

    def test_text_grows_with_the_desktop_but_never_shrinks(self):
        view = case_view(CASES[0])

        def height(factor):
            view["textScale"] = factor
            box = next(box for string, _color, box in painted_texts(painter.paint_content, view)
                       if string == "Release to select")
            return box[2] - box[0]

        self.assertGreater(height(1.2), height(1) * 1.1)
        self.assertEqual(height(0.8), height(1))

    def test_the_value_has_the_colour_of_the_text(self):
        # On the light skin a function's pastel colour is hard to read.
        view = case_view(next(case for case in CASES if case["name"] == "frost-small"))
        colors = {string: color for string, color, _box in painted_texts(painter.paint_content, view)}
        self.assertEqual(colors["30%"], tuple(view["skin"]["palette"]["text"]))
        preview = painter.DialView(view["skin"], MENU, COLORS, title="Brightness", selected=True, value=30, unit="%")
        colors = {string: color for string, color, _box in painted_texts(painter.paint_dial, preview, 0, 0, 360)}
        self.assertEqual(colors["30%"], tuple(view["skin"]["palette"]["text"]))


if __name__ == "__main__":
    unittest.main()
