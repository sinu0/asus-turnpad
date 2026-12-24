"""The dialogs behind the Dial Controls page as the pages open them, and the row of
one action, which the SpaceMouse page shares."""

from gi.repository import Adw, GLib, Gtk

from config.labels import describe_step, format_keys
from config.schema import StepType
from config_app.app_part import AppPart
from config_app.function_editor import FunctionEditor
from config_app.function_library import FunctionLibrary
from config_app.recorder_dialog import MacroRecorderDialog
from config_app.step_dialog import StepDialog
from config_app.widgets import _icon_button


class FunctionDialogs(AppPart):
    """Mixin of the settings app's Application (main.py), which holds the state."""

    def _show_function_library(self, profile, group=None, on_added=None):
        FunctionLibrary(self, profile, group, on_added).present()

    def _show_function_editor(self, profile, segment, group=None, on_close=None):
        FunctionEditor(self, profile, segment, group, on_close).present()

    def _show_step_dialog(self, holder, field, index, changed, title=None):
        StepDialog(self, holder, field, index, changed, title).present()

    def _remove_with_undo(self, items, item, name, refresh=None, restored=None):
        """Take ``item`` out of ``items`` (the object itself, another may be equal);
        the toast puts it back. ``refresh()`` redraws an open editor after both,
        ``restored()`` runs before the item is shown again."""
        def changed():
            self._changed()
            if refresh is not None:
                refresh()

        def undo():
            items.insert(min(position, len(items)), item)
            if restored is not None:
                restored()
            changed()

        position = next(index for index, known in enumerate(items) if known is item)
        del items[position]
        changed()
        self._toast(f"Removed “{name}”", undo=undo)

    def _record_macro(self, holder, field, changed):
        """Record keys from the keyboard into holder's macro field (append or replace)."""
        steps = getattr(holder, field)

        def done(recorded, replace):
            if replace:
                steps[:] = recorded
            else:
                steps.extend(recorded)
            changed()

        MacroRecorderDialog(self, len(steps), done).present()

    def _step_row(self, segment, field, index, step, changed, title=None):
        steps = getattr(segment, field)
        row = Adw.ActionRow(title=GLib.markup_escape_text(describe_step(step)))
        row.item = step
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

        if len(steps) > 1:
            up = _icon_button("go-up-symbolic", "Run earlier", lambda: move(-1))
            up.set_sensitive(index > 0)
            row.add_suffix(up)
            down = _icon_button("go-down-symbolic", "Run later", lambda: move(1))
            down.set_sensitive(index < len(steps) - 1)
            row.add_suffix(down)
        row.add_suffix(_icon_button("user-trash-symbolic", "Remove action",
                                    lambda: self._remove_with_undo(steps, step, describe_step(step), changed), "error"))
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
