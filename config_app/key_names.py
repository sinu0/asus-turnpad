"""The key names a pressed key is stored under in a macro."""

from gi.repository import Gdk

from config.key_characters import CHARACTERS, KEYS
from config.labels import EVDEV_CODE_NAMES
from config.labels import MODIFIER_KEYS as MODIFIER_KEY_NAMES
from config_app import hardware as hw

# Names of GDK key symbols, for keys whose hardware code has no evdev name.
SYMBOL_KEYS = {
    "Return": "KEY_ENTER",
    "KP_Enter": "KEY_ENTER",
    "Escape": "KEY_ESC",
    "BackSpace": "KEY_BACKSPACE",
    "Tab": "KEY_TAB",
    "ISO_Left_Tab": "KEY_TAB",
    "space": "KEY_SPACE",
    "Delete": "KEY_DELETE",
    "Insert": "KEY_INSERT",
    "Home": "KEY_HOME",
    "End": "KEY_END",
    "Page_Up": "KEY_PAGEUP",
    "Page_Down": "KEY_PAGEDOWN",
    "Left": "KEY_LEFT",
    "Right": "KEY_RIGHT",
    "Up": "KEY_UP",
    "Down": "KEY_DOWN",
    "bracketleft": "KEY_LEFTBRACE",
    "bracketright": "KEY_RIGHTBRACE",
    "braceleft": "KEY_LEFTBRACE",
    "braceright": "KEY_RIGHTBRACE",
    "minus": "KEY_MINUS",
    "underscore": "KEY_MINUS",
    "equal": "KEY_EQUAL",
    "plus": "KEY_EQUAL",
    "comma": "KEY_COMMA",
    "less": "KEY_COMMA",
    "period": "KEY_DOT",
    "greater": "KEY_DOT",
    "slash": "KEY_SLASH",
    "semicolon": "KEY_SEMICOLON",
    "apostrophe": "KEY_APOSTROPHE",
    "grave": "KEY_GRAVE",
    "backslash": "KEY_BACKSLASH",
    "KP_Add": "KEY_KPPLUS",
    "KP_Subtract": "KEY_KPMINUS",
    "XF86AudioMute": "KEY_MUTE",
    "XF86AudioPlay": "KEY_PLAYPAUSE",
    "XF86AudioNext": "KEY_NEXTSONG",
    "XF86AudioPrev": "KEY_PREVIOUSSONG",
    "XF86AudioRaiseVolume": "KEY_VOLUMEUP",
    "XF86AudioLowerVolume": "KEY_VOLUMEDOWN",
}


def character_key(name, plain, shifted, has_character):
    """The name of the character that the key ``name`` types, for shortcuts by
    character: ``plain`` alone, ``shifted`` with Shift. ``has_character(text)``
    tells whether the keyboard layout types ``text`` at all. None = no key name
    stands for the character (ö)."""
    if name not in CHARACTERS:
        return name
    if plain in KEYS:
        return KEYS[plain]
    # The digits of a French or Czech keyboard need Shift.
    if shifted.isdigit() and shifted in KEYS:
        return KEYS[shifted]
    # The driver takes the position of a character the layout lacks (Cyrillic),
    # but would press another key for the ";" of a German keyboard.
    return None if has_character(CHARACTERS[name]) else name


def layout_key(name, layout=None):
    """character_key() of the key ``name`` in the keyboard layout number ``layout``
    (None: the one in use, which GTK tells since 4.18)."""
    code = hw.code_for_name(name)
    display = Gdk.Display.get_default()
    if name not in CHARACTERS or code is None or display is None:
        return name
    if layout is None:
        keyboard = display.get_default_seat().get_keyboard()
        layout = max(keyboard.get_active_layout_index(), 0) if hasattr(keyboard, "get_active_layout_index") else 0

    def typed(state):
        found, keyval, _group, _level, _consumed = display.translate_key(code + 8, state, layout)
        return chr(Gdk.keyval_to_unicode(keyval)).lower() if found else ""

    def has_character(character):
        found, keys = display.map_keyval(Gdk.unicode_to_keyval(ord(character)))
        return found and any(key.group == layout for key in keys)

    return character_key(name, typed(Gdk.ModifierType(0)), typed(Gdk.ModifierType.SHIFT_MASK), has_character)


def event_keys(keyval, keycode, state, name_for=None):
    """Translate a captured key press into the evdev names the driver uses.

    Returns [] for a modifier on its own (the rest of the shortcut is
    still to come) and None for a key the driver cannot send. The
    hardware keycode (evdev code + 8) names the physical key, which
    ``name_for`` (layout_key) turns into that of its character; the key
    symbol is only the fallback.
    """
    modifiers = []
    if state & Gdk.ModifierType.CONTROL_MASK:
        modifiers.append("KEY_LEFTCTRL")
    if state & Gdk.ModifierType.SHIFT_MASK:
        modifiers.append("KEY_LEFTSHIFT")
    if state & Gdk.ModifierType.ALT_MASK:
        modifiers.append("KEY_LEFTALT")
    if state & Gdk.ModifierType.SUPER_MASK:
        modifiers.append("KEY_LEFTMETA")

    key = EVDEV_CODE_NAMES.get(keycode - 8)
    if key in MODIFIER_KEY_NAMES:
        return []
    if key and key != "KEY_RESERVED":
        key = name_for(key) if name_for is not None else key
        return [*modifiers, key] if key else None

    name = Gdk.keyval_name(Gdk.keyval_to_lower(keyval)) or ""
    if len(name) == 1 and name.isalnum():
        key = f"KEY_{name.upper()}"
    elif name.startswith("F") and name[1:].isdigit() and 1 <= int(name[1:]) <= 24:
        key = f"KEY_{name}"
    else:
        key = SYMBOL_KEYS.get(name)
    return [*modifiers, key] if key else None


def is_laptop_hotkey(key):
    """Volume, brightness and similar keys that laptops put on the F keys."""
    code = next((code for code, name in EVDEV_CODE_NAMES.items() if name == key), 0)
    return code >= 113 and not 183 <= code <= 194 and key not in MODIFIER_KEY_NAMES
