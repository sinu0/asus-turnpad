"""The editor of one action of a macro."""

import shlex

from gi.repository import Adw, GLib, Gtk

from config.schema import MacroStep, StepType
from config_app.editor_dialog import EditorDialog
from config_app.shortcut_editor import ShortcutEditor
from config_app.widgets import _spin_row

ACTION_TYPES = (
    ("Keyboard shortcut", StepType.KEYSTROKE),
    ("Media key", StepType.MEDIA),
    ("Volume", StepType.VOLUME),
    ("Brightness", StepType.BRIGHTNESS),
    ("Scroll", StepType.SCROLL),
    ("Command", StepType.SHELL),
    ("Wait", StepType.DELAY),
)
TRIGGER_WORDS = {
    "macro_cw": "turning clockwise", "macro_ccw": "turning counter-clockwise", "macro_center": "tapping",
}
DIRECTIONS = {StepType.VOLUME: ("Louder", "Quieter"), StepType.BRIGHTNESS: ("Brighter", "Dimmer")}
SCROLL_NOTCH = 120
HOLD_KEYS = (("Ctrl", "KEY_LEFTCTRL"), ("Shift", "KEY_LEFTSHIFT"), ("Alt", "KEY_LEFTALT"))


def edited_type(step):
    """The action type that shows ``step`` in the editor."""
    # Older volume/brightness steps press a key combination (for example
    # Shift + Volume up for fine steps); edit them as shortcuts so the
    # combination survives saving.
    if step.type in (StepType.VOLUME, StepType.BRIGHTNESS) and step.keys and step.direction is None:
        return StepType.KEYSTROKE
    # A program with arguments, written by hand in config.json.
    return StepType.SHELL if step.type is StepType.COMMAND else step.type


def command_text(step):
    """The shell command that does what a command step does."""
    return step.script or (shlex.join([step.program, *(step.args or [])]) if step.program else "")


class StepDialog(EditorDialog):
    """Edits the action ``index`` of ``holder``'s macro ``field`` or adds one
    (``index`` None); ``changed()`` runs after Save. ``title`` names the holder."""

    def __init__(self, app, holder, field, index, changed, title=None):
        self.steps = getattr(holder, field)
        self.original = self.steps[index] if index is not None and 0 <= index < len(self.steps) else None
        super().__init__(app, "Edit action" if self.original else "New action", 560, 640)
        self.changed = changed
        self.step = self.original or MacroStep(type=StepType.KEYSTROKE, keys=[])
        # Commands of an application come from imports and assistants: kept, but not offered for other steps.
        self.types = (
            (("Application command", StepType.APP), *ACTION_TYPES) if self.step.type is StepType.APP else ACTION_TYPES)
        self.type = edited_type(self.step)

        self._add_buttons()
        self.page.add(self._basics_group(f"{title or holder.title} — {TRIGGER_WORDS[field]}"))
        self.shortcut = ShortcutEditor(self.step.keys or [], app.config.shortcuts_by_character)
        self.parts.append(self.shortcut)
        self.page.add(self.shortcut.group)
        self.page.add(self.shortcut.media_group)
        self.page.add(self._amount_group(field))
        self.page.add(self._command_group())
        self.page.add(self._delay_group())
        self._show_fields()
        self.type_row.connect("map", lambda row: row.grab_focus())

    # --- layout -------------------------------------------------------------------------

    def _add_buttons(self):
        self.header.set_show_end_title_buttons(False)
        self.header.set_show_start_title_buttons(False)
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda _button: self.dialog.close())
        self.header.pack_start(cancel)
        save = Gtk.Button(label="Save")
        save.add_css_class("suggested-action")
        save.connect("clicked", lambda _button: self._save())
        self.header.pack_end(save)

    def _basics_group(self, title):
        group = Adw.PreferencesGroup(
            title=GLib.markup_escape_text(title), description="The label appears as a hint below the dial.",
        )
        self.type_row = Adw.ComboRow(title="Action", model=Gtk.StringList.new([label for label, _kind in self.types]))
        self.type_row.set_selected([kind for _label, kind in self.types].index(self.type))
        self.type_row.connect("notify::selected", lambda *_args: self._type_chosen())
        group.add(self.type_row)
        self.app_command_row = Adw.ActionRow(
            title="Command", subtitle=GLib.markup_escape_text(self.step.command or ""))
        group.add(self.app_command_row)
        self.label_row = Adw.EntryRow(title="Label (optional)")
        self.label_row.set_text(self.step.title or "")
        group.add(self.label_row)
        return group

    def _amount_group(self, field):
        """Direction and amount of a volume, brightness or scroll action."""
        step = self.step
        self.field = field
        self.amount_group = group = Adw.PreferencesGroup(title="Direction")
        self.direction_names = Gtk.StringList.new(["Up", "Down"])
        self.direction_row = Adw.ComboRow(title="Direction", model=self.direction_names)
        down = field == "macro_ccw" if step.direction is None else step.direction in ("down", "counterclockwise", "left")
        self.direction_row.set_selected(1 if down else 0)
        group.add(self.direction_row)
        usual = SCROLL_NOTCH if step.type is StepType.SCROLL else 1
        self.amount_row = _spin_row(
            "Amount", None, step.value if isinstance(step.value, int) and step.value > 0 else usual, 1, 2000, 1, 0)
        group.add(self.amount_row)
        self.axis_row = Adw.ComboRow(title="Scroll axis", model=Gtk.StringList.new(["Vertical", "Horizontal"]))
        self.axis_row.set_selected(1 if step.axis == "horizontal" else 0)
        self.axis_row.connect("notify::selected", lambda *_args: self._axis_changed())
        group.add(self.axis_row)
        self.held_row = Adw.ActionRow(title="Hold while scrolling", subtitle="Ctrl turns scrolling into zoom in most apps")
        self.held_buttons = {}
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        box.set_valign(Gtk.Align.CENTER)
        for label, code in HOLD_KEYS:
            button = Gtk.ToggleButton(label=label)
            button.add_css_class("proart-key-choice")
            button.set_active(code in (step.modifiers or []))
            self.held_buttons[code] = button
            box.append(button)
        self.held_row.add_suffix(box)
        group.add(self.held_row)
        return group

    def _command_group(self):
        self.command_group = Adw.PreferencesGroup(
            title="Command", description="Runs through the shell. Prefer a shortcut when one exists.",
        )
        self.command_row = Adw.EntryRow(title="Command, e.g. gnome-calculator or ~/bin/my-script.sh")
        self.command_row.set_text(command_text(self.step))
        self.command_group.add(self.command_row)
        return self.command_group

    def _delay_group(self):
        self.delay_group = Adw.PreferencesGroup(title="Wait")
        self.delay_row = _spin_row("Seconds", None, self.step.duration or 0.1, 0, 10, 0.05, 2)
        self.delay_group.add(self.delay_row)
        return self.delay_group

    # --- the fields of the chosen type ----------------------------------------------------

    def _type_chosen(self):
        previous, self.type = self.type, self.types[self.type_row.get_selected()][1]
        # One row holds scroll units and how often a key is pressed.
        scroll = self.type is StepType.SCROLL
        if (previous is StepType.SCROLL) != scroll:
            self.amount_row.set_value(SCROLL_NOTCH if scroll else 1)
            # Clockwise is louder and brighter, but further down a page (presets.vertical_scroll()).
            vertical = scroll and self.axis_row.get_selected() == 0
            self.direction_row.set_selected(int((self.field == "macro_ccw") != vertical))
        self._show_fields()

    def _axis_changed(self):
        # Down the page becomes right and up becomes left.
        self.direction_row.set_selected(1 - self.direction_row.get_selected())
        self._show_fields()

    def _show_fields(self):
        scroll, app_command = self.type is StepType.SCROLL, self.type is StepType.APP
        self.app_command_row.set_visible(app_command)
        self.shortcut.group.set_visible(self.type in (StepType.KEYSTROKE, StepType.APP))
        self.shortcut.group.set_title(
            "Shortcut without the application's add-on (optional)" if app_command else "Shortcut")
        self.shortcut.media_group.set_visible(self.type is StepType.MEDIA)
        self.amount_group.set_visible(self.type in (StepType.VOLUME, StepType.BRIGHTNESS, StepType.SCROLL))
        self.amount_row.set_title(f"Scroll units ({SCROLL_NOTCH} = one notch)" if scroll else "Repeat")
        self.amount_row.set_subtitle("" if scroll else "Times per rotation step")
        horizontal = self.axis_row.get_selected() == 1
        names = DIRECTIONS.get(self.type, ("Right", "Left") if horizontal else ("Up", "Down"))
        selected = self.direction_row.get_selected()
        self.direction_names.splice(0, self.direction_names.get_n_items(), names)
        self.direction_row.set_selected(selected)
        self.axis_row.set_visible(scroll)
        self.held_row.set_visible(scroll)
        self.command_group.set_visible(self.type is StepType.SHELL)
        self.delay_group.set_visible(self.type is StepType.DELAY)

    # --- saving ------------------------------------------------------------------------------

    def _missing(self):
        """What keeps the action from being saved, or None."""
        if self.type in (StepType.KEYSTROKE, StepType.APP) and self.shortcut.unknown:
            return f"Unknown key: {', '.join(self.shortcut.unknown)}"
        if self.type in (StepType.KEYSTROKE, StepType.MEDIA) and not self.shortcut.keys:
            return "Press or choose a shortcut first"
        if self.type is StepType.SHELL and not self.command_row.get_text().strip():
            return "Enter a command first"
        return None

    def _edited_step(self):
        step = MacroStep(type=self.type, title=self.label_row.get_text().strip() or None)
        down = self.direction_row.get_selected() == 1
        if self.type in (StepType.KEYSTROKE, StepType.MEDIA):
            step.keys = self.shortcut.keys
        elif self.type is StepType.APP:
            step.command, step.keys = self.step.command, self.shortcut.keys or None
        elif self.type in (StepType.VOLUME, StepType.BRIGHTNESS):
            step.direction = "down" if down else "up"
            step.value = int(self.amount_row.get_value())
        elif self.type is StepType.SCROLL:
            step.direction = "counterclockwise" if down else "clockwise"
            step.value = int(self.amount_row.get_value())
            step.axis = "horizontal" if self.axis_row.get_selected() == 1 else None
            step.modifiers = [code for code, button in self.held_buttons.items() if button.get_active()] or None
        elif self.type is StepType.SHELL:
            step.script = self.command_row.get_text().strip()
        elif self.type is StepType.DELAY:
            step.duration = round(self.delay_row.get_value(), 2)
        return step

    def _save(self):
        missing = self._missing()
        if missing is not None:
            self.app._toast(missing)
            return
        # The step itself: another one of the list may be equal to it.
        position = next((place for place, item in enumerate(self.steps) if item is self.original), len(self.steps))
        self.steps[position:position + 1] = [self._edited_step()]
        self.dialog.close()
        self.changed()
