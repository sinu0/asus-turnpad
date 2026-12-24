"""The main window around the pages: header bar, banner, sidebar and toasts."""

from gi.repository import Adw, GObject, Gtk

from config.identity import APP_NAME
from config_app.app_menu import menu_button
from config_app.widgets import _page_sidebar

SIDEBAR_WIDTH = 218
# Below this width the sidebar opens over the page, with the button in the header bar.
NARROW_SP = 860
# Wide pages scroll sideways below their own width, so half a small screen is enough.
MINIMUM_WIDTH = 480
# The usual 5 seconds are short for somebody who uses the keyboard or a screen reader.
UNDO_SECONDS = 10


class MainWindow(Adw.ApplicationWindow):
    """Shows the pages of ``stack`` (an Adw.ViewStack) under ``banner``."""

    def __init__(self, app, stack, banner):
        super().__init__(application=app, title=APP_NAME, default_width=1080, default_height=760)
        self.add_css_class("proart-window")
        self.set_size_request(MINIMUM_WIDTH, 320)

        self._split = Adw.OverlaySplitView(
            sidebar=self._sidebar(stack), content=stack,
            min_sidebar_width=SIDEBAR_WIDTH, max_sidebar_width=SIDEBAR_WIDTH,
        )
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(f"max-width: {NARROW_SP}sp"))
        narrow.add_setter(self._split, "collapsed", True)
        self.add_breakpoint(narrow)
        stack.connect("notify::visible-child", lambda *_args: self._hide_sidebar())

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(self._header(stack))
        toolbar.add_top_bar(banner)
        toolbar.set_content(self._split)
        self._toasts = Adw.ToastOverlay(child=toolbar)
        self.set_content(self._toasts)

        self._last_toast = None
        # [(toast, undo)] of the changes that can still be taken back, the last one at the end.
        self._undos = []
        self._undo_dialog = lambda: None
        self.add_controller(self._undo_keys())

    @staticmethod
    def _sidebar(stack):
        sidebar = _page_sidebar(stack)
        sidebar.add_css_class("proart-sidebar")
        return sidebar

    def _hide_sidebar(self):
        """The page was chosen: show it."""
        if self._split.get_collapsed():
            self._split.set_show_sidebar(False)

    def _header(self, stack):
        header = Adw.HeaderBar()
        brand = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        brand.add_css_class("proart-brand")
        emblem = Gtk.Image.new_from_icon_name("input-dialpad-symbolic")
        emblem.set_pixel_size(20)
        brand.append(emblem)
        title = Gtk.Label(label=APP_NAME, xalign=0)
        title.add_css_class("title-4")
        brand.append(title)

        def show_title(*_args):
            """Without the sidebar nothing else says which page this is."""
            page = stack.get_page(stack.get_visible_child()) if self._split.get_collapsed() else None
            title.set_label(page.get_title() if page is not None else APP_NAME)

        stack.connect("notify::visible-child", show_title)
        self._split.connect("notify::collapsed", show_title)
        header.set_title_widget(brand)

        pages = Gtk.ToggleButton(icon_name="sidebar-show-symbolic", tooltip_text="Show the pages")
        self._split.bind_property("collapsed", pages, "visible", GObject.BindingFlags.SYNC_CREATE)
        self._split.bind_property(
            "show-sidebar", pages, "active", GObject.BindingFlags.SYNC_CREATE | GObject.BindingFlags.BIDIRECTIONAL)
        header.pack_start(pages)
        header.pack_end(menu_button())
        return header

    def toast(self, text, undo=None):
        """Show ``text`` where the user looks: in the open dialog when it has room
        for toasts (an Adw.ToastOverlay as its child), else in the window."""
        # At once: what the last one said is no longer true. One with Undo comes back afterwards.
        toast = Adw.Toast(use_markup=False, title=text, priority=Adw.ToastPriority.HIGH)
        if self._last_toast is not None:
            self._last_toast.dismiss()
        self._last_toast = toast if undo is None else None
        if undo is not None:
            toast.set_button_label("Undo")
            toast.set_timeout(UNDO_SECONDS)
            toast.connect("button-clicked", lambda _toast: undo())
            toast.connect("dismissed", self._forget_undo)
            self._undos.append((toast, undo))
        dialog = self.get_visible_dialog()
        if undo is not None and dialog is not None and self._undo_dialog() is not dialog:
            # The keys pressed in a dialog do not reach the window.
            dialog.add_controller(self._undo_keys())
            self._undo_dialog = dialog.weak_ref()
        overlay = dialog.get_child() if dialog is not None else None
        (overlay if isinstance(overlay, Adw.ToastOverlay) else self._toasts).add_toast(toast)

    def _forget_undo(self, toast):
        self._undos = [entry for entry in self._undos if entry[0] is not toast]

    def _undo_keys(self):
        # Behind the widgets: in a text field Ctrl+Z belongs to the text.
        keys = Gtk.ShortcutController()
        keys.add_shortcut(Gtk.Shortcut.new(
            Gtk.ShortcutTrigger.parse_string("<Control>z"), Gtk.CallbackAction.new(lambda *_args: self._undo_last())))
        return keys

    def _undo_last(self):
        if not self._undos:
            return False
        toast, undo = self._undos[-1]
        toast.dismiss()
        undo()
        return True
