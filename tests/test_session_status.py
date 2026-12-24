"""The state of the on-screen dial in words, from what GNOME Shell and systemd say."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config.identity import OVERLAY_SERVICE
from config_app.session_status import LEGACY_DIAL_SERVICE, dial_state

GNOME = {"XDG_CURRENT_DESKTOP": "ubuntu:GNOME", "XDG_SESSION_TYPE": "wayland"}
KDE = {"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "wayland"}


def shell(**info):
    reply = json.dumps({"type": "a{sv}", "data": [{key: {"type": "x", "data": value} for key, value in info.items()}]})
    return lambda *_command: reply


class DialStateTest(unittest.TestCase):
    def test_gnome_extension(self):
        for run, words in (
            (shell(state=1.0, enabled=True), "Running"),
            (shell(state=2.0, enabled=False), "switched off: switch it on"),
            (shell(state=2.0, enabled=True), "screen is locked"),
            (shell(state=3.0, error="no such file"), "no such file"),
            (shell(state=4.0), "does not support this version"),
            (shell(), "log out and in"),
            (lambda *_command: "", "does not answer"),
        ):
            with self.subTest(words=words):
                self.assertIn(words, dial_state(run, GNOME))

    def test_service_elsewhere(self):
        for output, words in (
            ("LoadState=loaded\nActiveState=active", "Running"),
            ("LoadState=not-found\nActiveState=inactive", "gtk4-layer-shell"),
            ("LoadState=loaded\nActiveState=failed", f"{OVERLAY_SERVICE} is failed"),
            ("", "unknown"),
        ):
            with self.subTest(words=words):
                self.assertIn(words, dial_state(lambda *_command, output=output: output, KDE))
        asked = []
        dial_state(lambda *command: asked.extend(command) or "", {**KDE, "XDG_SESSION_TYPE": "x11"})
        self.assertIn(LEGACY_DIAL_SERVICE, asked)


if __name__ == "__main__":
    unittest.main()
