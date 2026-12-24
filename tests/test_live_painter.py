"""overlay/painter.py paints the live dial like the GNOME extension.

tests/render_dial_reference.js paints every case of tests/dial_cases.py
with dial.js in gjs; paint_live_dial() paints the same state in Python. Both
use the same icon files, so the pictures differ only by rendering noise
(the tolerance of tools/update_previews.py).
"""

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

try:
    import cairo
    import gi

    gi.require_version("Rsvg", "2.0")
    from gi.repository import Rsvg
    import PIL  # noqa: F401
except (ImportError, ValueError):
    cairo = None

from dial_cases import (  # noqa: E402
    CASES, COLORS, MENU, MIN_PIXELS, NO_TITLES, case_view, changed_pixels, list_placement, reference_cases, signal,
)
from config.skins import builtin_skins, resolve_skin  # noqa: E402
from overlay import look  # noqa: E402

ICON_THEMES = ["/usr/share/icons/Adwaita", "/usr/share/icons/AdwaitaLegacy", "/usr/share/icons/hicolor"]

# States a compositor test does not need: other scripts, long names, a large
# text size and more functions than fit at full size.
TEXT_CASES = [
    {
        "name": "scripts",
        "overlay": {"skin": "glass"},
        "signal": signal("בהירות 🎨", ["בהירות 🎨", "ระดับเสียง", "音量"]),
        "details": {"profile": "日本語", "colors": COLORS,
                    "submenu": {"title": "音量", "items": ["静かにする", "🔊", "A name that is far too long for a row"],
                                "selected": 2}},
    },
    {
        "name": "large-text",
        "overlay": {"skin": "frost"},
        "textScale": 1.25,
        "signal": signal("音量を調整する機能の名前", NO_TITLES, value=64, unit="%"),
        "details": {"profile": "Default", "colors": COLORS, "color": "#f4c95d",
                    "hints": {"ccw": "A very long description of it", "cw": "大きくする", "center": "Mute"}},
    },
    {
        "name": "sixteen-functions",
        "overlay": {"skin": "glass"},
        "signal": signal("Menu", [f"Function {n}" for n in range(16)]),
        "details": {"profile": "A profile with a long name", "colors": COLORS},
    },
]
ALL_CASES = [*CASES, *TEXT_CASES]


def find_icon(name, cache={}):  # noqa: B006 (a cache on purpose)
    """findIcon() of render_dial_reference.js."""
    if name not in cache:
        cache[name] = None
        for theme in ICON_THEMES:
            found = _search(Path(theme), f"{name}.svg", 3) if Path(theme).is_dir() else None
            if found:
                cache[name] = found
                break
    return cache[name]


def _search(directory, file_name, depth):
    if (directory / file_name).exists():
        return str(directory / file_name)
    if depth == 0:
        return None
    for child in sorted(entry.name for entry in os.scandir(directory) if entry.is_dir()):
        found = _search(directory / child, file_name, depth - 1)
        if found:
            return found
    return None


def draw_icon(cr, name, x, y, size, color):
    path = name if name.startswith("/") else find_icon(name)
    if not path:
        return
    handle = Rsvg.Handle.new_from_file(path)
    cr.push_group()
    viewport = Rsvg.Rectangle()
    viewport.x, viewport.y, viewport.width, viewport.height = x, y, size, size
    handle.render_document(cr, viewport)
    mask = cr.pop_group()
    cr.set_source_rgba(*color)
    cr.mask(mask)


def paint_python(view, path, pixel_scale=1):
    from overlay.painter import paint_live_dial

    placement = look.overlay_placement({"width": 1920, "height": 1080}, view["appearance"]["scale"], "lower")
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, placement["width"] * pixel_scale,
                                 placement["height"] * pixel_scale)
    cr = cairo.Context(surface)
    cr.scale(pixel_scale, pixel_scale)
    paint_live_dial(cr, view, draw_icon)
    surface.write_to_png(str(path))


@unittest.skipUnless(shutil.which("gjs") and cairo is not None, "needs gjs, pycairo, Rsvg and Pillow")
class LivePainterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory(prefix="turnpad-live-painter-")
        cls.output = Path(cls.directory.name)
        cases = cls.output / "cases.json"
        cases.write_text(json.dumps(reference_cases(ALL_CASES)))
        subprocess.run(["gjs", "-m", str(ROOT / "tests" / "render_dial_reference.js"), str(cases),
                        str(cls.output / "reference")], check=True, capture_output=True, timeout=120)

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def test_every_case_matches_dial_js(self):
        for case in ALL_CASES:
            with self.subTest(case=case["name"]):
                python = self.output / f"{case['name']}.png"
                paint_python(case_view(case), python)
                pixels = changed_pixels(self.output / "reference" / f"{case['name']}.png", python)
                self.assertIsNotNone(pixels, "sizes differ")
                self.assertLess(pixels, MIN_PIXELS)

    def test_group_lists_match_dial_js(self):
        from overlay.painter import paint_live_submenu

        lists = 0
        for case in ALL_CASES:
            view = case_view(case)
            placed = list_placement(view)
            reference = self.output / "reference" / f"{case['name']}-list.png"
            with self.subTest(case=case["name"]):
                self.assertEqual(reference.exists(), placed is not None)
                if placed is None:
                    continue
                lists += 1
                surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, placed["width"], placed["height"])
                paint_live_submenu(cairo.Context(surface), view, placed["side"], placed["scale"], draw_icon)
                python = self.output / f"{case['name']}-list.png"
                surface.write_to_png(str(python))
                self.assertEqual(changed_pixels(reference, python), 0)
        self.assertEqual(lists, 3)

    def test_layers_paint_like_the_whole_dial(self):
        # The layer-shell dial paints three layers; together they are the dial.
        from overlay.painter import paint_background, paint_content, paint_pointer

        view = case_view(CASES[1])
        scale = view["appearance"]["scale"]
        placement = look.overlay_placement({"width": 1920, "height": 1080}, scale, "lower")
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, placement["width"], placement["height"])
        cr = cairo.Context(surface)
        paint_background(cr, view)
        paint_content(cr, view, {}, draw_icon)
        pointer = look.pointer_placement(view)
        half = look.POINTER_SIZE * scale / 2
        cr.translate(pointer["x"] * scale - half, pointer["y"] * scale - half)
        paint_pointer(cr, view, pointer["color"])
        surface.write_to_png(str(self.output / "layers.png"))
        paint_python(view, self.output / "whole.png")
        self.assertLess(changed_pixels(self.output / "whole.png", self.output / "layers.png"), MIN_PIXELS)

    def test_the_preview_paints_like_the_live_dial(self):
        # paint_dial() of the settings app has a gauge, centre and pointer of its own.
        from overlay.painter import PAINTED_D, DialView, paint_dial, paint_live_dial

        submenu = {"title": "Brightness", "items": ["Size", "Opacity"], "colors": COLORS, "selected": 1}
        states = [
            ("menu", signal("Menu"), {}, {}),
            ("highlighted", signal("Zoom"), {"pointer": 228}, {"title": "Zoom", "pointer": 228}),
            ("level", signal("Volume", NO_TITLES, value=64, unit="%"), {"color": COLORS[0], "pointer": 118},
             {"title": "Volume", "selected": True, "value": 64, "unit": "%", "pointer": 118}),
            ("endless", signal("Zoom", NO_TITLES), {"color": COLORS[3]}, {"title": "Zoom", "selected": True}),
            ("group", signal("Opacity"), {"submenu": submenu}, {"title": "Opacity", "submenu": submenu}),
        ]
        skins = builtin_skins()
        for skin_id in skins:
            for name, overlay_state, details, shown in states:
                with self.subTest(skin=skin_id, state=name):
                    live, preview = (cairo.ImageSurface(cairo.FORMAT_ARGB32, PAINTED_D, PAINTED_D) for _ in range(2))
                    cr = cairo.Context(live)
                    cr.translate(PAINTED_D / 2 - look.DIAL_R, PAINTED_D / 2 - look.DIAL_R)
                    view = case_view({"overlay": {"skin": skin_id, "show_hints": False}, "signal": overlay_state,
                                      "details": {"profile": "Krita", "colors": COLORS, "pointer": -1, **details}})
                    paint_live_dial(cr, view)
                    paint_dial(cairo.Context(preview), DialView(resolve_skin(skins, skin_id), MENU, COLORS,
                                                                profile="Krita", **shown), 0, 0, PAINTED_D)
                    live.write_to_png(str(self.output / "live.png"))
                    preview.write_to_png(str(self.output / "preview.png"))
                    self.assertLess(changed_pixels(self.output / "live.png", self.output / "preview.png"), MIN_PIXELS)

    def test_many_functions_keep_apart(self):
        from overlay import painter

        for count, tile_size in ((8, 1.25), (12, 1), (14, 1), (16, 1.25), (24, 1)):
            view = case_view({"overlay": {}, "signal": signal("Menu", [f"F{n}" for n in range(count)]), "details": {}})
            view["skin"] = {**view["skin"], "tileSize": tile_size}
            with self.subTest(count=count, tile_size=tile_size), \
                    mock.patch.object(painter, "_tile_path", wraps=painter._tile_path) as tiles:
                painter.paint_content(cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 360, 406)), view)
                radius = tiles.call_args.args[3]
                self.assertLess(2 * radius, 2 * look.ICON_R * math.sin(math.pi / count))
                if count <= 12 and tile_size == 1:
                    self.assertEqual(radius, painter.BUBBLE_R)

    def test_twice_the_pixels(self):
        # HiDPI outputs: the cached centre disc follows the pixel density.
        from overlay.painter import paint_content

        view = case_view(CASES[0])
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 720, 812)
        surface.set_device_scale(2, 2)
        cache = {}
        paint_content(cairo.Context(surface), view, cache)
        self.assertEqual(cache["center_image"].get_width(), 2 * 2 * 82)


if __name__ == "__main__":
    unittest.main()
