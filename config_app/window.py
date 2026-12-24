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
        toolbar.add_top_bar(self._header())
        toolbar.add_top_bar(banner)
        toolbar.set_content(self._split)
        self._toasts = Adw.ToastOverlay(child=toolbar)
        self.set_content(self._toasts)

    @staticmethod
    def _sidebar(stack):
        sidebar = _page_sidebar(stack)
        sidebar.add_css_class("proart-sidebar")
        return sidebar

    def _hide_sidebar(self):
        """The page was chosen: show it."""
        if self._split.get_collapsed():
            self._split.set_show_sidebar(False)

    def _header(self):
        header = Adw.HeaderBar()
        brand = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        brand.add_css_class("proart-brand")
        emblem = Gtk.Image.new_from_icon_name("input-dialpad-symbolic")
        emblem.set_pixel_size(20)
        brand.append(emblem)
        title = Gtk.Label(label=APP_NAME, xalign=0)
        title.add_css_class("title-4")
        brand.append(title)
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
        toast = Adw.Toast(use_markup=False, title=text)
        if undo is not None:
            toast.set_button_label("Undo")
            toast.connect("button-clicked", lambda _toast: undo())
        dialog = self.get_visible_dialog()
        overlay = dialog.get_child() if dialog is not None else None
        (overlay if isinstance(overlay, Adw.ToastOverlay) else self._toasts).add_toast(toast)
