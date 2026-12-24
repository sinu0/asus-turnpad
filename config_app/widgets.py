"""Widgets and rows the pages of the settings app share, with the fallbacks for
Libadwaita 1.5 (Ubuntu 24.04), and the app's style."""

import math
from pathlib import Path

from gi.repository import Adw, Gdk, GLib, Gtk

STYLE_FILE = Path(__file__).with_name("style.css")
DEFAULT_ACCENT = "#e7b98d"


def _load_proart_style():
    """Apply the local, intentionally restrained ProArt visual treatment."""
    # The palette is dark only; on a light desktop Adwaita would draw white
    # lists and cards on it.
    Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    display = Gdk.Display.get_default()
    if display is None or not STYLE_FILE.exists():
        return
    provider = Gtk.CssProvider()
    try:
        provider.load_from_path(str(STYLE_FILE))
    except GLib.Error:
        return
    Gtk.StyleContext.add_provider_for_display(
        display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )


def _clear_children(widget):
    child = widget.get_first_child()
    while child is not None:
        next_child = child.get_next_sibling()
        widget.remove(child)
        child = next_child


def _hex_to_rgb(text, fallback=DEFAULT_ACCENT):
    rgba = Gdk.RGBA()
    if not text or not rgba.parse(text):
        rgba.parse(fallback)
    return rgba.red, rgba.green, rgba.blue


def _rgba_to_hex(rgba):
    return "#{:02x}{:02x}{:02x}".format(
        round(rgba.red * 255), round(rgba.green * 255), round(rgba.blue * 255)
    )


def _set_icon_image(image, icon):
    """Show a theme icon name or an absolute picture path."""
    if icon.startswith("/"):
        image.set_from_file(icon)
    else:
        image.set_from_icon_name(icon)


def _icon_image(icon):
    image = Gtk.Image()
    _set_icon_image(image, icon)
    return image


def _icon_button(icon_name, tooltip, callback, *css):
    button = Gtk.Button.new_from_icon_name(icon_name)
    button.set_tooltip_text(tooltip)
    button.set_valign(Gtk.Align.CENTER)
    button.add_css_class("flat")
    for name in css:
        button.add_css_class(name)
    button.connect("clicked", lambda _button: callback())
    return button


# The rows below show plain text: titles carry names of profiles, functions and
# devices, which Adw would read as Pango markup. Texts are set afterwards: as
# constructor arguments they reach the labels before use_markup does.


def _button_row(title, icon_name):
    """A row that acts as a button; callers connect "activated".

    Adw.ButtonRow needs Libadwaita 1.6; older ones get an activatable ActionRow.
    """
    if hasattr(Adw, "ButtonRow"):
        row = Adw.ButtonRow(use_markup=False, start_icon_name=icon_name)
    else:
        row = Adw.ActionRow(use_markup=False, activatable=True)
        row.add_prefix(Gtk.Image.new_from_icon_name(icon_name))
    row.set_title(title)
    return row


def _page_sidebar(stack):
    """Navigation between the pages of an Adw.ViewStack.

    Adw.ViewSwitcherSidebar needs Libadwaita 1.9; older ones (Ubuntu 24.04,
    Debian 13) get a navigation list showing the same pages that follows the
    stack both ways, also when code switches the page.
    """
    if hasattr(Adw, "ViewSwitcherSidebar"):
        sidebar = Adw.ViewSwitcherSidebar()
        sidebar.set_stack(stack)
        return sidebar
    sidebar = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
    sidebar.add_css_class("navigation-sidebar")
    names = []
    pages = stack.get_pages()
    for index in range(pages.get_n_items()):
        page = pages.get_item(index)
        names.append(page.get_name())
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        box.append(Gtk.Image.new_from_icon_name(page.get_icon_name()))
        box.append(Gtk.Label(label=page.get_title(), xalign=0, hexpand=True))
        row = Gtk.ListBoxRow(child=box)
        # A page can be hidden (Screen without a screen): its row goes too.
        row.set_visible(page.get_visible())
        page.connect("notify::visible", lambda page, _param, row=row: row.set_visible(page.get_visible()))
        sidebar.append(row)

    def show_page(_sidebar, row):
        if row is not None and stack.get_visible_child_name() != names[row.get_index()]:
            stack.set_visible_child_name(names[row.get_index()])

    def follow_stack(*_args):
        name = stack.get_visible_child_name()
        if name in names:
            row = sidebar.get_row_at_index(names.index(name))
            if sidebar.get_selected_row() is not row:
                sidebar.select_row(row)

    sidebar.connect("row-selected", show_page)
    stack.connect("notify::visible-child-name", follow_stack)
    follow_stack()
    return sidebar


def _spin_row(title, subtitle, value, minimum, maximum, step, digits, changed=None):
    row = Adw.SpinRow(
        # Libadwaita 1.10 hides the row and the number in it from screen readers without a role.
        accessible_role=Gtk.AccessibleRole.GROUP, use_markup=False, digits=digits,
        adjustment=Gtk.Adjustment(lower=minimum, upper=maximum, step_increment=step, page_increment=10 * step),
    )
    row.set_title(title)
    if subtitle:
        row.set_subtitle(subtitle)
    row.set_value(value)
    if changed is not None:
        row.connect("notify::value", lambda row, _param: changed(row.get_value()))
    return row


def _scale_row(title, subtitle, value, changed):
    """A row with a 0-100 slider."""
    row = Adw.ActionRow(use_markup=False)
    row.set_title(title)
    if subtitle:
        row.set_subtitle(subtitle)
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
    scale.set_value(value)
    scale.set_draw_value(True)
    scale.set_value_pos(Gtk.PositionType.RIGHT)
    scale.set_size_request(180, -1)
    scale.set_valign(Gtk.Align.CENTER)
    scale.connect("value-changed", lambda scale: changed(int(round(scale.get_value()))))
    row.add_suffix(scale)
    return row


def _switch_row(title, subtitle, active, changed):
    row = Adw.SwitchRow(use_markup=False)
    row.set_title(title)
    if subtitle:
        row.set_subtitle(subtitle)
    row.set_active(active)
    row.connect("notify::active", lambda row, _param: changed(row.get_active()))
    return row


def _combo_row(title, subtitle, labels, selected, changed):
    row = Adw.ComboRow(use_markup=False, model=Gtk.StringList.new(labels))
    row.set_title(title)
    if subtitle:
        row.set_subtitle(subtitle)
    row.set_selected(selected)
    row.connect("notify::selected", lambda row, _param: changed(row.get_selected()))
    return row


def _colour_swatch(colour, size=14):
    area = Gtk.DrawingArea()
    area.set_content_width(size)
    area.set_content_height(size)
    area.set_valign(Gtk.Align.CENTER)

    def draw(_area, cr, width, height):
        cr.arc(width / 2, height / 2, min(width, height) / 2 - 0.5, 0, 2 * math.pi)
        cr.set_source_rgb(*_hex_to_rgb(colour))
        cr.fill()

    area.set_draw_func(draw)
    return area


def centred_square(width, height) -> tuple[float, float, float]:
    """x, y and size of the largest square in the middle of an area."""
    size = min(width, height)
    return (width - size) / 2, (height - size) / 2, size
