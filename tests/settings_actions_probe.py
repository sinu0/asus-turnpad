"""Uses the settings app's editors as a user does and reports what they do wrong.

Run by tests/test_settings_actions.py inside a headless mutter:

    python3 tests/settings_actions_probe.py result.json

Opens the app on the demo configuration of tools/screenshot_settings.py
(nothing is saved) and writes the faults as JSON: a dictionary from the name of
the check to what it found.
"""

import copy
import inspect
import json
import os
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

# What the widgets tell screen readers, without a screen reader.
os.environ["GTK_A11Y"] = "test"

import screenshot_settings as demo  # noqa: E402
from dialog_steps import close, opened, settled, until  # noqa: E402
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from config.schema import (  # noqa: E402
    MacroStep,
    Profile,
    ProfileContext,
    Segment,
    SpaceMouseAction,
    SpaceMouseButton,
    StepType,
)
from config_app import recorder_dialog  # noqa: E402
from config_app.context_dialogs import ContextEditor  # noqa: E402
from config_app.function_editor import FunctionEditor  # noqa: E402
from config_app.function_library import FunctionLibrary  # noqa: E402
from config_app.spacemouse_button_dialog import SpaceMouseButtonDialog  # noqa: E402
from config_app.step_dialog import ACTION_TYPES, StepDialog  # noqa: E402

# Between two steps. Idle callbacks run before the next one; what needs a frame is waited for.
TICK_MS = 10
KEY = "KEY_LEFTCTRL"


def find(widget, kind, text):
    """The first ``kind`` below ``widget`` with this title, label or tooltip."""
    for found in demo._descendants(widget, kind):
        for name in ("get_title", "get_label", "get_tooltip_text"):
            if getattr(found, name, lambda: None)() == text:
                return found
    raise LookupError(f"no {kind.__name__} “{text}”")


class Checks:
    """Every method is one check; it yields to let the main loop run."""

    def __init__(self, app):
        self.app = app
        self.toasts = []
        app._toast = lambda text, undo=None: self.toasts.append((text, undo))
        self.profile = Profile(name="Probe", app_id="probe.desktop")
        app.config.profiles.append(self.profile)

    def use(self, *segments, **values):
        """Show a profile with these functions."""
        self.app.config.profiles.remove(self.profile)
        self.profile = Profile(name="Probe", app_id="probe.desktop", segments=list(segments), **values)
        self.app.config.profiles.append(self.profile)
        self.app._select_profile(self.profile)
        self.toasts.clear()

    @staticmethod
    def show(editor):
        editor.present()
        yield from opened(editor.dialog)

    def undo(self):
        self.toasts[-1][1]()

    # --- actions -----------------------------------------------------------------------

    def every_type_of_action_can_be_saved(self):
        expected = {
            StepType.KEYSTROKE: MacroStep(StepType.KEYSTROKE, keys=[KEY]),
            StepType.MEDIA: MacroStep(StepType.MEDIA, keys=["KEY_MUTE"]),
            StepType.VOLUME: MacroStep(StepType.VOLUME, direction="up", value=1),
            StepType.BRIGHTNESS: MacroStep(StepType.BRIGHTNESS, direction="up", value=1),
            # The wheel's "counterclockwise" is down.
            StepType.SCROLL: MacroStep(StepType.SCROLL, direction="counterclockwise", value=120),
            StepType.SHELL: MacroStep(StepType.SHELL, script="true"),
            StepType.DELAY: MacroStep(StepType.DELAY, duration=0.1),
        }
        for number, (label, kind) in enumerate(ACTION_TYPES):
            segment, saved = Segment(title="Probe"), []
            editor = StepDialog(self.app, segment, "macro_cw", None, lambda saved=saved: saved.append(True))
            yield from self.show(editor)
            assert editor.dialog.get_focus() is editor.type_row, f"the focus is on {editor.dialog.get_focus()}"
            editor.type_row.set_selected(number)
            if kind is StepType.KEYSTROKE:
                find(editor.page, Gtk.ToggleButton, "Ctrl").set_active(True)
            elif kind is StepType.MEDIA:
                find(editor.page, Gtk.ToggleButton, "Mute").set_active(True)
            elif kind is StepType.SHELL:
                editor.command_row.set_text("true")
            find(editor.dialog, Gtk.Button, "Save").emit("clicked")
            yield
            assert segment.macro_cw == [expected[kind]] and saved == [True], f"{label}: {segment.macro_cw}"

    def the_amount_follows_the_type(self):
        segment = Segment(title="Probe", macro_cw=[MacroStep(StepType.SCROLL, direction="clockwise", value=5)])
        editor = StepDialog(self.app, segment, "macro_cw", 0, lambda: None)
        assert editor.amount_row.get_value() == 5, f"5 units open as {editor.amount_row.get_value()}"
        editor.axis_row.set_selected(1)
        assert editor.amount_row.get_value() == 5, "another axis changes the amount"
        assert editor._edited_step().direction == "counterclockwise", "up does not become left"
        editor.type_row.set_selected([kind for _label, kind in editor.types].index(StepType.VOLUME))
        assert editor.amount_row.get_value() == 1, f"a volume step repeats {editor.amount_row.get_value()} times"
        yield

    def a_program_with_arguments_opens_as_command(self):
        segment = Segment(title="Probe", macro_cw=[
            MacroStep(StepType.COMMAND, program="notify-send", args=["Hello world"])])
        editor = StepDialog(self.app, segment, "macro_cw", 0, lambda: None)
        yield from self.show(editor)
        editor._save()
        assert segment.macro_cw == [MacroStep(StepType.SHELL, script="notify-send 'Hello world'")], segment.macro_cw
        yield

    def an_unknown_key_is_not_saved(self):
        segment = Segment(title="Probe")
        editor = StepDialog(self.app, segment, "macro_cw", None, lambda: None)
        yield from self.show(editor)
        editor.shortcut._entry.set_text("Ctrl+Fooo")
        editor._save()
        assert not segment.macro_cw, segment.macro_cw
        find(editor.page, Gtk.ToggleButton, "Tab").set_active(True)
        editor._save()
        assert segment.macro_cw == [MacroStep(StepType.KEYSTROKE, keys=[KEY, "KEY_TAB"])], segment.macro_cw
        yield

    def the_shortcut_field_records_only_when_asked(self):
        editor = StepDialog(self.app, Segment(title="Probe"), "macro_cw", None, lambda: None)
        yield from self.show(editor)
        field = editor.shortcut
        # mutter 46 without a shell crashes when a window asks for the desktop's shortcuts.
        field._capture.get_native = lambda: None
        press = (SimpleNamespace(get_group=lambda: 0), Gdk.KEY_Tab, 15 + 8, Gdk.ModifierType(0))
        field._capture.grab_focus()
        yield
        assert not field._key_pressed(*press) and not field.keys, "the focused field takes Tab"
        field._capture.emit("clicked")
        assert field._key_pressed(*press) and field.keys == ["KEY_TAB"], f"recorded {field.keys}"
        assert not field._key_pressed(*press), "the field goes on recording"

    def a_removed_action_comes_back(self):
        steps = [MacroStep(StepType.DELAY, duration=0.1), MacroStep(StepType.DELAY, duration=0.1)]
        segment = Segment(title="Probe", macro_cw=list(steps))
        self.use(segment)
        editor = FunctionEditor(self.app, self.profile, segment)
        yield from self.show(editor)
        list(button for button in demo._descendants(editor.page, Gtk.Button)
             if button.get_tooltip_text() == "Remove action")[1].emit("clicked")
        assert len(segment.macro_cw) == 1 and segment.macro_cw[0] is steps[0], "the other action was removed"
        self.undo()
        assert segment.macro_cw[1] is steps[1], segment.macro_cw
        yield

    # --- functions ----------------------------------------------------------------------

    def a_value_command_is_stored_when_confirmed(self):
        segment = Segment(title="Probe")
        self.use(segment)
        editor = FunctionEditor(self.app, self.profile, segment)
        yield from self.show(editor)
        editor.value_row.set_text("rm -r ~/old")
        assert segment.value_command is None, "a half-typed command is stored"
        editor.value_row.emit("apply")
        assert segment.value_command == "rm -r ~/old", segment.value_command
        editor.value_row.set_text("rm -r ~/old/cache")
        editor.dialog.force_close()
        assert segment.value_command == "rm -r ~/old", segment.value_command
        assert "not saved" in self.toasts[-1][0], self.toasts
        yield

    def a_removed_function_comes_back(self):
        segments = [Segment(title=title) for title in "ABC"]
        self.use(*segments, mode="single", single_function="B")
        yield
        find(find(self.app._actions_box, Adw.ActionRow, "B"), Gtk.Button, "Remove function").emit("clicked")
        assert [item.title for item in self.profile.segments] == ["A", "C"], "Remove function removed something else"
        assert self.profile.single_function is None, "the dial stays bound to a removed function"
        self.undo()
        assert self.profile.segments[1] is segments[1] and self.profile.single_function == "B", self.profile
        find(self.app._actions_box, Adw.ActionRow, "B")
        # Meanwhile another function took the name.
        self.app._remove_segment(self.profile, segments[1])
        self.profile.segments.append(Segment(title="B"))
        self.undo()
        assert [item.title for item in self.profile.segments] == ["A", "B 2", "C", "B"], self.profile.segments
        yield

    def undo_works_after_the_group_editor_is_closed(self):
        items = [Segment(title="One"), Segment(title="Two")]
        group = Segment(title="Tools", items=list(items))
        self.use(group)
        editor = FunctionEditor(self.app, self.profile, group)
        yield from self.show(editor)
        find(find(editor.page, Adw.ActionRow, "One"), Gtk.Button, "Remove function").emit("clicked")
        assert group.items == items[1:], group.items
        yield from close(editor.dialog)
        yield
        assert not hasattr(editor, "dialog"), "the closed editor still holds its widgets"
        self.undo()
        assert group.items == items, group.items

    def a_blank_function_opens_its_editor(self):
        self.use()
        library = FunctionLibrary(self.app, self.profile)
        yield from self.show(library)
        library_dialog = library.dialog
        find(library.page, Adw.ActionRow, "Blank function").emit("activated")
        yield from until(lambda: self.app._window.get_visible_dialog() not in (None, library_dialog))
        dialog = self.app._window.get_visible_dialog()
        assert dialog is not None and dialog.get_title() == "Custom", dialog

    def a_function_moved_into_a_group_is_no_longer_the_single_one(self):
        group = Segment(title="Tools", items=[])
        self.use(Segment(title="Volume"), group, mode="single", single_function="Volume")
        library = FunctionLibrary(self.app, self.profile, group)
        yield from self.show(library)
        find(library.page, Adw.ActionRow, "Volume").emit("activated")
        assert [item.title for item in group.items] == ["Volume"] and self.profile.segments == [group], self.profile
        assert self.profile.single_function is None, "the dial stays bound to a function that left the menu"

    def a_function_can_leave_its_group(self):
        pen = Segment(title="Pen")
        group = Segment(title="Tools", items=[pen, Segment(title="Brush")])
        self.use(Segment(title="Pen"), group)
        editor = FunctionEditor(self.app, self.profile, group)
        yield from self.show(editor)
        find(editor.page, Adw.ActionRow, "Pen").emit("activated")
        yield from until(lambda: self.app._window.get_visible_dialog() is not editor.dialog)
        inner = self.app._window.get_visible_dialog()
        yield from opened(inner)
        find(inner, Adw.ActionRow, "Move out of the group").emit("activated")
        yield from until(lambda: self.app._window.get_visible_dialog() is editor.dialog)
        assert [item.title for item in group.items] == ["Brush"], group.items
        assert self.profile.segments[2] is pen and pen.title == "Pen 2", self.profile.segments
        rows = [row.get_title() for row in demo._descendants(editor.page, Adw.ActionRow)]
        assert "Pen" not in rows and "Brush" in rows, f"the group still shows {rows}"

    def another_profile_starts_at_the_top(self):
        many = [Segment(title=f"F{number}") for number in range(12)]
        self.use(*many)
        self.app._view_stack.set_visible_child_name("actions")
        yield from settled()
        scroll = self.app._actions_box.get_ancestor(Gtk.ScrolledWindow).get_vadjustment()
        scroll.set_value(400)
        yield from settled()
        self.app._select_profile(self.profile)
        yield from settled()
        assert scroll.get_value() == 400, "the same profile jumps"
        self.app._select_profile(self.app.config.profiles[0])
        yield from settled()
        assert scroll.get_value() == 0, f"another profile opens at {scroll.get_value()}"

    def screen_readers_find_numbers_and_colours(self):
        """Libadwaita 1.10 hides a number row that has no role."""
        self.use(Segment(title="A", macro_cw=[MacroStep(StepType.VOLUME, direction="up", value=1)]))
        editors = (FunctionEditor(self.app, self.profile, self.profile.segments[0]),
                   StepDialog(self.app, self.profile.segments[0], "macro_cw", 0, lambda: None))
        for editor in editors:
            rows = list(demo._descendants(editor.page, Adw.SpinRow))
            assert rows and all(row.get_accessible_role() == Gtk.AccessibleRole.GROUP for row in rows), rows
        colour = next(demo._descendants(editors[0].page, Gtk.ColorDialogButton))
        assert Gtk.test_accessible_has_property(colour, Gtk.AccessibleProperty.LABEL), "the colour button has no name"
        yield

    def the_recorder_names_keys_by_character(self):
        named = {"KEY_Y": "KEY_Z", "KEY_SEMICOLON": None}
        original, recorder_dialog.layout_key = recorder_dialog.layout_key, lambda name: named.get(name, name)
        try:
            for by_character, expected in ((True, [["KEY_Z"]]), (False, [["KEY_Y"], ["KEY_SEMICOLON"]])):
                self.app.config.shortcuts_by_character = by_character
                recorder = recorder_dialog.MacroRecorderDialog(self.app, 0, lambda _steps, _replace: None, nodes=[])
                yield from self.show(recorder)
                recorder.state = "recording"
                for number, name in enumerate(named):
                    recorder._from_device(name, 1, number)
                    recorder._from_device(name, 0, number)
                recorder._stop()
                keys = [step.keys for step in recorder.recording.steps()]
                assert keys == expected, keys
                assert recorder.note.get_label().startswith("A key was left out") == by_character, recorder.note.get_label()
                yield
        finally:
            recorder_dialog.layout_key = original

    def a_closed_group_editor_refreshes_the_list(self):
        group = Segment(title="Tools", items=[])
        self.use(group)
        closed = []
        editor = FunctionEditor(self.app, self.profile, group, on_close=lambda: closed.append(True))
        yield from self.show(editor)
        editor.dialog.force_close()
        assert closed, "the editor of a context keeps the old row of the group"

    def buttons_follow_a_renamed_function(self):
        self.use(Segment(title="Volume"))
        self.profile.spacemouse_buttons = {"12": SpaceMouseButton(press=SpaceMouseAction("function", function="Volume"))}
        editor = FunctionEditor(self.app, self.profile, self.profile.segments[0])
        yield from self.show(editor)
        find(editor.page, Adw.EntryRow, "Name").set_text("Loudness")
        editor.dialog.force_close()
        named = self.profile.spacemouse_buttons["12"].press.function
        assert named == "Loudness", f"the button opens {named}"
        yield

    def the_place_is_kept_after_a_change(self):
        self.use(*(Segment(title=f"F{number}") for number in range(12)))
        window = self.app._window
        self.app._view_stack.set_visible_child_name("actions")
        yield
        scroll = self.app._actions_box.get_ancestor(Gtk.ScrolledWindow).get_vadjustment()
        button = find(find(self.app._actions_box, Adw.ActionRow, "F8"), Gtk.Button, "Move later on the dial")
        button.grab_focus()
        yield from settled()
        before = scroll.get_value()
        for _move in range(2):
            window.get_focus().emit("clicked")
            yield from until(window.get_focus)
        yield from settled()
        assert self.profile.segments[10].title == "F8", [item.title for item in self.profile.segments]
        assert before > 0 and abs(scroll.get_value() - before) < 120, f"scrolled from {before} to {scroll.get_value()}"
        find(self.app._actions_box, Adw.ActionRow, "F9").grab_focus()
        yield
        scroll.set_value(scroll.get_value() + 60)
        yield
        before = scroll.get_value()
        self.app._show_function_editor(self.profile, self.profile.segments[8])
        yield from close(window.get_visible_dialog())
        yield from settled()
        assert abs(scroll.get_value() - before) < 5, f"closing an editor scrolls from {before} to {scroll.get_value()}"
        focus = window.get_focus()
        assert getattr(focus, "item", None) is self.profile.segments[8], f"closing an editor leaves the focus on {focus}"

    def adding_a_function_keeps_the_focus(self):
        group = Segment(title="Tools", items=[Segment(title="Pen")])
        self.use(group)
        window = self.app._window
        self.app._view_stack.set_visible_child_name("actions")
        yield
        editor = FunctionEditor(self.app, self.profile, group)
        for place, container in (("page", self.app._actions_box), ("group editor", editor.page)):
            if place == "group editor":
                yield from self.show(editor)
            add = find(container, Adw.ButtonContent, "Add function").get_ancestor(Gtk.Button)
            add.grab_focus()
            add.emit("clicked")
            library = window.get_visible_dialog()
            yield from opened(library)
            find(library, Adw.ActionRow, "Zoom").emit("activated")
            yield from until(lambda library=library: library.get_parent() is None)
            yield from settled()
            focus = window.get_focus()
            assert focus is not None and isinstance(focus.get_child(), Adw.ButtonContent), f"{place}: focus on {focus}"

    def replaced_rows_are_freed(self):
        self.use(Segment(title="A"))
        look = find(self.app._actions_box, Adw.ExpanderRow, "On-screen dial").weak_ref()
        self.app._changed()
        yield from until(lambda: look() is None)
        assert look() is None, "the dial look row of the page before stays in memory"

    def closed_editors_are_freed(self):
        self.use(Segment(title="Probe", macro_cw=[MacroStep(StepType.DELAY, duration=0.1)]))
        context = ProfileContext("Probe", title="probe", segments=[Segment(title="Own")])
        self.profile.contexts.append(context)
        segment = self.profile.segments[0]
        for editor in (
            FunctionEditor(self.app, self.profile, segment), StepDialog(self.app, segment, "macro_cw", 0, lambda: None),
            FunctionLibrary(self.app, self.profile), ContextEditor(self.app, self.profile, context),
            SpaceMouseButtonDialog(self.app, 0),
        ):
            kind, dialog = type(editor).__name__, editor.dialog.weak_ref()
            yield from self.show(editor)
            editor.dialog.force_close()
            del editor
            yield from until(lambda: dialog() is None)
            assert dialog() is None, f"a closed {kind} stays in memory"

    # --- contexts -------------------------------------------------------------------------

    def contexts_come_back(self):
        self.use(Segment(title="A"))
        context = ProfileContext(
            "Mine", title="x", segments=[Segment(title="Own")], spacemouse_buttons={"12": SpaceMouseButton()})
        self.profile.contexts.append(context)
        self.app._changed()
        yield
        find(find(self.app._actions_box, Adw.ActionRow, "Mine"), Gtk.Button, "Remove context").emit("clicked")
        assert not self.profile.contexts, "the context is still there"
        self.undo()
        assert self.profile.contexts[0] is context, self.profile.contexts

        editor = ContextEditor(self.app, self.profile, context)
        yield from self.show(editor)
        find(editor.page, Adw.ActionRow, "Start again from the profile's functions").emit("activated")
        assert [item.title for item in context.segments] == ["A"], context.segments
        self.undo()
        assert [item.title for item in context.segments] == ["Own"], context.segments
        find(editor.page, Gtk.Button, "Back to the profile's buttons").emit("clicked")
        assert not context.spacemouse_buttons, context.spacemouse_buttons
        self.undo()
        assert list(context.spacemouse_buttons) == ["12"], context.spacemouse_buttons
        find(editor.page, Adw.EntryRow, "Name").set_text("Renamed")
        editor.dialog.force_close()
        assert context.name == "Renamed", f"the typed name is lost: {context.name}"

    # --- the SpaceMouse page ------------------------------------------------------------------

    def every_layer_can_be_chosen(self):
        """GTK crashed when the list was replaced inside its own signal."""
        app = self.app
        app.config.spacemouse.layers = {"One": {}, "Two": {}}
        app._sm_scope = app._sm_layer = None
        app._refresh_spacemouse_page()
        row = app._sm_layer_row
        labels = ["One", "Two", None]
        for number in range(12):
            row.set_selected((number + 1) % 4)
            yield
            if (number + 1) % 4 == 3:
                dialog = app._window.get_visible_dialog()
                assert dialog is not None, "New layer… asks for no name"
                yield from close(dialog)
                continue
            wanted = [None, *labels][(number + 1) % 4]
            assert app._sm_layer == wanted, f"layer {app._sm_layer} instead of {wanted}"
        app.config.spacemouse.layers = {}
        app._refresh_spacemouse_page()

    def every_action_of_a_key_can_be_chosen(self):
        self.use(Segment(title="Volume"), Segment(title="Tools", items=[Segment(title="Pen")]))
        app = self.app
        app.config.spacemouse.layers = {"One": {}}
        app._sm_scope = self.profile
        app._refresh_spacemouse_page()
        editor = SpaceMouseButtonDialog(app, 13)
        yield from self.show(editor)
        find(editor.page, Adw.SwitchRow, "Own binding for Probe").set_active(True)
        section = editor.parts[0]
        for number, kind in enumerate(section.choices):
            section.type_row.set_selected(number)
            rows = (section.group_row, section.function_by_row, section.function_row,
                    section.extras.layer_row, section.extras.mode_row, section.extras.motion_row)
            for row in rows:
                # The last entry of the layer list asks for a name.
                for entry in range(row.get_model().get_n_items() - (row is section.extras.layer_row)):
                    row.set_selected(entry)
            yield
            action = section.working["press"]
            shown = action.type if action is not None else "none"
            assert shown == kind or shown == "modifier", f"{kind} gives {action}"
        stored = self.profile.spacemouse_buttons["13"]
        assert stored.press is not None, stored
        app.config.spacemouse.layers = {}
        app._sm_scope = None

    def undo_works_while_the_editor_of_a_key_closes(self):
        steps = [MacroStep(StepType.DELAY, duration=1.0), MacroStep(StepType.DELAY, duration=2.0)]
        self.use(spacemouse_buttons={"13": SpaceMouseButton(press=SpaceMouseAction("macro", macro=steps))})
        self.app._sm_scope = self.profile
        editor = SpaceMouseButtonDialog(self.app, 13)
        yield from self.show(editor)
        find(editor.page, Gtk.Button, "Remove action").emit("clicked")
        assert len(self.profile.spacemouse_buttons["13"].press.macro) == 1, "nothing was removed"
        editor.dialog.force_close()
        self.undo()
        assert self.profile.spacemouse_buttons["13"].press.macro == steps, self.profile.spacemouse_buttons
        self.app._sm_scope = None

    def an_ignored_spacemouse_is_called_that(self):
        settings, row = self.app.config.spacemouse, self.app._sm_status_row
        settings.enabled = True
        self.app._update_spacemouse_status({"spacemouse": False, "touchpad": "ASCF1A00:00 2808:0220 Touchpad"})
        assert "Ignored" in row.get_subtitle(), row.get_subtitle()
        self.app._update_spacemouse_status({"spacemouse": False, "touchpad": "", "mouse": True})
        assert "Ignored" not in row.get_subtitle(), row.get_subtitle()
        settings.enabled = False
        yield

    def the_spacemouse_page_follows_the_device(self):
        app = self.app
        asked, app._call_driver = [], lambda method, *_rest: asked.append(method)
        state = {"spacemouse": True, "spacemouse_device": "3Dconnexion SpaceMouse Pro"}
        app._on_spacemouse_driver_state(json.dumps(state))
        app._on_spacemouse_driver_state(json.dumps(state))
        del app._call_driver
        assert asked == ["GetStatus"], f"a new device asks for {asked}"
        app._update_spacemouse_status(state)
        yield
        menu = app._sm_rows[4]
        assert (menu.get_title(), menu.get_subtitle()) == ("Menu", "Dial"), f"{menu.get_title()}: {menu.get_subtitle()}"
        profiles = list(app.config.profiles)
        app._add_application("Blender", "org.blender.Blender.desktop")
        question = app._window.get_visible_dialog()
        yield from opened(question)
        question.emit("response", "basic")
        added = app.config.profiles.pop()
        assert profiles == app.config.profiles and added.spacemouse_buttons["0"].label == "Edit mode / Mode pie", (
            added.spacemouse_buttons)
        app._sm_device = ""
        app._refresh_all()
        yield

    # --- profiles, calibration, layout ------------------------------------------------------------

    def equal_profiles_are_told_apart(self):
        first, second = Profile(name="Twin", app_id=None), Profile(name="Twin", app_id=None)
        self.app.config.profiles += [first, second]
        self.app._select_profile(second)
        self.app._confirm_remove_profile(first)
        self.app._window.get_visible_dialog().emit("response", "remove")
        assert self.app._current_profile() is second, "the profile shown is not in the configuration"
        self.app._duplicate_profile(second)
        self.app._duplicate_profile(second)
        names = [profile.name for profile in self.app.config.profiles if profile.name.startswith("Twin")]
        assert sorted(names) == ["Twin", "Twin (copy 2)", "Twin (copy)"], names
        self.app.config.profiles[:] = [
            profile for profile in self.app.config.profiles if not profile.name.startswith("Twin")]
        yield

    def a_long_profile_name_fits(self):
        width = self.app._window.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        self.use(Segment(title="A"))
        self.profile.name = "A profile name of many ordinary words that somebody typed without a thought for the window"
        self.app._refresh_all()
        yield
        longer = self.app._window.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        assert longer <= width + 160, f"the window needs {longer} px instead of {width}"

    def a_calibration_can_always_be_ended(self):
        app = self.app
        geometry = copy.copy(app.config.geometry)
        app._on_calibration_progress(None, None, None, None, None, GLib.Variant(
            "(s)", (json.dumps({"active": True, "message": "Trace the ring"}),)))
        assert app._calibration_cancel.get_visible(), "no Cancel during a measurement"
        # No driver runs here to answer.
        app._calibration_cancel.emit("clicked")
        assert app._calibration_start.get_visible() and not app._calibration_cancel.get_visible(), "Cancel does nothing"
        measured = {"circle_diameter": 999, "center_button_diameter": 388, "center_x": 3341, "center_y": 640}
        app._apply_calibration(measured, "proartp16")
        app._rebuild_page("calibration")
        assert app._calibration_revert.get_visible(), "a page built again does not ask to keep the measurement"
        app._calibration_revert.emit("clicked")
        assert app.config.geometry == geometry, app.config.geometry
        app._apply_calibration(measured, "proartp16")
        app._calibration_keep.emit("clicked")
        assert app.config.geometry.circle_diameter == 999, app.config.geometry
        app._apply_calibration(measured, "proartp16")
        saved = copy.deepcopy(app.config)
        saved.geometry = geometry
        app._stored.outside_change = lambda: saved
        app._outside_change_waits()
        question = app._window.get_visible_dialog()
        yield from opened(question)
        question.emit("response", "file")
        assert app._calibration_start.get_visible(), "the settings of the file count as a measurement to keep"
        yield


def run(app, result):
    checks = Checks(app)
    names = sys.argv[2:] or [name for name, value in vars(Checks).items() if inspect.isgeneratorfunction(value)]
    for name in names:
        try:
            yield from getattr(checks, name)()
        except Exception as error:
            where = traceback.extract_tb(error.__traceback__)[-1]
            result[name] = f"{type(error).__name__}: {error} (line {where.lineno})"
        while (dialog := app._window.get_visible_dialog()) is not None:
            yield from close(dialog)
        yield
    app.quit()


def main():
    config = demo.demo_config()
    demo.replace_in_app(CONFIG_FILE=Path(__file__), load_config=lambda: config, load_skins=demo.builtin_skins)
    demo.demo_hardware()
    Adw.init()
    app = demo.ScreenshotApp()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    result = {}

    def start(_app):
        Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
        runner = run(app, result)

        def tick():
            try:
                next(runner)
            except StopIteration:
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE

        # Behind the app's own idle callbacks, which a busy loop would hold up.
        GLib.timeout_add(TICK_MS, tick, priority=GLib.PRIORITY_LOW)

    app.connect("activate", start)
    app.run([])
    Path(sys.argv[1]).write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
