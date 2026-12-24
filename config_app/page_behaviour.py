"""The Behaviour page: how the dial switches on and follows the finger."""

from gi.repository import Adw, Gtk

from config_app.widgets import _spin_row
from dial_gesture import SCROLL_TRIGGER_DEGREES


class BehaviourPage:
    """Mixin of the settings app's Application (main.py), which holds the state."""

    def _build_behaviour_page(self):
        content = self._page_box()
        activation = Adw.PreferencesGroup(
            title="Activation",
            description="Hold the illuminated corner icon of the touchpad to switch the DialPad on or off.",
        )
        activation.add(_spin_row(
            "Hold time", "Seconds the corner icon must be held",
            self.config.activation.activation_time, 0.1, 5.0, 0.1, 1,
            lambda value: self._set_config("activation", "activation_time", round(value, 2)),
        ))
        coactivator = Adw.ActionRow(
            title="Co-activator keys",
            subtitle="Hold these too while pressing the icon, so it cannot switch on by accident; none = icon alone",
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
        activation.add(coactivator)
        activation.add(_spin_row(
            "Switch off after inactivity", "Minutes without touch; 0 keeps the DialPad on",
            self.config.gesture.disable_inactivity_time / 60, 0, 120, 1, 0,
            lambda value: self._set_config("gesture", "disable_inactivity_time", int(value * 60)),
        ))
        content.append(activation)
        content.append(self._light_group())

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
            "Jitter filter", "Ignore finger movements smaller than this many degrees",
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
        content.append(gesture)
        return self._scrolled_content(content)
