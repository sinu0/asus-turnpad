"""The command asus-turnpad."""

import contextlib
import io
import unittest
from unittest import mock

from gi.repository import GLib

import dialpad_dbus
import turnpad_command


class TurnpadCommandTest(unittest.TestCase):
    def run_command(self, *arguments, answer=None):
        with mock.patch.object(turnpad_command, "call_driver", side_effect=[answer]) as call, \
                contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            status = turnpad_command.main(list(arguments))
        return status, out.getvalue(), err.getvalue(), call.mock_calls

    def test_toggle(self):
        self.assertEqual(self.run_command("toggle", answer=True), (0, "", "", [mock.call("Toggle")]))
        self.assertEqual(self.run_command("toggle", answer=False)[0], 1)

    def test_status(self):
        status, out, _, calls = self.run_command("status", answer={"mode": "multi", "enabled": True})
        self.assertEqual((status, out, calls), (0, "enabled: True\nmode: multi\n", [mock.call("GetStatus")]))

    def test_the_driver_does_not_run(self):
        status, out, err, _ = self.run_command("status", answer=GLib.Error("no such name"))
        self.assertEqual((status, out), (1, ""))
        self.assertIn("systemctl --user status asus-turnpad", err)

    def test_arguments(self):
        for arguments, expected in ((("--help",), 0), ((), 2), (("nonsense",), 2), (("toggle", "twice"), 2)):
            with self.subTest(arguments=arguments):
                status, out, err, calls = self.run_command(*arguments)
                self.assertEqual((status, calls), (expected, []))
                self.assertIn("asus-turnpad toggle", err if expected else out)

    def test_the_driver_has_the_methods(self):
        for method in turnpad_command.METHODS.values():
            self.assertIsNotNone(dialpad_dbus.INTERFACE_INFO.lookup_method(method), method)


if __name__ == "__main__":
    unittest.main()
