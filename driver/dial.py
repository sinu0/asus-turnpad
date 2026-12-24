"""The dial: on and off, its menu, the lists of groups and the selected function."""

import logging
from time import monotonic as time

from config.identity import SLUG
from config.legacy_adapter import NOTHING_SELECTED, menu_title
from dial_gesture import SCROLL_TRIGGER_DEGREES, scroll_acceleration_multiplier
from driver import actions, config_file, hardware, profile, publish, worker
from driver.state import state

log = logging.getLogger(SLUG)

# Turning per step of the highlight in a group's list.
SUBMENU_STEP_DEGREES = 30


def activate_dialpad():
    if state.session_away:
        log.info("The session is locked or not in front: the dial stays off")
        return

    # A previous touch session must never leave the next activation in a
    # selected function with no visible way back to the menu.
    reset_center()

    # unlock
    hardware.send_value_to_touchpad("0x60")
    # activate
    hardware.send_value_to_touchpad("0x01")

    config_file.config_set(config_file.CONFIG_ENABLED, True)

    #set_touchpad_prop_tap_to_click(false)

    # Switched on by a shortcut there is no touch: the inactivity time starts now.
    state.last_event_time = time()
    state.dialpad = True

    if state.emulation:
        hardware.set_emulated_dial_owns_touchpad(True)

    # Brightness reads the keyboard backlight over D-Bus: not on the touch thread.
    worker.enqueue_action(hardware.apply_backlight)

    if publish.overlay_enabled():
        publish.send_to_socket({config_file.CONFIG_ENABLED: state.dialpad})

    show_initial_function_state()


def deactivate_dialpad(stay_enabled=False):
    """``stay_enabled``: the next start of the driver switches the dial on again."""
    # Discard any selected radial function before the next activation.
    reset_center()

    # First, or the action thread could switch the light on again after this.
    state.dialpad = False
    # lock
    hardware.send_value_to_touchpad("0x61")
    # deactivate
    hardware.send_value_to_touchpad("0x00")

    if not stay_enabled:
        config_file.config_set(config_file.CONFIG_ENABLED, False)

    if state.emulation:
        hardware.set_emulated_dial_owns_touchpad(False)

    if publish.overlay_enabled():
        publish.send_to_socket({config_file.CONFIG_ENABLED: state.dialpad})


# Function to enable/disable the DialPad
def toggle_top_right_icon(current_state_is_enabled):

    log.info(f"Toggling top-right icon: {'Disabling' if current_state_is_enabled else 'Enabling'}")
    if current_state_is_enabled:
        deactivate_dialpad()
    else:
        activate_dialpad()


def reset_center():
    state.center_activated = False
    state.title = None
    state.treshold = None
    state.submenu = None
    state.submenu_index = 0


def send_function_details(function_title):
    settings = profile.function_settings(function_title)
    hints = settings.get("hints") if isinstance(settings.get("hints"), dict) else {}
    publish.send_details(
        profile=profile.profile_meta().get("name") or "",
        mode="multi" if state.multi_app_mode else "single",
        color=settings.get("color") or "",
        hints=hints,
        hold_returns=bool(state.multi_app_mode),
        pointer=-1,
        look=profile.overlay_look(function_title),
        # A function of a group is not in the menu: its icon comes along,
        # and holding the centre goes back to the group's list.
        icon=settings.get("icon") or "",
        parent=state.submenu or "",
        submenu=None,
    )


def show_multifunction_menu():
    if publish.overlay_enabled():
        publish.send_details(
            profile=profile.profile_meta().get("name") or "",
            mode="multi",
            colors=profile.menu_colors(),
            color="",
            hints={},
            pointer=-1,
            look=profile.overlay_look(),
            parent="",
            submenu=None,
        )
        publish.send_to_socket({
            "titles": state.multi_app_mode_titles,
            "icons": state.multi_app_mode_icons,
            "title": NOTHING_SELECTED,
        })


def show_submenu():
    """The open group's list beside the menu; the highlighted function is
    the title, so the centre (and an older overlay) shows it."""
    items = profile.group_settings().get("items", {})
    titles = list(items)
    if not titles:
        return_to_multifunction_menu()
        return
    state.submenu_index = max(0, min(state.submenu_index, len(titles) - 1))
    state.title = titles[state.submenu_index]
    if publish.overlay_enabled():
        menu_titles = state.multi_app_mode_titles or []
        # No pointer here: the touch loop moves the finger dot meanwhile.
        publish.send_details(
            profile=profile.profile_meta().get("name") or "",
            mode="multi",
            colors=profile.menu_colors(),
            color=items[state.title].get("color") or "",
            hints={},
            look=profile.overlay_look(),
            parent="",
            submenu={
                "title": state.submenu,
                "index": menu_titles.index(state.submenu) if state.submenu in menu_titles else -1,
                "items": titles,
                "icons": [entry.get("icon") or "" for entry in items.values()],
                "colors": [entry.get("color") or "" for entry in items.values()],
                "selected": state.submenu_index,
            },
        )
        publish.send_to_socket({
            "titles": state.multi_app_mode_titles,
            "icons": state.multi_app_mode_icons,
            "title": state.title,
        })


def open_submenu(group_title, index=0):
    """Open a group's list: turning moves the highlight, a tap on the centre
    chooses, holding it goes back to the menu."""
    state.center_activated = False
    state.submenu = group_title
    state.submenu_index = index
    show_submenu()
    log.info("Opened the DialPad list of %s", group_title)


def move_submenu_highlight(direction):
    """One step along the list; it stops at both ends."""
    step = 1 if direction == "clockwise" else -1
    index = max(0, min(len(profile.submenu_titles()) - 1, state.submenu_index + step))
    if index == state.submenu_index:
        return False
    state.submenu_index = index
    show_submenu()
    return True


def enter_function(function_title, query_value=True):
    """Bind the dial to one function of the current multi-function profile."""
    selected_shortcuts = profile.function_entry(function_title)
    state.center_activated = True
    state.title = function_title
    if state.app_name and profile.profile_meta().get("remember_last", True):
        state.last_function_by_app[profile.function_memory_key()] = (state.submenu, function_title)
    if publish.overlay_enabled():
        send_function_details(function_title)
        publish.send_to_socket({
            "titles": [],
            "icons": [],
            "value": 0,
            "unit": "",
            "title": function_title,
        })
    if query_value and state.dialpad:
        worker.enqueue_action(lambda: actions.send_function_value(selected_shortcuts, function_title))
    return True


def show_single_function():
    settings = profile.single_function_settings()
    state.title = settings.get("title") or None
    if publish.overlay_enabled():
        send_function_details(state.title)
        publish.send_to_socket({"titles": [], "icons": [], "value": 0, "unit": "", "title": state.title or ""})
    if state.title and state.dialpad and settings.get("value"):
        function_title = state.title
        worker.enqueue_action(lambda: actions.send_function_value(settings, function_title))


def remembered_function():
    """(group, function) to reopen for this application, or None."""
    if not state.multi_app_mode or not profile.profile_meta().get("remember_last", True):
        return None
    remembered = state.last_function_by_app.get(profile.function_memory_key())
    if not isinstance(remembered, tuple) or len(remembered) != 2:
        return None
    group, function_title = remembered
    menu_titles = state.multi_app_mode_titles or []
    if group is None:
        segment = state.app_specific_shortcuts.get(function_title) if function_title in menu_titles else None
    else:
        segment = profile.group_settings(group).get("items", {}).get(function_title) if group in menu_titles else None
    if isinstance(segment, dict) and (segment.get("clockwise") or segment.get("counterclockwise")):
        return remembered
    return None


def show_initial_function_state():
    """Show the menu, the remembered function or the single bound function."""
    if state.multi_app_mode:
        remembered = remembered_function()
        reset_center()
        if remembered:
            state.submenu = remembered[0]
            enter_function(remembered[1])
        else:
            show_multifunction_menu()
    elif profile.single_function_settings():
        reset_center()
        show_single_function()


def select_multifunction_segment():
    """Select the highlighted radial-menu segment or invoke an action-only one."""
    # A final touch-release frame can arrive after the DialPad was disabled.
    # It must not select a function in the next session.
    if not state.dialpad or not state.multi_app_mode or not state.title:
        return False

    # A group opens its list at once; one level only, so not inside a list.
    if not state.submenu and profile.is_group(state.title):
        open_submenu(state.title)
        return True

    selected_shortcuts = profile.function_entry(state.title)
    has_rotation = bool(
        selected_shortcuts.get("clockwise")
        or selected_shortcuts.get("counterclockwise")
    )
    if not has_rotation:
        # Action-only segments (for example Mute or Notifications) are
        # invoked by tapping their sector and then stay in the menu, or in
        # the list they were chosen from.
        selected_title = state.title
        if state.submenu:
            show_submenu()
        else:
            state.title = None
            show_multifunction_menu()
        modifiers = set(state.active_modifiers)
        worker.enqueue_action(lambda: actions.run_menu_action(selected_shortcuts, modifiers, selected_title))
        return True

    selected_title = state.title
    enter_function(selected_title)
    log.info("Selected DialPad function %s; hold the center to return to the menu", selected_title)
    return True


def return_to_multifunction_menu():
    selected_title = state.title
    reset_center()
    # Leaving a function on purpose means the next activation opens the menu.
    state.last_function_by_app.pop(profile.function_memory_key(), None)
    show_multifunction_menu()
    log.info("Returned to the DialPad menu from %s", selected_title)


def leave_function():
    """One level back: from a function of a group to its list, from
    anything else to the menu."""
    if state.submenu and state.center_activated:
        titles = profile.submenu_titles()
        state.last_function_by_app.pop(profile.function_memory_key(), None)
        open_submenu(state.submenu, titles.index(state.title) if state.title in titles else 0)
    else:
        return_to_multifunction_menu()


def release_center(duration_held, hold_fired):
    """The centre button is let go: a finger lifted from it, or the mouse's
    middle button released. A hold already went back (hold_fired)."""
    if state.multi_app_mode:
        if hold_fired:
            return
        if state.center_activated:
            # Tap runs the function's own centre action
            # (for example "Fit image"); a long press or a
            # function without one returns to the menu.
            if duration_held < state.center_hold_time and profile.function_has_center_action(state.title):
                selected_shortcuts = profile.function_entry(state.title)
                function_title = state.title
                modifiers = set(state.active_modifiers)
                worker.enqueue_action(
                    lambda selected_shortcuts=selected_shortcuts, modifiers=modifiers, function_title=function_title:
                        actions.run_function_center_action(selected_shortcuts, modifiers, function_title)
                )
            else:
                leave_function()
        elif state.submenu and duration_held >= state.center_hold_time:
            # A still finger sends no frame in which the hold could fire.
            leave_function()
        else:
            select_multifunction_segment()
    else:
        shortcuts = state.app_specific_shortcuts
        modifiers = set(state.active_modifiers)
        worker.enqueue_action(
            lambda shortcuts=shortcuts, modifiers=modifiers: actions.run_center_action(shortcuts, modifiers)
        )


def show_menu_after_gesture():
    """Back to showing the menu (or the open list) when no function is selected."""
    if state.multi_app_mode and not state.center_activated:
        if state.submenu:
            show_submenu()
        else:
            show_multifunction_menu()


def rotate_selected_function(direction):
    """A turning step without the touch loop's threshold (the mouse wheel's notch)."""
    settings = profile.function_settings(state.title)
    shortcuts = profile.function_entry(state.title) if state.center_activated else {}
    if not shortcuts:
        shortcuts = state.app_specific_shortcuts
    scroll_multiplier = profile.profile_float("scroll_speed") if profile.shortcut_has_scroll_action(shortcuts, direction) else 1
    actions.queue_rotation_action(shortcuts, direction, scroll_multiplier, state.title, True, settings if settings else shortcuts)


def rotate_menu_highlight(direction):
    """One step along the radial menu, wrapping around; empty sectors are skipped."""
    titles = state.multi_app_mode_titles or []
    filled = [index for index, title in enumerate(titles) if title]
    if not filled:
        return False
    step = 1 if direction == "clockwise" else -1
    if state.title and state.title in titles:
        index = filled[(filled.index(titles.index(state.title)) + step) % len(filled)]
    else:
        index = filled[0] if step > 0 else filled[-1]
    state.title = titles[index]
    if publish.overlay_enabled():
        publish.send_to_socket({"titles": state.multi_app_mode_titles, "icons": state.multi_app_mode_icons, "title": state.title})
    return True


def menu_is_highlighted():
    """Is a sector of the menu itself highlighted (no list, no function)?"""
    return bool(state.multi_app_mode and state.title and not state.center_activated and not state.submenu)


def clear_menu_highlight():
    """Back to the menu with nothing highlighted: the finger left the dial, so
    lifting it chooses nothing."""
    state.title = None
    show_multifunction_menu()


def highlight_menu_slice(slice_idx):
    """Highlight the radial menu's sector ``slice_idx`` (a finger's slice, or
    the mouse pointer's)."""
    try:
        state.title = state.multi_app_mode_titles[slice_idx]
    except IndexError:
        state.title = None

    if publish.overlay_enabled():
        publish.send_to_socket({"titles": state.multi_app_mode_titles, "icons": state.multi_app_mode_icons, "title": state.title})


def turn_selected_function(rotation, angle):
    """The finger's (or the mouse pointer's) angle in a selected function or
    the single function: the tracker's threshold crossings run its turning
    actions, the progress goes to the overlay."""
    settings = profile.function_settings(state.title)
    # A held Ctrl, Shift or Alt can have a rotation step of its own.
    held_steps = profile.shortcuts_for_modifiers(settings.get("held_tresholds") or [], state.active_modifiers)
    try:
        state.treshold = int((held_steps or [settings])[0]["treshold"])
    except (KeyError, TypeError, ValueError):
        state.treshold = state.default_treshold

    # A scroll uses a smaller angular step for smooth low-speed
    # control.  Other actions, and a held key's own step, retain their
    # configured threshold.
    sht = profile.function_entry(state.title) if state.center_activated else {}
    if not sht:
        sht = state.app_specific_shortcuts
    is_scroll_action = profile.shortcut_has_scroll_action(sht, "clockwise") or profile.shortcut_has_scroll_action(sht, "counterclockwise")
    trigger_threshold = min(state.treshold, SCROLL_TRIGGER_DEGREES) if is_scroll_action and not held_steps else state.treshold
    # Per-application sensitivity, as in ASUS Dial settings.
    trigger_threshold = max(2, trigger_threshold / profile.profile_float("sensitivity"))
    show_progress = trigger_threshold >= state.socket_send_progress_above_treshold

    previous_progress = rotation.progress(trigger_threshold)
    triggered = rotation.update(angle, time(), trigger_threshold)

    if triggered is None:
        progress = rotation.progress(trigger_threshold)
        if show_progress and publish.overlay_enabled() and abs(progress - previous_progress) >= 3:
            publish.send_to_socket({
                "value_angle_start": rotation.start_angle or 0.0,
                "value": progress,
                "title": state.title,
                "value_show_only_progress": True
            })
    else:
        direction, degrees_per_second = triggered
        scroll_multiplier = (
            scroll_acceleration_multiplier(degrees_per_second)
            * profile.profile_float("scroll_speed")
            if profile.shortcut_has_scroll_action(sht, direction)
            else 1
        )
        log.debug(
            "Threshold crossed (%s) at %.0f°/s, scroll multiplier x%d",
            direction,
            degrees_per_second,
            scroll_multiplier,
        )

        if show_progress and publish.overlay_enabled():
            publish.send_to_socket({
                "value_angle_start": rotation.start_angle or 0.0,
                "value": 0,
                "title": state.title,
                "value_show_only_progress": True
            })

        actions.queue_rotation_action(
            sht, direction, scroll_multiplier, state.title,
            not show_progress, settings if settings else sht,
        )


def rotate_dial(direction):
    """One step of the dial for the mouse wheel: along the menu, along an
    open list, or turning the selected function."""
    if state.multi_app_mode and state.submenu and not state.center_activated:
        move_submenu_highlight(direction)
    elif state.multi_app_mode and not state.center_activated:
        rotate_menu_highlight(direction)
    else:
        rotate_selected_function(direction)


def go_back():
    """One level back: out of a function or a list (the mouse's right button,
    the SpaceMouse's back action); nothing in the plain menu."""
    if state.multi_app_mode and (state.center_activated or state.submenu):
        leave_function()
        return True
    return False


def tap_center():
    """A tap on the centre button, on what is highlighted (a SpaceMouse
    button let go after tilting)."""
    if not state.dialpad or not state.title:
        return False
    release_center(0.0, False)
    show_menu_after_gesture()
    return True


def open_group_list(group_title=None):
    """Open the list of a group of the current profile's menu (the first one by default)."""
    if not (state.dialpad and state.multi_app_mode):
        return False
    group_title = menu_title(group_title) if group_title else None
    groups = [entry for entry in (state.multi_app_mode_titles or []) if entry and profile.is_group(entry)]
    target = group_title if group_title in groups else (groups[0] if groups and not group_title else None)
    if target is None:
        return False
    open_submenu(target)
    return True


def enter_named_function(function_title=None, slot=None):
    """Enter a function of the current profile by name, or by its place in the
    menu (``slot``, from 0; a group opens its list). Functions inside groups
    are found too."""
    if not (state.dialpad and state.multi_app_mode):
        return False
    titles = [entry for entry in (state.multi_app_mode_titles or []) if entry]
    if function_title is None:
        if slot is None or slot >= len(titles):
            return False
        function_title = titles[slot]
    else:
        function_title = menu_title(function_title)
    if function_title in titles:
        reset_center()
        state.title = function_title
        return select_multifunction_segment()
    for group in titles:
        items = profile.group_settings(group).get("items") if profile.is_group(group) else None
        if items and function_title in items:
            open_submenu(group, list(items).index(function_title))
            state.title = function_title
            return select_multifunction_segment()
    return False
