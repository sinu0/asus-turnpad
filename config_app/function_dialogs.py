"""The dialogs behind the Dial Controls page: the function library, the editor of
one function or group, and the editor of one action."""

import copy
from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from config.labels import (
    EVDEV_CODE_NAMES,
    GROUP_ICON,
    ICON_CHOICES,
    describe_step,
    format_keys,
    keys_to_text,
    order_keys,
    parse_keys,
    segment_icon,
)
from config.labels import MODIFIER_KEYS as MODIFIER_KEY_NAMES
from config.presets import FUNCTION_LIBRARY, LIBRARY_CATEGORIES, pack_for_app, segment_color, variant_summary
from config.schema import (
    DARKTABLE_APP_ID,
    MODIFIER_KEYS,
    MacroStep,
    ModifierActions,
    Segment,
    StepType,
    darktable_colour_labels_segment,
)
from config_app.recorder_dialog import MacroRecorderDialog
from config_app.widgets import (
    _combo_row,
    _icon_button,
    _icon_image,
    _rgba_to_hex,
    _set_icon_image,
    _spin_row,
    _switch_row,
)
from dial_gesture import SCROLL_TRIGGER_DEGREES

TRIGGERS = (
    ("macro_cw", "Turn clockwise", "object-rotate-right-symbolic",
     "Runs once per rotation step. Several actions run from top to bottom."),
    ("macro_ccw", "Turn counter-clockwise", "object-rotate-left-symbolic",
     "Runs once per rotation step. Several actions run from top to bottom."),
    ("macro_center", "Tap", "input-touchpad-symbolic",
     "Tap the centre while the function is active; a function with only a tap "
     "action runs straight from its menu sector"),
)

ACTION_TYPES = (
    ("Keyboard shortcut", StepType.KEYSTROKE),
    ("Media key", StepType.MEDIA),
    ("Volume", StepType.VOLUME),
    ("Brightness", StepType.BRIGHTNESS),
    ("Scroll", StepType.SCROLL),
    ("Command", StepType.SHELL),
    ("Wait", StepType.DELAY),
)


class FunctionDialogs:
    """Mixin of the settings app's Application (main.py), which holds the state."""

    # --- function library -------------------------------------------------------

    def _show_function_library(self, profile, group=None, on_added=None):
        """Functions to add to the menu, or to group's list (one level: no
        groups in a group)."""
        title = "Add a function" if group is None else f"Add to “{group.title}”"
        dialog = Adw.Dialog(title=title, content_width=560, content_height=680)
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        view.add_top_bar(header)
        search = Gtk.SearchEntry()
        search.set_placeholder_text("Search functions")
        search.set_margin_start(12)
        search.set_margin_end(12)
        search.set_margin_bottom(6)
        view.add_top_bar(search)

        page = Adw.PreferencesPage()
        view.set_content(page)
        dialog.set_child(view)
        groups = []

        def add(segment):
            segment.title = self._unique_title(profile, segment.title, group=group)
            if group is None:
                profile.segments.append(segment)
                self._preview_title = segment.title
            else:
                group.items.append(segment)
            dialog.close()
            self._changed()
            if on_added is not None:
                on_added()
            self._toast(f"Added “{segment.title}”")
            if segment.is_group:
                # A new group is empty: open it to add its functions.
                GLib.idle_add(lambda: self._show_function_editor(profile, segment) and False)

        def move_here(segment):
            profile.segments.remove(segment)
            if profile.single_function == segment.title:
                profile.single_function = None
            segment.title = self._unique_title(profile, segment.title, group=group)
            group.items.append(segment)
            dialog.close()
            self._changed()
            if on_added is not None:
                on_added()
            self._toast(f"Moved “{segment.title}” into “{group.title}”")

        def rebuild():
            for section in groups:
                page.remove(section)
            groups.clear()
            query = search.get_text().strip().lower()

            pack = pack_for_app(profile.app_id)
            movable = [segment for segment in profile.segments if not segment.is_group] if group is not None else []
            if movable and not query:
                section = Adw.PreferencesGroup(
                    title="From the dial",
                    description="Moves a function of the radial menu into this group.",
                )
                for segment in movable:
                    row = Adw.ActionRow(title=GLib.markup_escape_text(segment.title))
                    row.add_prefix(_icon_image(segment_icon(segment)))
                    row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
                    row.set_activatable(True)
                    row.connect("activated", lambda _row, segment=segment: move_here(segment))
                    section.add(row)
                page.add(section)
                groups.append(section)

            if pack is not None and not query and group is None:
                section = Adw.PreferencesGroup(title="Pre-programmed")
                variants = [(False, f"Basic {pack.name} functions")]
                if pack.advanced:
                    variants.append((True, f"Advanced {pack.name} functions"))
                for advanced, title in variants:
                    row = Adw.ActionRow(
                        title=title,
                        subtitle=f"{variant_summary(pack, advanced)}: "
                                 + ", ".join(segment.title for segment in pack.segments(advanced)),
                    )
                    row.add_prefix(Gtk.Image.new_from_icon_name("starred-symbolic"))
                    row.set_activatable(True)
                    row.connect("activated", lambda _row, advanced=advanced: (
                        dialog.close(), self._apply_pack(profile, pack, advanced),
                        on_added() if on_added is not None else None))
                    section.add(row)
                page.add(section)
                groups.append(section)

            extras = []
            if profile.app_id == DARKTABLE_APP_ID:
                extras.append(("Darktable", "Colour labels", "bookmark-new-symbolic", "F1 / F2 / F3 colour labels", darktable_colour_labels_segment))
            entries = [
                (preset.category, preset.title, preset.icon_name, preset.description, preset.factory)
                for preset in FUNCTION_LIBRARY
                # One level: no group inside a group.
                if group is None or not preset.factory().is_group
            ] + extras
            categories = list(LIBRARY_CATEGORIES) + (["Darktable"] if extras else [])
            for category in categories:
                rows = [
                    entry for entry in entries
                    if entry[0] == category and (
                        not query or query in entry[1].lower() or query in entry[3].lower()
                    )
                ]
                if not rows:
                    continue
                section = Adw.PreferencesGroup(title=category)
                for _category, title, icon_name, description, factory in rows:
                    row = Adw.ActionRow(title=title, subtitle=description)
                    row.add_prefix(Gtk.Image.new_from_icon_name(icon_name))
                    row.add_suffix(Gtk.Image.new_from_icon_name("list-add-symbolic"))
                    row.set_activatable(True)
                    row.connect("activated", lambda _row, factory=factory: add(factory()))
                    section.add(row)
                page.add(section)
                groups.append(section)

            section = Adw.PreferencesGroup(title="Custom")
            row = Adw.ActionRow(title="Blank function", subtitle="Assign your own shortcuts, scroll or commands")
            row.add_prefix(Gtk.Image.new_from_icon_name("document-new-symbolic"))
            row.set_activatable(True)
            row.connect("activated", lambda _row: add(Segment(title="Custom")))
            section.add(row)
            if group is None:
                row = Adw.ActionRow(
                    title="Group",
                    subtitle="A folder on the dial: choosing it opens a list of more functions beside the dial",
                )
                row.add_prefix(Gtk.Image.new_from_icon_name(GROUP_ICON))
                row.set_activatable(True)
                row.connect("activated", lambda _row: add(Segment(title="Group", items=[])))
                section.add(row)
            page.add(section)
            groups.append(section)

        search.connect("search-changed", lambda _entry: rebuild())
        rebuild()
        dialog.present(self._window)

    # --- function editor ----------------------------------------------------------

    def _show_function_editor(self, profile, segment, group=None, on_close=None):
        """Edit a function, a group (its functions instead of actions) or,
        with group, a function in that group's list."""
        dialog = Adw.Dialog(title=segment.title, content_width=600, content_height=720)
        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        page = Adw.PreferencesPage()
        view.set_content(page)
        dialog.set_child(Adw.ToastOverlay(child=view))
        state = {"groups": [], "item_rows": []}
        siblings = group.items if group is not None else profile.segments

        def changed(rebuild_lists=False):
            self._schedule_save()
            if rebuild_lists:
                build_triggers()
            if segment.is_group:
                group_preview.queue_draw()

        general = Adw.PreferencesGroup(title="Group" if segment.is_group else "Function")
        name = Adw.EntryRow(title="Name")
        name.set_text(segment.title)

        def rename(entry):
            text = entry.get_text().strip()
            if not text or text == segment.title:
                return
            unique = self._unique_title(profile, text, ignore=segment, group=group)
            if group is None and profile.single_function == segment.title:
                profile.single_function = unique
            segment.title = unique
            dialog.set_title(unique)
            show_icon()
            changed()

        name.connect("changed", rename)
        general.add(name)

        colour_row = Adw.ActionRow(title="Colour", subtitle="Identifies the function on the dial")
        colour_button = Gtk.ColorDialogButton.new(Gtk.ColorDialog(with_alpha=False))
        colour_button.set_valign(Gtk.Align.CENTER)
        rgba = Gdk.RGBA()
        position = siblings.index(segment) if segment in siblings else 0
        rgba.parse(segment_color(segment, position))
        colour_button.set_rgba(rgba)

        def colour_changed(button, _param):
            segment.color = _rgba_to_hex(button.get_rgba())
            changed()

        colour_button.connect("notify::rgba", colour_changed)
        colour_row.add_suffix(colour_button)
        general.add(colour_row)

        icon_row = Adw.ActionRow(title="Icon")
        icon_preview = Gtk.Image(pixel_size=20)
        icon_row.add_prefix(icon_preview)
        icon_choices = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=8,
                                   min_children_per_line=8, homogeneous=True)
        icon_popover = Gtk.Popover()
        icon_menu = Gtk.MenuButton(label="Choose…", popover=icon_popover, valign=Gtk.Align.CENTER)
        icon_row.add_suffix(icon_menu)
        icon_row.set_activatable_widget(icon_menu)

        def show_icon():
            icon = segment_icon(segment)
            _set_icon_image(icon_preview, icon)
            automatic = "Automatic: a list" if segment.is_group else "Automatic: matches the function name"
            icon_row.set_subtitle(
                GLib.markup_escape_text(Path(icon).name if icon.startswith("/") else "Your choice")
                if segment.icon_url else automatic
            )

        def choose_icon(icon):
            segment.icon_url = icon
            icon_popover.popdown()
            show_icon()
            changed()

        def choose_file(_button):
            icon_popover.popdown()
            images = Gtk.FileFilter(name="Icons (SVG, PNG)")
            images.add_suffix("svg")
            images.add_suffix("png")
            filters = Gio.ListStore.new(Gtk.FileFilter)
            filters.append(images)
            chooser = Gtk.FileDialog(title="Choose an icon", filters=filters)

            def opened(source, result):
                try:
                    file = source.open_finish(result)
                except GLib.Error:
                    return
                if file is not None and file.get_path():
                    choose_icon(file.get_path())

            chooser.open(self._window, None, opened)

        theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        for icon_name in ICON_CHOICES:
            icon_name = f"{icon_name}-symbolic"
            if not theme.has_icon(icon_name):
                continue
            button = Gtk.Button(icon_name=icon_name, tooltip_text=icon_name.removesuffix("-symbolic"))
            button.add_css_class("flat")
            button.connect("clicked", lambda _button, name=icon_name: choose_icon(name))
            icon_choices.append(button)
        icon_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        automatic = Gtk.Button(label="Automatic (from the name)")
        automatic.connect("clicked", lambda _button: choose_icon(None))
        from_file = Gtk.Button(label="Picture file…")
        from_file.connect("clicked", choose_file)
        icon_box.append(automatic)
        icon_box.append(icon_choices)
        icon_box.append(from_file)
        icon_popover.set_child(icon_box)
        show_icon()
        general.add(icon_row)

        if not segment.is_group:
            general.add(_spin_row(
                "Rotation step",
                f"Degrees per action, at most {SCROLL_TRIGGER_DEGREES} when it scrolls; "
                f"0 uses the global default ({self.config.gesture.default_threshold}°)",
                segment.treshold or 0, 0, 360, 5, 0,
                lambda value: (setattr(segment, "treshold", int(value) or None), changed()),
            ))
        general.add(_switch_row(
            "Show on the dial" if group is None else "Show in the list", None, segment.enabled,
            lambda active: (setattr(segment, "enabled", active), changed()),
        ))

        def set_look(key, value):
            if value is None:
                segment.overlay.pop(key, None)
            else:
                segment.overlay[key] = value
            changed()

        def inherited(key):
            value = profile.overlay.get(key, getattr(self.config.overlay, key))
            return group.overlay.get(key, value) if group is not None else value

        general.add(self._dial_look_expander(
            "Where and how the dial shows while this group's list is open or one of its functions is selected"
            if segment.is_group else "Where and how the dial shows while this function is selected",
            segment.overlay.get, set_look, "As group" if group is not None else "As profile", inherited,
        ))

        if segment.is_group:
            # The dial as it shows with this group's list open.
            group_preview = Gtk.DrawingArea(content_height=230)
            group_preview.set_margin_bottom(6)
            group_preview.set_draw_func(lambda _area, cr, width, height:
                                        self._draw_group_preview(profile, segment, cr, width, height))
            preview_group = Adw.PreferencesGroup()
            preview_group.add(group_preview)
            page.add(preview_group)

            items = Adw.PreferencesGroup(
                title="Functions in the group",
                description="Choosing the group on the dial opens them as a list beside it: turn to move the "
                "highlight, tap the centre to choose, hold it to go back.",
            )
            add = Gtk.Button()
            add.add_css_class("suggested-action")
            add.set_child(Adw.ButtonContent(icon_name="list-add-symbolic", label="Add function"))
            add.set_valign(Gtk.Align.CENTER)
            add.connect("clicked", lambda _button: self._show_function_library(profile, segment, build_items))
            items.set_header_suffix(add)

            def build_items():
                for row in state["item_rows"]:
                    items.remove(row)
                rows = [
                    self._function_row(profile, item, index, len(segment.items) - 1, segment, build_items)
                    for index, item in enumerate(segment.items)
                ]
                if not rows:
                    empty = Adw.ActionRow(
                        title="No functions yet",
                        subtitle="Add functions from the library or move them here from the dial.",
                    )
                    empty.add_prefix(Gtk.Image.new_from_icon_name("dialog-information-symbolic"))
                    rows.append(empty)
                for row in rows:
                    items.add(row)
                state["item_rows"] = rows
                group_preview.queue_draw()

            build_items()
            # The functions first: they are what a group is for.
            page.add(items)
            page.add(general)
            dialog.connect("closed", lambda _dialog: self._changed())
            dialog.present(self._window)
            return

        page.add(general)

        value_group = Adw.PreferencesGroup(
            title="Live value",
            description="Optional shell command whose output is shown in the dial centre, e.g. the volume level.",
        )
        value_row = Adw.EntryRow(title="Value command")
        value_row.set_text(segment.value_command or "")
        value_row.connect("changed", lambda entry: (setattr(segment, "value_command", entry.get_text().strip() or None), changed()))
        value_group.add(value_row)
        unit_row = Adw.EntryRow(title="Unit (use % for a level gauge)")
        unit_row.set_text(segment.unit or "")
        unit_row.connect("changed", lambda entry: (setattr(segment, "unit", entry.get_text().strip() or None), changed()))
        value_group.add(unit_row)
        page.add(value_group)

        # The trigger groups below show the plain actions or those while a
        # keyboard key is held (Segment.with_modifier).
        held_keys = [None, *MODIFIER_KEYS]
        held_group = Adw.PreferencesGroup(
            title="Keyboard keys",
            description="Holding Ctrl, Shift or Alt on the keyboard while turning or tapping can run other "
            "actions or use another rotation step. The key stays held, so the application sees it too.",
        )
        held_row = _combo_row(
            "Actions for", None, ["No key held", *(f"{name} held" for name in MODIFIER_KEYS)], 0,
            lambda index: (state.update(held=held_keys[index]), build_triggers()),
        )
        held_group.add(held_row)
        page.add(held_group)

        def held_summary():
            names = [name for name, actions in segment.with_modifier.items() if not actions.is_empty()]
            held_row.set_subtitle(f"Own settings with {' and '.join(names)}" if names else "Only actions without a key")

        def build_triggers():
            for group in state["groups"]:
                page.remove(group)
            state["groups"] = []
            held_summary()
            held = state.get("held")
            holder = segment if held is None else segment.with_modifier.setdefault(held, ModifierActions())
            title = segment.title if held is None else f"{segment.title} with {held}"
            # The driver runs a function with nothing to turn as soon as it
            # is chosen in the menu (select_multifunction_segment).
            if held is None and not segment.turns():
                kind = Adw.PreferencesGroup()
                row = Adw.ActionRow(
                    title="Launcher",
                    subtitle="Nothing to turn: choosing this function in the radial menu runs its tap action "
                    "at once and the dial stays in the menu. Add a turning action to make it a dial function.",
                )
                row.add_prefix(Gtk.Image.new_from_icon_name("system-run-symbolic"))
                kind.add(row)
                page.add(kind)
                state["groups"].append(kind)
            if held is not None:
                step_group = Adw.PreferencesGroup()
                step_group.add(_spin_row(
                    f"Rotation step with {held}",
                    "Degrees per action; more degrees give finer control, 0 keeps the function's step",
                    holder.treshold or 0, 0, 360, 5, 0,
                    lambda value: (setattr(holder, "treshold", int(value) or None), held_summary(), changed()),
                ))
                page.add(step_group)
                state["groups"].append(step_group)
            for field, label, icon_name, description in TRIGGERS:
                if held is not None:
                    label = f"{label} with {held}"
                    description = f"Instead of the actions above while {held} is held"
                group = Adw.PreferencesGroup(title=label, description=description)
                add = _icon_button(
                    "list-add-symbolic", "Add action",
                    lambda field=field: self._show_step_dialog(
                        holder, field, None, lambda: changed(True), title
                    ),
                )
                record = _icon_button(
                    "media-record-symbolic", "Record the keys you press as actions",
                    lambda holder=holder, field=field: self._record_macro(holder, field, lambda: changed(True)),
                )
                tools = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
                tools.append(record)
                tools.append(add)
                group.set_header_suffix(tools)
                steps = getattr(holder, field)
                if not steps:
                    empty = Adw.ActionRow(
                        title="No action",
                        subtitle="Press + to add one" if held is None
                        else "Press + to add one; without one the usual action runs",
                    )
                    empty.add_css_class("dim-label")
                    group.add(empty)
                for index, step in enumerate(steps):
                    group.add(self._step_row(holder, field, index, step, lambda: changed(True), title))
                page.add(group)
                state["groups"].append(group)

        build_triggers()

        def closed(_dialog):
            self._changed()
            if on_close is not None:
                on_close()

        dialog.connect("closed", closed)
        dialog.present(self._window)

    def _record_macro(self, holder, field, changed):
        """Record keys from the keyboard into holder's macro field (append or replace)."""
        steps = getattr(holder, field)

        def done(recorded, replace):
            if replace:
                steps[:] = recorded
            else:
                steps.extend(recorded)
            changed()

        MacroRecorderDialog(self._window, len(steps), done).present()

    def _step_row(self, segment, field, index, step, changed, title=None):
        steps = getattr(segment, field)
        row = Adw.ActionRow(title=GLib.markup_escape_text(describe_step(step)))
        row.set_subtitle(GLib.markup_escape_text(self._step_hint(step)))
        row.add_prefix(Gtk.Image.new_from_icon_name(self._icon_for_step(step)))
        row.set_activatable(True)
        row.set_tooltip_text("Click to edit")
        row.connect("activated", lambda _row: self._show_step_dialog(segment, field, index, changed, title))

        def move(offset):
            target = index + offset
            if 0 <= target < len(steps):
                steps[index], steps[target] = steps[target], steps[index]
                changed()

        def remove():
            if 0 <= index < len(steps):
                del steps[index]
                changed()

        if len(steps) > 1:
            up = _icon_button("go-up-symbolic", "Run earlier", lambda: move(-1))
            up.set_sensitive(index > 0)
            row.add_suffix(up)
            down = _icon_button("go-down-symbolic", "Run later", lambda: move(1))
            down.set_sensitive(index < len(steps) - 1)
            row.add_suffix(down)
        row.add_suffix(_icon_button("user-trash-symbolic", "Remove action", remove, "error"))
        return row

    @staticmethod
    def _icon_for_step(step):
        icons = {
            StepType.KEYSTROKE: "input-keyboard-symbolic",
            StepType.SCROLL: "view-continuous-symbolic",
            StepType.MEDIA: "media-playback-start-symbolic",
            StepType.BRIGHTNESS: "display-brightness-symbolic",
            StepType.VOLUME: "audio-volume-high-symbolic",
            StepType.COMMAND: "utilities-terminal-symbolic",
            StepType.SHELL: "utilities-terminal-symbolic",
            StepType.DELAY: "alarm-symbolic",
        }
        return icons.get(step.type, "emblem-system-symbolic")

    @staticmethod
    def _step_hint(step):
        if step.type in (StepType.KEYSTROKE, StepType.MEDIA):
            return f"Shortcut: {format_keys(step.keys)}"
        if step.type is StepType.SCROLL:
            axis = "Horizontal" if step.axis == "horizontal" else "Vertical"
            held = f" with {format_keys(step.modifiers)} held" if step.modifiers else ""
            return f"{axis} scroll, {step.value or 120} units{held}"
        if step.type is StepType.VOLUME:
            return "System audio level"
        if step.type is StepType.BRIGHTNESS:
            return "Display brightness"
        if step.type is StepType.COMMAND:
            return " ".join([step.program or "", *(step.args or [])]).strip() or "Choose a program"
        if step.type is StepType.SHELL:
            return step.script or "Enter a command"
        if step.type is StepType.DELAY:
            return "Pause between steps"
        return step.type.value

    @staticmethod
    def _event_keys(keyval, keycode, state):
        """Translate a captured key press into the evdev names the driver uses.

        Returns [] for a modifier on its own (the rest of the shortcut is
        still to come) and None for a key the driver cannot send. The
        hardware keycode (evdev code + 8) names the physical key, which is
        what the driver presses; the key symbol is only the fallback.
        """
        modifiers = []
        if state & Gdk.ModifierType.CONTROL_MASK:
            modifiers.append("KEY_LEFTCTRL")
        if state & Gdk.ModifierType.SHIFT_MASK:
            modifiers.append("KEY_LEFTSHIFT")
        if state & Gdk.ModifierType.ALT_MASK:
            modifiers.append("KEY_LEFTALT")
        if state & Gdk.ModifierType.SUPER_MASK:
            modifiers.append("KEY_LEFTMETA")

        key = EVDEV_CODE_NAMES.get(keycode - 8)
        if key in MODIFIER_KEY_NAMES:
            return []
        if key and key != "KEY_RESERVED":
            return [*modifiers, key]

        name = Gdk.keyval_name(Gdk.keyval_to_lower(keyval)) or ""
        special = {
            "Return": "KEY_ENTER",
            "KP_Enter": "KEY_ENTER",
            "Escape": "KEY_ESC",
            "BackSpace": "KEY_BACKSPACE",
            "Tab": "KEY_TAB",
            "ISO_Left_Tab": "KEY_TAB",
            "space": "KEY_SPACE",
            "Delete": "KEY_DELETE",
            "Insert": "KEY_INSERT",
            "Home": "KEY_HOME",
            "End": "KEY_END",
            "Page_Up": "KEY_PAGEUP",
            "Page_Down": "KEY_PAGEDOWN",
            "Left": "KEY_LEFT",
            "Right": "KEY_RIGHT",
            "Up": "KEY_UP",
            "Down": "KEY_DOWN",
            "bracketleft": "KEY_LEFTBRACE",
            "bracketright": "KEY_RIGHTBRACE",
            "braceleft": "KEY_LEFTBRACE",
            "braceright": "KEY_RIGHTBRACE",
            "minus": "KEY_MINUS",
            "underscore": "KEY_MINUS",
            "equal": "KEY_EQUAL",
            "plus": "KEY_EQUAL",
            "comma": "KEY_COMMA",
            "less": "KEY_COMMA",
            "period": "KEY_DOT",
            "greater": "KEY_DOT",
            "slash": "KEY_SLASH",
            "semicolon": "KEY_SEMICOLON",
            "apostrophe": "KEY_APOSTROPHE",
            "grave": "KEY_GRAVE",
            "backslash": "KEY_BACKSLASH",
            "KP_Add": "KEY_KPPLUS",
            "KP_Subtract": "KEY_KPMINUS",
            "XF86AudioMute": "KEY_MUTE",
            "XF86AudioPlay": "KEY_PLAYPAUSE",
            "XF86AudioNext": "KEY_NEXTSONG",
            "XF86AudioPrev": "KEY_PREVIOUSSONG",
            "XF86AudioRaiseVolume": "KEY_VOLUMEUP",
            "XF86AudioLowerVolume": "KEY_VOLUMEDOWN",
        }
        if len(name) == 1 and name.isalpha():
            key = f"KEY_{name.upper()}"
        elif len(name) == 1 and name.isdigit():
            key = f"KEY_{name}"
        elif name.startswith("F") and name[1:].isdigit() and 1 <= int(name[1:]) <= 24:
            key = f"KEY_{name}"
        else:
            key = special.get(name)
        if not key:
            return None
        return [*modifiers, key]

    @staticmethod
    def _is_laptop_hotkey(key):
        """Volume, brightness and similar keys that laptops put on the F keys."""
        code = next((code for code, name in EVDEV_CODE_NAMES.items() if name == key), 0)
        return code >= 113 and not 183 <= code <= 194 and key not in MODIFIER_KEY_NAMES

    @staticmethod
    def _boxed_list(row):
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        rows.add_css_class("boxed-list")
        rows.append(row)
        return rows

    @staticmethod
    def _shortcut_help_button():
        text = (
            "<b>One action presses one shortcut.</b> All its keys go down together "
            "(Ctrl, Shift, Alt and Super first) and are released again.\n\n"
            "<b>Three ways to set it</b>\n"
            "• <b>Record:</b> click the field and press the whole shortcut, "
            "e.g. hold Ctrl and press F12.\n"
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
        label = Gtk.Label(label=text, use_markup=True, wrap=True, xalign=0, max_width_chars=48)
        for side in ("top", "bottom", "start", "end"):
            getattr(label, f"set_margin_{side}")(12)
        button = Gtk.MenuButton(icon_name="help-about-symbolic", popover=Gtk.Popover(child=label))
        button.set_tooltip_text("How shortcuts work")
        button.set_valign(Gtk.Align.CENTER)
        button.add_css_class("flat")
        return button

    def _show_step_dialog(self, segment, field, index, changed, title=None):
        """Edit a step of segment's field (or of a ModifierActions; title names it)."""
        steps = getattr(segment, field)
        original = steps[index] if index is not None and 0 <= index < len(steps) else None
        step = copy.deepcopy(original) if original else MacroStep(type=StepType.KEYSTROKE, keys=[])
        trigger = {"macro_cw": "turning clockwise", "macro_ccw": "turning counter-clockwise",
                   "macro_center": "tapping"}[field]

        dialog = Adw.Dialog(title="Edit action" if original else "New action", content_width=560, content_height=640)
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(False)
        header.set_show_start_title_buttons(False)
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda _button: dialog.close())
        header.pack_start(cancel)
        save = Gtk.Button(label="Save")
        save.add_css_class("suggested-action")
        header.pack_end(save)
        view.add_top_bar(header)
        page = Adw.PreferencesPage()
        view.set_content(page)
        dialog.set_child(Adw.ToastOverlay(child=view))

        basics = Adw.PreferencesGroup(
            title=GLib.markup_escape_text(f"{title or segment.title} — {trigger}"),
            description="The label appears as a hint below the dial.",
        )
        shown_type = step.type
        # Older volume/brightness steps press a key combination (for example
        # Shift + Volume up for fine steps); edit them as shortcuts so the
        # combination survives saving.
        if step.type in (StepType.VOLUME, StepType.BRIGHTNESS) and step.keys and step.direction is None:
            shown_type = StepType.KEYSTROKE
        # Commands of an application come from imports and assistants: kept, but not offered for other steps.
        types = (("Application command", StepType.APP), *ACTION_TYPES) if step.type is StepType.APP else ACTION_TYPES
        selected_type = next((position for position, (_label, kind) in enumerate(types) if kind is shown_type), 0)
        type_row = Adw.ComboRow(title="Action", model=Gtk.StringList.new([label for label, _kind in types]))
        type_row.set_selected(selected_type)
        basics.add(type_row)
        app_command_row = Adw.ActionRow(title="Command", subtitle=GLib.markup_escape_text(step.command or ""))
        basics.add(app_command_row)
        label_row = Adw.EntryRow(title="Label (optional)")
        label_row.set_text(step.title or "")
        basics.add(label_row)
        page.add(basics)

        # Keyboard shortcut ---------------------------------------------------------
        key_state = {"keys": list(step.keys or []), "listening": False, "note": None}
        shortcut_group = Adw.PreferencesGroup(
            title="Shortcut",
            description="Keys pressed together. Record them, click them below or type them, e.g. Ctrl+F12.",
        )
        shortcut_group.set_header_suffix(self._shortcut_help_button())
        # One box keeps the order; a group puts its rows before other widgets.
        shortcut_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        shortcut_group.add(shortcut_box)
        capture = Gtk.Button()
        capture.add_css_class("proart-key-capture")
        capture.set_tooltip_text("Click here, then press the whole shortcut, e.g. hold Ctrl and press F12")
        shortcut_box.append(capture)
        capture_hint = Gtk.Label(xalign=0, wrap=True)
        capture_hint.add_css_class("caption")
        capture_hint.add_css_class("dim-label")
        capture_hint.set_margin_top(6)
        capture_hint.set_margin_bottom(6)
        shortcut_box.append(capture_hint)
        key_names = Adw.EntryRow(title="Or type keys joined by +, e.g. F12, Ctrl+F12, Alt+Left")
        shortcut_box.append(self._boxed_list(key_names))
        key_buttons = []
        media_buttons = []
        syncing = {"active": False}

        def refresh_shortcut(update_entry=True):
            syncing["active"] = True
            keys = key_state["keys"]
            if key_state["listening"]:
                capture.set_label("Press the keys now…")
                capture.add_css_class("listening")
            else:
                capture.set_label(format_keys(keys) if keys else "Click to record a shortcut")
                capture.remove_css_class("listening")
            if key_state["note"]:
                capture_hint.set_text(key_state["note"])
            elif key_state["listening"]:
                capture_hint.set_text("Recording: press the whole shortcut, e.g. hold Ctrl and press F12. "
                                      "Desktop shortcuts are paused meanwhile; click elsewhere to stop.")
            else:
                capture_hint.set_text("Click the field above to record a shortcut from your keyboard.")
            for code, button in key_buttons:
                button.set_active(code in keys)
            for codes, button in media_buttons:
                button.set_active(keys == codes)
            media_group.set_description(
                GLib.markup_escape_text(f"Chosen: {format_keys(keys)}") if keys else "Choose one key."
            )
            if update_entry:
                key_names.set_text(keys_to_text(keys))
                key_names.remove_css_class("error")
            syncing["active"] = False

        def set_listening(listening):
            key_state["listening"] = listening
            if listening:
                key_state["note"] = None
            # Desktop shortcuts (a drop-down terminal on F12, screenshots)
            # would take the keys first; GNOME asks once for permission.
            native = capture.get_native()
            surface = native.get_surface() if native else None
            if isinstance(surface, Gdk.Toplevel):
                if listening:
                    surface.inhibit_system_shortcuts(None)
                else:
                    surface.restore_system_shortcuts()
            refresh_shortcut(update_entry=False)

        controller = Gtk.EventControllerKey.new()

        def capture_key(_controller, keyval, keycode, state):
            captured = self._event_keys(keyval, keycode, state)
            if captured == []:
                return True
            if captured is None:
                key_state["note"] = "This key can't be recorded. Type its name in the field below, e.g. F12."
            else:
                key_state["keys"] = captured
                key_state["note"] = (
                    "Recorded a special key. If you meant an F key, hold Fn while pressing it, "
                    "or type it below, e.g. F12."
                    if self._is_laptop_hotkey(captured[-1])
                    else "Recorded. Press other keys to replace it, or click elsewhere."
                )
            key_state["listening"] = False
            refresh_shortcut()
            return True

        controller.connect("key-pressed", capture_key)
        capture.add_controller(controller)
        focus = Gtk.EventControllerFocus.new()
        focus.connect("enter", lambda _controller: set_listening(True))
        focus.connect("leave", lambda _controller: set_listening(False))
        capture.add_controller(focus)
        capture.connect("clicked", lambda _button: set_listening(True))
        capture.connect("unmap", lambda _button: set_listening(False))

        def names_changed(entry):
            if syncing["active"]:
                return
            keys, unknown = parse_keys(entry.get_text())
            key_state["keys"] = keys
            if unknown:
                entry.add_css_class("error")
                key_state["note"] = (
                    f"Unknown key: {', '.join(unknown)}. Use names such as Ctrl, Shift, Alt, Super, "
                    "A–Z, 0–9, F1–F24, Left, Up, Home, End, PgUp, PgDn, Del, Esc, Enter, Space, Tab."
                )
            else:
                entry.remove_css_class("error")
                key_state["note"] = None
            refresh_shortcut(update_entry=False)

        key_names.connect("changed", names_changed)

        def key_board(choices):
            board = Gtk.FlowBox()
            board.set_selection_mode(Gtk.SelectionMode.NONE)
            board.set_max_children_per_line(10)
            board.set_homogeneous(True)
            board.set_margin_top(8)
            for label, code in choices:
                button = Gtk.ToggleButton(label=label)
                button.add_css_class("proart-key-choice")
                button.set_tooltip_text(f"Part of the shortcut while highlighted ({keys_to_text([code])})")
                key_buttons.append((code, button))

                def toggle_key(widget, key=code):
                    if syncing["active"]:
                        return
                    keys = [entry for entry in key_state["keys"] if entry != key]
                    if widget.get_active():
                        keys.append(key)
                    key_state["keys"] = order_keys(keys)
                    key_state["note"] = None
                    refresh_shortcut()

                button.connect("toggled", toggle_key)
                board.append(button)
            return board

        shortcut_box.append(key_board((
            ("Ctrl", "KEY_LEFTCTRL"), ("Shift", "KEY_LEFTSHIFT"), ("Alt", "KEY_LEFTALT"),
            ("Super", "KEY_LEFTMETA"), ("[", "KEY_LEFTBRACE"), ("]", "KEY_RIGHTBRACE"),
            ("=", "KEY_EQUAL"), ("-", "KEY_MINUS"), ("Z", "KEY_Z"), ("Y", "KEY_Y"),
            ("←", "KEY_LEFT"), ("→", "KEY_RIGHT"), ("↑", "KEY_UP"), ("↓", "KEY_DOWN"),
            ("PgUp", "KEY_PAGEUP"), ("PgDn", "KEY_PAGEDOWN"), ("Space", "KEY_SPACE"),
            ("Enter", "KEY_ENTER"), ("Tab", "KEY_TAB"), ("Esc", "KEY_ESC"),
        )))
        more_choices = (
            *((f"F{number}", f"KEY_F{number}") for number in range(1, 13)),
            ("Home", "KEY_HOME"), ("End", "KEY_END"), ("Ins", "KEY_INSERT"), ("Del", "KEY_DELETE"),
            ("Bksp", "KEY_BACKSPACE"), ("Print", "KEY_SYSRQ"), (",", "KEY_COMMA"), (".", "KEY_DOT"),
            ("/", "KEY_SLASH"), (";", "KEY_SEMICOLON"), ("'", "KEY_APOSTROPHE"), ("\\", "KEY_BACKSLASH"),
        )
        more_keys = Adw.ExpanderRow(title="More keys", subtitle="F1–F12, Home, End, Delete, Backspace, Print…")
        more_keys.add_row(key_board(more_choices))
        more_keys.set_expanded(any(code in key_state["keys"] for _label, code in more_choices))
        more_list = self._boxed_list(more_keys)
        more_list.set_margin_top(8)
        shortcut_box.append(more_list)
        page.add(shortcut_group)

        media_group = Adw.PreferencesGroup(title="Media keys")
        media_box = Gtk.FlowBox()
        media_box.set_selection_mode(Gtk.SelectionMode.NONE)
        media_box.set_max_children_per_line(4)
        for label, keys in (
            ("Mute", ["KEY_MUTE"]),
            ("Play / Pause", ["KEY_PLAYPAUSE"]),
            ("Next track", ["KEY_NEXTSONG"]),
            ("Previous track", ["KEY_PREVIOUSSONG"]),
            ("Stop", ["KEY_STOPCD"]),
            ("Mic mute", ["KEY_MICMUTE"]),
            ("Kbd light +", ["KEY_KBDILLUMUP"]),
            ("Kbd light −", ["KEY_KBDILLUMDOWN"]),
        ):
            button = Gtk.ToggleButton(label=label)
            button.add_css_class("proart-key-choice")
            media_buttons.append((keys, button))

            def choose_media(widget, shortcut=keys):
                if syncing["active"]:
                    return
                key_state["keys"] = list(shortcut) if widget.get_active() else []
                refresh_shortcut()

            button.connect("toggled", choose_media)
            media_box.append(button)
        media_group.add(media_box)
        page.add(media_group)

        # Direction / amount ----------------------------------------------------------
        amount_group = Adw.PreferencesGroup(title="Direction")
        direction_names = Gtk.StringList.new(["Up", "Down"])
        direction_row = Adw.ComboRow(title="Direction", model=direction_names)
        default_down = field == "macro_ccw"
        if step.direction is not None:
            default_down = step.direction in ("down", "counterclockwise", "left")
        direction_row.set_selected(1 if default_down else 0)
        amount_group.add(direction_row)
        amount_row = Adw.SpinRow.new_with_range(1, 2000, 1)
        amount_row.set_title("Amount")
        amount_row.set_value(step.value if isinstance(step.value, int) and step.value > 0 else 1)
        amount_group.add(amount_row)
        axis_row = Adw.ComboRow(title="Scroll axis", model=Gtk.StringList.new(["Vertical", "Horizontal"]))
        axis_row.set_selected(1 if step.axis == "horizontal" else 0)
        amount_group.add(axis_row)
        held_row = Adw.ActionRow(title="Hold while scrolling", subtitle="Ctrl turns scrolling into zoom in most apps")
        held_buttons = {}
        held_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        held_box.set_valign(Gtk.Align.CENTER)
        for label, code in (("Ctrl", "KEY_LEFTCTRL"), ("Shift", "KEY_LEFTSHIFT"), ("Alt", "KEY_LEFTALT")):
            button = Gtk.ToggleButton(label=label)
            button.add_css_class("proart-key-choice")
            button.set_active(code in (step.modifiers or []))
            held_buttons[code] = button
            held_box.append(button)
        held_row.add_suffix(held_box)
        amount_group.add(held_row)
        page.add(amount_group)

        command_group = Adw.PreferencesGroup(
            title="Command",
            description="Runs through the shell. Prefer a shortcut when one exists.",
        )
        command_row = Adw.EntryRow(title="Command, e.g. gnome-calculator or ~/bin/my-script.sh")
        command_row.set_text(step.script or " ".join([step.program or "", *(step.args or [])]).strip())
        command_group.add(command_row)
        page.add(command_group)

        delay_group = Adw.PreferencesGroup(title="Wait")
        delay_row = Adw.SpinRow.new_with_range(0, 10, 0.05)
        delay_row.set_title("Seconds")
        delay_row.set_digits(2)
        delay_row.set_value(step.duration or 0.1)
        delay_group.add(delay_row)
        page.add(delay_group)

        def current_type():
            return types[type_row.get_selected()][1]

        def refresh_fields(*_args):
            action = current_type()
            app_command_row.set_visible(action is StepType.APP)
            shortcut_group.set_visible(action in (StepType.KEYSTROKE, StepType.APP))
            shortcut_group.set_title(
                "Shortcut without the application's add-on (optional)" if action is StepType.APP else "Shortcut")
            media_group.set_visible(action is StepType.MEDIA)
            amount_group.set_visible(action in (StepType.VOLUME, StepType.BRIGHTNESS, StepType.SCROLL))
            amount_row.set_title("Scroll units (120 = one notch)" if action is StepType.SCROLL else "Repeat")
            amount_row.set_subtitle("" if action is StepType.SCROLL else "Times per rotation step")
            horizontal = axis_row.get_selected() == 1
            names = {
                StepType.VOLUME: ["Louder", "Quieter"],
                StepType.BRIGHTNESS: ["Brighter", "Dimmer"],
            }.get(action, ["Right", "Left"] if horizontal else ["Up", "Down"])
            selected = direction_row.get_selected()
            direction_names.splice(0, direction_names.get_n_items(), names)
            direction_row.set_selected(selected)
            axis_row.set_visible(action is StepType.SCROLL)
            held_row.set_visible(action is StepType.SCROLL)
            command_group.set_visible(action in (StepType.SHELL, StepType.COMMAND))
            delay_group.set_visible(action is StepType.DELAY)
            if action is StepType.SCROLL and amount_row.get_value() < 10:
                amount_row.set_value(120)

        type_row.connect("notify::selected", refresh_fields)
        axis_row.connect("notify::selected", refresh_fields)
        refresh_shortcut()
        refresh_fields()

        def accept(_button):
            action = current_type()
            keys = [key for key in key_state["keys"] if key]
            if action in (StepType.KEYSTROKE, StepType.MEDIA) and not keys:
                self._toast("Press or choose a shortcut first")
                return
            if action in (StepType.SHELL, StepType.COMMAND) and not command_row.get_text().strip():
                self._toast("Enter a command first")
                return
            down = direction_row.get_selected() == 1
            result = MacroStep(type=StepType.SHELL if action is StepType.COMMAND else action)
            result.title = label_row.get_text().strip() or None
            if action in (StepType.KEYSTROKE, StepType.MEDIA):
                result.keys = keys
            elif action is StepType.APP:
                result.command, result.keys = step.command, keys or None
            elif action in (StepType.VOLUME, StepType.BRIGHTNESS):
                result.direction = "down" if down else "up"
                result.value = amount_row.get_value_as_int()
            elif action is StepType.SCROLL:
                result.direction = "counterclockwise" if down else "clockwise"
                result.value = amount_row.get_value_as_int()
                result.axis = "horizontal" if axis_row.get_selected() == 1 else None
                held = [code for code, button in held_buttons.items() if button.get_active()]
                result.modifiers = held or None
            elif action in (StepType.SHELL, StepType.COMMAND):
                result.script = command_row.get_text().strip()
            elif action is StepType.DELAY:
                result.duration = round(delay_row.get_value(), 2)
            # The step itself: another one of the list may be equal to it.
            position = next((place for place, item in enumerate(steps) if item is original), len(steps))
            steps[position:position + 1] = [result]
            dialog.close()
            changed()

        save.connect("clicked", accept)
        dialog.present(self._window)
