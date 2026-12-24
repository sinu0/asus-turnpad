"""overlay/look.py decides like the GNOME extension.

The same inputs go through the JavaScript originals in dial.js (run in gjs)
and their Python twins; the results must be equal. Plain numbers and names
come from one file, gnome/extension/dial_spec.json.
"""

import dataclasses
import itertools
import re
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from config import schema  # noqa: E402
from config.dial_spec import SPEC  # noqa: E402
from config.skins import builtin_skins, resolve_skin  # noqa: E402
from dial_cases import normal, run_gjs  # noqa: E402
from overlay import look  # noqa: E402

DIAL_JS = ROOT / "gnome" / "extension" / "dial.js"
EXTENSION_JS = ROOT / "gnome" / "extension" / "extension.js"

MONITORS = [(1920, 1080), (1440, 900), (2560, 1600), (1280, 720), (3440, 1440), (800, 600), (1707, 1067)]
SCALES = [0.6, 0.85, 1.0, 1.25, 1.6]
POSITIONS = ["center", "lower", "bottom", "top", "custom", "pointer", "side", None]
CUSTOM = [[0, 0], [0.5, 0.5], [1, 1], [0.25, 0.75], [0.123, 0.987]]
SIDES = ["below-right", "below-left", "above-right", "above-left", "right", "left", "above", "below", "nope"]
GAPS = [0, 24, 37.5, 400]
# Pointers as fractions of the monitor: corners, edges, centre and odd spots.
POINTER_SPOTS = [(0, 0), (1, 0), (0, 1), (0.9995, 0.9995), (0.5, 0.5), (0.5, 0), (0, 0.5), (1, 0.5), (0.5, 1),
                 (0.31, 0.77), (0.123, 0.456)]


def spot(w, h, fx, fy):
    """A pointer on a monitor: whole pixels, or fractional ones for odd spots."""
    return [w * fx, h * fy] if (fx, fy) == (0.123, 0.456) else [round(w * fx), round(h * fy)]

LOOKS = [
    {},
    None,
    {"position": "custom", "custom_x": 0.9, "visibility": "fade", "fade_opacity": 50},
    {"position": "side", "custom_x": 7, "visibility": "loud", "fade_opacity": -1},
    {"position": "top", "custom_x": True, "custom_y": "0.3", "visibility": "pill", "fade_opacity": 100},
    {"custom_y": 0, "fade_opacity": 0, "visibility": ["pill"]},
    {"position": "pointer", "pointer_side": "left", "pointer_gap": 0, "visibility": "pill"},
    {"position": "pointer", "pointer_side": "above", "pointer_gap": 400},
    {"position": "pointer", "pointer_side": "sideways", "pointer_gap": 401, "visibility": "pill"},
    {"pointer_side": ["left"], "pointer_gap": "24", "visibility": "pill"},
    {"pointer_side": "above-left", "pointer_gap": True},
]
APPEARANCES = [
    {"position": "lower", "custom_x": 0.5, "custom_y": 0.5, "visibility": "full", "fade_opacity": 35},
    {"position": "bottom", "custom_x": 0.2, "custom_y": 0.8, "visibility": "pill", "fade_opacity": 70},
    {"position": "pointer", "pointer_side": "right", "pointer_gap": 60, "visibility": "pill"},
    {},
]

MENU = ["Volume", "Brightness", "", "Zoom", "Undo / Redo"]
COLORS = ["#6cb6ff", "f4c95d", "bad", "#e7b98d", None]


def state(title, titles, **extra):
    return {
        "enabled": True, "title": title, "titles": titles, "icons": ["", "", "", "my-zoom", ""][:len(titles)],
        "menuTitles": MENU, "menuIcons": ["", "/nonexistent.svg", "", "my-zoom", ""],
        "value": 64, "valueAngleStart": 0, "unit": "%", "centerPressed": False,
        "valueShowOnlyProgress": False, "touching": True, **extra,
    }


# Groups whose list is open (details.submenu as the driver sends it) and
# broken payloads that must not open one.
SUBMENUS = [
    {"title": "Brightness", "index": 1, "items": ["Size", "Opacity", "Flow"], "icons": ["", "my-flow", ""],
     "colors": ["#6cb6ff", "#f4c95d", "bad"], "selected": 1},
    {"title": "Undo / Redo", "items": [f"Item {n}" for n in range(12)], "icons": ["a", None, 7],
     "colors": COLORS, "selected": 9},
    {"title": "Undo / Redo", "items": [f"Item {n}" for n in range(12)], "selected": 99},
    {"title": "Zoom", "items": ["One", None, 3, 2.5, True], "selected": "2"},
    {"title": "Not in the menu", "items": ["A", "B"], "selected": -4},
    {"title": "Volume", "items": ["A", "B"], "selected": 0.5},
    {"title": "Volume", "items": ["A", "B"], "selected": "nope"},
    {"title": "Volume", "items": []},
    {"title": "Volume", "items": "AB"},
    {"title": "Volume"},
    None,
    "Volume",
]


def views():
    skin = resolve_skin(builtin_skins(), "glass")
    states = [
        state("Zoom", MENU),
        state("Menu", MENU),
        state("", MENU),
        state("Volume", ["", "", "", "", ""]),
        state("Volume", [], unit=""),
        state("Undo / Redo", [], valueShowOnlyProgress=True, value=-30),
        state("Unknown", MENU),
        state("Brightness", [], touching=False),
        state("Zoom", ["A", "B", "C", "D", "E", "F", "G", "H", "Zoom"]),
    ]
    details = [
        {"profile": "Krita", "colors": COLORS, "color": "#ff0000", "pointer": 228},
        {"profile": "", "colors": [], "color": "", "pointer": -1},
        {"colors": COLORS, "pointer": 0},
        {"profile": "darktable", "colors": COLORS, "color": "nope", "pointer": 359.5},
    ]
    groups = [
        {"profile": "Krita", "colors": COLORS, "pointer": 40, "submenu": submenu} for submenu in SUBMENUS
    ] + [
        # A function chosen from a group: its icon comes from the driver.
        {"profile": "Krita", "colors": COLORS, "color": "#ff0000", "parent": "Brightness", "icon": "my-size"},
        {"profile": "Krita", "colors": COLORS, "parent": "Brightness", "icon": None},
    ]
    group_states = [
        state("Opacity", MENU),
        state("Item 9", ["A", "B", "C", "D", "E", "F", "G", "H", "Undo / Redo"]),
        state("Size", [], unit=""),
        state("Opacity", MENU, enabled=False),
    ]
    result = []
    pairs = list(itertools.product(states, details)) + list(itertools.product(group_states, groups))
    for index, (st, de) in enumerate(pairs):
        appearance = {"scale": SCALES[index % len(SCALES)], "show_pointer": index % 3 != 0,
                      "show_hints": index % 4 != 1}
        result.append({"state": st, "details": de, "appearance": appearance,
                       "accent": [0.9, 0.7, 0.5, 1], "skin": skin})
    return result


SCRIPT = """
import GLib from 'gi://GLib';
import { effectiveLook, iconLayout, overlayPlacement, parseColor, pillContent, pillPlacement, pillSizes,
         pointerPlacement, isSelectedMode, segmentState, iconNameFor, openSubmenu, submenuLayout,
         submenuPlacement, submenuSize } from '%s';
const input = JSON.parse(new TextDecoder().decode(GLib.file_get_contents(ARGV[0])[1]));
const out = {};
out.placements = input.placements.map(([w, h, scale, position, custom, ...near]) =>
    overlayPlacement({ width: w, height: h }, scale, position, custom, ...near));
out.looks = input.looks.map(([appearance, look]) => effectiveLook(appearance, look));
out.pills = input.pills.map(([w, h, scale, look, pw, ph, pointer]) =>
    pillPlacement({ width: w, height: h }, scale, look, pw, ph, pointer));
out.views = input.views.map(view => ({
    pill: pillContent(view),
    icons: iconLayout(view),
    pointer: pointerPlacement(view),
    selected: isSelectedMode(view.state),
    segments: segmentState(view.state),
    submenu: openSubmenu(view),
    listIcons: submenuLayout(view),
    listIconsSmall: submenuLayout(view, 0.6123),
}));
out.lists = input.lists.map(([w, h, scale, position, custom, pointer, side, gap, count, hints, preferRight]) => {
    const monitor = { width: w, height: h };
    const dial = overlayPlacement(monitor, scale, position, custom, pointer, side, gap);
    const size = submenuSize(count, hints);
    return { size, placed: submenuPlacement(monitor, dial, scale, size, preferRight) };
});
out.pillSizes = input.pillScales.map(scales => pillSizes(...scales));
out.colors = input.colors.map(text => parseColor(text, [9, 9, 9, 9]));
out.iconNames = input.titles.map(iconNameFor);
print(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("gjs"), "gjs is not installed")
class LookTwinsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.input = {
            "placements": [
                [w, h, scale, position, custom]
                for (w, h), scale, position, custom in itertools.product(MONITORS, SCALES, POSITIONS, CUSTOM)
            ] + [
                [w, h, scale, position, None, spot(w, h, *at), side, gap]
                for (w, h), scale, position, at, side, gap in itertools.product(
                    MONITORS, SCALES, ["pointer", "lower"], POINTER_SPOTS, SIDES, GAPS)
            ] + [
                # Without a pointer "pointer" is "lower".
                [w, h, scale, "pointer", None, None, "left", 24] for (w, h), scale in itertools.product(MONITORS, SCALES)
            ],
            "looks": [[appearance, rule] for appearance in APPEARANCES for rule in LOOKS],
            "pills": [
                [w, h, scale, look.effective_look(appearance, rule), pw, ph, pointer and spot(w, h, *pointer)]
                for (w, h), scale, appearance, rule, (pw, ph), pointer in itertools.product(
                    MONITORS[:3], SCALES[::2], APPEARANCES, LOOKS, [(200, 40), (151, 37), (2000, 50)],
                    [None, (0, 0), (0.5, 0.5), (1, 1), (0.31, 0.77)])
            ],
            "views": views(),
            "lists": [
                [w, h, scale, position, custom, spot(w, h, *at) if at else None, side, 24, count, hints, right]
                for (w, h), scale, (position, custom, at, side), count, hints, right in itertools.product(
                    MONITORS, SCALES,
                    [("lower", None, None, None), ("top", None, None, None), ("custom", [0, 0.5], None, None),
                     ("custom", [1, 1], None, None), ("custom", [0.123, 0.987], None, None),
                     ("pointer", None, (0.5, 0.5), "below-right"), ("pointer", None, (1, 1), "left"),
                     ("pointer", None, (0, 0.5), "right"), ("pointer", None, (0.31, 0.77), "above"),
                     ("pointer", None, (0.123, 0.456), "below-left")],
                    [1, 3, 7, 12], [True, False], [True, False])
            ],
            "colors": ["#e7b98d", "E7B98D", " #102030 ", "#12345", "#1234567", None, 7, "#gggggg"],
            "pillScales": [*([scale] for scale in [*SCALES, 0.7, 1.1]), [1, 1.25], [1.6, 1.3], [1, 0.8], [1, 3]],
            "titles": ["Volume", "Brush size", "Lock screen", "Terminal", "", "Something else",
                       *(word for words, _icon in SPEC["iconRules"] for word in words)],
        }
        cls.js = run_gjs(SCRIPT % DIAL_JS.as_uri(), cls.input)

    def test_overlay_placement(self):
        for args, expected in zip(self.input["placements"], self.js["placements"]):
            w, h, scale, position, custom, *near = args
            with self.subTest(args=args):
                self.assertEqual(look.overlay_placement({"width": w, "height": h}, scale, position, custom, *near),
                                 expected)

    def test_effective_look(self):
        for (appearance, rule), expected in zip(self.input["looks"], self.js["looks"]):
            with self.subTest(appearance=appearance, look=rule):
                self.assertEqual(normal(look.effective_look(appearance, rule)), normal(expected))

    def test_pill_placement(self):
        for args, expected in zip(self.input["pills"], self.js["pills"]):
            w, h, scale, rule, pw, ph, pointer = args
            with self.subTest(args=args):
                self.assertEqual(look.pill_placement({"width": w, "height": h}, scale, rule, pw, ph, pointer), expected)

    def test_pill_sizes(self):
        for scales, expected in zip(self.input["pillScales"], self.js["pillSizes"]):
            self.assertEqual(look.pill_sizes(*scales), expected, scales)
        # Only the text follows the desktop's text size, and never below its own.
        self.assertEqual(look.pill_sizes(1, 1.25), {**look.pill_sizes(1), "font": 19})
        self.assertEqual(look.pill_sizes(1, 0.8), look.pill_sizes(1))
        # Halves go up like Math.round(), not to the even number.
        self.assertEqual(look.pill_sizes(1.1)["font"], 17)

    def test_views(self):
        for view, expected in zip(self.input["views"], self.js["views"]):
            with self.subTest(title=view["state"]["title"], titles=view["state"]["titles"], details=view["details"]):
                self.assertEqual(normal(look.pill_content(view)), normal(expected["pill"]))
                self.assertEqual(normal(look.icon_layout(view)), normal(expected["icons"]))
                self.assertEqual(normal(look.pointer_placement(view)), normal(expected["pointer"]))
                self.assertEqual(look.is_selected_mode(view["state"]), expected["selected"])
                self.assertEqual(normal(look.segment_state(view["state"])), normal(expected["segments"]))
                self.assertEqual(normal(look.open_submenu(view)), normal(expected["submenu"]))
                self.assertEqual(normal(look.submenu_layout(view)), normal(expected["listIcons"]))
                self.assertEqual(normal(look.submenu_layout(view, 0.6123)), normal(expected["listIconsSmall"]))

    def test_group_lists_were_compared(self):
        opened = [expected["submenu"] for expected in self.js["views"] if expected["submenu"]]
        self.assertGreaterEqual(len(opened), 12)
        self.assertEqual({submenu["preferRight"] for submenu in opened}, {True, False})

    def test_submenu_placement(self):
        for args, expected in zip(self.input["lists"], self.js["lists"]):
            w, h, scale, position, custom, pointer, side, gap, count, hints, right = args
            with self.subTest(args=args):
                monitor = {"width": w, "height": h}
                dial = look.overlay_placement(monitor, scale, position, custom, pointer, side, gap)
                size = look.submenu_size(count, hints)
                self.assertEqual(size, expected["size"])
                self.assertEqual(normal(look.submenu_placement(monitor, dial, scale, size, right)),
                                 normal(expected["placed"]))

    def test_parse_color(self):
        for text, expected in zip(self.input["colors"], self.js["colors"]):
            with self.subTest(text=text):
                self.assertEqual(normal(look.parse_color(text, [9, 9, 9, 9])), normal(expected))

    def test_icon_names(self):
        for title, expected in zip(self.input["titles"], self.js["iconNames"]):
            self.assertEqual(look.icon_name_for(title), expected)


class SpecTest(unittest.TestCase):
    """dial_spec.json is the only place of the values both dials use."""

    def test_both_dials_read_every_value(self):
        read = {}
        for path in (DIAL_JS, EXTENSION_JS):
            for names, section in re.findall(r"const \{([^}]*)\} = SPEC\.(\w+);", path.read_text()):
                read.setdefault(section, set()).update(re.findall(r"\w+", names))
        python = "".join((ROOT / path).read_text() for path in ("overlay/look.py", "overlay/painter.py", "overlay/text.py", "overlay/pictures.py", "config/skins.py"))
        for section in ("dial", "list", "timing", "look", "skins"):
            with self.subTest(section=section):
                # A name dial.js misspells would be undefined, not an error.
                self.assertEqual(read[section], set(SPEC[section]))
                self.assertEqual([name for name in SPEC[section] if f'["{name}"]' not in python], [])

    def test_config_schema_allows_the_same(self):
        self.assertEqual(schema.OVERLAY_POSITIONS, look.LOOK_POSITIONS)
        self.assertEqual(schema.OVERLAY_VISIBILITIES, look.LOOK_VISIBILITIES)
        self.assertEqual(schema.POINTER_SIDES, look.POINTER_SIDES)
        self.assertEqual(schema.POINTER_GAP_MAX, look.POINTER_GAP_MAX)
        defaults = dataclasses.asdict(schema.OverlayConfig())
        self.assertEqual({key: defaults[key] for key in look.DEFAULT_APPEARANCE}, look.DEFAULT_APPEARANCE)


class AppearanceTest(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(look.load_appearance(None), look.DEFAULT_APPEARANCE)

    def test_values_are_kept_in_range(self):
        appearance = look.load_appearance({"scale": 9, "hide_delay_ms": -5, "skin": "midnight", "accent": None})
        self.assertEqual(appearance["scale"], 1.6)
        self.assertEqual(appearance["hide_delay_ms"], 0)
        self.assertEqual(appearance["skin"], "midnight")
        self.assertEqual(appearance["accent"], "#e7b98d")
        # Number(x) || default, like the extension.
        self.assertEqual(look.load_appearance({"scale": "abc"})["scale"], 1)
        self.assertEqual(look.load_appearance({"scale": 0})["scale"], 1)
        self.assertEqual(look.load_appearance({"scale": "0.7"})["scale"], 0.7)
        self.assertEqual(look.load_appearance({"hide_delay_ms": 20000})["hide_delay_ms"], 10000)

    def test_light_skin_follows_the_desktop(self):
        appearance = look.load_appearance({"skin": "midnight", "skin_light": "frost", "follow_system_style": True})
        self.assertEqual(look.skin_id(appearance, prefers_dark=True), "midnight")
        self.assertEqual(look.skin_id(appearance, prefers_dark=False), "frost")
        appearance["follow_system_style"] = False
        self.assertEqual(look.skin_id(appearance, prefers_dark=False), "midnight")
        self.assertEqual(look.skin_id({"skin": ""}, prefers_dark=True), "glass")


class DriverStateTest(unittest.TestCase):
    def test_menu_titles_are_remembered(self):
        current = look.new_state()
        look.apply_overlay_state(current, (True, "Zoom", ["Zoom", "Volume"], ["", "x"], 0, 0.0, "", False, False, True))
        look.apply_overlay_state(current, (True, "Volume", ["", ""], ["", ""], 30, 0.0, "%", False, False, True))
        self.assertEqual(current["menuTitles"], ["Zoom", "Volume"])
        self.assertEqual(current["menuIcons"], ["", "x"])
        self.assertTrue(look.is_selected_mode(current))

    def test_legacy_driver_touches_while_enabled(self):
        current = look.new_state()
        look.apply_overlay_state(current, (True, "", [], [], 0, 0.0, "", False, False))
        self.assertTrue(current["touching"])

    def test_details_match_the_extension(self):
        text = EXTENSION_JS.read_text()
        block = re.search(r"this\._details = \{(.*?)\n        \};", text, re.S).group(1)
        self.assertEqual(re.findall(r"^\s*(\w+):", block, re.M), list(look.new_details()))

    def test_details_merge_and_ignore_garbage(self):
        details = look.new_details()
        look.merge_details(details, '{"profile": "Krita", "pointer": 90}')
        look.merge_details(details, "not json")
        look.merge_details(details, "[1, 2]")
        self.assertEqual(details["profile"], "Krita")
        self.assertEqual(details["pointer"], 90)
        self.assertEqual(details["mode"], "multi")

    def test_content_key_covers_the_icons(self):
        # The layer-shell dial paints them into the content layer.
        appearance, skin = look.load_appearance({}), {}
        keys = {look.content_key(look.make_view({**look.new_state(), **state}, {**look.new_details(), **details},
                                                appearance, skin))
                for state, details in [({}, {}), ({"icons": ["a"]}, {}), ({"menuIcons": ["a"]}, {}), ({}, {"icon": "a"})]}
        self.assertEqual(len(keys), 4)

    def test_icon_source(self):
        self.assertEqual(look.icon_source("Volume", ""), "audio-volume-high-symbolic")
        self.assertEqual(look.icon_source("Volume", "my-icon"), "my-icon")
        self.assertEqual(look.icon_source("Volume", "/nonexistent/icon.svg"), "audio-volume-high-symbolic")
        self.assertEqual(look.icon_source("Volume", str(DIAL_JS)), str(DIAL_JS))


if __name__ == "__main__":
    unittest.main()
