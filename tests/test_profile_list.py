"""The list of profiles: which menu is the default one, removing and importing."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config.legacy_adapter import shortcuts_from_config
from config.schema import Profile, Segment, _default_config
from config_app import profile_list as pl


def profile(name, app_id=None, *titles):
    return Profile(name=name, app_id=app_id, segments=[Segment(title=title) for title in titles])


class DefaultMenuTest(unittest.TestCase):
    def test_owner_is_the_one_the_driver_uses(self):
        empty, default = profile("Empty"), profile("Default", None, "Volume")
        krita = profile("Krita", "krita.desktop", "Brush")
        for profiles, owner in (
            ([krita, default], default), ([empty, default], default), ([empty, krita], krita), ([krita], krita),
        ):
            with self.subTest(names=[item.name for item in profiles]):
                self.assertIs(pl.default_menu_owner(profiles), owner)
                config = _default_config()
                config.profiles = profiles
                menu = shortcuts_from_config(config)["none"]
                self.assertIn(owner.segments[0].title, menu)
        self.assertIsNone(pl.default_menu_owner([empty]))

    def test_texts_name_the_profile_that_takes_over(self):
        empty, default = profile("Empty"), profile("Default", None, "Volume")
        krita = profile("Krita", "krita.desktop", "Brush")
        self.assertIn("“Krita”", pl.removal_text(default, [default, krita]))
        self.assertNotIn("Krita", pl.removal_text(profile("Other", None, "A"), [default, krita]))
        self.assertIn("no menu", pl.removal_text(default, [default]))
        self.assertIn("“Default” is used", pl.summary(empty, [empty, default]))
        self.assertIn("falls back to the default", pl.summary(profile("Empty app", "a.desktop"), [default]))
        self.assertEqual(pl.summary(default, [default]), "Radial menu · 1 function")

    def test_use_as_default_moves_equal_profiles_by_identity(self):
        first, second = profile("Default", None, "A"), profile("Default", None, "A")
        self.assertEqual([id(item) for item in pl.with_default([first, second], second)], [id(second), id(first)])


class ImportTest(unittest.TestCase):
    def setUp(self):
        self.default = profile("Default", None, "Volume")
        # An old configuration can have two for an application; the driver takes the last.
        self.krita = [profile("Krita", "krita.desktop", "Old"), profile("Krita 2", "krita.desktop", "Older")]
        self.local = [self.default, *self.krita]

    def test_replaces_all_profiles_of_the_application(self):
        new, mine = profile("Mine", "krita.desktop", "New"), profile("Mine", None, "Own")
        self.assertEqual(pl.with_imported(self.local, [new, mine]), [self.default, new, mine])
        self.assertEqual(pl.with_imported(self.local, [new, mine], mine), [mine, self.default, new])
        self.assertEqual(self.local, [self.default, *self.krita])

    def test_undo_keeps_what_was_done_since(self):
        new, later = profile("Mine", "krita.desktop", "New"), profile("Later", "later.desktop")
        imported = pl.with_imported(self.local, [new])
        self.assertEqual(pl.without_change(imported, self.local, imported), self.local)
        # One profile added and the default one removed after the import.
        self.assertEqual(pl.without_change([new, later], self.local, imported), [*self.krita, later])
        # A copy of a profile is equal to it, but another one.
        copied = profile("Mine", "krita.desktop", "New")
        self.assertIs(pl.without_change([new, copied], [], [new])[0], copied)

    def test_says_when_letters_mean_another_key(self):
        self.assertEqual((pl.letters_text(True, True), pl.letters_text(False, False)), ("", ""))
        self.assertIn("“Letters follow the keyboard layout” (Behaviour page) is off", pl.letters_text(True, False))
        self.assertIn("by their place", pl.letters_text(False, True))

    def test_says_what_it_replaces(self):
        text = pl.import_text(self.local, [profile("Mine", "krita.desktop", "New", "Zoom"), profile("Fake\n• Default", None)])
        self.assertEqual(text.splitlines(), [
            "• Mine (replaces your “Krita”): New, Zoom", "• Fake ⏎ • Default: no functions"])

    def test_lists_every_command_on_one_line(self):
        commands = [("Handy", f"Launch {number}", f"true {number}") for number in range(40)]
        commands.append(("Handy", "Last", "true\n• Handy › Nice: harmless"))
        lines = [line for line in pl.commands_text(commands).splitlines() if line.startswith("•")]
        self.assertEqual(len(lines), 41)
        self.assertIn("⏎", lines[-1])


if __name__ == "__main__":
    unittest.main()
