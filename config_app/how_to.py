"""How the dial is switched on, turned and left in each mode: the page at the end
of the setup assistant, also opened from the menu."""

from gi.repository import Adw, Gtk

from config_app import hardware as hw
from config_app import spacemouse as sm
from spacemouse_devices import SPACEPILOT_PRO, index_label, model_for_name

LIST_NOTE = "A group opens a list beside the dial: turn to pick a function, choose as usual, go back to leave it."
BY_SHORTCUT = "Use the keyboard shortcut (Driver page)"


def _hold_time(config):
    seconds = f"{config.activation.activation_time:g}"
    return f"{seconds} second{'' if seconds == '1' else 's'}"


def _mouse_switch(mouse):
    if not hw.lacks_key(hw.input_devices_text(), mouse):
        return f"Press the toggle key on the mouse: {hw.describe_key(mouse.toggle_key)}"
    return BY_SHORTCUT if mouse.device else "First choose a button of your mouse as the toggle key (Driver page)"


def _spacemouse_key(config, device, action):
    """The button that does ``action`` in all applications on the SpaceMouse ``device``, "" when none does."""
    model = model_for_name(device) if device else SPACEPILOT_PRO
    index = next((int(index) for index, button in sm.global_buttons(config, device).items()
                  if button.press is not None and button.press.type == action), None)
    if index is None:
        return ""
    return "the first button" if model is None and index == 0 else index_label(model, index)


def guide(mode, config, device=""):
    """(title, [(step, how)]) for ``mode``, one of hardware.dial_modes(); ``device`` names the SpaceMouse."""
    if mode == hw.MODE_TOUCHPAD:
        corner = f"Hold the top-right corner of the touchpad for {_hold_time(config)}"
        return "Touchpad mode", [
            ("Switch on or off", corner if config.emulation.corner else BY_SHORTCUT),
            ("Turn", "Circle a finger anywhere on the touchpad"),
            ("Choose", "Touch where the function is on the dial and lift the finger; the middle is the centre button"),
            ("Go back", "Hold the middle of the touchpad"),
        ]
    if mode == hw.MODE_MOUSE:
        return "Mouse-only mode", [
            ("Switch on or off", _mouse_switch(config.mouse)),
            ("Turn", "Turn the wheel" + (", or move the mouse in circles" if config.mouse.motion else "")),
            ("Choose", "Click the left or the middle button"),
            ("Go back", "Click the right button, or hold the middle one"),
        ]
    if mode == hw.MODE_SPACEMOUSE:
        dial, back = (_spacemouse_key(config, device, action) for action in ("dial", "back"))
        return "SpaceMouse mode", [
            ("Switch on or off", f"Press {dial} on the SpaceMouse; the SpaceMouse page can give this to another button"
             if dial else "First give a button of the SpaceMouse the action Dial (SpaceMouse page)"),
            ("Turn", "Twist the cap"),
            ("Choose", "Tilt the cap towards a function, then release the button or push the cap down"),
            ("Go back", f"Press {back} on the SpaceMouse, or hold the cap down" if back else "Hold the cap down"),
        ]
    if mode == hw.MODE_KNOB:
        return "ASUS Dial", [
            ("Switch on or off", "Nothing to do: the dial opens when you use the knob"),
            ("Turn", "Turn the knob"),
            ("Choose", "Press the knob"),
            ("Go back", "Hold the knob down"),
        ]
    return "DialPad mode", [
        ("Switch on or off", f"Hold the symbol in the top-right corner of the touchpad for {_hold_time(config)}"),
        ("Turn", "Circle a finger on the printed ring"),
        ("Choose", "Touch the ring where the function is and lift the finger; tap the centre for a function's own action"),
        ("Go back", "Hold the centre button"),
    ]


def _guides(config, found):
    """The guides of the modes in use."""
    device = next((name for _vendor, _product, name in found.spacemice), "")
    return [guide(mode, config, device) for mode in hw.dial_modes(config, found)]


def switch_on_text(config, found):
    """How the dial is switched on in the modes in use, for the Behaviour page."""
    return " ".join(f"{steps[0][1]}." for _title, steps in _guides(config, found))


def how_to_content(config, found):
    """The guides, as the content of a page."""
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
    for title, steps in _guides(config, found):
        group = Adw.PreferencesGroup(title=title)
        for step, how in steps:
            row = Adw.ActionRow(title=step, use_markup=False)
            row.set_subtitle(how)
            row.set_subtitle_lines(0)
            group.add(row)
        content.append(group)
    note = Gtk.Label(label=LIST_NOTE, xalign=0, wrap=True)
    note.add_css_class("dim-label")
    content.append(note)
    return content


def show_how_to(parent, config, found):
    content = how_to_content(config, found)
    for setter in (content.set_margin_top, content.set_margin_bottom, content.set_margin_start, content.set_margin_end):
        setter(18)
    scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=content)
    view = Adw.ToolbarView(content=scroll)
    view.add_top_bar(Adw.HeaderBar())
    Adw.Dialog(title="How to use the dial", content_width=560, content_height=640, child=view).present(parent)
