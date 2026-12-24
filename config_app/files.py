"""Exporting text to a file and importing it, wherever the chosen file is (GIO reads
and writes also what has no local path, such as a network folder)."""

from gi.repository import Gio, GLib, Gtk


def read_text(file):
    """The text of ``file`` (a Gio.File); raises GLib.Error or ValueError."""
    _ok, content, _etag = file.load_contents(None)
    return content.decode("utf-8")


def write_text(file, text):
    """Replace the content of ``file``; raises GLib.Error."""
    file.replace_contents(text.encode("utf-8"), None, False, Gio.FileCreateFlags.NONE, None)


def export_text(app, title, name, text, exported):
    """Ask where to save ``text``; the toast ``exported`` says that it worked."""

    def finish(dialog, result):
        try:
            file = dialog.save_finish(result)
        except GLib.Error:
            return  # closed without a choice
        try:
            write_text(file, text)
        except GLib.Error as error:
            app._toast(f"Export failed: {error.message}")
        else:
            app._toast(exported)

    Gtk.FileDialog(title=title, initial_name=name).save(app._window, None, finish)


def import_text(app, title, use):
    """Ask for a JSON file and hand its text to ``use(text)``."""

    def finish(dialog, result):
        try:
            file = dialog.open_finish(result)
        except GLib.Error:
            return
        try:
            text = read_text(file)
        except GLib.Error as error:
            app._toast(f"Import failed: {error.message}")
        except ValueError:
            app._toast("Import failed: this is not a text file")
        else:
            use(text)

    json_files = Gtk.FileFilter()
    json_files.set_name("JSON")
    json_files.add_suffix("json")
    filters = Gio.ListStore.new(Gtk.FileFilter)
    filters.append(json_files)
    Gtk.FileDialog(title=title, filters=filters).open(app._window, None, finish)
