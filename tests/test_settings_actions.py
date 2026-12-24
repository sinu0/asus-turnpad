"""The settings app's editors do what they say: tests/settings_actions_probe.py saves
actions, picks list entries, removes and undoes in a headless mutter."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import headless


@unittest.skipUnless(headless.AVAILABLE, "needs mutter for a headless display")
class SettingsActionsTest(unittest.TestCase):
    def test_editing(self):
        with tempfile.TemporaryDirectory(prefix="turnpad-actions-") as directory:
            output = Path(directory) / "result.json"
            process = headless.start("settings_actions_probe.py", output, directory=directory, name="actions")
            _stdout, errors = process.communicate(timeout=120)
            if not output.exists():
                self.fail(f"the probe did not finish (a crash?)\n{errors[-2000:]}")
            faults = json.loads(output.read_text())
        for check, fault in faults.items():
            with self.subTest(check):
                self.fail(fault)
        self.assertEqual(headless.complaints(errors), [])


if __name__ == "__main__":
    unittest.main()
