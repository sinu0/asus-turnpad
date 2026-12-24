"""The base of the settings app's editors: a dialog with a page of settings that is
freed once it is closed."""

from gi.repository import Adw, GLib


class EditorDialog:
    """``page`` is the dialog's Adw.PreferencesPage, ``closed`` says whether the
    user is done with it. Subclasses overwrite ``_on_closed()``."""

    def __init__(self, app, title, width, height):
        self.app = app
        self.closed = False
        # Objects with widgets and handlers of their own, freed with the dialog.
        self.parts = []
        self.page = Adw.PreferencesPage()
        self.header = Adw.HeaderBar()
        self.view = Adw.ToolbarView(content=self.page)
        self.view.add_top_bar(self.header)
        # The overlay shows the application's messages while the dialog is open.
        self.dialog = Adw.Dialog(
            title=title, content_width=width, content_height=height, child=Adw.ToastOverlay(child=self.view),
        )
        self.dialog.connect("closed", lambda _dialog: self._close())
        self.dialog.connect("notify::parent", self._on_parent_changed)

    def present(self):
        self.dialog.present(self.app._window)

    def _close(self):
        self.closed = True
        self._on_closed()

    def _on_closed(self):
        """What the editor does once, when the user closes it."""

    def _on_parent_changed(self, dialog, _param):
        if dialog.get_parent() is None:
            # The closing animation is over.
            GLib.idle_add(self._free)

    def _free(self):
        """Forget the widgets: their handlers lead to this object and it leads to
        the widgets around them, a circle Python cannot see through GTK. Without
        this every dialog stays in memory."""
        for owner in (*self.parts, self):
            vars(owner).clear()
            # For callbacks that come later: an answer of the driver, an Undo.
            owner.closed = True
        return GLib.SOURCE_REMOVE
