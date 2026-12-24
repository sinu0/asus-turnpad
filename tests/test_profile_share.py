import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.presets import profile_for_pack, pack_for_app  # noqa: E402
from config.profile_share import (  # noqa: E402
    ProfileTextError, ai_prompt, character_keys, named_by_character, profile_json, profiles_from_text, profiles_json,
)
from config.schema import MacroStep, Profile, Segment, StepType, _encoder, shell_commands  # noqa: E402

# An assistant's answer to ai_prompt() for "Files (Nautilus): zoom, back/forward
# history, tabs, show hidden files and a terminal launcher", with the prose,
# code fence and short key names assistants tend to add.
ASSISTANT_ANSWER = """Here is a profile for GNOME Files:

```json
{
  "name": "Files",
  "app_id": "org.gnome.Nautilus.desktop",
  "mode": "multi",
  "sensitivity": 1.0,
  "scroll_speed": 1.0,
  "remember_last": true,
  "segments": [
    {
      "title": "Zoom",
      "color": "#e7b98d",
      "treshold": 30,
      "macro_cw": [{"type": "keystroke", "keys": ["KEY_LEFTCTRL", "KEY_EQUAL"], "title": "Larger icons"}],
      "macro_ccw": [{"type": "keystroke", "keys": ["KEY_LEFTCTRL", "KEY_MINUS"], "title": "Smaller icons"}],
      "macro_center": [{"type": "keystroke", "keys": ["Ctrl", "0"], "title": "Normal size"}]
    },
    {
      "title": "History",
      "icon_url": "go-previous-symbolic",
      "macro_cw": [{"type": "keystroke", "keys": ["KEY_LEFTALT", "KEY_RIGHT"], "title": "Forward"}],
      "macro_ccw": [{"type": "keystroke", "keys": ["KEY_LEFTALT", "KEY_LEFT"], "title": "Back"}],
      "macro_center": [{"type": "keystroke", "keys": ["KEY_LEFTALT", "KEY_UP"], "title": "Parent folder"}]
    },
    {
      "title": "Tabs",
      "macro_cw": [{"type": "keystroke", "keys": ["KEY_LEFTCTRL", "KEY_PAGEDOWN"], "title": "Next tab"}],
      "macro_ccw": [{"type": "keystroke", "keys": ["KEY_LEFTCTRL", "KEY_PAGEUP"], "title": "Previous tab"}],
      "macro_center": [{"type": "keystroke", "keys": ["KEY_LEFTCTRL", "KEY_T"], "title": "New tab"}]
    },
    {
      "title": "Scroll",
      "macro_cw": [{"type": "scroll", "direction": "clockwise", "value": 120}],
      "macro_ccw": [{"type": "scroll", "direction": "counterclockwise", "value": 120}]
    },
    {
      "title": "Hidden files",
      "icon_url": "view-reveal-symbolic",
      "macro_cw": [],
      "macro_ccw": [],
      "macro_center": [{"type": "keystroke", "keys": ["KEY_LEFTCTRL", "KEY_H"], "title": "Show hidden files"}]
    },
    {
      "title": "Terminal",
      "color": "not a colour",
      "macro_cw": [],
      "macro_ccw": [],
      "macro_center": [{"type": "shell", "script": "kgx || gnome-terminal", "title": "Open a terminal"}]
    }
  ]
}
```

Turn Zoom to resize icons; tap the centre to reset."""


class ProfileShareTest(unittest.TestCase):
    def test_prompt_holds_the_format_and_the_profile(self):
        profile = Profile(name="Files", app_id="org.gnome.Nautilus.desktop")
        prompt = ai_prompt(profile)
        self.assertIn('"keystroke"', prompt)
        self.assertTrue(prompt.endswith("My idea: "))
        self.assertEqual(profiles_from_text(prompt)[0].app_id, profile.app_id)

    def test_round_trip_of_a_preset(self):
        profile = profile_for_pack(pack_for_app("org.gimp.GIMP.desktop"))
        (copy,) = profiles_from_text(profile_json(profile))
        self.assertEqual(_encoder(copy), _encoder(profile))

    def test_old_key_codes_travel_as_names(self):
        steps = [MacroStep(StepType.KEYSTROKE, keys=["29", "44"]), MacroStep(StepType.KEYSTROKE, keys=["4"])]
        profile = Profile(name="Old", segments=[Segment(title="Undo", macro_cw=steps)])
        (copy,) = profiles_from_text(profile_json(profile))
        self.assertEqual([step.keys for step in copy.segments[0].macro_cw], [["KEY_LEFTCTRL", "KEY_Z"], ["KEY_3"]])
        self.assertEqual(steps[1].keys, ["4"])

    def test_reads_an_assistant_answer(self):
        (profile,) = profiles_from_text(ASSISTANT_ANSWER)
        self.assertEqual(profile.app_id, "org.gnome.Nautilus.desktop")
        self.assertEqual([segment.title for segment in profile.segments],
                         ["Zoom", "History", "Tabs", "Scroll", "Hidden files", "Terminal"])
        zoom = profile.segments[0]
        self.assertEqual(zoom.treshold, 30)
        # Short key names become the evdev names the driver sends.
        self.assertEqual(zoom.macro_center[0].keys, ["KEY_LEFTCTRL", "KEY_0"])
        self.assertIsNone(profile.segments[5].color)
        self.assertEqual(profile.segments[3].macro_cw[0].type, StepType.SCROLL)
        # The import dialog lists the command before anything runs.
        self.assertEqual(shell_commands([profile]), [("Files", "Terminal", "kgx || gnome-terminal")])

    def test_reads_an_export_file(self):
        profiles = [Profile(name="A"), Profile(name="B", app_id="b.desktop")]
        text = json.dumps({"dialpad_profiles": 1, "profiles": [_encoder(item) for item in profiles]})
        self.assertEqual([profile.name for profile in profiles_from_text(text)], ["A", "B"])

    def test_says_what_the_letters_of_its_keys_are(self):
        steps = [MacroStep(StepType.KEYSTROKE, keys=["KEY_LEFTCTRL", "KEY_Z"])]
        profile = Profile(name="Undo", segments=[Segment(title="Undo", macro_cw=steps)])
        for by_character in (True, False):
            for text in (profile_json(profile, by_character), profiles_json([profile, profile], by_character)):
                self.assertIs(named_by_character(text), by_character)
                self.assertEqual(profiles_from_text(text)[0].segments[0].macro_cw[0].keys, steps[0].keys)
        # An assistant's answer and what was shared before the word existed.
        for text in (ai_prompt(profile), '{"dialpad_profiles": 1, "profiles": []}', "[{}]"):
            self.assertTrue(named_by_character(text))
        self.assertFalse(named_by_character('{"version": 2, "profiles": []}'))
        self.assertEqual(character_keys([profile]), ["KEY_Z"])

    def test_refuses_a_newer_format(self):
        profiles = json.loads(profile_json(Profile(name="A")))
        for newer in ({"dialpad_profiles": 2}, {"version": 99}, {"turnpad_settings": 2}):
            with self.subTest(newer=newer), self.assertRaisesRegex(ProfileTextError, "newer version of Turnpad"):
                profiles_from_text(json.dumps({**profiles, **newer}))

    def test_reads_what_people_and_assistants_write(self):
        text = '{"name": "Cut \\ud83d", "segments": [{"title": "Zoom", "threshold": 45, "macro_cw": ' \
               '[{"type": "keystroke", "keys": ["Ctrl", "+"]}, {"type": "keystroke", "keys": ["+", "Ctrl"]}], ' \
               '"with_modifier": {"Ctrl": {"threshold": 90}}}]}'
        (profile,) = profiles_from_text(text)
        (zoom,) = profile.segments
        self.assertEqual((profile.name, zoom.treshold, zoom.with_modifier["Ctrl"].treshold), ("Cut ?", 45, 90))
        self.assertEqual([step.keys for step in zoom.macro_cw], [["KEY_LEFTCTRL", "KEY_EQUAL"]] * 2)
        self.assertIn('"treshold": 45', profile_json(profile))

    def test_explains_what_is_wrong(self):
        cases = {
            "no json here": "No profile found",
            '{"name": "X"}': "its \"segments\" list is missing",
            '{"segments": [{"macro_cw": []}]}': "has no \"title\"",
            '{"segments": [{"title": "T", "macro_cw": [{"type": "press"}]}]}': "unknown step type",
            '{"segments": [{"title": "T", "macro_cw": [{"type": "keystroke", "keys": ["Hyper", "Q"]}]}]}':
                "unknown key Hyper",
            '{"segments": [{"title": "T", "macro_cw": [{"type": "shell"}]}]}': "needs a \"script\"",
            '{"segments": [{"title": "T", "with_modifier": {"Meta": {}}}]}': "\"with_modifier\" takes",
            '{"segments": [{"title": "T", "with_modifier": {"Ctrl": {"macro_cw": [{"type": "shell"}]}}}]}':
                "needs a \"script\"",
        }
        for text, message in cases.items():
            with self.subTest(text=text):
                with self.assertRaises(ProfileTextError) as caught:
                    profiles_from_text(text)
                self.assertIn(message, str(caught.exception))

    def test_titles_stay_unique_and_single_mode_has_a_function(self):
        text = json.dumps({"name": "P", "mode": "single", "single_function": "Missing",
                           "segments": [{"title": "Zoom"}, {"title": "zoom"}]})
        (profile,) = profiles_from_text(text)
        self.assertEqual([segment.title for segment in profile.segments], ["Zoom", "zoom 2"])
        self.assertEqual(profile.single_function, "Zoom")

    def test_reads_a_group(self):
        text = json.dumps({"name": "Krita", "mode": "single", "segments": [
            {"title": "Brush", "color": "#ffad66", "macro_cw": [{"type": "shell", "script": "dropped"}], "items": [
                {"title": "Size", "treshold": 20,
                 "macro_cw": [{"type": "keystroke", "keys": ["]"]}],
                 "macro_ccw": [{"type": "keystroke", "keys": ["["]}]},
                {"title": "size", "macro_center": [{"type": "shell", "script": "krita --reset"}]},
            ]},
            {"title": "Zoom"},
        ]})
        (profile,) = profiles_from_text(text)
        brush = profile.segments[0]
        self.assertTrue(brush.is_group)
        # A group has no steps of its own; its functions keep theirs.
        self.assertEqual(brush.macro_cw, [])
        self.assertEqual([item.title for item in brush.items], ["Size", "size 2"])
        self.assertEqual(brush.items[0].macro_cw[0].keys, ["KEY_RIGHTBRACE"])
        # The dial is bound to a function, never to a group.
        self.assertEqual(profile.single_function, "Zoom")
        self.assertEqual(shell_commands([profile]), [("Krita", "Brush › size 2", "krita --reset")])
        (copy,) = profiles_from_text(profile_json(profile))
        self.assertEqual(_encoder(copy), _encoder(profile))

    def test_groups_go_one_level_deep(self):
        cases = {
            '{"segments": [{"title": "G", "items": {"title": "A"}}]}': "must be a list",
            '{"segments": [{"title": "G", "items": [{"title": "A", "items": []}]}]}': "one level deep",
            '{"segments": [{"title": "G", "items": [{"macro_cw": []}]}]}': "has no \"title\"",
            '{"segments": [{"title": "G", "items": [{"title": "A", "macro_cw": [{"type": "press"}]}]}]}':
                "unknown step type",
        }
        for text, message in cases.items():
            with self.subTest(text=text):
                with self.assertRaises(ProfileTextError) as caught:
                    profiles_from_text(text)
                self.assertIn(message, str(caught.exception))

    def test_reads_actions_with_a_held_key(self):
        text = json.dumps({"name": "P", "segments": [{
            "title": "Brush",
            "macro_cw": [{"type": "keystroke", "keys": ["KEY_RIGHTBRACE"]}],
            "with_modifier": {"Shift": {"macro_cw": [{"type": "keystroke", "keys": ["Ctrl", "]"]}]}},
        }]})
        (profile,) = profiles_from_text(text)
        variant = profile.segments[0].with_modifier["Shift"]
        self.assertEqual(variant.macro_cw[0].keys, ["KEY_LEFTCTRL", "KEY_RIGHTBRACE"])

    def test_reads_the_rotation_step_of_a_held_key(self):
        for given, kept in ((90, 90), (2, None), ("fine", None)):
            with self.subTest(given=given):
                text = json.dumps({"name": "P", "segments": [{
                    "title": "Zoom", "macro_cw": [{"type": "scroll", "direction": "clockwise", "value": 120}],
                    "with_modifier": {"Ctrl": {"treshold": given}},
                }]})
                (profile,) = profiles_from_text(text)
                held = profile.segments[0].with_modifier.get("Ctrl")
                self.assertEqual(held and held.treshold, kept)

    def test_wrong_types_are_repaired_or_explained(self):
        (profile,) = profiles_from_text('{"name": null, "segments": [{"title": 5, "color": 5, "icon_url": []}]}')
        self.assertEqual((profile.name, profile.segments[0].title), ("Imported profile", "5"))
        self.assertEqual((profile.segments[0].color, profile.segments[0].icon_url), (None, None))
        for function in (
            {"title": ["x"]}, {"title": "A", "macro_cw": 5}, {"title": "A", "macro_cw": [{"type": ["shell"]}]},
            {"title": "A", "macro_center": [{"type": "shell", "script": {"a": 1}}]},
        ):
            with self.subTest(function=function), self.assertRaises(ProfileTextError):
                profiles_from_text(json.dumps({"name": "P", "segments": [function]}))
        with self.assertRaises(ProfileTextError):
            profiles_from_text("[" * 20000)

    def test_format_describes_held_keys(self):
        self.assertIn('"with_modifier"', ai_prompt(Profile(name="P")))


if __name__ == "__main__":
    unittest.main()
