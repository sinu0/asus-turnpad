"""The Driver page: the driver's status, the modes of this computer, the setup
assistant and exporting or importing all settings."""

import copy
import dataclasses
import json
import os
import threading

from gi.repository import Adw, Gio, GLib, Gtk

from config.identity import DBUS_INTERFACE, DBUS_NAME, DBUS_PATH, SLUG
from config.schema import (
    CONFIG_DIR,
    CONFIG_FILE,
    ConfigError,
    describe_changes,
    merge_portable,
    portable_config,
    settings_document,
    settings_from_text,
    shell_commands,
)
from config_app import diagnostics_report, files
from config_app import hardware as hw
from config_app import profile_list as pl
from config_app import screen_page as sp
from config_app import spacemouse as sm
from config_app.app_part import AppPart
from config_app.device_dialogs import MousePicker, SetupAssistant
from config_app.session_status import SETUP_ADVICE, dial_state
from config_app.widgets import _icon_button, _spin_row, _switch_row


def without_import(now, imported, previous):
    """``now`` with what an import changed as it was before; what was changed since then stays."""
    if now == imported:
        return previous
    if not dataclasses.is_dataclass(now):
        return now
    result = copy.copy(now)
    for name in vars(now):
        setattr(result, name, without_import(*(getattr(settings, name) for settings in (now, imported, previous))))
    return result


def toggle_command():
    """Switches the dial on or off; for a keyboard shortcut."""
    if GLib.find_program_in_path(SLUG):
        return f"{SLUG} toggle"
    return f"gdbus call --session --dest {DBUS_NAME} --object-path {DBUS_PATH} --method {DBUS_INTERFACE}.Toggle"


class DriverPage(AppPart):
    """Mixin of the settings app's Application (main.py), which holds the state."""

    def _build_diagnostics_page(self):
        content = self._page_box()
        status = Adw.PreferencesGroup(title="Driver status")
        rows = {}
        for key, title in (
            ("service", "Driver"),
            ("enabled", "Dial"),
            ("application", "Focused application"),
            ("profile", "Active profile"),
            ("function", "Selected function"),
            ("environment", "Environment"),
            ("touchpad", "Mode"),
            ("configuration", "Configuration"),
        ):
            row = Adw.ActionRow(use_markup=False, title=title, subtitle="Unknown")
            row.set_subtitle_lines(0)
            status.add(row)
            rows[key] = row
        self._diagnostics_rows = rows
        self._dial_state_row = Adw.ActionRow(use_markup=False, title="On-screen dial", subtitle="Unknown")
        self._dial_state_row.set_subtitle_lines(0)
        status.add(self._dial_state_row)

        refresh = _icon_button("view-refresh-symbolic", "Refresh", self._refresh_diagnostics)
        status.set_header_suffix(refresh)
        content.append(status)
        content.append(self._devices_group())
        content.append(self._shortcut_group())
        content.append(self._emulation_group())
        content.append(self._mouse_group())
        self._openers_group = Adw.PreferencesGroup()
        hint = Adw.ActionRow(title=hw.TWO_OPENERS_HINT)
        hint.set_title_lines(0)
        hint.add_prefix(Gtk.Image.new_from_icon_name("dialog-warning-symbolic"))
        self._openers_group.add(hint)
        content.append(self._openers_group)
        self._update_openers_hint()

        tools = Adw.PreferencesGroup(title="Tools")
        reload_row = Adw.ActionRow(title="Reload configuration", subtitle="The driver normally reloads after every change")
        reload_button = Gtk.Button(label="Reload")
        reload_button.set_valign(Gtk.Align.CENTER)
        reload_button.connect("clicked", lambda _button: self._reload_driver())
        reload_row.add_suffix(reload_button)
        tools.add(reload_row)
        folder_row = Adw.ActionRow(title="Configuration file", subtitle=GLib.markup_escape_text(str(CONFIG_FILE)))
        open_button = Gtk.Button(label="Open folder")
        open_button.set_valign(Gtk.Align.CENTER)
        open_button.connect(
            "clicked",
            lambda _button: Gtk.FileLauncher.new(Gio.File.new_for_path(str(CONFIG_DIR))).launch(self._window, None, None),
        )
        folder_row.add_suffix(open_button)
        tools.add(folder_row)
        export_row = Adw.ActionRow(
            title="Export all settings",
            subtitle="Profiles, dial look, gesture feel and SpaceMouse buttons as a file for another computer; "
            "the touchpad, devices and modes of this computer are not included",
        )
        export_row.set_subtitle_lines(0)
        export_button = Gtk.Button(label="Export…")
        export_button.set_valign(Gtk.Align.CENTER)
        export_button.connect("clicked", lambda _button: self._export_settings())
        export_row.add_suffix(export_button)
        tools.add(export_row)
        import_row = Adw.ActionRow(
            title="Import settings",
            subtitle="Replaces the profiles and looks with the ones of an exported file; "
            "this computer's own devices and modes stay",
        )
        import_row.set_subtitle_lines(0)
        import_button = Gtk.Button(label="Import…")
        import_button.set_valign(Gtk.Align.CENTER)
        import_button.connect("clicked", lambda _button: self._import_settings())
        import_row.add_suffix(import_button)
        tools.add(import_row)
        report_row = Adw.ActionRow(
            title="Diagnostic report",
            subtitle="Versions, devices, services and the driver's last messages for a bug report; nothing is sent",
        )
        report_row.set_subtitle_lines(0)
        report_button = Gtk.Button(label="Copy diagnostic report")
        report_button.set_valign(Gtk.Align.CENTER)
        report_button.connect("clicked", self._copy_diagnostic_report)
        report_row.add_suffix(report_button)
        tools.add(report_row)
        content.append(tools)
        return self._scrolled_content(content)

    def _copy_diagnostic_report(self, button):
        """Collecting it asks other programs and can take a few seconds: not in the main loop."""
        button.set_sensitive(False)

        def work():
            try:
                report, error = diagnostics_report.build_report(), None
            except Exception as failure:
                report, error = None, failure
            GLib.idle_add(finished, report, error)

        def finished(report, error):
            button.set_sensitive(True)
            if error is not None:
                self._toast(f"The report could not be made: {error or type(error).__name__}")
                return GLib.SOURCE_REMOVE
            self._window.get_display().get_clipboard().set(report)
            self._toast("Report copied. Read it before you post it")
            return GLib.SOURCE_REMOVE

        threading.Thread(target=work, daemon=True).start()

    def _devices_group(self):
        """Detecting the hardware again and which pages to show."""
        group = Adw.PreferencesGroup(title="This computer")
        row = Adw.ActionRow(
            title="Set up devices again",
            subtitle="Looks for a DialPad, touchpad, mouse and SpaceMouse and suggests the modes",
        )
        row.set_subtitle_lines(0)
        button = Gtk.Button(label="Set up…")
        button.set_valign(Gtk.Align.CENTER)
        button.connect("clicked", lambda _button: self._show_setup_assistant())
        row.add_suffix(button)
        group.add(row)
        group.add(_switch_row(
            "Show all pages",
            "Also show the pages for hardware this computer does not seem to have (Calibration, SpaceMouse, Screen)",
            self._app_settings["show_all_pages"], self._on_show_all_pages,
        ))
        return group

    def _on_show_all_pages(self, active):
        if self._app_settings["show_all_pages"] == active:
            return
        self._app_settings["show_all_pages"] = active
        if not hw.save_app_settings(self._app_settings):
            self._toast("Could not save this preference")
        self._update_page_visibility()

    def _update_openers_hint(self):
        if self._openers_group is not None and self.config is not None:
            self._openers_group.set_visible(hw.two_openers(self.config))

    def _rescan_hardware(self):
        self._found = hw.detect(status=self._driver_status, ring=hw.ring_answer(self.config, self._app_settings))
        self._update_page_visibility()
        return self._found

    # --- Setup assistant -----------------------------------------------------------------------

    def _show_setup_assistant(self):
        if self.config is None or self._window is None:
            return
        self._rescan_hardware()
        assistant = SetupAssistant(
            self.config, self._found, self._rescan_hardware, self._finish_setup, self._dismiss_setup, self._toast,
            self._driver_watch.another_banner, lambda: self._view_stack.set_visible_child_name("calibration"),
        )
        self._setup_assistant = assistant
        assistant.present(self._window)

    def _finish_setup(self, main, spacemouse, mouse):
        config = self.config
        restart = hw.needs_restart(config, main, spacemouse, mouse)
        hw.apply_modes(config, main, spacemouse)
        config.mouse.device, config.mouse.toggle_key = mouse.device, mouse.toggle_key
        config.setup_done = True
        self._set_ring_unanswered(False)
        self._rebuild_page("diagnostics")
        self._rebuild_page("spacemouse")
        self._refresh_diagnostics()
        self._update_page_visibility()
        if restart:
            self._restart_driver()
        else:
            self._schedule_save()

    def _dismiss_setup(self):
        """The assistant was closed without applying: it does not come back by itself."""
        if self.config is not None and not self.config.setup_done:
            self.config.setup_done = True
            self._set_ring_unanswered(True)
            self._schedule_save()

    def _set_ring_unanswered(self, unanswered):
        if self._app_settings.get("ring_unanswered", False) != unanswered:
            self._app_settings["ring_unanswered"] = unanswered
            hw.save_app_settings(self._app_settings)

    # --- All settings: export and import ---------------------------------------------------------

    def _export_settings(self):
        files.export_text(
            self, "Export all settings", "turnpad-settings.json",
            json.dumps(settings_document(self.config), indent=2) + "\n", "Exported the settings",
        )

    def _import_settings(self):
        files.import_text(self, "Import settings", self._offer_settings)

    def _offer_settings(self, text):
        """Check an exported settings file, show what it changes and ask."""
        try:
            merged = merge_portable(self.config, settings_from_text(text))
        except ConfigError as error:
            alert = Adw.AlertDialog(heading="Not a usable settings file", body=str(error))
            alert.add_response("close", "Close")
            alert.present(self._window)
            return
        changes = describe_changes(self.config, merged)
        if not changes:
            self._toast("Nothing to import: these settings are the same")
            return
        body = (
            "This replaces:\n" + "\n".join(f"• {line}" for line in changes)
            + "\n\nThe touchpad, devices and modes of this computer stay as they are."
        )
        # Commands already in the settings here are no news; the new ones are asked about.
        known = set(shell_commands(self.config.profiles, self.config.spacemouse.buttons, self.config.spacemouse.layers))
        self._confirm_profiles(
            merged.profiles, lambda _response: self._apply_settings(merged),
            heading="Import these settings?", body=body, responses={"import": "Import"},
            spacemouse_buttons=merged.spacemouse.buttons, known_commands=known,
            spacemouse_layers=merged.spacemouse.layers,
        )

    def _apply_settings(self, merged):
        previous = self.config
        # A profile the import does not change stays the same object: what is changed in it later is no import.
        same = list(previous.profiles)
        merged.profiles = [same.pop(same.index(new)) if new in same else new for new in merged.profiles]
        self._use_settings(merged)
        imported, before, after = copy.deepcopy(merged), list(previous.profiles), list(merged.profiles)

        def undo():
            config = without_import(self.config, imported, previous)
            if config is not previous:
                config.profiles = pl.without_change(self.config.profiles, before, after)
            self._use_settings(config)

        self._toast("Imported the settings", undo=undo)

    def _use_settings(self, config):
        before = portable_config(self.config)["spacemouse"]
        self._screen_sync.mark(*sp.SCREEN_FIELDS)
        self._use_config(config)
        if before != portable_config(config)["spacemouse"] and config.spacemouse.enabled:
            # The driver reads the SpaceMouse settings when it starts.
            self._restart_driver()
        else:
            self._reload_driver()

    def _emulation_group(self):
        """Emulated dial for touchpads without a DialPad."""
        emulation = self.config.emulation
        group = Adw.PreferencesGroup(
            title="Touchpad mode",
            description=(
                "Without a DialPad (no printed dial, no light) the driver can emulate it: "
                "while the dial is on, the whole touchpad is the dial and the pointer stands still."
            ),
        )
        options = []

        def emulate_changed(active):
            for row in options:
                row.set_sensitive(active)
            if emulation.enabled != active:
                emulation.enabled = active
                # The driver picks its touchpad at start.
                self._restart_driver()

        group.add(_switch_row(
            "Touchpad mode", "Emulate the DialPad on any touchpad; restarts the driver",
            emulation.enabled, emulate_changed,
        ))
        options.append(_switch_row(
            "Switch with the top-right corner",
            "Hold the corner as long as the hold time on the Behaviour page; off: only the keyboard shortcut",
            emulation.corner, lambda active: self._set_config("emulation", "corner", active),
        ))
        options.append(_spin_row(
            "Centre button size", "Percent of the touchpad's height",
            emulation.center_size, 10, 60, 5, 0,
            lambda value: self._set_config("emulation", "center_size", int(value)),
        ))
        for row in options:
            row.set_sensitive(emulation.enabled)
            group.add(row)

        return group

    def _shortcut_group(self):
        """The command that switches the dial in every mode, for a shortcut of the desktop."""
        group = Adw.PreferencesGroup(title="Switch the dial on")
        shortcut = Adw.ActionRow(
            title="Keyboard shortcut",
            subtitle="Switches the dial on or off: add a custom shortcut with the copied command",
        )

        def copy_command():
            self._window.get_display().get_clipboard().set(toggle_command())
            self._toast("Command copied; paste it into a custom shortcut")

        shortcut.add_suffix(_icon_button("edit-copy-symbolic", "Copy the command", copy_command))
        if GLib.find_program_in_path("gnome-control-center"):
            shortcut.add_suffix(_icon_button(
                "preferences-desktop-keyboard-shortcuts-symbolic", "Open the keyboard settings",
                lambda: self._spawn(["gnome-control-center", "keyboard"], "GNOME Settings is not available"),
            ))
        group.add(shortcut)
        return group

    def _mouse_group(self):
        """A mouse as the dial for a computer without a touchpad."""
        mouse = self.config.mouse
        group = Adw.PreferencesGroup(
            title="Mouse-only mode",
            description=(
                "Without a touchpad a mouse can be the dial: the wheel turns it, the middle button is its "
                "centre, a left click selects and a right click goes back. While the dial is on, the "
                "pointer stands still (the driver grabs the mouse)."
            ),
        )
        options = []

        def enabled_changed(active):
            for row in options:
                row.set_sensitive(active)
            if mouse.enabled != active:
                mouse.enabled = active
                if active:
                    self._mouse_picker.suggest_key()
                self._update_openers_hint()
                # The driver opens its devices at start.
                self._restart_driver()

        group.add(_switch_row(
            "Mouse-only mode", "A mouse is the dial, no touchpad needed; restarts the driver",
            mouse.enabled, enabled_changed,
        ))

        def picked(_attribute):
            # The driver opens its devices at start.
            self._restart_driver() if mouse.enabled else self._schedule_save()

        self._mouse_picker = MousePicker(mouse, picked, self._window, self._toast)
        options.extend(self._mouse_picker.rows)

        def apply_mouse_setting(attribute, value):
            if getattr(mouse, attribute) != value:
                setattr(mouse, attribute, value)
                # Read when the driver starts.
                self._restart_driver_soon() if mouse.enabled else self._schedule_save()

        options.append(_switch_row(
            "Move the mouse around the dial",
            "The direction you move the mouse is the dial's angle: move towards a tile, circle to turn. "
            "The wheel keeps working",
            mouse.motion, lambda active: apply_mouse_setting("motion", active),
        ))
        options.append(_spin_row(
            "Size of the movement", "Mouse counts the hand travels before the dial follows; smaller is more sensitive",
            mouse.motion_radius, 50, 2000, 50, 0,
            lambda value: apply_mouse_setting("motion_radius", int(value)),
        ))

        tip = Adw.ActionRow(
            title="Which key?",
            subtitle=(
                "It must come from the mouse itself. Switching the dial on, a side button still does its own "
                "work too: it goes back in a browser. F13 does nothing else: map the button to it with Piper "
                "(Logitech G series) or the mouse's own software."
            ),
        )
        tip.set_subtitle_lines(0)
        options.append(tip)
        for row in options:
            row.set_sensitive(mouse.enabled)
            group.add(row)
        return group

    def _show_no_driver(self, error):
        for key, row in self._diagnostics_rows.items():
            row.set_visible(key == "service")
        if isinstance(error, GLib.Error) and not error.matches(Gio.dbus_error_quark(), Gio.DBusError.SERVICE_UNKNOWN):
            text = f"No answer: {error.message}"
        else:
            text = (f"Not running. Does it not start? {SETUP_ADVICE} "
                    "The diagnostic report below has the driver's messages.")
        self._diagnostics_rows["service"].set_subtitle(text)
        self._driver_status = None
        self._update_page_visibility()
        self._update_spacemouse_status(None)

    @staticmethod
    def _configuration_state(status):
        """What the driver runs from config.json (GetStatus), in words."""
        if "config_revision" not in status:
            return "Unknown (older driver)"
        revision = str(status.get("config_revision") or "")
        parts = [f"Applied ({revision})" if revision else "No config.json: the default functions"]
        if status.get("config_pending"):
            # The driver applies it between gestures.
            parts.append("the newest settings apply when the finger lifts")
        if status.get("config_error"):
            parts.append(f"not applied: {status['config_error']}")
        return " · ".join(parts)

    def _refresh_diagnostics(self):
        self._refresh_screen_presence()
        if self._mouse_picker is not None:
            # A mouse plugged in since the page was built.
            self._mouse_picker.refresh()
        self._rescan_hardware()
        rows = self._diagnostics_rows
        if not rows:
            return
        rows["service"].set_subtitle("Checking…")
        self._call_driver("GetStatus", "(a{sv})", self._on_diagnostics_status)
        if self._view_stack.get_visible_child_name() == "diagnostics":
            self._refresh_dial_state()

    def _dial_state(self):
        return dial_state(diagnostics_report.command_runner(), os.environ)

    def _refresh_dial_state(self):
        """Asks GNOME Shell or systemd: not in the main loop."""
        row = self._dial_state_row
        threading.Thread(
            target=lambda: GLib.idle_add(row.set_subtitle, self._dial_state()), daemon=True,
        ).start()

    def _on_diagnostics_status(self, connection, result, *_user_data):
        rows = self._diagnostics_rows
        if not rows:
            return
        try:
            if connection is None:
                raise RuntimeError("session bus not found")
            response = connection.call_finish(result)
            unpacked = response.unpack()
            status = unpacked[0] if unpacked else {}
            status = {key: self._unpack_dbus_value(value) for key, value in status.items()}
        except (GLib.Error, RuntimeError) as error:
            self._show_no_driver(error)
            return

        for row in rows.values():
            row.set_visible(True)
        rows["service"].set_subtitle("Running")
        self._driver_status = status
        self._update_page_visibility()
        self._update_spacemouse_status(status)
        rows["enabled"].set_subtitle("On" if status.get("enabled") else "Off")
        rows["application"].set_subtitle(str(status.get("application") or "None"))
        mode = "single function" if status.get("mode") == "single" else "radial menu"
        rows["profile"].set_subtitle(f"{status.get('profile') or 'Legacy layout'} · {mode}")
        rows["function"].set_subtitle(
            str(status.get("selected_function") or ("Menu" if status.get("menu_active") else "—"))
        )
        rows["environment"].set_subtitle(
            f"{status.get('session_type') or 'unknown session'} · {status.get('layout') or 'unknown layout'}"
        )
        if status.get("mouse"):
            dial_mode = f"Mouse-only mode · {status.get('mouse_device')}" if status.get("mouse_device") else "Mouse-only mode"
        else:
            dial_mode = f"{'Touchpad mode' if status.get('emulation') else 'DialPad mode'} · {status.get('touchpad') or 'unknown'}"
        if self.config.spacemouse.enabled or status.get("spacemouse"):
            device = status.get("spacemouse_device")
            if status.get("spacemouse"):
                extra = f"SpaceMouse mode · {device}" if device else "SpaceMouse mode"
            elif sm.ignored_beside_touchpad(status):
                extra = "SpaceMouse mode (ignored: the touchpad is the dial)"
            else:
                extra = "SpaceMouse mode (not connected)"
            alone = not status.get("mouse") and not status.get("emulation") and (
                status.get("spacemouse") or not status.get("touchpad"))
            dial_mode = extra if alone else f"{dial_mode} + {extra}"
        rows["touchpad"].set_subtitle(dial_mode)
        rows["configuration"].set_subtitle(self._configuration_state(status))
        max_x, max_y = int(status.get("touchpad_max_x") or 0), int(status.get("touchpad_max_y") or 0)
        if max_x > 0 and max_y > 0:
            self._touchpad_size = (max_x, max_y)
            if self._calibration_preview is not None:
                self._calibration_preview.queue_draw()
