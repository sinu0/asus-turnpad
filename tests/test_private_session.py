"""Nothing of a private session is left when it, or the program that started it, is cut short."""

import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import private_session

START = "import sys, time; sys.path.insert(0, 'tools'); import private_session\n" \
        "s = private_session.PrivateSession(['sleep', '60'], '800x600'); time.sleep(60)"


def processes(mark):
    """The process ids with MARK=mark in their environment."""
    found = []
    for entry in Path("/proc").glob("[0-9]*"):
        try:
            if f"TURNPAD_MARK={mark}".encode() in (entry / "environ").read_bytes().split(b"\0"):
                found.append(int(entry.name))
        except OSError:
            pass  # another user's, or gone
    return found


@unittest.skipUnless(private_session.AVAILABLE, "needs mutter for a headless display")
class CutShortTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.mark = f"{os.getpid()}-{self.id()}"
        # A killed program leaves its folder behind: here that is this one.
        environment = mock.patch.dict(os.environ, TURNPAD_MARK=self.mark, TMPDIR=directory.name)
        environment.start()
        self.addCleanup(environment.stop)

    def wait_until(self, ready, seconds=15):
        end = time.monotonic() + seconds
        while not ready() and time.monotonic() < end:
            time.sleep(0.05)
        self.assertTrue(ready())

    def test_after_a_timeout(self):
        session = private_session.PrivateSession(["sleep", "60"], "800x600")
        with self.assertRaises(subprocess.TimeoutExpired):
            session.finish(timeout=1)
        self.assertEqual(processes(self.mark), [])

    def test_after_the_program_was_killed(self):
        program = subprocess.Popen([sys.executable, "-c", START], cwd=ROOT)
        # dbus-run-session, its bus, mutter and sleep, besides the program and the guard.
        self.wait_until(lambda: len(processes(self.mark)) >= 6)
        program.send_signal(signal.SIGKILL)
        program.wait()
        self.wait_until(lambda: not processes(self.mark))


if __name__ == "__main__":
    unittest.main()
