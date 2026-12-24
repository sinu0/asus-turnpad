"""Widgets of the settings app for the hardware: the mouse and toggle key rows
(Driver page and setup assistant), the dialog that waits for a key, and the
first-run setup assistant. What they decide comes from ``config_app/hardware.py``
(pure, unit tested); this file only draws and wires it."""

import dataclasses

from gi.repository import Adw, Gdk, GLib, Gtk

from config.labels import KNOWN_KEYS
from config.schema import normalize_key_name
from config_app import hardware as hw
from config_app.how_to import how_to_content
from config_app.key_capture import EvdevWatcher

FINDING_ICONS = {
    "dialpad": "input-dialpad-symbolic",
    "touchpad": "input-touchpad-symbolic",
    "mouse": "input-mouse-symbolic",
    "spacemouse": "input-gaming-symbolic",
    "screen": "video-display-symbolic",
}


def _wrapped_label(text, *css):
    label = Gtk.Label(label=text, xalign=0, wrap=True)
    for name in css:
        label.add_css_class(name)
    return label


class KeyCaptureDialog:
    """Waits for the next key or mouse button and hands its evdev name to
    ``on_key``. The mouse's own events are read when its device can be opened
    (the key exactly as the driver sees it); otherwise this window's key and
    button presses count. Esc and Cancel leave without a result."""

    def __init__(self, nodes, mouse_label, on_key):
        self.on_key = on_key
        self.finished = False
        self.watcher = EvdevWatcher(nodes, self._from_device)
        self.reading = self.watcher.start() > 0

        self.dialog = Adw.Dialog(title="Toggle key", content_width=420)
        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        pad = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for setter in (pad.set_margin_top, pad.set_margin_bottom, pad.set_margin_start, pad.set_margin_end):
            setter(24)
        pad.set_halign(Gtk.Align.FILL)
        icon = Gtk.Image.new_from_icon_name("input-mouse-symbolic")
        icon.set_pixel_size(64)
        icon.add_css_class("dim-label")
        pad.append(icon)
        heading = Gtk.Label(label="Press the key or button now")
        heading.add_css_class("title-3")
        heading.set_wrap(True)
        pad.append(heading)
        if self.reading:
            body = (f"Listening to {mouse_label}: press the side button, or the key a button of the mouse sends "
                    "(set up in its own software). Nothing is grabbed: the desktop gets the key as well.")
        else:
            body = ("The mouse cannot be read directly here (you may not be in the “input” group, or it is not "
                    "connected), so this window listens instead: press a key, or click a side or the middle "
                    "button of the mouse on this window. The mouse itself has to send that key.")
        body_label = _wrapped_label(body, "dim-label")
        body_label.set_justify(Gtk.Justification.CENTER)
        body_label.set_xalign(0.5)
        pad.append(body_label)
        self.hint = _wrapped_label("", "error")
        self.hint.set_xalign(0.5)
        self.hint.set_justify(Gtk.Justification.CENTER)
        self.hint.set_visible(False)
        pad.append(self.hint)
        self.cancel = Gtk.Button(label="Cancel", halign=Gtk.Align.CENTER)
        self.cancel.connect("clicked", lambda _button: self.dialog.close())
        pad.append(self.cancel)
        self.pad = pad
        view.set_content(pad)
        self.dialog.set_child(view)

        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key_pressed)
        view.add_controller(keys)
        # Clicks anywhere but on Cancel; the gesture does not claim them.
        click = Gtk.GestureClick()
        click.set_button(0)
        click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        click.connect("pressed", self._clicked)
        pad.add_controller(click)
        self.dialog.connect("closed", lambda _dialog: self.watcher.stop())

    def present(self, parent):
        self.dialog.present(parent)

    def _say(self, hint):
        self.hint.set_label(hint)
        self.hint.set_visible(bool(hint))

    def _accept(self, name, hint=""):
        if self.finished:
            return
        name, reason = hw.captured_key(name) if name else (None, hint)
        if name is None:
            self._say(reason or hint)
            return
        self.finished = True
        self.watcher.stop()
        self.dialog.close()
        self.on_key(name)

    def _from_device(self, name):
        self._accept(name)
        return self.finished

    def _key_pressed(self, _controller, keyval, keycode, _state):
        if keyval == Gdk.KEY_Escape:
            return False  # the dialog closes
        if self.reading:
            return True
        name = hw.gtk_key_name(keycode)
        self._accept(name, "That key is not one the driver knows")
        return True

    def _clicked(self, gesture, _presses, x, y):
        if self.reading:
            return
        target = self.pad.pick(x, y, Gtk.PickFlags.DEFAULT)
        if target is not None and (target is self.cancel or target.is_ancestor(self.cancel)):
            return
        name, hint = hw.gtk_button_name(gesture.get_current_button())
        self._accept(name, hint)


class MousePicker:
    """The rows for a mouse dial: which mouse, which key switches the dial, and
    the key name typed (advanced). ``mouse`` is the MouseConfig edited;
    ``changed(attribute)`` runs after the user changed ``device`` or
    ``toggle_key``; ``parent`` is a widget of the window dialogs open over."""

    def __init__(self, mouse, changed, parent, toast):
        self.mouse = mouse
        self.changed = changed
        self.parent = parent
        self.toast = toast
        self.mice = []
        self.devices_text = ""
        self.values = [""]
        self._updating = False

        self.combo = Adw.ComboRow(title="Mouse", subtitle="The mouse that sends the toggle key and turns the dial")
        self.combo.set_model(Gtk.StringList.new([""]))
        self.combo.connect("notify::selected", self._on_selected)
        self.key_row = Adw.ActionRow(title="Toggle key")
        self.key_row.set_subtitle_lines(0)
        self.capture_button = Gtk.Button(label="Press the key…", valign=Gtk.Align.CENTER)
        self.capture_button.set_tooltip_text("Press the mouse button or key that should switch the dial on and off")
        self.capture_button.connect("clicked", lambda _button: self.capture())
        self.key_row.add_suffix(self.capture_button)
        self.entry = Adw.EntryRow(title="Key name (advanced), e.g. F13, KEY_3 or BTN_SIDE")
        self.entry.set_show_apply_button(True)
        self.entry.connect("apply", lambda _entry: self.use_typed_key())
        self.entry.set_text(mouse.toggle_key)
        self.rows = [self.combo, self.key_row, self.entry]
        self.refresh()

    def refresh(self):
        """Read the mice again (the page was shown, or a mouse was plugged in)."""
        self.devices_text = hw.input_devices_text()
        self.mice = hw.list_mice(self.devices_text)
        labels, self.values, selected = hw.mouse_choices(self.mice, self.mouse.device)
        self._updating = True
        self.combo.set_model(Gtk.StringList.new(labels))
        self.combo.set_selected(selected)
        self._updating = False
        self._show_key()

    def _show_key(self):
        text = hw.describe_key(self.mouse.toggle_key)
        self.key_row.remove_css_class("error")
        if self.lacks_key():
            text += "\nThe mouse does not have this key: press the button you want to use, " + (
                "or switch the dial with a keyboard shortcut." if self.mouse.device
                else "or choose the mouse by its name to switch the dial with a keyboard shortcut.")
        self.key_row.set_subtitle(GLib.markup_escape_text(text))

    def lacks_key(self):
        return hw.lacks_key(self.devices_text, self.mouse)

    def suggest_key(self, first_time=False):
        """Mouse-only mode is about to be switched on: take a button the mouse has when no key was chosen yet."""
        self.mouse.toggle_key = hw.key_to_start_with(self.devices_text, self.mouse, first_time)
        self.entry.set_text(self.mouse.toggle_key)
        self._show_key()

    def point_at_key(self):
        """The key keeps the dial from being switched on: show the row that says so."""
        self.key_row.add_css_class("error")
        self.capture_button.grab_focus()
        self.key_row.get_ancestor(Gtk.Viewport).scroll_to(self.key_row, None)

    def _on_selected(self, combo, _param):
        if self._updating:
            return
        index = combo.get_selected()
        if index >= len(self.values):
            return
        value = self.values[index]
        if value != self.mouse.device:
            self.mouse.device = value
            self._show_key()
            self.changed("device")

    def capture(self):
        nodes = hw.mouse_nodes(self.mice, self.mouse.device)
        labels = [mouse.label for mouse in self.mice if hw.device_matches(self.mouse.device, mouse.name)]
        label = labels[0] if len(labels) == 1 else "the mouse"
        KeyCaptureDialog(nodes, label, self.set_key).present(self.parent)

    def set_key(self, name):
        """Use ``name`` (an evdev KEY_/BTN_ name) as the toggle key."""
        self.entry.set_text(name)
        self.entry.remove_css_class("error")
        if self.mouse.toggle_key != name:
            self.mouse.toggle_key = name
            self.changed("toggle_key")
        self._show_key()
        self.toast(f"Toggle key: {hw.describe_key(name)}")

    def use_typed_key(self):
        """Take the key name in the entry; returns False and marks the entry when it is none."""
        name = normalize_key_name(self.entry.get_text(), "")
        # Keys come from the evdev table; mouse buttons cannot be checked here.
        if name not in KNOWN_KEYS and not name.startswith("BTN_") and hw.code_for_name(name) is None:
            self.entry.add_css_class("error")
            self.toast(f"“{self.entry.get_text().strip()}” is not a key name")
            return False
        self.entry.remove_css_class("error")
        if name != self.mouse.toggle_key:
            self.set_key(name)
        return True


class SetupAssistant:
    """The first-run dialog: what was found, the modes to use, how to use the dial.

    ``rescan()`` returns a fresh ``hardware.Detected``; ``finish(main,
    spacemouse, mouse)`` applies the choice (``mouse`` is a MouseConfig);
    ``dismissed()`` runs when the dialog is closed without applying it.
    ``banner()`` makes the banner about a driver that does not run, for the last
    page, and ``calibrate()`` opens the Calibration page."""

    def __init__(self, config, found, rescan, finish, dismissed, toast, banner=None, calibrate=None):
        self.config = config
        self.found = found
        self.rescan = rescan
        self.finish = finish
        self.dismissed = dismissed
        self.toast = toast
        self.banner = banner
        self.calibrate = calibrate
        self.done = False
        self._finding_rows = []
        self.mouse = dataclasses.replace(config.mouse)
        self.main = hw.current_main_mode(config)
        self.spacemouse = config.spacemouse.enabled
        self._suggest()
        self.dialog = None
        self.nav = None
        self.picker = None
        self._findings_group = None

    def _suggest(self):
        """A first run takes the suggestion; later runs start from what is set."""
        self.suggestion = hw.suggest_modes(self.found)
        if not self.config.setup_done:
            self.main = self.suggestion.main or self.main
            self.spacemouse = self.suggestion.spacemouse

    # Layout helpers ---------------------------------------------------------------------

    @staticmethod
    def _page(title, tag, content, buttons):
        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        content.set_margin_top(12)
        content.set_margin_bottom(12)
        content.set_margin_start(12)
        content.set_margin_end(12)
        clamp = Adw.Clamp()
        clamp.set_maximum_size(560)
        clamp.set_child(content)
        scroll.set_child(clamp)
        view.set_content(scroll)
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, halign=Gtk.Align.END)
        for setter in (bar.set_margin_top, bar.set_margin_bottom, bar.set_margin_start, bar.set_margin_end):
            setter(12)
        for button in buttons:
            bar.append(button)
        bar.set_visible(bool(buttons))
        view.add_bottom_bar(bar)
        return Adw.NavigationPage(child=view, title=title, tag=tag)

    def present(self, parent):
        self.dialog = Adw.Dialog(title="Set up devices", content_width=560, content_height=640)
        self.nav = Adw.NavigationView()
        self.nav.add(self._summary_page())
        self.dialog.set_child(Adw.ToastOverlay(child=self.nav))
        self.dialog.connect("closed", self._on_closed)
        self._go.connect("map", lambda button: button.grab_focus())
        self.dialog.present(parent)

    def _on_closed(self, _dialog):
        if not self.done:
            self.dismissed()

    # Step 1: what was found --------------------------------------------------------------

    def _summary_page(self):
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self._intro = _wrapped_label("", "dim-label")
        content.append(self._intro)
        self._findings_group = Adw.PreferencesGroup(title="Found")
        rescan = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        rescan.set_tooltip_text("Look again")
        rescan.add_css_class("flat")
        rescan.set_valign(Gtk.Align.CENTER)
        rescan.connect("clicked", lambda _button: self._rescan())
        self._findings_group.set_header_suffix(rescan)
        content.append(self._findings_group)
        later = Gtk.Button(label="Not now")
        later.connect("clicked", lambda _button: self.dialog.close())
        self._go = Gtk.Button(label="Continue")
        self._go.add_css_class("suggested-action")
        self._go.connect("clicked", lambda _button: self._after_findings())
        self._fill_findings()
        return self._page("Set up devices", "found", content, [later, self._go])

    def _fill_findings(self):
        group = self._findings_group
        for row in self._finding_rows:
            group.remove(row)
        self._finding_rows = []
        findings = hw.findings(self.found)
        anything = any(finding.found for finding in findings)
        self._intro.set_label(
            "Turnpad can drive its dial from a DialPad, any touchpad, a mouse or a SpaceMouse. "
            "This is what was found on this computer." if anything else
            "Nothing that can be a dial was found: Turnpad needs a touchpad, a mouse with a wheel or a SpaceMouse. "
            "Connect one and look again with the round arrow, or do this later: Driver page, Set up…"
        )
        self._go.set_visible(anything or bool(self.found.unsure))
        for finding in findings:
            row = Adw.ActionRow(title=GLib.markup_escape_text(finding.title))
            row.set_subtitle(GLib.markup_escape_text(finding.detail))
            row.set_subtitle_lines(0)
            row.add_prefix(Gtk.Image.new_from_icon_name(FINDING_ICONS.get(finding.kind, "input-dialpad-symbolic")))
            status = Gtk.Image.new_from_icon_name("object-select-symbolic" if finding.found else "window-close-symbolic")
            if not finding.found:
                status.add_css_class("dim-label")
            status.set_tooltip_text("Found" if finding.found else "Not found")
            row.add_suffix(status)
            group.add(row)
            self._finding_rows.append(row)

    def _rescan(self):
        self.found = self.rescan()
        self._suggest()
        self._fill_findings()

    def _after_findings(self):
        if self.found.unsure and not self.found.knob:
            self._ask_about_ring()
        else:
            self._show_choice()

    def _ask_about_ring(self):
        """An ASUS laptop the table does not list: only its user can see whether it has a DialPad."""
        found = self.found
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.append(_wrapped_label(
            f"{found.product or 'This laptop'} is not in the list of laptops Turnpad knows. Please look at its touchpad.",
            "dim-label",
        ))
        group = Adw.PreferencesGroup(title="Is a ring printed on the touchpad?")

        def answer(printed):
            self.found = hw.with_ring(found, printed)
            self._suggest()
            self.main = self.suggestion.main
            self._show_choice()

        for printed, title, subtitle in (
            (True, "Yes, there is a ring",
             "The touchpad is a DialPad: you turn on the printed ring and tap its centre. "
             "You measure the ring once with Calibration."),
            (False, "No, there is none",
             "Also when numbers are printed on it. The whole touchpad can be the dial instead: "
             "you circle a finger anywhere, and the dial on the screen shows where you are."),
        ):
            row = Adw.ActionRow(title=title, subtitle=subtitle, activatable=True)
            row.set_subtitle_lines(0)
            row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
            row.connect("activated", lambda _row, printed=printed: answer(printed))
            group.add(row)
        content.append(group)
        self.nav.push(self._page("Your touchpad", "ring", content, []))

    # Step 2: the modes ---------------------------------------------------------------------

    def _show_choice(self):
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.append(_wrapped_label("Choose what drives the dial. You can change this later on the Driver page.", "dim-label"))

        group = Adw.PreferencesGroup(title="Dial")
        self._radios = {}
        first = None
        options = (
            (hw.MODE_DIALPAD, "DialPad mode", "An ASUS laptop with the printed DialPad (its ring, centre and light) or the ASUS Dial knob"),
            (hw.MODE_TOUCHPAD, "Touchpad mode", "Any touchpad becomes the dial while it is on"),
            (hw.MODE_MOUSE, "Mouse-only mode", "A mouse: the wheel turns the dial, a button or key switches it on"),
        )
        for mode, title, subtitle in options:
            row = Adw.ActionRow(title=title, subtitle=subtitle)
            row.set_subtitle_lines(0)
            check = Gtk.CheckButton()
            check.set_valign(Gtk.Align.CENTER)
            if first is None:
                first = check
            else:
                check.set_group(first)
            check.set_active(self.main == mode)
            check.connect("toggled", self._on_main_toggled, mode)
            row.add_prefix(check)
            row.set_activatable_widget(check)
            if mode == self.suggestion.main:
                badge = Gtk.Label(label="Suggested")
                badge.add_css_class("proart-badge")
                badge.set_valign(Gtk.Align.CENTER)
                row.add_suffix(badge)
            group.add(row)
            self._radios[mode] = check
        content.append(group)

        sm_group = Adw.PreferencesGroup()
        self.sm_row = Adw.SwitchRow(title="SpaceMouse mode", subtitle="A 3Dconnexion SpaceMouse through spacenavd")
        self.sm_row.set_active(self.spacemouse)
        self.sm_row.connect("notify::active", self._on_spacemouse_toggled)
        if self.suggestion.spacemouse:
            badge = Gtk.Label(label="Suggested")
            badge.add_css_class("proart-badge")
            badge.set_valign(Gtk.Align.CENTER)
            self.sm_row.add_suffix(badge)
        sm_group.add(self.sm_row)
        content.append(sm_group)

        self.mouse_group = Adw.PreferencesGroup(title="Mouse")
        self.picker = MousePicker(self.mouse, lambda _attribute: self._update(), self.dialog, self.toast)
        for row in self.picker.rows:
            self.mouse_group.add(row)
        self.shortcut_row = Adw.SwitchRow(
            title="Use a keyboard shortcut instead",
            subtitle="For a mouse without a spare button; the Driver page has the command for the shortcut",
            # Chosen before: the mode is on and the mouse has never had the key.
            active=self.config.mouse.enabled,
        )
        self.mouse_group.add(self.shortcut_row)
        if not self.config.mouse.enabled:
            self.picker.suggest_key(first_time=not self.config.setup_done)
        content.append(self.mouse_group)

        self.hint_group = Adw.PreferencesGroup()
        hint = Adw.ActionRow(title=hw.TWO_OPENERS_HINT)
        hint.set_title_lines(0)
        hint.add_prefix(Gtk.Image.new_from_icon_name("dialog-warning-symbolic"))
        self.hint_group.add(hint)
        content.append(self.hint_group)

        self.notes = _wrapped_label("", "dim-label", "caption")
        content.append(self.notes)

        self.apply_button = Gtk.Button()
        self.apply_button.add_css_class("suggested-action")
        self.apply_button.connect("clicked", lambda _button: self._apply())
        page = self._page("Modes", "modes", content, [self.apply_button])
        self.nav.push(page)
        self._update()

    def _on_main_toggled(self, check, mode):
        if check.get_active():
            self.main = mode
            self._update()

    def _on_spacemouse_toggled(self, row, _param):
        self.spacemouse = row.get_active()
        self._update()

    def _update(self):
        self.mouse_group.set_visible(self.main == hw.MODE_MOUSE)
        # The driver uses a mouse without the key only when it is chosen by name.
        self.shortcut_row.set_visible(bool(self.mouse.device) and self.picker.lacks_key())
        self.hint_group.set_visible(self.main == hw.MODE_MOUSE and self.spacemouse)
        notes = hw.mode_notes(self.found, self.main, self.spacemouse)
        self.notes.set_label("\n".join(notes))
        self.notes.set_visible(bool(notes))
        restart = hw.needs_restart(self.config, self.main, self.spacemouse, self.mouse)
        self.apply_button.set_label("Apply and restart the driver" if restart else "Apply")

    def _apply(self):
        if self.main == hw.MODE_MOUSE:
            if not self.picker.use_typed_key():
                return
            by_shortcut = self.shortcut_row.get_visible() and self.shortcut_row.get_active()
            if self.picker.lacks_key() and not by_shortcut:
                self.picker.point_at_key()
                return
        self.done = True
        self.finish(self.main, self.spacemouse, self.mouse)
        self._show_how_to()

    # Step 3: how to use it -------------------------------------------------------------------

    def _show_how_to(self):
        content = how_to_content(self.config, self.found)
        close = Gtk.Button(label="Done")
        close.connect("clicked", lambda _button: self.dialog.close())
        buttons = [close]
        measured = self.found.layout or not self.found.dialpad or self.found.knob
        if self.calibrate is None or self.main != hw.MODE_DIALPAD or measured:
            close.add_css_class("suggested-action")
        else:
            content.prepend(_wrapped_label(
                "First measure the ring: this laptop is not in the list of known ones, so the dial does not know where it is."))
            calibrate = Gtk.Button(label="Calibrate now")
            calibrate.add_css_class("suggested-action")
            calibrate.connect("clicked", lambda _button: (self.dialog.close(), self.calibrate()))
            buttons.append(calibrate)
        page = self._page("How to use the dial", "how-to", content, buttons)
        if self.banner is not None:
            page.get_child().add_top_bar(self.banner())
        buttons[-1].connect("map", lambda button: button.grab_focus())
        # Nothing to go back to: the choice is made.
        self.nav.replace([page])
