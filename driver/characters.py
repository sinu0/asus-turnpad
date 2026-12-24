"""Which keys type a character with the keyboard layout in use.

A table is {character: [keys in press order]}: the modifiers the character
needs there (Shift, AltGr), then its key. The keymap listeners make one per
keymap; pure, so both kinds can be tested without a display.

A layout without the character ("z" on a Russian one) takes the key another
layout of the keymap has it on, and no entry at all means the position on a US
keyboard: toolkits look up a shortcut in the same way.
"""

from libevdev import EV_KEY

from config.key_characters import CHARACTERS

SHIFT_KEYS = ("KEY_LEFTSHIFT", "KEY_RIGHTSHIFT")
# What Shift makes of a digit or punctuation key of a US keyboard.
SHIFTED = dict(zip("`1234567890-=[]\\;',./", "~!@#$%^&*()_+{}|:\"<>?"))
# The keysym of an ASCII character is its code.
WANTED = {ord(character): character for character in {*CHARACTERS.values(), *SHIFTED.values()}}
ISO_LEVEL3_SHIFT = 0xFE03
# Letters, digits and punctuation have codes below this one on every keyboard.
TYPING_KEYS = 128


def _key(keycode):
    """The evdev key of an XKB keycode; None for keys no keyboard has for typing (KEY_DOLLAR)."""
    code = keycode - 8
    return EV_KEY.codes[code] if 0 <= code < TYPING_KEYS else None


def _altgr_key(keys):
    """Right Alt when it is one of the AltGr ``keys``, else any of them."""
    return EV_KEY.KEY_RIGHTALT if EV_KEY.KEY_RIGHTALT in keys else next(iter(keys), None)


def _easiest(candidates):
    """The table from (character, rank, keys); the lowest rank wins, then the first."""
    best = {}
    for character, rank, keys in candidates:
        if None not in keys and (character not in best or rank < best[character][0]):
            best[character] = (rank, keys)
    return {character: keys for character, (_rank, keys) in best.items()}


def table_from_keymap(keymap, active_layout):
    """From an xkb.Keymap and the index of the layout in use."""
    altgr = _altgr_key([
        _key(keycode) for keycode in keymap if (layouts := keymap.num_layouts_for_key(keycode))
        and keymap.key_get_syms_by_level(keycode, active_layout % layouts, 0) == [ISO_LEVEL3_SHIFT]
    ])
    modifier_keys = {"Shift": EV_KEY.KEY_LEFTSHIFT, "Mod5": altgr}
    names = [keymap.mod_get_name(index) for index in range(keymap.num_mods())]

    def effort(modifiers):
        return len(modifiers) + (altgr in modifiers)  # rather Shift than AltGr

    def modifiers_for(keycode, layout, level):
        """The keys that give the level; None when it needs others (Caps Lock)."""
        ways = []
        for mask in keymap.key_get_mods_for_level(keycode, layout, level):
            needed = [name for index, name in enumerate(names) if mask & (1 << index)]
            if all(name in modifier_keys for name in needed):
                ways.append([modifier_keys[name] for name in needed])
        return min(ways, key=effort, default=None)

    def candidates():
        for keycode in keymap:
            layouts = keymap.num_layouts_for_key(keycode)
            for layout in range(layouts):
                active = active_layout % layouts == layout
                # From another layout only the plain key: the modifiers there mean nothing here.
                for level in range(keymap.num_levels_for_key(keycode, layout) if active else 1):
                    keysyms = keymap.key_get_syms_by_level(keycode, layout, level)
                    if len(keysyms) != 1 or keysyms[0] not in WANTED:
                        continue
                    modifiers = modifiers_for(keycode, layout, level)
                    if modifiers is not None:
                        rank = (0, effort(modifiers)) if active else (1, layout)
                        yield WANTED[keysyms[0]], rank, [*modifiers, _key(keycode)]

    return _easiest(candidates())


def table_from_x11(display):
    """From an Xlib display. The core protocol lists a key's keysyms as: first
    layout plain and with Shift, second layout the same, then the first with AltGr."""
    altgr = _altgr_key([_key(keycode) for keycode, _index in display.keysym_to_keycodes(ISO_LEVEL3_SHIFT)])
    shift = EV_KEY.KEY_LEFTSHIFT
    ways = {0: (0, []), 1: (1, [shift]), 4: (2, [altgr]), 5: (3, [shift, altgr]), 2: (4, [])}

    def candidates():
        for keysym, character in WANTED.items():
            for keycode, index in display.keysym_to_keycodes(keysym):
                if index in ways:
                    rank, modifiers = ways[index]
                    yield character, rank, [*modifiers, _key(keycode)]

    return _easiest(candidates())


def chord(names, table):
    """The keys of a shortcut in press order: evdev keys for its characters,
    the names themselves for the rest and for characters the table does not have."""
    characters = {name: CHARACTERS[name] for name in names if CHARACTERS.get(name) in table}
    if any(name in SHIFT_KEYS for name in names):
        for name, character in characters.items():
            # "=" that needs Shift itself cannot be typed with one more Shift: then
            # Shift and = is the "+" a US keyboard makes of them.
            if len(table[character]) > 1 and SHIFTED.get(character) in table:
                characters[name] = SHIFTED[character]
                names = [other for other in names if other not in SHIFT_KEYS]
    keys = []
    for name in names:
        for key in table[characters[name]] if name in characters else [name]:
            if key not in keys:
                keys.append(key)
    return keys


def key_name(key, table):
    """The name a shortcut has for ``key``: the one of the character it types."""
    return next((name for name, character in CHARACTERS.items() if table.get(character) == [key]), key.name)
