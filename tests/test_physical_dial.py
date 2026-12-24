"""The physical ASUS Dial: finding its hidraw node, its reports, tap and hold."""

import ast
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import physical_dial  # noqa: E402

STUDIOBOOK = "ProArt StudioBook H5600QM_H5600QM"


def fake_hidraw(sysfs, node, uevent):
    os.makedirs(os.path.join(sysfs, node, "device"))
    with open(os.path.join(sysfs, node, "device", "uevent"), "w", encoding="utf-8") as file:
        file.write(uevent)


class FindTest(unittest.TestCase):
    def test_finds_the_knob_by_name_whatever_its_number(self):
        with tempfile.TemporaryDirectory() as sysfs:
            fake_hidraw(sysfs, "hidraw0", "DRIVER=hid-multitouch\nHID_ID=0018:000004F3:000031AF\nHID_NAME=ASUE1900:00 04F3:31AF\n")
            fake_hidraw(sysfs, "hidraw3", "DRIVER=hid-generic\nHID_ID=0018:00000B05:00000220\nHID_NAME=ASUS2020:00 0B05:0220\n")
            self.assertEqual(physical_dial.find_hidraw(sysfs, STUDIOBOOK), "/dev/hidraw3")
            self.assertEqual(physical_dial.hidraw_nodes(sysfs)[0][1], "ASUE1900:00 04F3:31AF")

    def test_finds_the_knob_by_id_when_named_otherwise(self):
        with tempfile.TemporaryDirectory() as sysfs:
            fake_hidraw(sysfs, "hidraw1", "HID_ID=0018:00000B05:00000220\nHID_NAME=Other\n")
            self.assertEqual(physical_dial.find_hidraw(sysfs, STUDIOBOOK), "/dev/hidraw1")

    def test_a_dialpad_laptop_with_the_same_device_has_no_knob(self):
        # Seen on the PX13: taking it for a knob would switch its DialPad off.
        with tempfile.TemporaryDirectory() as sysfs:
            fake_hidraw(sysfs, "hidraw5", "HID_ID=0018:00000B05:00000220\nHID_NAME=ASUS2020:00 0B05:0220\n")
            self.assertIsNone(physical_dial.find_hidraw(sysfs, "ProArt PX13 HN7306WV_HN7306WV"))
            self.assertEqual(physical_dial.find_hidraw(sysfs, "ProArt Studiobook H7604JI_H7604JI"), "/dev/hidraw5")

    def test_no_knob(self):
        with tempfile.TemporaryDirectory() as sysfs:
            fake_hidraw(sysfs, "hidraw0", "HID_NAME=ASUE1900:00 04F3:31AF\n")
            self.assertIsNone(physical_dial.find_hidraw(sysfs, STUDIOBOOK))


class ReportTest(unittest.TestCase):
    def test_reports(self):
        self.assertEqual(physical_dial.parse_report(bytes([1, 0, 0x01, 0])), (1, False))
        self.assertEqual(physical_dial.parse_report(bytes([1, 0, 0xff, 0])), (-1, False))
        self.assertEqual(physical_dial.parse_report(bytes([1, 0, 0xfe, 0])), (-2, False))
        self.assertEqual(physical_dial.parse_report(bytes([1, 1, 0, 0])), (0, True))
        self.assertIsNone(physical_dial.parse_report(bytes([1, 0, 1])))

    def test_h5600_reports(self):
        # From the H5600 in sinu0/asus-turnpad#5: the rotation fills bytes 2-3 (ff ff = -1)
        self.assertEqual(physical_dial.parse_report(bytes.fromhex("01000100")), (1, False))
        self.assertEqual(physical_dial.parse_report(bytes.fromhex("0100ffff")), (-1, False))
        self.assertEqual(physical_dial.parse_report(bytes.fromhex("01010000")), (0, True))
        self.assertEqual(physical_dial.parse_report(bytes.fromhex("01000000")), (0, False))


class ButtonTest(unittest.TestCase):
    def test_short_press_is_a_tap(self):
        button = physical_dial.DialButton()
        self.assertIsNone(button.update(True, 0.0))
        self.assertIsNone(button.poll(0.2, 0.5))
        self.assertEqual(button.update(False, 0.3), "tap")
        self.assertIsNone(button.update(False, 0.4))

    def test_holding_fires_once_and_is_no_tap(self):
        button = physical_dial.DialButton()
        button.update(True, 0.0)
        self.assertEqual(button.poll(0.5, 0.5), "hold")
        self.assertIsNone(button.poll(0.9, 0.5))
        self.assertIsNone(button.update(False, 1.0))


class ListenerTest(unittest.TestCase):
    """listen_physical_dial_events() of dialpad.py with a scripted device: each
    pass of the loop takes one step (bytes = a report, an OSError, None = nothing)
    and 0.05 s."""

    def run_loop(self, steps, find=lambda: "/dev/hidraw1", opens=None, pending=lambda: False, room=lambda: True):
        with open(os.path.join(ROOT, "dialpad.py"), encoding="utf-8") as source:
            tree = ast.parse(source.read())
        nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "listen_physical_dial_events"]
        steps = list(steps)
        log, clock, closed, opened = [], [100.0], [], []
        opens = list(opens or [])

        def select(read, _write, _error, timeout):
            clock[0] += timeout
            if not steps:
                driver["stop_threads"] = True
            elif read and steps[0] is not None:
                return read, [], []
            else:
                steps.pop(0)
            return [], [], []

        def read(_fd, _size):
            step = steps.pop(0)
            if isinstance(step, OSError):
                raise step
            return step

        def open_node(path, _flags):
            problem = opens.pop(0) if opens else None
            if problem:
                raise problem
            opened.append((path, clock[0]))
            return 9

        def note(text, *args):
            log.append(text % args)

        done = []
        driver = {
            "physical_dial": SimpleNamespace(
                DialButton=physical_dial.DialButton, parse_report=physical_dial.parse_report,
                REPORT_SIZE=physical_dial.REPORT_SIZE, find_hidraw=find),
            "os": SimpleNamespace(open=open_node, read=read, close=closed.append, O_RDONLY=0, O_NONBLOCK=0),
            "select": SimpleNamespace(select=select), "time": lambda: clock[0],
            "log": SimpleNamespace(info=lambda *_args: None, error=note),
            "stop_threads": False, "center_hold_time": 0.5, "INPUT_POLL_SECONDS": 0.05,
            "action_queue": SimpleNamespace(empty=room), "enqueue_action": lambda job: job(),
            "driver_updates_pending": pending,
            "process_pending_driver_updates": lambda: done.append("updates"),
            "physical_dial_event": lambda *args: done.append(args),
            "physical_dial_rested": lambda: done.append("rested"),
        }
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "dialpad.py", "exec"), driver)
        driver["listen_physical_dial_events"]()
        self.assertEqual(len(closed), len(opened))
        return done, opened, log

    def test_a_lost_knob_is_found_again_under_its_new_number(self):
        nodes = ["/dev/hidraw1", None, "/dev/hidraw4"]
        done, opened, log = self.run_loop(
            [bytes([1, 1, 0, 0]), OSError(19, "No such device")] + [None] * 100 + [bytes([1, 0, 1, 0])],
            find=lambda: nodes.pop(0))
        self.assertEqual([path for path, _when in opened], ["/dev/hidraw1", "/dev/hidraw4"])
        self.assertGreaterEqual(opened[1][1] - opened[0][1], 4)
        # The press of the lost knob is forgotten: neither held nor tapped.
        self.assertEqual([item for item in done if isinstance(item, tuple)], [(0, None, True), (1, None, False)])
        self.assertEqual(len(log), 1)

    def test_a_node_without_permission_is_tried_again_and_logged_once(self):
        denied = [PermissionError(13, "Permission denied", "/dev/hidraw1") for _ in range(3)]
        done, opened, log = self.run_loop([None] * 130 + [bytes([1, 0, 1, 0])], opens=denied)
        self.assertEqual((len(opened), len(log)), (1, 1))
        self.assertIn((1, None, False), done)

    def test_updates_apply_while_the_knob_rests_but_not_while_it_is_pressed(self):
        waiting = [True, True]
        done, _opened, _log = self.run_loop([None] * 2, pending=lambda: bool(waiting) and waiting.pop())
        self.assertEqual(done, ["updates"] * 2)
        done, _opened, _log = self.run_loop([bytes([1, 1, 0, 0])] + [None] * 3, pending=lambda: True)
        self.assertEqual(done, [(0, None, True)])

    def test_resting_waits_for_the_actions_before_it(self):
        # A launcher holds the action thread: the overlay still has to hide afterwards.
        ticks = []

        def room():
            ticks.append(1)
            return len(ticks) > 20

        done, _opened, _log = self.run_loop([bytes([1, 0, 1, 0])] + [None] * 30, room=room)
        self.assertEqual(done, [(1, None, False), "rested"])


if __name__ == "__main__":
    unittest.main()
