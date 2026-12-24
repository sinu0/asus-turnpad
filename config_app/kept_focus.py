"""Rows that are replaced after a change, without the user losing their place."""

from contextlib import contextmanager

from gi.repository import Adw, GLib, Gtk


def _descendants(widget):
    child = widget.get_first_child()
    while child is not None:
        yield child
        yield from _descendants(child)
        child = child.get_next_sibling()


def _rows(container):
    return [widget for widget in _descendants(container) if isinstance(widget, Adw.PreferencesRow)]


def _header_buttons(container):
    """The buttons outside the rows; their number and order stay when rows change."""
    return [widget for widget in _descendants(container)
            if isinstance(widget, Gtk.Button) and widget.get_ancestor(Adw.PreferencesRow) is None]


def _shown(row):
    """What tells the row again: the very ``item`` it was made for, else its title."""
    return id(row.item) if hasattr(row, "item") else row.get_title()


@contextmanager
def kept_focus(container):
    """While the rows in ``container`` are replaced the focus is nowhere: GTK
    would move it to the first control left and scroll there. Afterwards the
    same button of the same row has it again, or the row that took its place,
    or the same button above the rows."""
    root = container.get_root()
    focus = root.get_focus() if root is not None else None
    if focus is None or not focus.is_ancestor(container):
        yield
        return
    rows = _rows(container)
    # The innermost row: rows can hold rows.
    position = max((index for index, row in enumerate(rows) if focus is row or focus.is_ancestor(row)), default=None)
    shown = _shown(rows[position]) if position is not None else None
    tooltip = focus.get_tooltip_text()
    buttons = _header_buttons(container)
    button = buttons.index(focus) if focus in buttons else None
    del rows, buttons, focus
    root.set_focus(None)
    yield
    if position is not None or button is not None:
        # GTK scrolls to the focus, so the new rows need their place first: the next frame.
        frames = iter((GLib.SOURCE_CONTINUE, GLib.SOURCE_REMOVE))

        def placed(container, _clock):
            again = next(frames)
            if not again and container.get_root().get_focus() is None:
                if button is None:
                    _focus_row(_rows(container), position, shown, tooltip)
                else:
                    _header_buttons(container)[button].grab_focus()
            return again

        container.add_tick_callback(placed)


def _focus_row(rows, position, shown, tooltip):
    if not rows:
        return
    row = next((row for row in rows if _shown(row) == shown), rows[min(position, len(rows) - 1)])
    button = next((widget for widget in _descendants(row) if tooltip and widget.get_tooltip_text() == tooltip), None)
    if button is None or not button.grab_focus():
        row.grab_focus()
