"""What other threads asked for, applied by the input loop between gestures."""

import logging
from time import monotonic as time

from config.identity import SLUG
from driver import calibration, config_sync, dial, publish, spacemouse, window
from driver.state import state

log = logging.getLogger(SLUG)


def driver_updates_pending():
    """Whether process_pending_driver_updates() has something to do."""
    with state.driver_state_lock:
        return bool(state.gesture_running or state.pending_active_application is not None or state.pending_config_reload
                    or state.pending_file_reload or state.pending_controls or state.pending_context_refresh
                    or state.pending_calibration or dial_is_idle() or calibration.calibration_expired())


def dial_is_idle():
    """The dial is on and nobody used it for the configured time (0 = never off by itself)."""
    return bool(state.dialpad and state.disable_due_inactivity_time and state.last_event_time
                and time() > state.last_event_time + state.disable_due_inactivity_time)


def process_pending_driver_updates(gesture_idle=True):
    """Apply what the D-Bus thread requested.

    While a finger is on the dial (gesture_idle False) configuration and
    application changes wait, so one gesture never mixes two configurations
    or virtual devices.
    """
    state.gesture_running = not gesture_idle
    with state.driver_state_lock:
        calibration_request = state.pending_calibration
        state.pending_calibration = None
        if gesture_idle:
            active_application = state.pending_active_application
            reload_config = state.pending_config_reload
            reload_file = state.pending_file_reload
            prepared = state.pending_gui_config
            controls = list(state.pending_controls)
            title_pushed = state.pending_window_title_set
            new_window_title = state.pending_window_title
            refresh_context = state.pending_context_refresh
            state.pending_active_application = None
            state.pending_config_reload = False
            state.pending_file_reload = False
            state.pending_gui_config = None
            state.pending_window_title = None
            state.pending_window_title_set = False
            state.pending_context_refresh = False
            state.pending_controls.clear()
        else:
            active_application = None
            reload_config = False
            reload_file = False
            controls = []
            title_pushed = False
            new_window_title = None
            refresh_context = False

    if title_pushed:
        state.pushed_window_title = new_window_title

    if calibration_request == "start":
        calibration.start_calibration()
    elif calibration_request == "cancel":
        calibration.stop_calibration(cancelled=True)
    calibration.end_expired_calibration()

    # The linked application's mode or a setting of the menu may have changed.
    refresh_menu = refresh_context or reload_file

    if reload_file:
        try:
            config_sync.load_all_config_values()
            # Settings from the GUI configuration take precedence.
            config_sync.apply_gui_settings()
        except Exception:
            log.exception("Config directory change handler failed")

    if reload_config and prepared is not None:
        refresh_menu = config_sync.apply_gui_config(prepared) or refresh_menu

    if refresh_menu:
        # The profile and its contexts are looked at again ("" = no application is known).
        active_application = active_application or state.window_binary or ""

    if active_application is not None:
        # After a reload, colours, hints and titles may have changed even
        # when the application did not.
        window.window_was_changed(active_application or None, force=reload_config)

    # After the application: a command meets the profile it was sent for.
    for command in controls:
        try:
            apply_control(command)
        except Exception:
            log.exception("Control command %r failed", command)

    # Here and not on a thread of its own: the loop that sees the touches knows the
    # last one, and no gesture runs beside the switching.
    if gesture_idle and dial_is_idle():
        dial.deactivate_dialpad()
        log.info("DialPad deactivated")

    publish.publish_driver_state()


def apply_control(command):
    """Run one parsed Control command (dialpad_dbus.parse_control) on the input
    loop, where the SpaceMouse buttons run their actions."""
    verb, argument = command
    # Nothing runs behind the lock screen.
    if state.session_away and verb != "dial-off":
        return
    # For the inactivity time: a dial can be used from another program alone.
    state.last_event_time = time()
    if verb == "toggle":
        dial.toggle_top_right_icon(state.dialpad)
    elif verb == "dial-on":
        if not state.dialpad:
            dial.toggle_top_right_icon(state.dialpad)
    elif verb == "dial-off":
        if state.dialpad:
            dial.toggle_top_right_icon(state.dialpad)
    elif verb == "rotate":
        if state.dialpad:
            for _ in range(abs(argument)):
                dial.rotate_dial("clockwise" if argument > 0 else "counterclockwise")
    elif verb == "select":
        dial.tap_center()
    elif verb == "back":
        dial.go_back()
    elif verb == "function":
        if not state.dialpad:
            dial.toggle_top_right_icon(state.dialpad)
        dial.enter_named_function(slot=argument)
    elif verb == "function-title":
        if not state.dialpad:
            dial.toggle_top_right_icon(state.dialpad)
        dial.enter_named_function(argument)
    elif verb == "group":
        if not state.dialpad:
            dial.toggle_top_right_icon(state.dialpad)
        dial.open_group_list(argument)
    elif verb == "button":
        action = spacemouse.control_button_action(argument, spacemouse.active_layer())
        if action is not None:
            if action.type in ("layer", "motion"):
                # Their state lives in the SpaceMouse source.
                source = spacemouse.spacemouse_source()
                if source is not None:
                    source.run_state_action(argument, action)
            else:
                spacemouse.run_spacemouse_action(action)
