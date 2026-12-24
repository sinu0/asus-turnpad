"""Applying configurations: config.json, the dialpad_dev file and the default functions."""

import hashlib
import json
import logging

from config.identity import SLUG
from config.legacy_adapter import shortcuts_from_config
from config.migrate import layout_geometry
from config.schema import CONFIG_FILE, _default_config, config_from_text
from driver import config_file, dial, hardware, keymap, profile, virtual_device, worker
from driver.state import state

log = logging.getLogger(SLUG)


def read_gui_config():
    """(config, shortcuts, revision) from config.json; raises when it is unusable.

    Without config.json config is None (geometry and timings are the layout's and
    the dialpad_dev file's) and the shortcuts are the default functions.
    """
    if not CONFIG_FILE.exists():
        return None, default_shortcuts(), ""
    data = CONFIG_FILE.read_bytes()
    config = config_from_text(data.decode("utf-8"))
    return config, shortcuts_from_config(config), hashlib.sha256(data).hexdigest()[:12]


def default_shortcuts():
    """The functions a new configuration starts with."""
    return shortcuts_from_config(_default_config())


def set_config_status(**values):
    with state.driver_state_lock:
        state.config_status.update(values)


def settings_without_profiles():
    """What a config.json with an unusable function still says: the mode, the measured
    ring, the timings. A driver without them would look for a DialPad on a computer
    that has only a mouse. None when nothing of it can be used."""
    try:
        return config_from_text(json.dumps({**json.loads(CONFIG_FILE.read_bytes()), "profiles": []}))
    except Exception:
        return None


def load_gui_shortcuts():
    try:
        state.gui_config, state.app_shortcuts, revision = read_gui_config()
    except Exception as error:
        log.error("Failed to load config.json, using the default functions: %s", error)
        state.app_shortcuts = default_shortcuts()
        state.gui_config = settings_without_profiles()
        set_config_status(error=str(error))
        return False

    set_config_status(revision=revision, error="")
    if state.gui_config is None:
        return False
    log.info("Loaded GUI configuration from %s", CONFIG_FILE)
    return True


def apply_gui_config(prepared):
    """Run a configuration from read_gui_config(); keep the running one if it fails."""
    previous = (state.gui_config, state.app_shortcuts)
    state.gui_config, state.app_shortcuts, revision = prepared
    try:
        apply_gui_settings()
        virtual_device.enable_config_macro_capabilities(reset_udev=True)
    except Exception as error:
        log.exception("Configuration reload failed; keeping the running configuration")
        state.gui_config, state.app_shortcuts = previous
        try:
            apply_gui_settings()
        except Exception:
            log.exception("Restoring the running configuration failed")
        set_config_status(error=str(error) or type(error).__name__, pending=False)
        return False

    set_config_status(revision=revision, error="", pending=False)
    log.info("Applied configuration %s", revision or "(default functions)")
    return True


def apply_gui_settings():
    if state.gui_config is None:
        return False

    geometry = state.gui_config.geometry
    activation = state.gui_config.activation
    gesture = state.gui_config.gesture

    if (state.gui_config.emulation.enabled and not state.mouse_mode) != state.emulation:
        log.info("DialPad emulation %s after the driver restarts", "starts" if state.gui_config.emulation.enabled else "ends")
    if state.gui_config.mouse.enabled != state.mouse_mode:
        log.info("Mouse dial %s after the driver restarts", "starts" if state.gui_config.mouse.enabled else "ends")
    if state.gui_config.spacemouse.enabled != state.spacemouse_wanted:
        log.info("SpaceMouse mode %s after the driver restarts", "starts" if state.gui_config.spacemouse.enabled else "ends")

    if state.emulation:
        # The emulated dial follows the touchpad, not a calibrated geometry.
        hardware.apply_emulated_geometry()
    # The file values of another layout must not move the dial away from this
    # touchpad's ring. A measured ring stays, also when a newer laptop table
    # names another layout for this laptop, and any saved one when the table no
    # longer lists the laptop: the driver's layout is only a guess then.
    elif (state.gui_config.device_name and state.model and state.gui_config.device_name != state.model
          and not state.layout_guessed
          and geometry == layout_geometry(state.gui_config.device_name)):
        log.warning(
            "config.json geometry is for layout %s, the driver runs %s; using the layout geometry",
            state.gui_config.device_name, state.model,
        )
    else:
        state.circle_diameter = geometry.circle_diameter
        state.center_button_diameter = geometry.center_button_diameter
        state.circle_center_x = geometry.center_x
        state.circle_center_y = geometry.center_y
        state.top_right_icon_width = geometry.width
        state.top_right_icon_height = geometry.height

    state.activation_time = activation.activation_time
    state.coactivator_keys = activation.coactivator_keys
    state.default_treshold = gesture.default_threshold
    state.slices_minimum_count = gesture.slices_minimum_count
    state.disable_due_inactivity_time = gesture.disable_inactivity_time
    state.angle_hysteresis = max(0, gesture.hysteresis)
    state.center_hold_time = max(0.2, float(gesture.center_hold_time))
    state.socket_send_progress_above_treshold = int(state.gui_config.overlay.progress_above_degrees)

    if state.keymap_loaded:
        try:
            keymap.load_evdev_keys_for_coactivator_modifiers(state.coactivator_keys)
        except Exception:
            log.debug("Failed to load GUI co-activator modifiers", exc_info=True)

    # A changed brightness setting applies to a DialPad that is on.
    if state.dialpad:
        worker.enqueue_action(hardware.apply_backlight)

    return True


def load_all_config_values():
    with state.config_lock:
        config_file.read_config_file()

        state.disable_due_inactivity_time = config_file.config_number(config_file.CONFIG_DISABLE_DUE_INACTIVITY_TIME, config_file.CONFIG_DISABLE_DUE_INACTIVITY_TIME_DEFAULT)
        state.activation_time = config_file.config_number(config_file.CONFIG_ACTIVATION_TIME, config_file.CONFIG_ACTIVATION_TIME_DEFAULT)
        # Edited by hand it may also be a word such as "true".
        enabled = state.config.BOOLEAN_STATES.get(str(config_file.config_get(config_file.CONFIG_ENABLED, config_file.CONFIG_ENABLED_DEFAULT)).lower(), False)
        state.slices_minimum_count = config_file.config_number(config_file.CONFIG_SLICES_MINIMUM_COUNT, config_file.CONFIG_SLICES_MINIMUM_COUNT_DEFAULT, int)
        state.default_treshold = config_file.config_number(config_file.CONFIG_DEFAULT_TRESHOLD, config_file.CONFIG_DEFAULT_TRESHOLD_DEFAULT, int)
        config_file.config_get(config_file.CONFIG_SUPPRESS_APP_SPECIFICS_SHORTCUTS, config_file.CONFIG_SUPPRESS_APP_SPECIFICS_SHORTCUTS_DEFAULT)

        state.coactivator_keys = config_file.config_get(config_file.CONFIG_TOP_RIGHT_ICON_COACTIVATOR_KEY, config_file.CONFIG_TOP_RIGHT_ICON_COACTIVATOR_KEY_DEFAULT).strip().split()

        keymap.load_evdev_keys_for_coactivator_modifiers(state.coactivator_keys)

        state.socket_enabled = config_file.config_get(config_file.CONFIG_SOCKET_ENABLED, config_file.CONFIG_SOCKET_ENABLED_DEFAULT)
        state.socket_send_progress_above_treshold = config_file.config_number(config_file.CONFIG_SOCKET_SEND_PROGRESS_ABOVE_TRESHOLD, config_file.CONFIG_SOCKET_SEND_PROGRESS_ABOVE_TRESHOLD_DEFAULT, int)

        state.multi_app_mode_titles = profile.pad_to_minimum(state.multi_app_mode_titles, state.slices_minimum_count)
        state.multi_app_mode_icons = profile.pad_to_minimum(state.multi_app_mode_icons, state.slices_minimum_count)

    if enabled is not state.dialpad:
        dial.toggle_top_right_icon(state.dialpad)


def check_config_values_changes():
    # The watcher calls this 0.1 s after the first accepted event, because the
    # file might be read so fast that changes will not be there yet. The input
    # loop loads them: they switch the dial and replace what a gesture works with.
    log.info("check_config_values_changes: detected external change of config file -> loading changes")
    with state.driver_state_lock:
        state.pending_file_reload = True
