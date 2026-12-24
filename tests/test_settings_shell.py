"""The settings app's window, skins, imports, setup and saving at work (tests/shell_probe.py)."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import headless


@unittest.skipUnless(headless.AVAILABLE, "needs mutter for a headless display")
class SettingsShellTest(unittest.TestCase):
    def test_using_the_app(self):
        with tempfile.TemporaryDirectory(prefix="turnpad-shell-") as home:
            output = Path(home) / "result.json"
            with mock.patch.dict(os.environ, HOME=home):
                process = headless.start("shell_probe.py", output, directory=home, name="shell")
            _stdout, errors = process.communicate(timeout=120)
            self.assertTrue(output.exists(), f"the probe did not finish\n{errors[-3000:]}")
            faults = json.loads(output.read_text()) + headless.complaints(errors)
        self.assertEqual(faults, [], "\n".join(faults))


if __name__ == "__main__":
    unittest.main()
