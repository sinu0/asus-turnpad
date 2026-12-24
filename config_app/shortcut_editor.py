"""The shortcut of the action editor: recorded, clicked together or typed."""

from gi.repository import Adw, Gdk, GLib, Gtk

from config.labels import format_keys, keys_to_text, order_keys, parse_keys
from config_app.key_names import event_keys, is_laptop_hotkey, layout_key

COMMON_KEYS = (
    ("Ctrl", "KEY_LEFTCTRL"), ("Shift", "KEY_LEFTSHIFT"), ("Alt", "KEY_LEFTALT"),
    ("Super", "KEY_LEFTMETA"), ("[", "KEY_LEFTBRACE"), ("]", "KEY_RIGHTBRACE"),
    ("=", "KEY_EQUAL"), ("-", "KEY_MINUS"), ("Z", "KEY_Z"), ("Y", "KEY_Y"),
    ("←", "KEY_LEFT"), ("→", "KEY_RIGHT"), ("↑", "KEY_UP"), ("↓", "KEY_DOWN"),
    ("PgUp", "KEY_PAGEUP"), ("PgDn", "KEY_PAGEDOWN"), ("Space", "KEY_SPACE"),
    ("Enter", "KEY_ENTER"), ("Tab", "KEY_TAB"), ("Esc", "KEY_ESC"),
)
MORE_KEYS = (
    *((f"F{number}", f"KEY_F{number}") for number in range(1, 13)),
    ("Home", "KEY_HOME"), ("End", "KEY_END"), ("Ins", "KEY_INSERT"), ("Del", "KEY_DELETE"),
    ("Bksp", "KEY_BACKSPACE"), ("Print", "KEY_SYSRQ"), (",", "KEY_COMMA"), (".", "KEY_DOT"),
    ("/", "KEY_SLASH"), (";", "KEY_SEMICOLON"), ("'", "KEY_APOSTROPHE"), ("\\", "KEY_BACKSLASH"),
)
MEDIA_KEYS = (
    ("Mute", "KEY_MUTE"),
    ("Play / Pause", "KEY_PLAYPAUSE"),
    ("Next track", "KEY_NEXTSONG"),
    ("Previous track", "KEY_PREVIOUSSONG"),
    ("Stop", "KEY_STOPCD"),
    ("Mic mute", "KEY_MICMUTE"),
    ("Kbd light +", "KEY_KBDILLUMUP"),
    ("Kbd light −", "KEY_KBDILLUMDOWN"),
)
HELP = (
    "<b>One action presses one shortcut.</b> All its keys go down together "
    "(Ctrl, Shift, Alt and Super first) and are released again.\n\n"
    "<b>Three ways to set it</b>\n"
    "• <b>Record:</b> click the field (or press Space or Enter on it) and press the whole "
    "shortcut once, e.g. hold Ctrl and press F12.\n"
    "• <b>Click:</b> toggle keys below. Every highlighted key is part of the shortcut; "
    "F1–F12 and more are under “More keys”.\n"
    "• <b>Type:</b> key names joined with +, e.g. <tt>F12</tt>, <tt>Ctrl+F12</tt>, "
    "<tt>Ctrl+Shift+Z</tt>, <tt>Alt+Left</tt>.\n\n"
    "<b>Several shortcuts in a row</b> (e.g. Ctrl+C, then Ctrl+V): save this action, "
    "then press + next to the same trigger to add the next one. They run from top to bottom; "
    "put a Wait action between them if the application needs time.\n\n"
    "<b>Laptop F keys</b> often send volume or brightness instead. If recording F12 gives "
    "something else, hold Fn while pressing it, click F12 under “More keys” or type F12."
)


def _boxed_list(row):
    rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
    rows.add_css_class("boxed-list")
    rows.append(row)
    return rows


def _help_button():
    label = Gtk.Label(label=HELP, use_markup=True, wrap=True, xalign=0, max_width_chars=48)
    for side in ("top", "bottom", "start", "end"):
        getattr(label, f"set_margin_{side}")(12)
    button = Gtk.MenuButton(icon_name="help-about-symbolic", popover=Gtk.Popover(child=label))
    button.set_tooltip_text("How shortcuts work")
    button.set_valign(Gtk.Align.CENTER)
    button.add_css_class("flat")
    return button


class ShortcutEditor:
    """Two groups that edit one list of ``keys``: ``group`` (any shortcut) and
    ``media_group`` (one media key). ``unknown`` holds the typed names that are
    no keys. With ``by_character`` a recorded key is stored under the character
    it types (DialPadConfig.shortcuts_by_character)."""

    def __init__(self, keys, by_character):
        self.keys = list(keys)
        self.unknown = []
        self.by_character = by_character
        self.listening = False
        self.note = None
        # The buttons and the entry are following ``keys``.
        self._syncing = False
        self._key_buttons = []
        self._media_buttons = []
        self.group = self._shortcut_group()
        self.media_group = self._build_media_group()
        self._refresh()

    # --- layout -------------------------------------------------------------------

    def _shortcut_group(self):
        group = Adw.PreferencesGroup(
            title="Shortcut",
            description="Keys pressed together. Record them, click them below or type them, e.g. Ctrl+F12.",
        )
        group.set_header_suffix(_help_button())
        # One box keeps the order; a group puts its rows before other widgets.
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        group.add(box)
        self._capture = self._capture_button()
        box.append(self._capture)
        self._hint = Gtk.Label(xalign=0, wrap=True)
        self._hint.add_css_class("caption")
        self._hint.add_css_class("dim-label")
        self._hint.set_margin_top(6)
        self._hint.set_margin_bottom(6)
        box.append(self._hint)
        self._entry = Adw.EntryRow(title="Or type keys joined by +, e.g. F12, Ctrl+F12, Alt+Left")
        self._entry.connect("changed", lambda _entry: self._typed())
        box.append(_boxed_list(self._entry))
        box.append(self._key_board(COMMON_KEYS))
        more = Adw.ExpanderRow(title="More keys", subtitle="F1–F12, Home, End, Delete, Backspace, Print…")
        more.add_row(self._key_board(MORE_KEYS))
        more.set_expanded(any(code in self.keys for _label, code in MORE_KEYS))
        more_list = _boxed_list(more)
        more_list.set_margin_top(8)
        box.append(more_list)
        return group

    def _capture_button(self):
        button = Gtk.Button()
        button.add_css_class("proart-key-capture")
        button.set_tooltip_text("Click here, then press the whole shortcut, e.g. hold Ctrl and press F12")
        keys = Gtk.EventControllerKey.new()
        keys.connect("key-pressed", self._key_pressed)
        button.add_controller(keys)
        focus = Gtk.EventControllerFocus.new()
        focus.connect("leave", lambda _controller: self._listen(False))
        button.add_controller(focus)
        button.connect("clicked", lambda _button: self._listen(True))
        button.connect("unmap", lambda _button: self._listen(False))
        return button

    def _key_board(self, choices):
        board = Gtk.FlowBox()
        board.set_selection_mode(Gtk.SelectionMode.NONE)
        board.set_max_children_per_line(10)
        board.set_homogeneous(True)
        board.set_margin_top(8)
        for label, code in choices:
            button = Gtk.ToggleButton(label=label)
            button.add_css_class("proart-key-choice")
            button.set_tooltip_text(f"Part of the shortcut while highlighted ({keys_to_text([code])})")
            button.connect("toggled", self._key_toggled, code)
            self._key_buttons.append((code, button))
            board.append(button)
        return board

    def _build_media_group(self):
        group = Adw.PreferencesGroup(title="Media keys")
        box = Gtk.FlowBox()
        box.set_selection_mode(Gtk.SelectionMode.NONE)
        box.set_max_children_per_line(4)
        for label, code in MEDIA_KEYS:
            button = Gtk.ToggleButton(label=label)
            button.add_css_class("proart-key-choice")
            button.connect("toggled", self._media_toggled, code)
            self._media_buttons.append((code, button))
            box.append(button)
        group.add(box)
        return group

    # --- the keys -------------------------------------------------------------------

    def _use(self, keys, note=None, unknown=()):
        self.keys, self.note, self.unknown = keys, note, list(unknown)

    def _key_toggled(self, button, code):
        if self._syncing:
            return
        keys = [key for key in self.keys if key != code]
        if button.get_active():
            keys.append(code)
        self._use(order_keys(keys))
        self._refresh()

    def _media_toggled(self, button, code):
        if self._syncing:
            return
        self._use([code] if button.get_active() else [])
        self._refresh()

    def _typed(self):
        if self._syncing:
            return
        keys, unknown = parse_keys(self._entry.get_text())
        self._use(keys, unknown=unknown, note=(
            f"Unknown key: {', '.join(unknown)}. Use names such as Ctrl, Shift, Alt, Super, "
            "A–Z, 0–9, F1–F24, Left, Up, Home, End, PgUp, PgDn, Del, Esc, Enter, Space, Tab."
        ) if unknown else None)
        self._refresh(update_entry=False)

    # --- recording --------------------------------------------------------------------

    def _listen(self, listening):
        if listening == self.listening:
            return
        self.listening = listening
        if listening:
            self.note = None
        # Desktop shortcuts (a drop-down terminal on F12, screenshots)
        # would take the keys first; GNOME asks once for permission.
        native = self._capture.get_native()
        surface = native.get_surface() if native else None
        if isinstance(surface, Gdk.Toplevel):
            if listening:
                surface.inhibit_system_shortcuts(None)
            else:
                surface.restore_system_shortcuts()
        self._refresh(update_entry=False)

    def _key_pressed(self, controller, keyval, keycode, state):
        if not self.listening:
            # Tab, Enter and Esc work as everywhere.
            return False
        layout = controller.get_group()
        keys = event_keys(
            keyval, keycode, state, (lambda name: layout_key(name, layout)) if self.by_character else None)
        if keys == []:
            return True
        if keys is None:
            self.note = "This key can't be recorded. Type its name in the field below, e.g. F12."
        else:
            self._use(keys, note=(
                "Recorded a special key. If you meant an F key, hold Fn while pressing it, "
                "or type it below, e.g. F12."
                if is_laptop_hotkey(keys[-1])
                else "Recorded. Click the field again to replace it."
            ))
        self._listen(False)
        self._refresh()
        return True

    # --- what is shown --------------------------------------------------------------------

    def _refresh(self, update_entry=True):
        self._syncing = True
        if self.listening:
            self._capture.set_label("Press the keys now…")
            self._capture.add_css_class("listening")
        else:
            self._capture.set_label(format_keys(self.keys) if self.keys else "Click to record a shortcut")
            self._capture.remove_css_class("listening")
        if self.note:
            self._hint.set_text(self.note)
        elif self.listening:
            self._hint.set_text("Recording: press the whole shortcut, e.g. hold Ctrl and press F12. "
                                "Desktop shortcuts are paused meanwhile; click elsewhere to stop.")
        else:
            self._hint.set_text("Click the field above to record a shortcut from your keyboard.")
        for code, button in self._key_buttons:
            button.set_active(code in self.keys)
        for code, button in self._media_buttons:
            button.set_active(self.keys == [code])
        self.media_group.set_description(
            GLib.markup_escape_text(f"Chosen: {format_keys(self.keys)}") if self.keys else "Choose one key."
        )
        if update_entry:
            self._entry.set_text(keys_to_text(self.keys))
        if self.unknown:
            self._entry.add_css_class("error")
        else:
            self._entry.remove_css_class("error")
        self._syncing = False
