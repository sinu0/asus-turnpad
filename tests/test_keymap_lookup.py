"""The driver's Wayland keymap lookup (keysym name → evdev keys) on xkb.py,
against keymaps compiled from layout names (what the driver does without
pywayland), and what happens when a keymap comes late, never or no more.
"""

import os
import signal
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("XKB_LOG_LEVEL", "critical")

import dialpad  # noqa: E402
import xkb  # noqa: E402
from driver import keymap, virtual_device  # noqa: E402
from driver.state import state  # noqa: E402
from tests.driver_case import DriverTestCase, set_state  # noqa: E402

try:
    from xkbcommon import xkb as reference
except ImportError:
    reference = None

KEY_1, KEY_Y, KEY_A, KEY_Z, KEY_LEFTSHIFT = 2, 21, 30, 44, 42
# <LVL3>, the first key with ISO_Level3_Shift (Right Alt comes later)
KEY_LEVEL3 = 84


def lookup(xkb_module, layout, layout_index=None):
    """load_evdev_key_for_wayland(name) for a keymap of these layouts."""
    compiled = xkb_module.Context(no_environment_names=True).keymap_new_from_names(layout=layout).state_new()

    def find(name):
        set_state(keyboard_state=compiled, layout_index=layout_index)
        # EV_KEY.codes[code] is the code itself here
        with mock.patch.multiple(keymap, xkb=xkb_module, EV_KEY=SimpleNamespace(codes=range(1024)),
                                 set_evdev_key_for_char=lambda char, key: None), \
                mock.patch.object(virtual_device, "enable_key", lambda key: None):
            return keymap.load_evdev_key_for_wayland(name, compiled)

    return find


class LateCompositorTest(DriverTestCase):
    def test_the_keymap_follows_once_the_compositor_answers(self):
        answers = [OSError("no compositor"), OSError("no compositor"), None]
        listened = []

        class Display:
            def __init__(self, name):
                self.name = name

            def connect(self):
                answer = answers.pop(0)
                if answer:
                    raise answer

            def disconnect(self):
                pass

        state.display_wayland_var = "wayland-1"
        self.replace_everywhere(sleep=lambda _seconds: None)
        with mock.patch.object(keymap, "Display", Display, create=True):  # not there without pywayland
            self.replace(keymap, load_keymap_listener_wayland=lambda: listened.append(True))
            keymap.wait_for_wayland()
        self.assertEqual((answers, listened), ([], [True]))


class KeymapEventTest(DriverTestCase):
    def test_the_compositors_descriptor_is_closed(self):
        # One arrives with every keymap event; they added up until the driver had none left.
        seen = []
        compiled = SimpleNamespace(state_new=lambda: "state")
        context = SimpleNamespace(keymap_new_from_buffer=lambda data, length: seen.append(data[:length]) or compiled)
        self.replace(keymap, xkb=SimpleNamespace(Context=lambda: context), wl_load_keymap_state=lambda: None)
        fd = os.memfd_create("keymap")
        os.write(fd, b"keymap\0")
        keymap.wl_keyboard_keymap_handler(None, 1, fd, 7)
        self.assertEqual((seen, state.keyboard_state), ([b"keymap"], "state"))
        with self.assertRaises(OSError):
            os.fstat(fd)


class SeatTest(DriverTestCase):
    def test_only_a_seat_with_a_keyboard_is_asked_for_it(self):
        # GNOME's mutter crashes otherwise. A keyboard that is plugged in again is a new one.
        class Seat:
            capability = SimpleNamespace(keyboard=2)

            def __init__(self):
                self.dispatcher, self.keyboards = {}, []

            def get_keyboard(self):
                self.keyboards.append(SimpleNamespace(dispatcher={}))
                return self.keyboards[-1]

        seat = Seat()
        with mock.patch.object(keymap, "WlSeat", Seat, create=True):
            keymap.wl_registry_handler(SimpleNamespace(bind=lambda *_args: seat), 1, "wl_seat", 7)
            counts = []
            for capabilities in (1, 3, 3, 1, 3):
                seat.dispatcher["capabilities"](seat, capabilities)
                counts.append(len(seat.keyboards))
        self.assertEqual(counts, [0, 1, 1, 1, 2])
        self.assertIs(seat.keyboards[-1].dispatcher["keymap"], keymap.wl_keyboard_keymap_handler)


class KeymapLossTest(DriverTestCase):
    def test_a_lost_display_ends_the_driver_through_its_cleanup(self):
        class Display:
            def next_event(self):
                raise ConnectionError("the X server is gone")

        state.display = Display()
        self.addCleanup(signal.signal, signal.SIGUSR1, signal.getsignal(signal.SIGUSR1))
        signal.signal(signal.SIGUSR1, dialpad.stop_on_keymap_loss)
        # What the start code waits for on the main thread ends with the listener.
        with self.assertRaises(SystemExit) as left:
            threading.Thread(target=keymap.load_keymap_listener_x11).start()
            threading.Event().wait(5)
        self.assertEqual(left.exception.code, 1)

        # The clean up closes the display itself: that is no failure.
        state.stop_threads = True
        keymap.load_keymap_listener_x11()

    def test_the_start_does_not_wait_for_a_keymap_for_ever(self):
        clock, loaded = [0.0], []

        def sleep(seconds):
            clock[0] += seconds
            self.assertLess(clock[0], 60)

        self.replace_everywhere(monotonic=lambda: clock[0], sleep=sleep)
        self.replace(keymap, KEYMAP_WAIT_SECONDS=10, load_keymap_from_rule_names=lambda: loaded.append(clock[0]))
        keymap.wait_for_keymap()
        self.assertEqual(len(loaded), 1)
        state.keymap_loaded = True
        keymap.wait_for_keymap()
        self.assertEqual(len(loaded), 1)


class KeymapLookupTest(DriverTestCase):
    def test_us(self):
        key = lookup(xkb, "us")
        self.assertEqual(key("a"), KEY_A)
        self.assertEqual(key("exclam"), [KEY_LEFTSHIFT, KEY_1])
        self.assertIsNone(key("aogonek"))

    def test_polish_altgr(self):
        key = lookup(xkb, "pl")
        self.assertEqual(key("aogonek"), [KEY_LEVEL3, KEY_A])

    def test_gnome_layout_index_picks_the_layout(self):
        self.assertEqual(lookup(xkb, "pl,de", layout_index=0)("y"), KEY_Y)
        self.assertEqual(lookup(xkb, "pl,de", layout_index=1)("y"), KEY_Z)

    @unittest.skipIf(reference is None, "python-xkbcommon is not installed")
    def test_same_keys_as_python_xkbcommon(self):
        names = ["a", "u", "space", "BackSpace", "Return", "exclam", "at", "Shift_L", "Control_L", "Alt_L",
                 "ISO_Level3_Shift", "Meta_L", "aogonek", "zabovedot", "y", "z", "EuroSign"]
        for layout in ("us", "pl", "de", "fr", "pl,us"):
            ours, theirs = lookup(xkb, layout), lookup(reference, layout)
            for name in names:
                with self.subTest(layout=layout, name=name):
                    self.assertEqual(ours(name), theirs(name))


if __name__ == "__main__":
    unittest.main()
