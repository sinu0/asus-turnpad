"""The editor of one function or group of the dial."""

from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from config.labels import ICON_CHOICES, segment_icon
from config.presets import segment_color
from config.schema import MODIFIER_KEYS, ModifierActions
from config_app import spacemouse_extra as sx
from config_app.editor_dialog import EditorDialog
from config_app.kept_focus import kept_focus
from config_app.widgets import _combo_row, _icon_button, _rgba_to_hex, _set_icon_image, _spin_row, _switch_row
from dial_gesture import SCROLL_TRIGGER_DEGREES

TRIGGERS = (
    ("macro_cw", "Turn clockwise", "Runs once per rotation step. Several actions run from top to bottom."),
    ("macro_ccw", "Turn counter-clockwise", "Runs once per rotation step. Several actions run from top to bottom."),
    ("macro_center", "Tap",
     "Tap the centre while the function is active; a function with only a tap "
     "action runs straight from its menu sector"),
)


class FunctionEditor(EditorDialog):
    """Edits a function, a group (its functions instead of actions) or, with
    ``group``, a function in that group's list. ``on_close()`` runs last."""

    def __init__(self, app, profile, segment, group=None, on_close=None):
        super().__init__(app, segment.title, 600, 720)
        self.profile = profile
        self.segment = segment
        self.group = group
        self.on_close = on_close
        self.first_title = segment.title
        self.group_preview = None
        if segment.is_group:
            # The functions first: they are what a group is for.
            self.page.add(self._preview_section())
            self.page.add(self._items_section())
            self.page.add(self._general_section())
            self._show_items()
        else:
            self.page.add(self._general_section())
            self.held = None
            self.trigger_sections = []
            self._show_triggers()

    def _changed(self):
        self.app._schedule_save()
        if self.group_preview is not None:
            self.group_preview.queue_draw()

    def _set(self, attribute, value):
        setattr(self.segment, attribute, value)
        self._changed()

    def _on_closed(self):
        app = self.app
        if self.segment.title != self.first_title:
            sx.rename_function(self.profile, self.first_title, self.segment)
        if not self.segment.is_group and self.value_row.get_text().strip() != (self.segment.value_command or ""):
            app._toast("The value command was not saved: confirm it with Enter or the tick")
        app._changed()
        if self.on_close is not None:
            self.on_close()

    # --- name, colour, icon and the rare settings ------------------------------------------

    def _general_section(self):
        segment = self.segment
        section = Adw.PreferencesGroup(title="Group" if segment.is_group else "Function")
        name = Adw.EntryRow(title="Name")
        name.set_text(segment.title)
        name.connect("changed", self._rename)
        section.add(name)
        section.add(self._colour_row())
        section.add(self._icon_row())
        shown = _switch_row(
            "Show on the dial" if self.group is None else "Show in the list", None, segment.enabled,
            lambda active: self._set("enabled", active),
        )
        look = self.app._dial_look_expander(
            "Where and how the dial shows while this group's list is open or one of its functions is selected"
            if segment.is_group else "Where and how the dial shows while this function is selected",
            segment.overlay.get, self._set_look, "As group" if self.group is not None else "As profile",
            self._inherited_look,
        )
        if segment.is_group:
            section.add(shown)
            section.add(look)
            return section
        # Folded, so that the actions are in view.
        more = Adw.ExpanderRow(title="More", subtitle="Rotation step, live value and how the dial shows")
        for row in (self._step_row(), *self._value_rows(), shown, look):
            more.add_row(row)
        section.add(more)
        if self.group is not None:
            out = Adw.ActionRow(
                title="Move out of the group", subtitle="Back among the functions of the dial", activatable=True)
            out.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
            out.connect("activated", lambda _row: self._move_out())
            section.add(out)
        # The last row: it chooses what the sections below show, the plain actions
        # or those while a key of the keyboard is held (Segment.with_modifier).
        self.held_row = _combo_row(
            "Actions for", None, ["No key held", *(f"{name} held" for name in MODIFIER_KEYS)], 0, self._choose_held)
        section.add(self.held_row)
        return section

    def _move_out(self):
        segment, group, profile = self.segment, self.group, self.profile
        group.items.remove(segment)
        segment.title = self.app._unique_title(profile, segment.title)
        profile.segments.append(segment)
        self.app._toast(f"Moved “{segment.title}” out of “{group.title}”")
        self.dialog.close()

    def _rename(self, entry):
        segment, text = self.segment, entry.get_text().strip()
        if not text or text == segment.title:
            return
        unique = self.app._unique_title(self.profile, text, ignore=segment, group=self.group)
        if self.group is None and self.profile.single_function == segment.title:
            self.profile.single_function = unique
        segment.title = unique
        self.dialog.set_title(unique)
        self._show_icon()
        self._changed()

    def _colour_row(self):
        segment = self.segment
        siblings = self.group.items if self.group is not None else self.profile.segments
        row = Adw.ActionRow(title="Colour", subtitle="Identifies the function on the dial")
        button = Gtk.ColorDialogButton.new(Gtk.ColorDialog(with_alpha=False))
        button.set_valign(Gtk.Align.CENTER)
        rgba = Gdk.RGBA()
        rgba.parse(segment_color(segment, siblings.index(segment) if segment in siblings else 0))
        button.set_rgba(rgba)
        button.connect("notify::rgba", lambda button, _param: self._set("color", _rgba_to_hex(button.get_rgba())))
        button.update_property([Gtk.AccessibleProperty.LABEL], ["Colour"])
        row.add_suffix(button)
        return row

    def _step_row(self):
        return _spin_row(
            "Rotation step",
            f"Degrees per action, at most {SCROLL_TRIGGER_DEGREES} when it scrolls; "
            f"0 uses the global default ({self.app.config.gesture.default_threshold}°)",
            self.segment.treshold or 0, 0, 360, 5, 0, lambda value: self._set("treshold", int(value) or None),
        )

    def _value_rows(self):
        self.value_row = Adw.EntryRow(title="Command whose output the dial shows, e.g. the volume level")
        self.value_row.set_text(self.segment.value_command or "")
        # The driver runs the command as soon as it is saved: never a half-typed one.
        self.value_row.set_show_apply_button(True)
        self.value_row.connect("apply", lambda entry: self._set("value_command", entry.get_text().strip() or None))
        unit = Adw.EntryRow(title="Unit of that value (use % for a level gauge)")
        unit.set_text(self.segment.unit or "")
        unit.connect("changed", lambda entry: self._set("unit", entry.get_text().strip() or None))
        return self.value_row, unit

    def _set_look(self, key, value):
        if value is None:
            self.segment.overlay.pop(key, None)
        else:
            self.segment.overlay[key] = value
        self._changed()

    def _inherited_look(self, key):
        value = self.profile.overlay.get(key, getattr(self.app.config.overlay, key))
        return self.group.overlay.get(key, value) if self.group is not None else value

    # --- the icon -------------------------------------------------------------------------

    def _icon_row(self):
        self.icon_row = Adw.ActionRow(title="Icon")
        self.icon_preview = Gtk.Image(pixel_size=20)
        self.icon_row.add_prefix(self.icon_preview)
        self.icon_popover = Gtk.Popover(child=self._icon_choices())
        menu = Gtk.MenuButton(label="Choose…", popover=self.icon_popover, valign=Gtk.Align.CENTER)
        self.icon_row.add_suffix(menu)
        self.icon_row.set_activatable_widget(menu)
        self._show_icon()
        return self.icon_row

    def _icon_choices(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        automatic = Gtk.Button(label="Automatic (from the name)")
        automatic.connect("clicked", lambda _button: self._choose_icon(None))
        box.append(automatic)
        icons = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=8,
                            min_children_per_line=8, homogeneous=True)
        theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        for choice in ICON_CHOICES:
            icon_name = f"{choice}-symbolic"
            if not theme.has_icon(icon_name):
                continue
            button = Gtk.Button(icon_name=icon_name, tooltip_text=choice)
            button.add_css_class("flat")
            button.connect("clicked", lambda _button, name=icon_name: self._choose_icon(name))
            icons.append(button)
        box.append(icons)
        from_file = Gtk.Button(label="Picture file…")
        from_file.connect("clicked", lambda _button: self._choose_file())
        box.append(from_file)
        return box

    def _show_icon(self):
        icon = segment_icon(self.segment)
        _set_icon_image(self.icon_preview, icon)
        automatic = "Automatic: a list" if self.segment.is_group else "Automatic: matches the function name"
        self.icon_row.set_subtitle(
            GLib.markup_escape_text(Path(icon).name if icon.startswith("/") else "Your choice")
            if self.segment.icon_url else automatic
        )

    def _choose_icon(self, icon):
        self.icon_popover.popdown()
        self._set("icon_url", icon)
        self._show_icon()

    def _choose_file(self):
        self.icon_popover.popdown()
        images = Gtk.FileFilter(name="Icons (SVG, PNG)")
        images.add_suffix("svg")
        images.add_suffix("png")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(images)

        def opened(chooser, result):
            try:
                file = chooser.open_finish(result)
            except GLib.Error:
                return
            if file.get_path() and not self.closed:
                self._choose_icon(file.get_path())

        Gtk.FileDialog(title="Choose an icon", filters=filters).open(self.app._window, None, opened)

    # --- the functions of a group ------------------------------------------------------------

    def _preview_section(self):
        """The dial as it shows with this group's list open."""
        self.group_preview = Gtk.DrawingArea(content_height=230)
        self.group_preview.set_margin_bottom(6)
        draw, profile, segment = self.app._draw_group_preview, self.profile, self.segment
        self.group_preview.set_draw_func(
            lambda _area, cr, width, height: draw(profile, segment, cr, width, height))
        section = Adw.PreferencesGroup()
        section.add(self.group_preview)
        return section

    def _items_section(self):
        self.items_section = Adw.PreferencesGroup(
            title="Functions in the group",
            description="Choosing the group on the dial opens them as a list beside it: turn to move the "
            "highlight, tap the centre to choose, hold it to go back.",
        )
        add = Gtk.Button()
        add.add_css_class("suggested-action")
        add.set_child(Adw.ButtonContent(icon_name="list-add-symbolic", label="Add function"))
        add.set_valign(Gtk.Align.CENTER)
        add.connect("clicked", lambda _button: self.app._show_function_library(
            self.profile, self.segment, self._show_items))
        self.items_section.set_header_suffix(add)
        self.item_rows = []
        return self.items_section

    def _show_items(self):
        # An Undo may come after the editor was closed.
        if self.closed:
            return
        with kept_focus(self.items_section):
            for row in self.item_rows:
                self.items_section.remove(row)
            last = len(self.segment.items) - 1
            self.item_rows = [
                self.app._function_row(self.profile, item, index, last, self.segment, self._show_items)
                for index, item in enumerate(self.segment.items)
            ]
            if not self.item_rows:
                empty = Adw.ActionRow(
                    title="No functions yet",
                    subtitle="Add functions from the library or move them here from the dial.",
                )
                empty.add_prefix(Gtk.Image.new_from_icon_name("dialog-information-symbolic"))
                self.item_rows.append(empty)
            for row in self.item_rows:
                self.items_section.add(row)
        self.group_preview.queue_draw()

    # --- the actions of a function ----------------------------------------------------------

    def _choose_held(self, index):
        self.held = [None, *MODIFIER_KEYS][index]
        self._show_triggers()

    def _show_held_summary(self):
        names = [name for name, actions in self.segment.with_modifier.items() if not actions.is_empty()]
        self.held_row.set_subtitle(
            f"Own settings with {' and '.join(names)}" if names
            else "Can differ while a key is held")

    def _actions_changed(self):
        # An Undo may come after the editor was closed.
        if self.closed:
            return
        self._changed()
        self._show_triggers()

    def _show_triggers(self):
        held, segment = self.held, self.segment
        holder = segment if held is None else segment.with_modifier.setdefault(held, ModifierActions())
        with kept_focus(self.page):
            for section in self.trigger_sections:
                self.page.remove(section)
            self.trigger_sections = [self._trigger_section(holder, *trigger) for trigger in TRIGGERS]
            if held is not None:
                self.trigger_sections.insert(0, self._held_step_section(holder))
            elif not segment.turns():
                self.trigger_sections.append(self._launcher_section())
            for section in self.trigger_sections:
                self.page.add(section)
        self._show_held_summary()

    @staticmethod
    def _launcher_section():
        # The driver runs a function with nothing to turn as soon as it
        # is chosen in the menu (select_multifunction_segment).
        section = Adw.PreferencesGroup()
        row = Adw.ActionRow(
            title="Launcher",
            subtitle="Nothing to turn: choosing this function in the radial menu runs its tap action "
            "at once and the dial stays in the menu. Add a turning action to make it a dial function.",
        )
        row.add_prefix(Gtk.Image.new_from_icon_name("system-run-symbolic"))
        section.add(row)
        return section

    def _held_step_section(self, holder):
        def changed(value):
            holder.treshold = int(value) or None
            self._show_held_summary()
            self._changed()

        section = Adw.PreferencesGroup(description=f"{self.held} stays held, so the application sees it too.")
        section.add(_spin_row(
            f"Rotation step with {self.held}",
            "Degrees per action; more degrees give finer control, 0 keeps the function's step",
            holder.treshold or 0, 0, 360, 5, 0, changed,
        ))
        return section

    def _trigger_section(self, holder, field, label, description):
        app, held, title = self.app, self.held, self.segment.title
        if held is not None:
            title = f"{title} with {held}"
            label = f"{label} with {held}"
            description = f"Replaces the function's usual actions while {held} is held"
        section = Adw.PreferencesGroup(title=label, description=description)
        tools = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        tools.append(_icon_button(
            "media-record-symbolic", "Record the keys you press as actions",
            lambda: app._record_macro(holder, field, self._actions_changed)))
        tools.append(_icon_button(
            "list-add-symbolic", "Add action",
            lambda: app._show_step_dialog(holder, field, None, self._actions_changed, title)))
        section.set_header_suffix(tools)
        steps = getattr(holder, field)
        if not steps:
            empty = Adw.ActionRow(
                title="No action",
                subtitle="Press + to add one" if held is None
                else "Press + to add one; without one the usual action runs",
            )
            empty.add_css_class("dim-label")
            section.add(empty)
        for index, step in enumerate(steps):
            section.add(app._step_row(holder, field, index, step, self._actions_changed, title))
        return section
