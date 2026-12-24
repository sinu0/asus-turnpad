"""The editor of one SpaceMouse key: what it does when pressed and held."""

import copy
from types import SimpleNamespace

from gi.repository import Adw, Gtk

from config.labels import keys_to_text, parse_keys
from config.schema import SPACEMOUSE_LABEL_MAX, SpaceMouseButton
from config_app import spacemouse as sm
from config_app import spacemouse_extra as sx
from config_app.editor_dialog import EditorDialog
from config_app.kept_focus import kept_focus
from config_app.spacemouse_ui import ActionExtras
from config_app.widgets import _button_row, _switch_row


class SpaceMouseButtonDialog(EditorDialog):
    """Edits the key with the raw button ``index`` in the scope and layer the
    SpaceMouse page shows. A key the device itself tells a short from a long
    press (function keys, T, R…) has two raw buttons: a press action for each,
    no hold."""

    def __init__(self, app, index):
        model, key_rows = app._spacemouse_key_rows()
        self.key_row = sm.row_for_index(key_rows, index)
        self.indexes = self.key_row.indexes if self.key_row is not None else (index,)
        self.profile = app._sm_scope
        self.layer = app._sm_layer
        super().__init__(app, self._title(index), 560, 700)
        # Per raw button: the actions being edited, what was last saved (an
        # action that is not valid yet, hold keys without keys, is not saved,
        # the previous one stays) and the label.
        self.states = {number: self._state(number) for number in self.indexes}
        self.sections = []
        scoped = self.profile is not None or self.layer is not None
        if scoped:
            self.page.add(self._scope_section())
        self._add_sections()
        if not scoped:
            self.page.add(self._reset_section())
        elif not self._owned():
            self._set_sensitive(False)

    def _title(self, index):
        key_row = self.key_row
        title = key_row.title if key_row is not None else f"Button {index}"
        if key_row is not None and key_row.dual:
            title = f"{title} · buttons {self.indexes[0]} and {self.indexes[1]}"
        elif key_row is not None and key_row.key is not None:
            title = f"{title} · button {index}"
        return f"{title} · layer “{self.layer}”" if self.layer is not None else title

    def _state(self, number):
        current, _source = sx.current_binding(self.app.config, self.profile, self.layer, number)
        working = {
            "press": copy.deepcopy(current.press) if current else None,
            "hold": copy.deepcopy(current.hold) if current else None,
        }
        return {"working": working, "stored": copy.deepcopy(working), "label": current.label if current else ""}

    def _commit(self, number):
        # An Undo may come after the editor was closed.
        if self.closed:
            return
        state = self.states[number]
        for slot, action in state["working"].items():
            if sm.is_valid(action):
                state["stored"][slot] = copy.deepcopy(action)
        button = SpaceMouseButton(
            press=copy.deepcopy(state["stored"]["press"]), hold=copy.deepcopy(state["stored"]["hold"]),
            label=state["label"],
        )
        sx.store_binding(self.app.config, self.profile, self.layer, number, button)
        self.app._spacemouse_changed()

    # --- the scope's own binding ------------------------------------------------------------

    def _owned(self):
        return any(sx.owns(self.app.config, self.profile, self.layer, number) for number in self.indexes)

    def _scope_section(self):
        profile, layer = self.profile, self.layer
        if layer is not None:
            title = f"Own binding in the layer “{layer}”" + (f" for {profile.name}" if profile is not None else "")
            below = "what All applications or the base map says" if profile is not None else "the base map says"
        else:
            title, below = f"Own binding for {profile.name}", "what All applications says"
        section = Adw.PreferencesGroup()
        section.add(_switch_row(title, f"Off: the key does {below}", self._owned(), self._own_binding))
        return section

    def _own_binding(self, active):
        self._set_sensitive(active)
        for number in self.indexes:
            if active:
                self._commit(number)
            else:
                sx.drop_binding(self.app.config, self.profile, self.layer, number)
        self.app._spacemouse_changed()

    def _set_sensitive(self, sensitive):
        for section in self.sections:
            section.set_sensitive(sensitive)

    def _reset_section(self):
        section = Adw.PreferencesGroup()
        reset = _button_row("Reset to default", "edit-undo-symbolic")
        reset.connect("activated", lambda _row: self._reset())
        section.add(reset)
        return section

    def _reset(self):
        for number in self.indexes:
            sm.reset_global_button(self.app.config, number)
        self.app._spacemouse_changed()
        self.dialog.close()

    # --- the actions ------------------------------------------------------------------------

    def _add_sections(self):
        if self.key_row is not None and self.key_row.dual:
            self._add_section(self.indexes[0], "press", "Short press", "Runs when the key is tapped.")
            self._add_section(
                self.indexes[1], "press", "Long press",
                "The device decides: hold the key for about 1 s. Runs when it reports the long press.",
            )
            return
        self._add_section(
            self.indexes[0], "press", "Press",
            "Runs when the button goes down; a modifier stays held until it is released.",
        )
        self._add_section(
            self.indexes[0], "hold", "Hold", "Runs instead when the button stays down for the long-press time.")

    def _add_section(self, number, slot, title, description):
        section = ActionSection(
            self.app, self.states[number]["working"], slot, title, description,
            f"Button {number} · {title}", lambda: self._commit(number),
        )
        self.parts += [section, section.extras]
        if slot == "press":
            section.group.add(self._label_row(number))
        self.sections.append(section.group)
        self.page.add(section.group)

    def _label_row(self, number):
        state = self.states[number]
        row = Adw.EntryRow(title="Label on the screen (empty: automatic)")
        row.set_show_apply_button(True)
        row.set_text(state["label"])

        def applied(row):
            state["label"] = row.get_text().strip()[:SPACEMOUSE_LABEL_MAX]
            row.set_text(state["label"])
            self._commit(number)

        row.connect("apply", applied)
        return row


class ActionSection:
    """One of Press and Hold in ``group``: the action type and the fields of the
    chosen type. They edit ``working[slot]``; ``commit()`` saves it. ``name``
    heads the dialog of a single step."""

    def __init__(self, app, working, slot, title, description, name, commit):
        self.app = app
        self.closed = False
        self.working = working
        self.slot = slot
        self.name = name
        self.commit = commit
        # {"active": True} while the rows follow the action; shared with the extras.
        self.syncing = {"active": True}
        self.holder = SimpleNamespace(macro_center=[], title=title)
        profiles = [app._sm_scope] if app._sm_scope is not None else app.config.profiles
        self.functions = sm.function_titles(profiles)
        self.groups = sm.group_titles(profiles)

        self.group = Adw.PreferencesGroup(title=title, description=description)
        choices = [item for item in sm.supported_choices() if slot == "press" or item[0] not in sm.PRESS_ONLY]
        self.choices = [key for key, _label in choices]
        self.type_row = Adw.ComboRow(title="Action", model=Gtk.StringList.new([label for _key, label in choices]))
        self.group.add(self.type_row)
        self.keys_row = Adw.EntryRow(title="Keys, e.g. Ctrl+Tab")
        self.keys_row.set_show_apply_button(True)
        self.group.add(self.keys_row)
        self.steps_row = Adw.ExpanderRow(title="Sequence of actions", subtitle="Runs instead of the keys above")
        self.group.add(self.steps_row)
        self.step_rows = []
        self._add_dial_rows()
        self.extras = ActionExtras(app, self.group, working, slot, commit, self.syncing, self.sync)
        self.type_row.connect("notify::selected", self._type_changed)
        self.keys_row.connect("apply", self._keys_applied)
        self.sync()

    def _add_dial_rows(self):
        """The rows that name a group or a function of the dial."""
        self.group_row = Adw.ComboRow(title="Group")
        self.function_by_row = Adw.ComboRow(
            title="Choose by", model=Gtk.StringList.new(["Name", "Position in the menu"]))
        self.function_row = Adw.ComboRow(title="Function")
        self.position_row = Adw.SpinRow.new_with_range(1, 12, 1)
        self.position_row.set_title("Position in the menu")
        self.position_row.set_subtitle("1 is the first entry of the dial's menu; a group opens its list")
        for row in (self.group_row, self.function_by_row, self.function_row, self.position_row):
            self.group.add(row)
        self.group_row.connect("notify::selected", self._group_changed)
        self.function_by_row.connect("notify::selected", self._function_changed)
        self.function_row.connect("notify::selected", self._function_changed)
        self.position_row.connect("notify::value", self._function_changed)

    # --- what is shown -----------------------------------------------------------------------

    def sync(self):
        """Show the working action in the rows without committing."""
        self.syncing["active"] = True
        action = self.working[self.slot]
        kind = action.type if action is not None else None
        choice = sm.choice_of(action)
        self.type_row.set_selected(self.choices.index(choice) if choice in self.choices else 0)
        self.keys_row.set_text(keys_to_text(action.keys) if action is not None and action.keys else "")
        self.holder.macro_center = action.macro if action is not None and action.macro is not None else []
        self._show_steps()
        if kind == "macro":
            self.steps_row.set_expanded(bool(self.holder.macro_center))
        self._show_group(action.group if kind == "group" else None)
        self._show_function(action if kind == "function" else None)
        self.extras.sync()
        self._show_fields()
        self.syncing["active"] = False

    def _show_group(self, named):
        if named and named not in self.groups:
            self.groups.append(named)
        self.group_row.set_model(Gtk.StringList.new(["First group of the profile", *self.groups]))
        self.group_row.set_selected(self.groups.index(named) + 1 if named else 0)

    def _show_function(self, action):
        chosen = action.function if action is not None else None
        if chosen and chosen not in self.functions:
            self.functions.append(chosen)
        self.function_by_row.set_selected(0 if chosen is not None or action is None or action.slot is None else 1)
        self.function_row.set_model(Gtk.StringList.new(self.functions))
        self.function_row.set_selected(self.functions.index(chosen) if chosen else 0)
        self.position_row.set_value((action.slot if action is not None and action.slot is not None else 0) + 1)

    def _show_fields(self):
        action = self.working[self.slot]
        kind = action.type if action is not None else "none"
        self.keys_row.set_visible(kind in ("macro", "key_hold", "app"))
        self.extras.show(kind)
        self.steps_row.set_visible(kind == "macro")
        self.group_row.set_visible(kind == "group")
        self.function_by_row.set_visible(kind == "function")
        by_position = self.function_by_row.get_selected() == 1
        self.function_row.set_visible(kind == "function" and not by_position)
        self.position_row.set_visible(kind == "function" and by_position)
        if kind == "key_hold" and not sm.is_valid(action):
            # Not saved until it has keys: the previous action stays.
            self.keys_row.set_title("Type the keys to hold, then Apply (not saved yet)")
            self.keys_row.add_css_class("error")
            return
        self.keys_row.set_title(
            "Keys held while the button is down, e.g. Ctrl+Shift" if kind == "key_hold"
            else "Keys to press when the application is not linked, e.g. E" if kind == "app"
            else "Keys, e.g. Ctrl+Tab"
        )
        self.keys_row.remove_css_class("error")

    # --- the sequence of actions ----------------------------------------------------------------

    def _show_steps(self):
        for row in self.step_rows:
            self.steps_row.remove(row)
        steps = self.holder.macro_center
        self.step_rows = [
            self.app._step_row(self.holder, "macro_center", position, step, self._steps_changed, self.name)
            for position, step in enumerate(steps)
        ]
        add = _button_row("Add an action", "list-add-symbolic")
        add.connect("activated", lambda _row: self.app._show_step_dialog(
            self.holder, "macro_center", None, self._steps_changed, self.name))
        self.step_rows.append(add)
        for row in self.step_rows:
            self.steps_row.add_row(row)
        self.steps_row.set_subtitle(
            f"{len(steps)} action{'s' if len(steps) != 1 else ''}, run instead of the keys"
            if steps else "Optional: several actions in a row instead of one shortcut"
        )

    def _steps_changed(self):
        # An Undo may come after the editor was closed.
        if self.closed:
            return
        action = self.working[self.slot]
        if action is not None and action.type == "macro":
            action.macro = self.holder.macro_center
        with kept_focus(self.steps_row):
            self._show_steps()
        self.commit()

    # --- edits ---------------------------------------------------------------------------------

    def _edited(self, kind):
        """The working action when the user, not sync(), changed a row of ``kind``."""
        action = self.working[self.slot]
        return action if action is not None and action.type == kind and not self.syncing["active"] else None

    def _type_changed(self, row, _param):
        if self.syncing["active"]:
            return
        action = sm.new_action(
            self.choices[row.get_selected()], self.working[self.slot],
            sx.action_layer_names(self.app.config, self.app._sm_scope),
        )
        if action is not None and action.type == "function" and action.function is None and action.slot is None:
            action.slot = 0
        if action is not None and action.type == "macro" and action.macro is None:
            action.macro = []
        self.working[self.slot] = action
        self.sync()
        if sm.is_valid(action):
            self.commit()

    def _keys_applied(self, row):
        action = self.working[self.slot]
        if action is None or self.syncing["active"]:
            return
        keys, unknown = parse_keys(row.get_text())
        if unknown:
            row.add_css_class("error")
            self.app._toast(f"Unknown key: {', '.join(unknown)}")
            return
        if action.type == "key_hold" and not keys:
            # The previous keys stay; the row says so.
            row.add_css_class("error")
            self.app._toast("Hold keys needs at least one key")
            return
        action.keys = keys or None
        self._show_fields()
        self.commit()

    def _group_changed(self, row, _param):
        action = self._edited("group")
        if action is not None:
            position = row.get_selected()
            action.group = self.groups[position - 1] if 1 <= position <= len(self.groups) else None
            self.commit()

    def _function_changed(self, *_args):
        action = self._edited("function")
        if action is None:
            return
        if self.function_by_row.get_selected() == 1:
            action.function, action.slot = None, int(self.position_row.get_value()) - 1
        else:
            position = self.function_row.get_selected()
            action.function = self.functions[position] if position < len(self.functions) else None
            action.slot = None if action.function else 0
        self._show_fields()
        self.commit()
