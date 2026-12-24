"""overlay/frontend.py without a compositor: animations and a driver that goes away."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))


def import_frontend():
    """The module; gtk4-layer-shell is only needed for real windows."""
    import gi
    import gi.repository

    require = gi.require_version
    with mock.patch.object(gi, "require_version",
                           lambda name, version: name == "Gtk4LayerShell" or require(name, version)), \
            mock.patch.object(gi.repository, "Gtk4LayerShell", mock.MagicMock(), create=True):
        from overlay import frontend
    return frontend


try:
    frontend = import_frontend()
except (ImportError, ValueError):
    frontend = None

from overlay import look  # noqa: E402
from overlay.visibility import Visibility  # noqa: E402
from test_overlay_visibility import FakeActor, FakeTimers  # noqa: E402


class FakeLoop:
    """GLib's clock and timers."""

    SOURCE_CONTINUE, SOURCE_REMOVE = True, False

    def __init__(self):
        self.now = 0
        self.steps = []

    def get_monotonic_time(self):
        return self.now

    def timeout_add(self, milliseconds, step):
        self.steps.append((milliseconds, step))
        return len(self.steps)

    def run(self):
        """How many steps the last animation takes."""
        milliseconds, step = self.steps[-1]
        count = 0
        while True:
            self.now += milliseconds * 1000
            count += 1
            if not step():
                return count


@unittest.skipUnless(frontend is not None, "needs GTK 4 and pycairo")
class AnimationTest(unittest.TestCase):
    def setUp(self):
        self.loop = FakeLoop()
        self.settings = {"gtk-enable-animations": True, "gtk-xft-dpi": 96 * 1024}
        gtk = SimpleNamespace(Settings=SimpleNamespace(
            get_default=lambda: SimpleNamespace(get_property=self.settings.get)))
        for name, fake in (("GLib", self.loop), ("Gtk", gtk)):
            patcher = mock.patch.object(frontend, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.dial = frontend.FadingWindow(mock.MagicMock())
        self.list = frontend.GroupList(mock.MagicMock(), mock.MagicMock(), mock.MagicMock(), self.dial)

    def test_the_dial_fades(self):
        self.dial.ease(255, look.FADE_IN_MS, look.ease_out_quad)
        self.assertGreater(self.loop.run(), 5)
        self.assertEqual(self.dial.opacity, 255)

    def test_without_animations_everything_appears_at_once(self):
        self.settings["gtk-enable-animations"] = False
        done = []
        self.dial.ease(255, look.FADE_IN_MS, look.ease_out_quad, lambda: done.append(True))
        self.assertEqual(self.loop.run(), 1)
        self.assertEqual((self.dial.opacity, done), (255, [True]))
        self.list.show_list()
        self.assertEqual(self.loop.run(), 1)
        self.assertEqual(self.list.window.set_opacity.call_args, mock.call(1.0))

    def test_text_size_of_the_desktop(self):
        self.settings["gtk-xft-dpi"] = 120 * 1024
        self.assertEqual(frontend._text_scale(), 1.25)
        self.settings["gtk-xft-dpi"] = -1  # unknown
        self.assertEqual(frontend._text_scale(), 1)


@unittest.skipUnless(frontend is not None, "needs GTK 4 and pycairo")
class DriverGoneTest(unittest.TestCase):
    def test_the_dial_hides(self):
        dial = frontend.DialFrontend()
        actor = FakeActor("dial")
        dial.visibility = Visibility(actor, FakeActor("pill"), FakeTimers(), dial._look, lambda: dial.state, lambda: 1500)
        look.apply_overlay_state(dial.state, (True, "Zoom", ["Zoom"], [""], 0, 0.0, "", False, False, True))
        dial.visibility.update(False, False)
        self.assertEqual(actor.opacity, 255)
        dial._on_driver_gone()
        self.assertEqual(actor.opacity, 0)
        self.assertFalse(dial.state["enabled"])

    def test_switched_off_the_dial_fades_with_its_last_picture(self):
        dial = frontend.DialFrontend()
        dial.visibility = mock.MagicMock()
        dial._look_key = frontend.json.dumps(dial._look())
        dial.layers, dial._update_pill, dial._update_submenu = mock.MagicMock(), mock.MagicMock(), mock.MagicMock()

        def send(enabled):
            values = (enabled, "", ["Zoom"], [""], 0, 0.0, "", False, False, enabled)
            dial._on_overlay_state(None, None, None, None, None, SimpleNamespace(unpack=lambda: values))

        send(True)
        send(False)
        dial._merge_details('{"pointer": -1}')
        self.assertEqual(dial.layers.update.call_count, 1)
        self.assertEqual(dial._update_pill.call_count, 1)
        self.assertEqual(dial.visibility.update.call_args, mock.call(True, True))


if __name__ == "__main__":
    unittest.main()
