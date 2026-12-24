"""How the dial is switched on, turned and left in each mode: the page at the end
of the setup assistant, also opened from the menu."""

from gi.repository import Adw, Gtk

from config_app import hardware as hw

LIST_NOTE = "A group opens a list beside the dial: turn to pick a function, choose as usual, go back to leave it."


def guide(mode, config):
    """(title, [(step, how)]) for ``mode``, one of hardware.dial_modes()."""
    if mode == hw.MODE_TOUCHPAD:
        corner = "Hold the top-right corner of the touchpad" if config.emulation.corner else "Use the keyboard shortcut (Driver page)"
        return "Touchpad mode", [
            ("Switch on or off", corner),
            ("Turn", "Circle a finger anywhere on the touchpad"),
            ("Choose", "Touch where the function is on the dial and lift the finger; the middle is the centre button"),
            ("Go back", "Hold the middle of the touchpad"),
        ]
    if mode == hw.MODE_MOUSE:
        return "Mouse-only mode", [
            ("Switch on or off", f"Press the toggle key on the mouse: {hw.describe_key(config.mouse.toggle_key)}"),
            ("Turn", "Turn the wheel" + (", or move the mouse in circles" if config.mouse.motion else "")),
            ("Choose", "Click the left or the middle button"),
            ("Go back", "Click the right button, or hold the middle one"),
        ]
    if mode == hw.MODE_SPACEMOUSE:
        return "SpaceMouse mode", [
            ("Switch on or off", "Press the button set to Dial on the SpaceMouse page: Menu, unless you changed it"),
            ("Turn", "Twist the cap"),
            ("Choose", "Tilt the cap towards a function, then release the button or push the cap down"),
            ("Go back", "Press Esc on the SpaceMouse, or hold the cap down"),
        ]
    if mode == hw.MODE_KNOB:
        return "ASUS Dial", [
            ("Switch on or off", "Nothing to do: the dial opens when you use the knob"),
            ("Turn", "Turn the knob"),
            ("Choose", "Press the knob"),
            ("Go back", "Hold the knob down"),
        ]
    return "DialPad mode", [
        ("Switch on or off", "Hold the illuminated top-right corner of the touchpad"),
        ("Turn", "Circle a finger on the printed ring"),
        ("Choose", "Touch the ring where the function is and lift the finger; tap the centre for a function's own action"),
        ("Go back", "Hold the centre button"),
    ]


def switch_on_text(config, found):
    """How the dial is switched on in the modes in use, for the Behaviour page."""
    return " ".join(f"{guide(mode, config)[1][0][1]}." for mode in hw.dial_modes(config, found))


def how_to_content(config, found):
    """The guides of the modes in use, as the content of a page."""
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
    for mode in hw.dial_modes(config, found):
        title, steps = guide(mode, config)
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
