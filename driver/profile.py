"""What the active profile says: lookups in the shortcuts config/legacy_adapter.py made from it."""

from config.legacy_adapter import META_KEY
from config.schema import StepType
from driver.state import state


def profile_meta():
    shortcuts = state.app_specific_shortcuts
    meta = shortcuts.get(META_KEY) if isinstance(shortcuts, dict) else None
    return meta if isinstance(meta, dict) else {}


def single_function_settings():
    """Settings of the bound function in single-function mode."""
    single = profile_meta().get("single")
    return single if isinstance(single, dict) else {}


def profile_float(key, default=1.0):
    try:
        return max(0.25, min(float(profile_meta().get(key, default)), 4.0))
    except (TypeError, ValueError):
        return default


def group_settings(group_title=None):
    """The menu entry of a group, the open one by default; {} if it is none."""
    group_title = group_title or state.submenu
    group = state.app_specific_shortcuts.get(group_title) if state.multi_app_mode and group_title else None
    return group if isinstance(group, dict) and isinstance(group.get("items"), dict) else {}


def is_group(function_title):
    return bool(function_title) and bool(group_settings(function_title))


def submenu_titles():
    return list(group_settings().get("items", {})) if state.submenu else []


def function_entry(function_title):
    """A function's shortcuts: from the open group's list, else from the menu."""
    entries = group_settings().get("items") if state.submenu else state.app_specific_shortcuts
    entry = entries.get(function_title) if isinstance(entries, dict) and function_title else None
    return entry if isinstance(entry, dict) else {}


def function_settings(function_title):
    """Return the segment dictionary that defines a function's metadata."""
    if state.multi_app_mode:
        return function_entry(function_title)
    return single_function_settings()


def function_memory_key():
    """What the last used function is remembered under: the profile, and the
    context in force when it has one."""
    return (state.app_name, state.context_name) if state.context_name else state.app_name


def menu_colors():
    colors = []
    for menu_title in state.multi_app_mode_titles or []:
        segment = state.app_specific_shortcuts.get(menu_title) if menu_title else None
        colors.append(segment.get("color") or "" if isinstance(segment, dict) else "")
    return colors


def overlay_look(function_title=None):
    """How the on-screen dial shows: the profile's overrides, then the
    selected function's; the extension applies them over config defaults."""
    look = {}
    sources = [profile_meta()]
    if state.submenu:
        sources.append(group_settings())
    if function_title is not None:
        sources.append(function_settings(function_title))
    for source in sources:
        if isinstance(source.get("overlay"), dict):
            look.update(source["overlay"])
    return look


def modifier_names(modifier):
    """Key names in a shortcut's "modifier": an evdev code, a name or a list of them."""
    if modifier is None:
        return set()
    items = modifier if isinstance(modifier, (list, tuple, set)) else [modifier]
    return {getattr(item, "name", str(item)) for item in items}


def shortcuts_for_modifiers(entries, held):
    """The entries bound to a held keyboard modifier, otherwise those without one.

    A function without a variant for the held key keeps working; the
    application sees the held key with it (Ctrl + scroll zooms).
    """
    entries = [entry for entry in entries if isinstance(entry, dict)]
    held_names = modifier_names(held)
    bound = [entry for entry in entries if modifier_names(entry.get("modifier")) & held_names]
    return bound or [entry for entry in entries if not entry.get("modifier")]


def shortcut_has_scroll_action(shortcuts, direction):
    """Return whether a rotation direction resolves to a config scroll macro."""
    entries = shortcuts.get(direction, []) if isinstance(shortcuts, dict) else []
    if not isinstance(entries, list):
        entries = [entries]

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        macros = entry.get("macro", [])
        if any(
            getattr(step, "type", None) is StepType.SCROLL for step in macros
        ):
            return True
    return False


def function_has_center_action(function_title):
    center = function_entry(function_title).get("center") or []
    return bool(shortcuts_for_modifiers(center if isinstance(center, list) else [center], state.active_modifiers))


def pad_to_minimum(arr, minimum):
    if arr is None:
        arr = []
    return arr + [None] * max(0, minimum - len(arr))
