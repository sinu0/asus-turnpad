"""Closing the settings app during guided calibration: the driver must stop measuring."""

import importlib
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    # config_app exports main(); this is the module.
    app_main = importlib.import_module("config_app.main")
except (ImportError, ValueError):  # pragma: no cover
    app_main = None


@unittest.skipIf(app_main is None, "needs GTK 4 and Libadwaita")
class CloseTest(unittest.TestCase):
    def close(self, measuring):
        app, calls = app_main.Application(), []
        app._calibration_cancel = SimpleNamespace(get_visible=lambda: measuring)
        app._call_driver = calls.append
        app._session_bus = SimpleNamespace(flush_sync=lambda _cancellable: calls.append("flush"))
        with mock.patch.object(app_main.Adw.Application, "do_shutdown"):
            app.do_shutdown()
        return calls

    def test_a_measurement_is_cancelled_before_the_process_ends(self):
        self.assertEqual(self.close(measuring=True), ["CancelCalibration", "flush"])

    def test_nothing_is_cancelled_otherwise(self):
        self.assertEqual(self.close(measuring=False), ["flush"])


if __name__ == "__main__":
    unittest.main()
