"""The settings app keeps its layout on monitors from 1080p to 4K.

tests/layout_probe.py opens the app (demo configuration, nothing saved) in a
headless mutter, so no window shows up, and reports widgets that reach past
the window at the sizes those monitors give it. Every size runs in its own
mutter at the same time.
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import headless


def probe_sizes():
    # The probe imports GTK; read the sizes without starting it.
    namespace = {}
    source = (ROOT / "tests" / "layout_probe.py").read_text()
    start = source.index("SIZES = {")
    exec(source[start:source.index("}", start) + 1], namespace)
    return list(namespace["SIZES"])


@unittest.skipUnless(headless.AVAILABLE, "needs mutter for a headless display")
class SettingsLayoutTest(unittest.TestCase):
    def test_nothing_reaches_past_the_window(self):
        with tempfile.TemporaryDirectory(prefix="turnpad-layout-", ignore_cleanup_errors=True) as directory:
            runs = []
            for number, size in enumerate(probe_sizes()):
                output = Path(directory) / f"{number}.json"
                process = headless.start("layout_probe.py", output, size, directory=directory, name=f"layout-{number}")
                runs.append((size, output, process))
            faults = []
            for size, output, process in runs:
                _stdout, errors = process.communicate(timeout=120)
                if not output.exists():
                    self.fail(f"{size}: the probe did not finish\n{errors[-2000:]}")
                faults += json.loads(output.read_text())
                faults += [f"{size}: {line}" for line in headless.complaints(errors)]
        self.assertEqual(faults, [], "\n".join(faults))


if __name__ == "__main__":
    unittest.main()
