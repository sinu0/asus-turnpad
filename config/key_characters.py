"""The characters behind the key names of shortcuts.

With ``DialPadConfig.shortcuts_by_character`` a letter or punctuation key in a
macro means the character it has on a US keyboard: KEY_Z is "z", whichever key
types it. The driver looks up the key for the character when it sends one, the
macro recorder looks up the name for the character of the key it saw. Keys
without a character (F5, Enter, arrows) are always themselves.
"""

import string

CHARACTERS = {
    **{f"KEY_{letter.upper()}": letter for letter in string.ascii_lowercase},
    **{f"KEY_{digit}": digit for digit in string.digits},
    "KEY_MINUS": "-",
    "KEY_EQUAL": "=",
    "KEY_LEFTBRACE": "[",
    "KEY_RIGHTBRACE": "]",
    "KEY_SEMICOLON": ";",
    "KEY_APOSTROPHE": "'",
    "KEY_GRAVE": "`",
    "KEY_BACKSLASH": "\\",
    "KEY_COMMA": ",",
    "KEY_DOT": ".",
    "KEY_SLASH": "/",
}
KEYS = {character: key for key, character in CHARACTERS.items()}
