"""Which profile the focused application gets: from its id, its window class or its program."""

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from config.presets import volume  # noqa: E402
from config.schema import DialPadConfig, Profile, ProfileContext  # noqa: E402
from desktop.active_window import WindowInfo  # noqa: E402
from driver import publish, remote, updates, window  # noqa: E402
from driver.state import state  # noqa: E402
from tests.driver_case import DialCase, set_state  # noqa: E402

FIREFOX = WindowInfo("firefox", "/usr/lib/firefox/firefox", "GIMP - Tutorials — Mozilla Firefox")
CHROME = WindowInfo("Google-chrome", "/opt/google/chrome/chrome", "Inbox - Google Chrome")


class FocusedProfileCase(DialCase):
    def setUp(self):
        super().setUp()
        self.replace(publish, publish_driver_state=lambda: None)

    def load_profiles(self, *app_ids):
        self.load_dial(DialPadConfig(profiles=[
            Profile(name=app_id or "Default", app_id=app_id, segments=[volume()]) for app_id in ("", *app_ids)
        ]))

    def poll(self, info):
        """One answer of the desktop, applied by the input loop. The profile it gives."""
        def sleep(_seconds):
            state.stop_threads = True

        set_state(stop_threads=False)
        self.replace_everywhere(sleep=sleep)
        self.replace(window, get_active_window=lambda: info)
        window.check_window()
        updates.process_pending_driver_updates()
        return state.app_name


class PolledWindowTest(FocusedProfileCase):
    def test_a_word_in_the_title_selects_no_profile(self):
        self.load_profiles("org.gimp.GIMP.desktop", "org.blender.Blender.desktop")
        self.assertEqual(self.poll(FIREFOX), "none")
        self.assertEqual(state.window_title, FIREFOX.title)  # for the contexts
        self.assertEqual(self.poll(WindowInfo("foot", "/usr/bin/foot", "~/blender/scripts: vim")), "none")
        self.assertEqual(self.poll(WindowInfo(title="GIMP")), "none")

    def test_the_id_selects_the_profile_whatever_the_program_is_called(self):
        self.load_profiles("google-chrome.desktop", "com.obsproject.Studio.desktop", "libreoffice-writer.desktop",
                           "org.gnome.Meld.desktop")
        for info, profile_id in (
            (CHROME, "google-chrome.desktop"),
            (WindowInfo("com.obsproject.Studio", "/usr/bin/obs"), "com.obsproject.Studio.desktop"),
            (WindowInfo("libreoffice-writer", "/usr/lib/libreoffice/program/soffice.bin"), "libreoffice-writer.desktop"),
            (WindowInfo("org.gnome.Meld", "/usr/bin/python3.14", "a : b"), "org.gnome.Meld.desktop"),
        ):
            with self.subTest(info=info):
                self.assertEqual(self.poll(info), profile_id)

    def test_the_program_counts_where_the_id_selects_nothing(self):
        # The desktop id of VS Code from the AUR; its windows are called "code".
        self.load_profiles("visual-studio-code.desktop")
        code = WindowInfo("Code", "/opt/visual-studio-code/code")
        self.assertEqual(self.poll(code), "visual-studio-code.desktop")
        # A layout file names paths.
        state.app_shortcuts = {"none": {}, "/usr/share/code/code": {}}
        self.assertEqual(window.polled_application(WindowInfo("code", "/usr/share/code/code")), "/usr/share/code/code")
        # An application without a profile keeps its id, and one without an id its program.
        self.assertEqual(self.poll(CHROME), "none")
        self.assertEqual(state.window_binary, "Google-chrome")
        self.assertEqual(window.polled_application(WindowInfo(None, "/usr/bin/kate")), "/usr/bin/kate")
        self.assertIsNone(window.polled_application(WindowInfo()))


class MatchTest(FocusedProfileCase):
    def test_the_exact_id_wins_over_an_earlier_partial_match(self):
        self.load_profiles("firefox.desktop", "firefox-developer-edition.desktop", "org.kicad.kicad.desktop",
                           "org.kicad.pcbnew.desktop")
        for window_id, profile_id in (
            ("firefox-developer-edition.desktop", "firefox-developer-edition.desktop"),
            ("firefox-developer-edition", "firefox-developer-edition.desktop"),
            ("org.kicad.pcbnew.desktop", "org.kicad.pcbnew.desktop"),
            ("Firefox", "firefox.desktop"),
            ("/usr/lib/firefox/firefox", "firefox.desktop"),
            ("org.gnome.Nautilus", "none"),
            (None, "none"),
        ):
            with self.subTest(window_id=window_id):
                self.assertEqual(window.profile_for_window(window_id), profile_id)


    def test_a_profile_matches_at_the_start_of_a_word(self):
        self.load_profiles("code.desktop", "com.obsproject.Studio.desktop")
        for window_id, profile_id in (
            ("org.gnome.Decoder.desktop", "none"),
            ("visual-studio-code", "code.desktop"),
            ("obs", "com.obsproject.Studio.desktop"),
            ("obsidian", "none"),
        ):
            with self.subTest(window_id=window_id):
                self.assertEqual(window.profile_for_window(window_id), profile_id)


class PushedWindowTest(FocusedProfileCase):
    def test_the_poll_does_not_replace_what_the_desktop_pushes(self):
        # GNOME on X11: the extension pushes desktop ids, the poll finds the program.
        self.load_profiles("google-chrome.desktop")
        chrome = WindowInfo(None, "/opt/google/chrome/chrome", "Inbox")
        for push in (lambda: remote.on_dbus_active_application("google-chrome.desktop"),
                     lambda: remote.on_dbus_active_window("google-chrome.desktop", "Inbox")):
            state.focus_pushed = False
            self.assertEqual(self.poll(chrome), "none")
            push()
            self.assertEqual(self.poll(chrome), "google-chrome.desktop")
            self.assertEqual(self.poll(chrome), "google-chrome.desktop")

    def test_the_polled_title_selects_the_context_of_an_application_pushed_without_one(self):
        self.load_dial(DialPadConfig(profiles=[
            Profile(name="Default", segments=[volume()]),
            Profile(name="Browser", app_id="google-chrome.desktop", segments=[volume()],
                    contexts=[ProfileContext(name="Mail", title="inbox")]),
        ]))
        chrome = WindowInfo("Google-chrome", None, "News")
        remote.on_dbus_active_application("google-chrome.desktop")
        self.poll(chrome)
        self.assertEqual(state.context_name, "")
        self.poll(chrome._replace(title="Inbox"))
        self.assertEqual((state.app_name, state.context_name), ("google-chrome.desktop", "Mail"))
        remote.on_dbus_active_window("google-chrome.desktop", "News")
        self.poll(chrome._replace(title="Inbox"))
        self.assertEqual(state.context_name, "")


class AccessibilityTest(FocusedProfileCase):
    def test_the_events_put_no_sleeping_callback_into_the_main_loop(self):
        calls = []

        class Registry:
            registerEventListener = staticmethod(lambda *_args: None)
            start = staticmethod(lambda **options: calls.append(options))

        # pyatspi is optional: the name may not be there.
        with mock.patch.object(window, "pyatspi", type("pyatspi", (), {"Registry": Registry}), create=True):
            window.check_window_pyatspi()
        self.assertEqual(calls, [{"gil": False}])


if __name__ == "__main__":
    unittest.main()
