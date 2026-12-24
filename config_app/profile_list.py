"""What the Apps & Profiles page says and decides about the list of profiles
(GTK-free). The driver uses one profile per application and, everywhere else,
the first one without an application that has functions."""

KEYS_NOTE = ("A profile presses keys in whatever window has the focus, so it can also type commands. "
             "Use only profiles you trust.")


def counted(number, noun):
    return f"{number} {noun}{'s' if number != 1 else ''}"


def _one_line(text):
    """``text`` with its line breaks shown, so it cannot pass for several entries of a list."""
    return " ⏎ ".join(str(text).splitlines())


def default_menu_owner(profiles):
    """The profile whose menu is used where no application profile applies, as in
    config/legacy_adapter.py; None when no profile has a function."""
    usable = [profile for profile in profiles if profile.active_segments()]
    return next((profile for profile in usable if profile.app_id is None), usable[0] if usable else None)


def summary(profile, profiles):
    """One line about ``profile`` for its row."""
    active = profile.active_segments()
    if not active:
        if profile.app_id is not None:
            return "No functions — falls back to the default profile"
        owner = default_menu_owner(profiles)
        return f"No functions — the menu of “{owner.name}” is used instead" if owner else "No functions"
    segment = profile.single_segment() if profile.mode == "single" else None
    if segment is not None:
        return f"Single function · {segment.title}"
    return f"Radial menu · {counted(len(active), 'function')}"


def removal_text(profile, profiles):
    """What removing ``profile`` does, for the question before it."""
    text = "Its functions and actions will be deleted."
    if profile is default_menu_owner(profiles):
        owner = default_menu_owner([item for item in profiles if item is not profile])
        text += (f" Applications without their own profile then use the menu of “{owner.name}”." if owner
                 else " It is the last profile with functions: the dial will have no menu.")
    return text


def with_default(profiles, profile):
    """The list with ``profile`` in front: the first one without an application is the default."""
    return [profile, *(item for item in profiles if item is not profile)]


def with_imported(profiles, imported, default=None):
    """The list with ``imported`` added. A profile for an application takes the
    place of the one(s) it has, the others go last; ``default``, one of the
    imported ones, becomes the default profile."""
    result = list(profiles)
    for profile in imported:
        same = [item for item in result if profile.app_id and item.app_id == profile.app_id]
        if same:
            result[next(index for index, item in enumerate(result) if item is same[0])] = profile
            result = [item for item in result if not any(item is old for old in same)]
        else:
            result.append(profile)
    return with_default(result, default) if default is not None else result


def without_change(profiles, before, after):
    """``profiles`` with the change from ``before`` to ``after`` taken back; what was added
    or removed since then stays so. The objects count: a copy of a profile is equal to it."""
    def among(profile, items):
        return any(item is profile for item in items)

    kept = [profile for profile in before if among(profile, profiles) or not among(profile, after)]
    return kept + [profile for profile in profiles if not among(profile, before) and not among(profile, after)]


def letters_text(theirs, ours):
    """What to know about the keys of ready or imported profiles, "" when nothing. ``theirs``: a
    letter in them is that character, else its place on a keyboard; ``ours``: the same here."""
    if theirs == ours:
        return ""
    if theirs:
        return ("These shortcuts name keys by their character. Here “Letters follow the keyboard layout” "
                "(Behaviour page) is off, so on your keyboard some of them press other keys: "
                "switch it on, or correct them afterwards.")
    return ("These shortcuts name keys by their place on the keyboard they were made with, which was not a US one. "
            "Some of them may press other keys here: check them afterwards.")


def import_text(profiles, imported):
    """What an import adds and replaces, one line per profile."""
    lines = []
    for profile in imported:
        functions = ", ".join(segment.title for segment in profile.segments) or "no functions"
        replaced = [item.name for item in profiles if profile.app_id and item.app_id == profile.app_id]
        note = f" (replaces your “{replaced[0]}”)" if replaced else ""
        lines.append(f"• {_one_line(profile.name)}{note}: {_one_line(functions)}")
    return "\n".join(lines)


def commands_text(commands):
    """The warning with all ``commands``, (profile, function, command) each."""
    listing = "\n".join(
        f"• {_one_line(profile)} › {_one_line(function)}: {_one_line(command)}" for profile, function, command in commands
    )
    return f"These programs and shell commands run with your rights when their functions are used:\n\n{listing}"
