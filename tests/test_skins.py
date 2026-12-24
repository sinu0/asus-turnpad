import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from config.schema import OverlayConfig, _decoder  # noqa: E402
from config.skins import (  # noqa: E402
    BUILTIN_SKINS_FILE,
    DIR_KEY,
    FALLBACK_SKIN,
    OUTLINE_BOX,
    OUTLINE_POINTS_MAX,
    OUTLINE_RADIUS_MIN,
    PALETTE_KEYS,
    TILE_SIZE_MAX,
    color_to_hex,
    load_skins,
    mirror_index,
    new_skin_id,
    outline_limit,
    parse_color,
    resample_outline,
    resolve_skin,
    save_user_skin,
    without_private_keys,
)

from overlay.look import load_appearance  # noqa: E402

from dial_cases import normal, run_gjs  # noqa: E402

DIAL_JS = ROOT / "gnome" / "extension" / "dial.js"
EXAMPLES = ROOT / "examples" / "skins"


class BuiltinSkinsTest(unittest.TestCase):
    def setUp(self):
        with open(BUILTIN_SKINS_FILE) as handle:
            self.skins = json.load(handle)

    def test_every_builtin_skin_is_complete(self):
        keys = {key for key, _label, _help in PALETTE_KEYS}
        for skin_id, skin in self.skins.items():
            with self.subTest(skin=skin_id):
                self.assertEqual(set(skin["palette"]), keys)
                self.assertIn(skin["menu"], ("bubbles", "segments"))
                self.assertTrue(skin["name"])

    def test_fallback_matches_glass(self):
        self.assertEqual(FALLBACK_SKIN["palette"], self.skins["glass"]["palette"])


class ShapeTest(unittest.TestCase):
    def skins(self, **skin):
        skins = load_skins(Path(tempfile.mkdtemp()))
        skins["test"] = {"base": "glass", DIR_KEY: "/skins", **skin}
        return skins

    def test_shape_and_tiles_resolve_and_clamp(self):
        skin = resolve_skin(self.skins(shape="octagon", tile="hexagon", tileSize=9), "test")
        self.assertEqual((skin["shape"], skin["tile"], skin["tileSize"]), ("octagon", "hexagon", TILE_SIZE_MAX))
        skin = resolve_skin(self.skins(shape="blob", tile=3, tileSize="big"), "test")
        self.assertEqual((skin["shape"], skin["tile"], skin["tileSize"]), ("circle", "circle", 1))

    def test_custom_outline_stays_in_the_dial_square(self):
        skin = resolve_skin(self.skins(shape="custom", outline={"points": [2, 2, 0.1, 2], "smooth": False}), "test")
        self.assertEqual(skin["shape"], "custom")
        self.assertFalse(skin["outline"]["smooth"])
        self.assertEqual(skin["outline"]["points"], [OUTLINE_BOX, OUTLINE_BOX, OUTLINE_RADIUS_MIN, OUTLINE_BOX])
        # A full-size square reaches into the corners.
        self.assertAlmostEqual(outline_limit(1, 8), 1.5)
        # Without a usable outline the dial stays round.
        self.assertEqual(resolve_skin(self.skins(shape="custom", outline={"points": [1, 1]}), "test")["shape"], "circle")

    def test_background_picture_is_a_plain_png_next_to_the_skin(self):
        skin = resolve_skin(self.skins(background={"image": "photo.png", "opacity": 3}), "test")
        self.assertEqual(skin["background"], {"path": "/skins/photo.png", "opacity": 1.0})
        for image in ("../secret.png", "/etc/photo.png", "photo.jpg"):
            with self.subTest(image=image):
                self.assertIsNone(resolve_skin(self.skins(background={"image": image}), "test")["background"])

    def test_null_background_removes_the_base_picture(self):
        skins = self.skins(background=None)
        skins["glass"] = {**skins["glass"], "background": {"image": "a.png"}}
        self.assertIsNone(resolve_skin(skins, "test")["background"])

    def test_outline_helpers(self):
        self.assertEqual(resample_outline([1.0, 0.5], 4), [1.0, 0.75, 0.5, 0.75])
        self.assertEqual(len(resample_outline([1.0] * 6, 99)), 24)
        self.assertEqual([mirror_index(index, 8) for index in range(8)], [0, 7, 6, 5, 4, 3, 2, 1])

    def test_loader_notes_are_not_saved(self):
        self.assertEqual(without_private_keys({"name": "x", DIR_KEY: "/a"}), {"name": "x"})


RESOLVE_SCRIPT = """
import GLib from 'gi://GLib';
import { resolveSkin } from '%s';
const { skins, ids } = JSON.parse(new TextDecoder().decode(GLib.file_get_contents(ARGV[0])[1]));
print(JSON.stringify(ids.map(id => resolveSkin(skins, id))));
"""


def palette_skin(**colours):
    return {"base": "glass", "palette": colours}


def outline_skin(points, **extra):
    return {"base": "glass", "shape": "custom", "outline": {"points": points, **extra}}


def picture_skin(image, **extra):
    return {"base": "glass", "background": {"image": image, **extra}}


# Skins people and assistants could write, right and wrong, by what is odd.
ODD_SKINS = {
    "empty": {},
    "own look, no base": {"menu": "segments", "palette": {"text": "#112233"}},
    "unknown base": {"base": "nowhere", "tile": "hexagon"},
    "base is itself": {"base": "base is itself", "menu": "spiral", "palette": {"text": "pink"}},
    "base goes round": {"base": "comes back", "tile": "square"},
    "comes back": {"base": "base goes round", "shape": "octagon"},
    "base is a list": {"base": ["frost"], "tile": "diamond"},
    "base is a number": {"base": 5},
    "5": {"menu": "segments"},
    **{f"chain {n}": {"base": f"chain {n + 1}", "tileSize": 0.8 + n / 100, "palette": {"rim": [n / 10, 0, 0]}}
       for n in range(10)},
    "text for a palette": {"base": "frost", "palette": "blue"},
    "null palette": {"base": "frost", "palette": None},
    "unknown colour key": palette_skin(glow="#ffffff"),
    "hex colours": palette_skin(text="#11223380", rim="ABCDEF", icon=" #102030 ", muted="#12345", track="#1234567"),
    "other colour types": palette_skin(text=None, rim=True, icon=112233, muted={}, track="", bubble=[]),
    "channel lists": palette_skin(text=[1, 0, 0], rim=[2, -1, 0.5, 0.5], icon=["0.25", 0, 1, "0.5"], muted=[1, 0],
                                  track=[0.1, 0.2, 0.3, 0.4, 0.5]),
    "broken channels": palette_skin(text=["x", 0, 0], rim=[None, 0, 1], icon=[1, 1, 1, None], muted=[1, 1, 1, "half"],
                                    track=[1, 1, 1, 1, "extra"], bubble=[True, False, ""], segment=[[1], [2, 3], 0]),
    "shadow over 1": palette_skin(shadow=7),
    "shadow below 0": palette_skin(shadow=-1),
    "shadow as text": palette_skin(shadow="0.2"),
    "shadow word": palette_skin(shadow="lots"),
    "shadow null": palette_skin(shadow=None),
    "shadow empty": palette_skin(shadow=""),
    "shadow endless": palette_skin(shadow=float("inf")),
    "wrong names": {"base": "classic", "menu": "Segments", "shape": 3, "tile": ["square"]},
    **{f"tile size {size}": {"base": "glass", "tileSize": size} for size in (0, 0.9, 9, "1", None, True, float("inf"))},
    "outline": outline_skin([1, 0.7, 1, 0.7, 1]),
    "sharp outline": outline_skin([1, 1.41] * 4, smooth=False),
    "smooth is 0": outline_skin([1, 1, 1], smooth=0),
    "outline past the limits": outline_skin([9, 0.1, -3, 9, 9, 9, 9]),
    "outline as text": outline_skin(["1", " 0.8 ", "0.9"]),
    "outline with null": outline_skin([None, 1, 1]),
    "outline with a word": outline_skin([1, 1, "one"]),
    "endless outline": outline_skin([1, 1, float("inf")]),
    "two points": outline_skin([1, 1]),
    "most points": outline_skin([0.9] * OUTLINE_POINTS_MAX),
    "too many points": outline_skin([0.9] * (OUTLINE_POINTS_MAX + 1)),
    "outline is a list": {"base": "glass", "shape": "custom", "outline": [1, 1, 1]},
    "broken outline over a good one": {**outline_skin("round"), "base": "outline"},
    "outline of the base": {"base": "outline", "shape": "circle"},
    "picture": picture_skin("photo-1.PNG", opacity=0.4),
    "picture without opacity": picture_skin("photo.png"),
    **{f"picture opacity {opacity}": picture_skin("photo.png", opacity=opacity)
       for opacity in (3, -1, None, "0.5", "", "half", True, float("-inf"))},
    **{f"picture name {name!r}": picture_skin(name)
       for name in ("../up.png", "/etc/a.png", "a.jpg", "a b.png", ".png", "a.png\n", "zdjęcie.png", None, 5, "")},
    "picture is a name": {"base": "glass", "background": "photo.png"},
    "picture kept": {"base": "picture"},
    "picture removed": {"base": "picture", "background": None},
    "broken picture over a good one": {**picture_skin("a.jpg"), "base": "picture"},
}


@unittest.skipUnless(shutil.which("gjs"), "gjs is not installed")
class ResolveTwinsTest(unittest.TestCase):
    """resolveSkin() in dial.js and resolve_skin() make the same of a skin."""

    def test_every_skin_resolves_alike(self):
        skins = {**load_skins(EXAMPLES), **{skin_id: {**skin, DIR_KEY: "/skins"} for skin_id, skin in ODD_SKINS.items()}}
        skins["picture without a directory"] = picture_skin("photo.png")
        ids = [*skins, "missing"]
        script = RESOLVE_SCRIPT % DIAL_JS.as_uri()
        for skin_id, expected in zip(ids, run_gjs(script, {"skins": skins, "ids": ids})):
            with self.subTest(skin=skin_id):
                self.assertEqual(normal(resolve_skin(skins, skin_id)), normal(expected))


class ResolveSkinTest(unittest.TestCase):
    def test_base_fills_missing_colours(self):
        skins = load_skins(Path("/nonexistent"))
        skins["mine"] = {"base": "frost", "menu": "segments", "palette": {"rim": "#ff000080"}}
        resolved = resolve_skin(skins, "mine")
        frost = resolve_skin(skins, "frost")
        self.assertEqual(resolved["menu"], "segments")
        self.assertEqual(resolved["palette"]["text"], frost["palette"]["text"])
        self.assertAlmostEqual(resolved["palette"]["rim"][3], 128 / 255)

    def test_broken_skin_still_paints(self):
        skins = {"bad": {"base": "bad", "menu": "spiral", "palette": {"text": "pink", "shadow": "lots"}}}
        resolved = resolve_skin(skins, "bad")
        self.assertEqual(resolved["menu"], "bubbles")
        self.assertEqual(resolved["palette"]["shadow"], FALLBACK_SKIN["palette"]["shadow"])
        self.assertEqual(len(resolved["palette"]["text"]), 4)

    def test_a_number_without_end_still_paints(self):
        huge = int("9" * 400)
        skin = {"palette": {"text": [huge, 0, 0], "shadow": huge}, "tileSize": huge, "outline": {"points": [huge, -huge] * 6},
                "background": {"image": "a.png", "opacity": huge}, DIR_KEY: "/skins"}
        resolved = resolve_skin({"bad": skin}, "bad")
        self.assertEqual((resolved["tileSize"], resolved["outline"]), (FALLBACK_SKIN["tileSize"], None))
        self.assertEqual(resolved["background"]["opacity"], 1)
        self.assertEqual(load_appearance({"scale": huge, "hide_delay_ms": -huge})["hide_delay_ms"], 0)

    def test_unknown_id_uses_default(self):
        skins = load_skins(Path("/nonexistent"))
        self.assertEqual(resolve_skin(skins, "missing"), resolve_skin(skins, "glass"))

    def test_colour_round_trip(self):
        self.assertEqual(color_to_hex(parse_color("#e7b98d", (0, 0, 0, 1))), "#e7b98d")
        self.assertEqual(color_to_hex(parse_color("#11223380", (0, 0, 0, 1))), "#11223380")
        self.assertEqual(parse_color([1, 0, 0], (0, 0, 0, 1)), (1.0, 0.0, 0.0, 1.0))


class UserSkinsTest(unittest.TestCase):
    def test_user_file_adds_a_skin(self):
        with tempfile.TemporaryDirectory() as directory:
            path = save_user_skin("night-owl", {"name": "Night owl", "base": "midnight"}, Path(directory))
            self.assertEqual(path.name, "night-owl.json")
            skins = load_skins(Path(directory))
            self.assertEqual(skins["night-owl"]["name"], "Night owl")
            self.assertIn("glass", skins)

    def test_damaged_files(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "deep.json").write_text('{"name": ' + "[" * 200000)
            Path(directory, "cut.json").write_text('{"name": "Cut \\ud83d"}')
            skins = load_skins(Path(directory))
        self.assertNotIn("deep", skins)
        self.assertEqual(skins["cut"]["name"], "Cut ?")

    def test_new_id_avoids_clashes(self):
        self.assertEqual(new_skin_id("Dark glass!", {"dark-glass": {}}), "dark-glass-2")
        self.assertEqual(new_skin_id("", {}), "skin")

    def test_overlay_keeps_any_skin_name(self):
        self.assertEqual(_decoder({"skin": "night-owl"}, OverlayConfig).skin, "night-owl")
        self.assertEqual(_decoder({"skin": ""}, OverlayConfig).skin, "glass")
        self.assertEqual(_decoder({}, OverlayConfig).skin, "glass")

    def test_light_skin_defaults(self):
        overlay = _decoder({}, OverlayConfig)
        self.assertEqual(overlay.skin_light, "frost")
        self.assertFalse(overlay.follow_system_style)
        overlay = _decoder({"skin_light": None, "follow_system_style": 1}, OverlayConfig)
        self.assertEqual(overlay.skin_light, "frost")
        self.assertIs(overlay.follow_system_style, True)


class ExampleSkinsTest(unittest.TestCase):
    def test_examples_load_as_written(self):
        skins = load_skins(EXAMPLES)
        examples = sorted(path.stem for path in EXAMPLES.glob("*.json"))
        self.assertTrue(examples)
        for skin_id in examples:
            with self.subTest(skin=skin_id):
                written = json.loads((EXAMPLES / f"{skin_id}.json").read_text())
                resolved = resolve_skin(skins, skin_id)
                if written.get("outline"):
                    # Within the limits, so loading changes nothing.
                    self.assertEqual(resolved["outline"]["points"], written["outline"]["points"])
                if written.get("background"):
                    self.assertTrue(Path(resolved["background"]["path"]).is_file())


if __name__ == "__main__":
    unittest.main()
