"""The Behaviour page: how the dial switches on and follows the finger."""

from gi.repository import Adw, Gtk

from config_app import hardware as hw
from config_app.app_part import AppPart
from config_app.how_to import switch_on_text
from config_app.widgets import _spin_row, _switch_row
from dial_gesture import SCROLL_TRIGGER_DEGREES


class BehaviourPage(AppPart):
    """Mixin of the settings app's Application (main.py), which holds the state."""

    def _build_behaviour_page(self):
        content = self._page_box()
        modes = hw.dial_modes(self.config, self._found)
        show_all = self._app_settings["show_all_pages"]
        content.append(self._activation_group(show_all or hw.MODE_DIALPAD in modes or hw.MODE_TOUCHPAD in modes))
        if show_all or hw.MODE_DIALPAD in modes:
            content.append(self._light_group())
        content.append(self._rotation_group())
        content.append(self._letters_group())
        return self._scrolled_content(content)

    def _activation_group(self, touchpad):
        """Switching the dial on and off; ``touchpad`` = by holding a corner of it."""
        activation = Adw.PreferencesGroup(
            title="Activation", description=switch_on_text(self.config, self._found),
        )
        if touchpad:
            def hold_time_changed(value):
                self._set_config("activation", "activation_time", round(value, 2))
                activation.set_description(switch_on_text(self.config, self._found))

            activation.add(_spin_row(
                "Hold time", "Seconds the corner must be held",
                self.config.activation.activation_time, 0.1, 5.0, 0.1, 1, hold_time_changed,
            ))
            activation.add(self._coactivator_row())
        activation.add(_spin_row(
            "Switch off after inactivity", "Minutes without use; 0 keeps the dial on",
            self.config.gesture.disable_inactivity_time / 60, 0, 120, 1, 0,
            lambda value: self._set_config("gesture", "disable_inactivity_time", int(value * 60)),
        ))
        return activation

    def _coactivator_row(self):
        coactivator = Adw.ActionRow(
            title="Keys to hold with the corner",
            subtitle="So that the corner alone does not switch the dial on by accident; none: the corner is enough",
        )
        coactivator_box = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER)

        def coactivator_toggled(button, name):
            keys = [key for key in self.config.activation.coactivator_keys if key not in (name, "Ctrl")]
            if button.get_active():
                keys.append(name)
            self._set_config("activation", "coactivator_keys", keys)

        held_keys = self.config.activation.coactivator_keys
        # The driver takes modifier names (Control, not Ctrl) and tracks only these three.
        for label, name in (("Ctrl", "Control"), ("Shift", "Shift"), ("Alt", "Alt")):
            button = Gtk.ToggleButton(label=label)
            button.add_css_class("proart-key-choice")
            button.set_active(name in held_keys or (name == "Control" and "Ctrl" in held_keys))
            button.connect("toggled", coactivator_toggled, name)
            coactivator_box.append(button)
        coactivator.add_suffix(coactivator_box)
        return coactivator

    def _light_group(self):
        group = Adw.PreferencesGroup(
            title="DialPad light",
            description="Brightness of the DialPad while it is on.",
        )
        backlight = self.config.backlight
        level = _spin_row(
            "Brightness", "0 keeps the light off; the dial still works",
            backlight.level, 0, 8, 1, 0,
            lambda value: self._set_config("backlight", "level", int(value)),
        )
        level.set_sensitive(not backlight.follow_keyboard)

        def follow_changed(active):
            level.set_sensitive(not active)
            self._set_config("backlight", "follow_keyboard", active)

        group.add(_switch_row(
            "Follow keyboard backlight",
            "The keyboard brightness key sets the DialPad light too, including off",
            backlight.follow_keyboard, follow_changed,
        ))
        group.add(level)
        return group

    def _rotation_group(self):
        gesture = Adw.PreferencesGroup(
            title="Rotation",
            description="Global defaults; profiles can scale them with their own sensitivity.",
        )
        gesture.add(_spin_row(
            "Default rotation step", f"Degrees of rotation per action; scrolling uses at most {SCROLL_TRIGGER_DEGREES}",
            self.config.gesture.default_threshold, 5, 360, 5, 0,
            lambda value: self._set_config("gesture", "default_threshold", int(value)),
        ))
        gesture.add(_spin_row(
            "Ignore small movements", "Degrees of shaking that do not count as turning",
            self.config.gesture.hysteresis, 0, 30, 1, 0,
            lambda value: self._set_config("gesture", "hysteresis", int(value)),
        ))
        gesture.add(_spin_row(
            "Centre hold for menu", "Seconds to hold the centre to return to the radial menu",
            self.config.gesture.center_hold_time, 0.2, 2.0, 0.05, 2,
            lambda value: self._set_config("gesture", "center_hold_time", round(value, 2)),
        ))
        gesture.add(_spin_row(
            "Minimum menu sectors", "Smaller menus are padded so sectors stay comfortable",
            self.config.gesture.slices_minimum_count, 1, 12, 1, 0,
            lambda value: self._set_config("gesture", "slices_minimum_count", int(value)),
        ))
        return gesture

    def _letters_group(self):
        group = Adw.PreferencesGroup(title="Shortcuts")

        def changed(active):
            self.config.shortcuts_by_character = active
            self._schedule_save()

        row = _switch_row(
            "Letters follow the keyboard layout",
            "On: Ctrl+Z presses the key that types z on your keyboard. "
            "Off: it presses the key where a US keyboard has the Z",
            self.config.shortcuts_by_character, changed,
        )
        row.set_subtitle_lines(0)
        group.add(row)
        return group
