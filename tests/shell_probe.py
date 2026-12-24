"""Uses the settings app like a person and reports what went wrong.

Run by tests/test_settings_shell.py inside a headless mutter with an empty HOME:

    python3 tests/shell_probe.py result.json

The configuration, the skins folder and the bus are real, but belong to the
test; no program is started and the hardware is the one of the demo.
"""

import copy
import json
import os
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import screenshot_settings as demo  # noqa: E402
from dialog_steps import close, opened, until  # noqa: E402
from gi.repository import Adw, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from config import schema  # noqa: E402
from config.identity import DBUS_NAME  # noqa: E402
from config.skins import SKINS_DIR  # noqa: E402
from config_app import driver_watch, hardware, skin_editor  # noqa: E402
from config_app.device_dialogs import SetupAssistant  # noqa: E402
from config_app.session_status import SETUP_ADVICE, SETUP_COMMAND  # noqa: E402

TICK_MS = 120
GRACE_MS = 200


def label_of(button):
    return button.get_label() or ""


def button(widget, text):
    return next(item for item in demo._descendants(widget, Gtk.Button) if label_of(item) == text)


def titles(widget):
    return [row.get_title() for row in demo._descendants(widget, Adw.PreferencesRow) if row.get_visible()]


def ticks(milliseconds):
    for _ in range(milliseconds // TICK_MS + 1):
        yield


def write_outside(name):
    """Another program saves the settings with this name of the first profile."""
    config = schema.config_from_text(schema.CONFIG_FILE.read_text())
    config.profiles[0].name = name
    schema.save_config(config)


class Probe:
    def __init__(self, app):
        self.app = app
        self.faults = []

    def check(self, ok, fault):
        if not ok:
            self.faults.append(fault)

    @property
    def dialog(self):
        return self.app._window.get_visible_dialog()

    def answer(self, response):
        dialog = self.dialog
        self.check(isinstance(dialog, Adw.AlertDialog) and dialog.has_response(response), f"nothing asks for “{response}”")
        if isinstance(dialog, Adw.AlertDialog):
            dialog.emit("response", response)
            dialog.force_close()

    def run(self):
        for step in (
            self.driver_banner, self.sidebar, self.menu, self.toasts, self.style_rows, self.skin_gallery,
            self.skin_editor, self.pasted_picture, self.unwritable_skins, self.profile_import, self.app_picker,
            self.default_profiles, self.settings_import, self.assistant, self.assistant_mouse_key, self.assistant_ring,
            self.behaviour, self.restarts, self.outside_changes, self.unsaved,
            self.closing,
        ):
            try:
                yield from step()
            except Exception:
                self.faults.append(f"{step.__name__} failed:\n{traceback.format_exc()}")
            while self.dialog is not None:
                yield from close(self.dialog)
            yield

    def steps(self):
        """run(), but a dialog that has come up is open before it is used."""
        waited = lambda: None  # noqa: E731
        for _ in self.run():
            if self.dialog is not None and self.dialog is not waited():
                yield from opened(self.dialog)
                # Once for each dialog; not held, a check looks whether it is freed.
                waited = self.dialog.weak_ref() if self.dialog is not None else waited
            yield

    def driver_banner(self):
        banner = self.app._driver_watch.banner
        # On a busy computer the bus answers late, and only then the wait begins.
        yield from until(banner.get_revealed)
        self.check(banner.get_revealed(), "no banner without a driver")
        rows = self.app._diagnostics_rows
        self.check("GDBus.Error" not in rows["service"].get_subtitle() and not rows["profile"].get_visible(),
                   "the Driver page does not say in words that the driver is not running")
        owner = Gio.bus_own_name(Gio.BusType.SESSION, DBUS_NAME, Gio.BusNameOwnerFlags.NONE, None, None, None)
        yield from until(lambda: not banner.get_revealed())
        self.check(not banner.get_revealed(), "the banner stays when the driver runs")
        Gio.bus_unown_name(owner)
        yield from until(banner.get_revealed)
        self.check(banner.get_revealed(), "no banner after the driver went away")
        banner.emit("button-clicked")
        self.check(len(self.spawned) == 1 and "restart" in self.spawned[0][2], "the banner's button does not start the driver")
        said = []
        self.app._driver_watch.look(said.append)
        yield from until(lambda: said)
        self.check(SETUP_ADVICE not in said[0] and "Restart the computer" in said[0], f"a failed start says {said}")
        self.set_up = False
        self.app._driver_watch.look(said.append)
        yield from until(lambda: SETUP_ADVICE in banner.get_title())
        self.check("did not start" in banner.get_title() and SETUP_ADVICE in banner.get_title() and said[-1] == banner.get_title(),
                   f"a user without the one-time setup reads “{banner.get_title()}”")
        self.app._driver_watch.another_banner().emit("button-clicked")
        self.check(banner.get_button_label() == "Copied" and len(self.spawned) == 1, "the button starts what cannot start")
        copied = []
        banner.get_clipboard().read_text_async(None, lambda board, result: copied.append(board.read_text_finish(result)))
        yield from until(lambda: copied)
        self.check(copied == [SETUP_COMMAND], f"the button copies {copied}")
        self.set_up = True

    def sidebar(self):
        window, split = self.app._window, self.app._window._split

        def header():
            return [label_of(label) for label in demo._descendants(next(demo._descendants(window, Adw.HeaderBar)), Gtk.Label)]

        yield from demo.resize(window, 720, 800)
        self.check("Dial Controls" in header(), f"the header of a narrow window says {header()}")
        self.check(split.get_collapsed() and not split.get_show_sidebar(), "the sidebar takes room in half a screen")
        split.set_show_sidebar(True)
        yield
        self.app._view_stack.set_visible_child_name("look")
        yield
        self.check(not split.get_show_sidebar(), "the sidebar stays over the page that was chosen")
        self.check("Skins" in header(), f"without the sidebar the header says {header()} on the page Skins")
        yield from demo.resize(window, 1080, 760)
        self.check(not split.get_collapsed() and split.get_show_sidebar(), "the sidebar does not come back")
        self.check("Turnpad" in header(), f"the header beside the sidebar says {header()}")

    def menu(self):
        self.check(self.app.get_accels_for_action("window.close") == ["<Control>q", "<Control>w"], "no Ctrl+Q and Ctrl+W")
        for action in ("how-to", "about"):
            self.app.activate_action(action, None)
            yield
            self.check(self.dialog is not None, f"the menu's {action} shows nothing")
            self.dialog.force_close()
            yield

    def toasts(self):
        profile = self.app.config.profiles[0]
        self.app._show_function_editor(profile, profile.segments[0])
        yield
        shown = []
        self.dialog.get_child().add_toast = shown.append
        self.app._toast("Seen")
        self.check(len(shown) == 1, "a message from a dialog is shown behind it")

        def undo_key(widget):
            """The action of Ctrl+Z: the keys pressed in a dialog do not reach the window."""
            keys = [shortcut for controller in widget.observe_controllers()
                    if isinstance(controller, Gtk.ShortcutController) for shortcut in controller]
            return next((key.get_action() for key in keys if key.get_trigger().to_string() == "<Control>z"), None)

        self.app._toast("Removed", undo=lambda: None)
        self.check(undo_key(self.dialog) is not None, "no Ctrl+Z in a dialog")
        self.app._window._undos.clear()
        yield from close(self.dialog)
        gone, undone = [], []
        messages, add = self.app._window._toasts, self.app._window._toasts.add_toast
        messages.add_toast = lambda toast: (
            toast.connect("dismissed", lambda toast: gone.append(toast.get_title())), add(toast))
        for text, undo in (("First", None), ("Removed A", lambda: undone.append("A")),
                           ("Removed B", lambda: undone.append("B")), ("Second", None), ("Third", None)):
            self.app._toast(text, undo=undo)
            yield
        del messages.add_toast
        self.check(gone == ["First", "Second"], f"old messages wait for their turn or an Undo is gone: {gone}")
        for expected in (["B"], ["B", "A"], ["B", "A"]):
            undo_key(self.app._window).activate(Gtk.ShortcutActionFlags(0), self.app._window, None)
            self.check(undone == expected, f"Ctrl+Z took back {undone} instead of {expected}")

    def style_rows(self):
        self.app._view_stack.set_visible_child_name("look")
        self.app.config.overlay.follow_system_style = True
        self.app._on_skins_changed()
        for attribute, (row, _handler) in self.app._style_rows.items():
            model = row.get_model()
            for index, skin_id in enumerate(self.app._skins):
                row.set_selected(index)
                self.check(getattr(self.app.config.overlay, attribute) == skin_id, f"{attribute} is not {skin_id}")
                self.check(row.get_model() is model, f"choosing {skin_id} replaces the list that reports the choice")
                yield
        self.app.config.overlay.follow_system_style = False
        self.app._on_skins_changed()

    def skin_gallery(self):
        gallery = self.app._skin_gallery
        card = gallery.get_child_at_index(1)
        card.grab_focus()
        card.activate()
        yield
        self.check(self.app.config.overlay.skin == list(self.app._skins)[1], "Enter on a skin does not use it")
        self.check(card.is_focus() and card.is_selected(), "the chosen skin loses the focus or is not marked")

    def skin_editor(self):
        def edit():
            self.app._show_skin_editor(None, self.app._new_skin_draft("glass"))
            yield
            return self.dialog

        dialog = yield from edit()
        dialog.close()
        yield
        self.check(self.dialog is None, "an unchanged skin asks before closing")
        dialog = yield from edit()
        next(demo._descendants(dialog, Adw.EntryRow)).set_text("Changed")
        dialog.close()
        yield
        self.answer("keep")
        yield
        self.check(self.dialog is dialog, "Keep editing closes the skin editor")
        dialog.close()
        yield
        self.answer("discard")
        yield
        self.check(self.dialog is None and not list(SKINS_DIR.glob("*.json")), "Discard keeps the skin or the dialog")
        dialog = yield from edit()
        next(demo._descendants(dialog, Adw.EntryRow)).set_text("Mine")
        button(dialog, "Save").emit("clicked")
        yield from until(lambda: self.dialog is None)
        self.check(self.dialog is None, "Save asks whether to discard the changes")
        self.check([path.name for path in SKINS_DIR.glob("*.json")] == ["mine.json"], "Save stores no skin")
        self.check(self.app.config.overlay.skin == "mine", "the saved skin is not used")
        closed = dialog.weak_ref()
        del dialog
        yield from until(lambda: closed() is None)
        self.check(closed() is None, "a closed skin editor stays in memory")

    def pasted_picture(self):
        SKINS_DIR.mkdir(parents=True, exist_ok=True)
        source = Path(os.environ["HOME"]) / "photo.png"
        GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 20, 10).savev(str(source), "png", [], [])
        editor = skin_editor.SkinEditor(self.app, None, self.app._new_skin_draft("glass"))
        editor.present()
        yield
        dialog = self.dialog
        chosen = SimpleNamespace(open_finish=lambda _result: Gio.File.new_for_path(str(source)))
        editor._on_picture_chosen(chosen, None)
        text = json.dumps(editor._snapshot())
        self.check((SKINS_DIR / "photo.png").exists(), "the picture is not imported")
        editor._on_pasted(SimpleNamespace(read_text_finish=lambda _result: text), None)
        yield
        self.check(self.dialog not in (None, dialog), "the pasted skin opens no editor")
        self.check((SKINS_DIR / "photo.png").exists(), "pasting a skin deletes its picture")
        self.dialog.close()
        yield
        self.answer("discard")
        yield
        self.check(not (SKINS_DIR / "photo.png").exists(), "the picture of a discarded skin stays")

    def unwritable_skins(self):
        def refuse(*_arguments):
            raise PermissionError(13, "Permission denied")

        editor = skin_editor.SkinEditor(self.app, None, self.app._new_skin_draft("glass"))
        editor.present()
        yield
        save, skin_editor.save_user_skin = skin_editor.save_user_skin, refuse
        editor._save()
        skin_editor.save_user_skin = save
        self.check("Permission denied" in self.toasts_seen[-1], "a skin that cannot be saved says nothing")
        self.check(self.dialog is editor.dialog, "the draft is gone")

    def profile_import(self):
        config = self.app.config
        before = list(config.profiles)
        mine = schema.Profile(name="Mine", segments=[schema.Segment(title="Own")])
        krita = schema.Profile(name="Other Krita", app_id="org.kde.krita.desktop", segments=[schema.Segment(title="Size")])
        self.app._offer_profiles([mine, krita])
        yield
        text = f"{self.dialog.get_body()}\n{self.dialog.get_extra_child().get_label()}"
        self.check("replaces your “Krita”" in text and "presses keys" in text, f"the import does not say what it does: {text}")
        self.check(config.profiles == before, "the import does not wait for the answer")
        self.answer("default")
        self.check(config.profiles[0] is mine and krita in config.profiles, "the import does not add the profiles")
        self.undo()
        self.check([id(item) for item in config.profiles] == [id(item) for item in before], "Undo keeps the import")

    def app_picker(self):
        self.app._show_app_picker("no such application")

        def says_so():
            return any(label_of(label) == "No application found" and label.get_mapped()
                       for label in demo._descendants(self.dialog, Gtk.Label))

        yield from until(says_so)
        self.check(says_so(), "an empty list of applications says nothing")

    def default_profiles(self):
        config = self.app.config
        extra = schema.Profile(name="Second", segments=[schema.Segment(title="Own")])
        config.profiles.append(extra)
        self.app._refresh_all()
        yield
        use = next(item for item in demo._descendants(self.app._page_bins["profiles"], Gtk.Button)
                   if item.get_tooltip_text() == "Use as default" and item.get_sensitive())
        use.emit("clicked")
        self.check(config.profiles[0] is extra, "Use as default does not move the profile to the front")
        self.undo()
        self.check(config.profiles[-1] is extra, "Undo keeps the other default profile")
        config.profiles.remove(extra)

    def settings_import(self):
        # Only the order differs: another default profile is active.
        config = self.app.config
        config.profiles.append(schema.Profile(name="Second", segments=[schema.Segment(title="Own")]))
        other = copy.deepcopy(config)
        other.profiles.insert(0, other.profiles.pop())
        self.app._offer_settings(json.dumps(schema.settings_document(other)))
        yield
        self.answer("import")
        self.check(self.app.config.profiles[0].name == "Second", "settings with another default profile are not imported")
        yield

    def assistant(self):
        config = copy.deepcopy(self.app.config)
        config.setup_done = False
        applied = []
        nothing, mouse = hardware.Detected(), hardware.Detected(mice=(hardware.Mouse("m", "m"),))
        assistant = SetupAssistant(config, nothing, lambda: mouse, lambda *choice: applied.append(choice),
                                   lambda: self.faults.append("Done dismisses the setup"), self.app._toast)
        assistant.present(self.app._window)
        yield
        assistant._rescan()
        self.check(assistant.main == hardware.MODE_MOUSE, "Look again keeps the mode that cannot work")
        assistant._show_choice()
        yield
        self.check("restart" in assistant.apply_button.get_label(), "the button does not say that the driver restarts")
        assistant.picker.entry.set_text("nonsense")
        assistant.picker.refresh()
        self.check(assistant.picker.entry.get_text() == "nonsense", "looking at the mice again deletes what is typed")
        assistant._apply()
        self.check(not applied and assistant.picker.entry.has_css_class("error"), "an unknown key is ignored")
        assistant.picker.entry.set_text("BTN_SIDE")
        assistant._apply()
        yield
        self.check(applied and applied[0][2].toggle_key == "BTN_SIDE", "the typed key is not used")
        self.check(assistant.nav.get_visible_page().get_tag() == "how-to", "the setup ends without saying how to go on")
        self.check(button(assistant.dialog, "Done").is_focus(), "Enter does not end the setup")
        button(assistant.dialog, "Done").emit("clicked")
        yield
        self.check(self.dialog is None, "Done does not close the setup")

    def assistant_mouse_key(self):
        """A mouse without the toggle key: refused, unless its user wants a keyboard shortcut."""
        plain = "N: Name=\"Plain Mouse\"\nH: Handlers=mouse1 event3\nB: KEY=70000 0 0 0 0\nB: REL=903\n"
        read, hardware.input_devices_text = hardware.input_devices_text, lambda: plain
        found = hardware.Detected(mice=tuple(hardware.list_mice(plain)))
        applied = []
        assistant = SetupAssistant(
            schema._default_config(), found, lambda: found, lambda *choice: applied.append(choice), lambda: None, self.app._toast)
        assistant.present(self.app._window)
        yield
        self.check(button(assistant.dialog, "Continue").is_focus(), "Enter does not go on")
        assistant._show_choice()
        yield
        assistant._apply()
        picker = assistant.picker
        self.check(not applied and picker.key_row.has_css_class("error"), "a key the mouse does not have is accepted")
        self.check(not assistant.shortcut_row.get_visible(), "without a chosen mouse a shortcut switches nothing")
        picker.combo.set_selected(1)
        yield
        self.check(assistant.shortcut_row.get_visible() and not assistant.shortcut_row.get_active(),
                   "a mouse without a spare button cannot be used")
        assistant._apply()
        self.check(not applied, "the key is given up by accident")
        assistant.shortcut_row.set_active(True)
        assistant._apply()
        yield
        self.check(len(applied) == 1 and applied[0][2].device == "Plain Mouse", f"the mouse is refused: {applied}")
        # The switch of the Driver page takes a button the mouse has, too.
        hardware.input_devices_text = lambda: plain.replace("KEY=70000", "KEY=1f0000")
        self.app._rebuild_page("diagnostics")
        next(row for row in demo._descendants(self.app._page_bins["diagnostics"], Adw.SwitchRow)
             if row.get_title() == "Mouse-only mode").set_active(True)
        self.check(self.app.config.mouse.toggle_key == "BTN_SIDE", f"the Driver page starts with {self.app.config.mouse}")
        self.app.config.mouse = schema.MouseConfig()
        hardware.input_devices_text = read
        self.app._rebuild_page("diagnostics")

    def assistant_ring(self):
        """On an ASUS laptop nobody knows the user says whether a ring is printed."""
        name = "ASUE1234:00 04F3:9999 Touchpad"
        found = hardware.Detected(vendor="ASUSTeK COMPUTER INC.", product="New", unsure=name, touchpads=(name,))
        for answer, mode in (("Yes, there is a ring", hardware.MODE_DIALPAD), ("No, there is none", hardware.MODE_TOUCHPAD)):
            applied, measured = [], []
            assistant = SetupAssistant(
                schema._default_config(), found, lambda: found, lambda *choice, applied=applied: applied.append(choice),
                lambda: None, self.app._toast, self.app._driver_watch.another_banner, lambda measured=measured: measured.append(True))
            assistant.present(self.app._window)
            yield
            button(assistant.dialog, "Continue").emit("clicked")
            yield
            page = assistant.nav.get_visible_page()
            self.check(page.get_tag() == "ring", "nobody asks about the ring")
            next(row for row in demo._descendants(page, Adw.ActionRow) if row.get_title() == answer).emit("activated")
            yield
            self.check(assistant.main == mode, f"“{answer}” suggests {assistant.main}")
            assistant._apply()
            yield
            self.check(applied and applied[0][0] == mode, f"“{answer}” applies {applied}")
            if mode == hardware.MODE_DIALPAD:
                button(assistant.dialog, "Calibrate now").emit("clicked")
                self.check(measured, "Calibrate now does not lead to the calibration")
                yield from until(lambda: self.dialog is None)
            else:
                yield from close(assistant.dialog)

    def behaviour(self):
        config, saved = self.app.config, self.app._app_settings["show_all_pages"]
        self.app._app_settings["show_all_pages"] = False
        config.mouse.enabled = True
        self.app._view_stack.set_visible_child_name("device")
        yield
        page = self.app._page_bins["device"]
        text = " ".join(label_of(label) for label in demo._descendants(page, Gtk.Label))
        self.check("corner" not in text and "toggle key" in text, "Behaviour explains the touchpad to a mouse user")
        self.check("Follow keyboard backlight" not in titles(page), "Behaviour offers a light that is not there")
        letters = next(row for row in demo._descendants(page, Adw.SwitchRow) if "Letters" in row.get_title())
        letters.set_active(not config.shortcuts_by_character)
        self.check(letters.get_active() == config.shortcuts_by_character, "the switch for letters does nothing")
        config.mouse.enabled = False
        self.app._app_settings["show_all_pages"] = saved

    def restarts(self):
        self.app.config.mouse.enabled = True
        self.app._rebuild_page("diagnostics")
        row = next(row for row in demo._descendants(self.app._page_bins["diagnostics"], Adw.SpinRow)
                   if row.get_title() == "Size of the movement")
        self.spawned.clear()
        for value in range(400, 900, 50):
            row.set_value(value)
        yield from ticks(1100)
        self.check(len(self.spawned) == 1, f"ten steps of a setting restart the driver {len(self.spawned)} times")

    def outside_changes(self):
        self.app._save_config()
        write_outside("From outside")
        yield from ticks(700)
        self.check(self.app.config.profiles[0].name == "From outside", "a change of config.json is not shown")
        for response, expected in (("window", "Mine"), ("file", "Newest")):
            self.app.config.profiles[0].name = "Mine"
            self.app._schedule_save()
            write_outside("Theirs")
            self.app._save_config()
            yield
            self.check(json.loads(schema.CONFIG_FILE.read_text())["profiles"][0]["name"] == "Theirs", "nobody was asked")
            write_outside("Newest")
            self.answer(response)
            yield from ticks(700)
            names = (self.app.config.profiles[0].name, json.loads(schema.CONFIG_FILE.read_text())["profiles"][0]["name"])
            self.check(names == (expected, expected), f"after “{response}” the names are {names}")
        # The draft of a skin is no setting: Use the file leaves it.
        skin_editor.SkinEditor(self.app, None, self.app._new_skin_draft("glass"), changed=True).present()
        yield
        draft = self.dialog
        self.app.config.profiles[0].name = "Mine"
        write_outside("Newer still")
        self.app._save_config()
        yield
        self.answer("file")
        yield from until(lambda: self.dialog is draft)
        self.check(self.app.config.profiles[0].name == "Newer still" and self.dialog is draft, "Use the file closes the skin editor")
        draft.force_close()
        yield
        schema.CONFIG_FILE.write_text("{ half of a")
        self.app._save_config()
        self.check(len(list(schema.CONFIG_DIR.glob("config.broken-*.json"))) == 1, "a broken file is overwritten")

    def unsaved(self):
        """Closing asks before a change that cannot be saved is lost, also after Keep my changes."""
        def full(_config):
            raise OSError(28, "No space left on device")

        def asks():
            return self.dialog is not None and self.dialog.get_heading() == "Close without saving?"

        self.app._save_config()
        save, demo.app_main.save_config = demo.app_main.save_config, full
        self.app._schedule_save()
        self.app._window.close()
        yield from until(asks)
        self.check(asks() and "No space left" in self.dialog.get_body(), "a failed save closes the window without a word")
        yield
        self.dialog.force_close()
        yield
        write_outside("Theirs")
        self.app._window.close()
        yield from until(lambda: self.dialog is not None)
        yield
        button(self.dialog, "Keep my changes").emit("clicked")
        yield from until(asks)
        self.check(asks(), "“Keep my changes” closes the window without saving them")
        yield
        self.dialog.force_close()
        yield
        demo.app_main.save_config = save

    def closing(self):
        """The last step: the window asks before its change replaces another program's, then closes."""
        self.app._save_config()
        write_outside("Theirs at the end")
        self.app.config.profiles[0].name = "Mine at the end"
        self.app._schedule_save()
        self.app._window.close()
        yield
        self.check(self.app._window.get_visible(), "the window closes without asking")
        yield from close(self.dialog)
        yield
        self.check(self.app._window.get_visible(), "the window closes without an answer")
        self.app._schedule_save()
        self.app._window.close()
        yield from until(lambda: self.dialog is not None)
        yield from opened(self.dialog)
        button(self.dialog, "Use the file").emit("clicked")
        yield from ticks(700)
        self.check(False, "the window stays open after the answer")  # closing it ended the app

    def undo(self):
        self.check(self.undos and self.undos[-1] is not None, "there is no Undo")
        self.undos[-1]()


def main():
    output = Path(sys.argv[1])
    driver_watch.GRACE_MS = GRACE_MS
    schema.save_config(demo.demo_config())
    demo.demo_hardware()
    Adw.init()
    Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
    app = demo.app_main.Application()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    probe = Probe(app)
    probe.spawned, probe.toasts_seen, probe.undos = [], [], []
    probe.set_up = True
    driver_watch.DriverWatch._is_set_up = lambda _watch: probe.set_up
    app._spawn = lambda argv, *_rest: probe.spawned.append(argv)
    app._dial_state = lambda: "Running"
    show = app._toast

    def toast(text, *, undo=None):
        probe.toasts_seen.append(text)
        probe.undos.append(undo)
        show(text, undo=undo)

    app._toast = toast

    def start(_app):
        runner = probe.steps()

        def tick():
            try:
                next(runner)
            except StopIteration:
                app._window.close()
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE

        GLib.timeout_add(TICK_MS, tick)

    app.connect("activate", start)
    app.run([])
    name = json.loads(schema.CONFIG_FILE.read_text())["profiles"][0]["name"]
    probe.check(name == "Theirs at the end", f"the window closed with “{name}” in the file")
    output.write_text(json.dumps(probe.faults, indent=1))


if __name__ == "__main__":
    main()
