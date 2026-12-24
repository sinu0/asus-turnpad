"""Exporting to and importing from a file that has no local path."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    from config_app import files
    from gi.repository import Gio, GLib
except (ImportError, ValueError):  # pragma: no cover
    files = None


class RemoteFile:
    """A file on a server: GIO reads and writes it, get_path() has nothing."""

    def __init__(self, content=b"", error=None):
        self.content, self.error = content, error

    def get_path(self):
        return None

    def load_contents(self, _cancellable):
        if self.error:
            raise self.error
        return True, self.content, "etag"

    def replace_contents(self, content, *_arguments):
        if self.error:
            raise self.error
        self.content = content


@unittest.skipIf(files is None, "needs GTK 4 and Libadwaita")
class FilesTest(unittest.TestCase):
    def setUp(self):
        self.toasts = []
        self.app = SimpleNamespace(_window=None, _toast=self.toasts.append)

    def choose(self, file, action):
        """Run ``action`` with a file dialog that answers with ``file``."""
        dialog = mock.Mock()
        dialog.save_finish.return_value = dialog.open_finish.return_value = file
        answer = lambda *arguments: arguments[-1](dialog, None)
        dialog.save.side_effect = dialog.open.side_effect = answer
        with mock.patch.object(files.Gtk, "FileDialog", return_value=dialog):
            action()

    def test_export(self):
        file = RemoteFile()
        self.choose(file, lambda: files.export_text(self.app, "Export", "a.json", "{“ą”}", "Exported"))
        self.assertEqual((file.content.decode(), self.toasts), ("{“ą”}", ["Exported"]))

    def test_import(self):
        used = []
        self.choose(RemoteFile("ą".encode()), lambda: files.import_text(self.app, "Import", used.append))
        self.assertEqual((used, self.toasts), (["ą"], []))

    def test_failures_say_why(self):
        full = GLib.Error.new_literal(Gio.io_error_quark(), "No space left", Gio.IOErrorEnum.NO_SPACE)
        self.choose(RemoteFile(error=full), lambda: files.export_text(self.app, "Export", "a.json", "{}", "Exported"))
        self.choose(RemoteFile(error=full), lambda: files.import_text(self.app, "Import", self.fail))
        self.choose(RemoteFile(b"\xff\xfe"), lambda: files.import_text(self.app, "Import", self.fail))
        self.assertEqual(self.toasts, [
            "Export failed: No space left", "Import failed: No space left", "Import failed: this is not a text file"])


if __name__ == "__main__":
    unittest.main()
