"""The driver's Wayland keymap lookup (keysym name → evdev keys) on xkb.py.

``dialpad.py`` opens devices at import time, so the lookup functions are
extracted from its syntax tree, as in test_driver_state.py, and run against
keymaps compiled from layout names (what the driver does without pywayland).
"""

import ast
import mmap
import os
import signal
import sys
import threading
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.environ.setdefault("XKB_LOG_LEVEL", "critical")

from test_driver_reload import driver_functions  # noqa: E402

try:
    import xkb
except OSError:
    xkb = None

try:
    from xkbcommon import xkb as reference
except ImportError:
    reference = None

LOOKUP_FUNCTIONS = {"mod_name_to_specific_keysym_name", "load_evdev_key_for_wayland"}

KEY_1, KEY_Y, KEY_A, KEY_Z, KEY_LEFTSHIFT = 2, 21, 30, 44, 42
# <LVL3>, the first key with ISO_Level3_Shift (Right Alt comes later)
KEY_LEVEL3 = 84


def lookup(xkb_module, layout, layout_index=None):
    """load_evdev_key_for_wayland(name) for a keymap of these layouts."""
    with open(os.path.join(ROOT, "dialpad.py"), encoding="utf-8") as source:
        tree = ast.parse(source.read())
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in LOOKUP_FUNCTIONS]
    keymap = xkb_module.Context(no_environment_names=True).keymap_new_from_names(layout=layout)
    namespace = {
        "xkb": xkb_module,
        "display": None,
        "X11_LIBS_AVAILABLE": False,
        "keyboard_state": keymap.state_new(),
        "gnome_current_layout_index": layout_index,
        # EV_KEY.codes[code] is the code itself here
        "EV_KEY": SimpleNamespace(codes=range(1024)),
        "enable_key": lambda key: None,
        "set_evdev_key_for_char": lambda char, key: None,
    }
    exec(compile(ast.Module(body=functions, type_ignores=[]), "dialpad.py", "exec"), namespace)
    return lambda name: namespace["load_evdev_key_for_wayland"](name, namespace["keyboard_state"])


class LateCompositorTest(unittest.TestCase):
    def test_the_keymap_follows_once_the_compositor_answers(self):
        with open(os.path.join(ROOT, "dialpad.py"), encoding="utf-8") as source:
            tree = ast.parse(source.read())
        nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "wait_for_wayland"]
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

        namespace = {
            "stop_threads": False, "sleep": lambda _seconds: None, "Display": Display, "display_wayland_var": "wayland-1",
            "log": SimpleNamespace(info=lambda *_: None), "load_keymap_listener_wayland": lambda: listened.append(True),
        }
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "dialpad.py", "exec"), namespace)
        namespace["wait_for_wayland"]()
        self.assertEqual((answers, listened), ([], [True]))


class KeymapEventTest(unittest.TestCase):
    def test_the_compositors_descriptor_is_closed(self):
        # One arrives with every keymap event; they added up until the driver had none left.
        with open(os.path.join(ROOT, "dialpad.py"), encoding="utf-8") as source:
            tree = ast.parse(source.read())
        nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "wl_keyboard_keymap_handler"]
        seen = []
        context = SimpleNamespace(keymap_new_from_buffer=lambda data, length: seen.append(data[:length]) or SimpleNamespace(state_new=lambda: "state"))
        namespace = {
            "mmap": mmap, "os": os, "xkb": SimpleNamespace(Context=lambda: context), "wl_load_keymap_state": lambda: None,
        }
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "dialpad.py", "exec"), namespace)
        fd = os.memfd_create("keymap")
        os.write(fd, b"keymap\0")
        namespace["wl_keyboard_keymap_handler"](None, 1, fd, 7)
        self.assertEqual((seen, namespace["keyboard_state"]), ([b"keymap"], "state"))
        with self.assertRaises(OSError):
            os.fstat(fd)


class KeymapLossTest(unittest.TestCase):
    def test_a_lost_display_ends_the_driver_through_its_cleanup(self):
        class Display:
            def next_event(self):
                raise ConnectionError("the X server is gone")

        driver = driver_functions({"load_keymap_listener_x11", "stop_on_keymap_loss"}, {
            "display": Display(), "stop_threads": False, "os": os, "signal": signal, "sys": sys,
        })
        self.addCleanup(signal.signal, signal.SIGUSR1, signal.getsignal(signal.SIGUSR1))
        signal.signal(signal.SIGUSR1, driver["stop_on_keymap_loss"])
        # What the start code waits for on the main thread ends with the listener.
        with self.assertRaises(SystemExit) as left:
            threading.Thread(target=driver["load_keymap_listener_x11"]).start()
            threading.Event().wait(5)
        self.assertEqual(left.exception.code, 1)

        # The clean up closes the display itself: that is no failure.
        driver["stop_threads"] = True
        driver["load_keymap_listener_x11"]()

    def test_the_start_does_not_wait_for_a_keymap_for_ever(self):
        clock, loaded = [0.0], []

        def sleep(seconds):
            clock[0] += seconds
            self.assertLess(clock[0], 60)

        driver_functions({"wait_for_keymap"}, driver := {
            "keymap_loaded": False, "monotonic": lambda: clock[0], "sleep": sleep, "KEYMAP_WAIT_SECONDS": 10,
            "load_keymap_from_rule_names": lambda: loaded.append(clock[0]),
        })
        driver["wait_for_keymap"]()
        self.assertEqual(len(loaded), 1)
        driver["keymap_loaded"] = True
        driver["wait_for_keymap"]()
        self.assertEqual(len(loaded), 1)


@unittest.skipIf(xkb is None, "libxkbcommon is not installed")
class KeymapLookupTest(unittest.TestCase):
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
