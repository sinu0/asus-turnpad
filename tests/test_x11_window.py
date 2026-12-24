"""dialpad_ui.py, the dial's window on X11, painted without a screen."""

import json
import math
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    with mock.patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen"}):
        import dialpad_ui
        from PySide6.QtWidgets import QApplication

        application = QApplication.instance() or QApplication([])
except ImportError:
    dialpad_ui = None


@unittest.skipUnless(dialpad_ui is not None, "needs PySide6")
class X11WindowTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="turnpad-x11-")
        self.addCleanup(temporary.cleanup)
        self.path = os.path.join(temporary.name, "dial.sock")
        patcher = mock.patch.object(dialpad_ui, "SOCKET_PATH", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.window = dialpad_ui.FloatingWindow()
        self.window.timer.stop()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.sock.close)
        self.driver = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.driver.setblocking(False)
        self.addCleanup(self.driver.close)

    def send(self, **message):
        self.driver.sendto((json.dumps(message) + "\n").encode(), self.path)

    def lit(self, titles, title):
        """The middle of the lit part of the ring, in degrees clockwise from the top, and its size."""
        self.send(enabled=True, title=title, titles=titles, icons=["" for _ in titles])
        self.window.read_socket()
        image = self.window.grab().toImage()
        x, y, radius = self.window.width() / 2, 50 + (self.window.height() - 90) / 2, 75
        lit = [angle for angle in range(360) if image.pixelColor(
            round(x + radius * math.sin(math.radians(angle))), round(y - radius * math.cos(math.radians(angle))),
        ).name() == dialpad_ui.COLOR_PROGRESS.name()]
        return (min(lit) + max(lit)) / 2, len(lit)

    def test_the_chosen_sector_lights_up(self):
        for count in (4, 6, 8):
            titles = [f"F{number}" for number in range(count)]
            slice_angle = 360 / count
            for index in (0, 1, count - 1):
                with self.subTest(count=count, index=index):
                    middle, size = self.lit(titles, titles[index])
                    self.assertAlmostEqual(middle, (index + 0.5) * slice_angle, delta=3)
                    self.assertAlmostEqual(size, slice_angle, delta=12)

    def test_an_icon_sits_in_its_sector(self):
        icon = os.path.join(os.path.dirname(self.path), "icon.svg")
        Path(icon).write_text('<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"><rect width="9" height="9"/></svg>')
        self.send(enabled=True, title="Menu", titles=list("ABCDEF"), icons=["", icon, "", "", "", ""])
        self.window.read_socket()
        image = self.window.grab().toImage()
        points = [(x, y) for x in range(image.width()) for y in range(image.height())
                  if image.pixelColor(x, y).name() == dialpad_ui.COLOR_CENTER_FONT and y > 50]
        points = [(x - self.window.width() / 2, y - 50 - (self.window.height() - 90) / 2) for x, y in points]
        points = [(x, y) for x, y in points if 60 < math.hypot(x, y) < 85]
        middle = [sum(values) / len(points) for values in zip(*points)]
        self.assertAlmostEqual(math.degrees(math.atan2(middle[0], -middle[1])), 90, delta=5)

    def test_it_keeps_up_with_fast_turning(self):
        for value in range(9):  # the kernel queues about ten
            self.send(title="Volume", value=value, unit="%")
        self.window.read_socket()
        self.assertEqual(self.window.value, 8)

    def test_a_long_menu_arrives_whole(self):
        titles = [f"A function with a long name {number}" * 4 for number in range(16)]
        self.send(title="Menu", titles=titles)
        self.window.read_socket()
        self.assertEqual(self.window.titles, titles)

    def test_it_listens_again_when_its_socket_was_removed(self):
        os.unlink(self.path)
        self.window.read_socket()
        self.send(title="Zoom")
        self.window.read_socket()
        self.assertEqual(self.window.title, "Zoom")

    def test_it_shows_while_touched_and_a_moment_longer(self):
        def state(**message):
            self.send(**message)
            self.window.read_socket()
            return self.window.isVisible(), self.window.idle.isActive()

        self.assertEqual(state(enabled=True), (True, True))
        self.window.idle.timeout.emit()
        self.assertEqual(state(touching=False), (False, True))
        self.assertEqual(state(touching=True), (True, False))
        self.assertEqual(state(title="Zoom"), (True, False))
        self.assertEqual(state(touching=False), (True, True))
        self.assertFalse(state(enabled=False)[0])

    def test_it_hides_when_the_driver_goes(self):
        self.send(enabled=True, touching=True)
        self.window.read_socket()
        self.assertTrue(self.window.isVisible())
        self.window.driver_gone()
        self.assertFalse(self.window.isVisible())
        # The next driver starts without a touch.
        self.send(enabled=True)
        self.window.read_socket()
        self.assertTrue(self.window.idle.isActive())

    def test_clicks_go_through_it(self):
        self.assertTrue(self.window.windowFlags() & dialpad_ui.Qt.WindowTransparentForInput)


if __name__ == "__main__":
    unittest.main()
