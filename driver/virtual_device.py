"""The virtual keyboard and wheel: enabling, sending and holding keys, replacing the device."""

import logging
import sys
import threading
from time import sleep

from libevdev import Device, EV_KEY, EV_REL, EV_SYN, InputEvent

from config.identity import SLUG
from config.runtime import MacroExecutionError
from config.schema import MacroStep, StepType, spacemouse_hold_keys, spacemouse_macros, spacemouse_modifier_keys
from driver import characters, worker
from driver.state import state

log = logging.getLogger(SLUG)

# How long keys held for scroll steps stay pressed after the last one.
SCROLL_MODIFIER_RELEASE_SECONDS = 0.35


def describe_virtual_device():
    """What the virtual keyboard will be, before the keyboard layout adds its keys."""
    state.dev = Device()
    # Other makes' touchpads may have a one-word name. The suffix keeps
    # the mouse finder (find_mouse) from taking this device for a mouse.
    state.dev.name = " ".join((state.touchpad_name or "Mouse").split(" ")[:2]) + " DialPad"
    enable_config_macro_capabilities()


def create_virtual_device():
    """Make the described device; ends the driver when it cannot be made."""
    try:
        state.udev = state.dev.create_uinput_device()
        log.info("Virtual device initialized successfully.")
        sleep(0.5)
    except Exception as e:
        log.error(f"Error initializing virtual device: {e}")
        sys.exit(1)


def isEvent(event):
    if hasattr(event, "name") and (event in EV_KEY.codes or event in EV_REL.codes):
        return True
    else:
        return False


def isEventList(events):
    if type(events) is list:
        for event in events:
            if not isEvent(event):
                return False
        return True
    else:
        return False


def enable_key(key_or_key_combination, reset_udev = False):
    enabled_keys_count = len(state.enabled_evdev_keys)

    if isEvent(key_or_key_combination):
      if key_or_key_combination not in state.enabled_evdev_keys:
          state.enabled_evdev_keys.append(key_or_key_combination)
          state.dev.enable(key_or_key_combination)
    elif isEventList(key_or_key_combination):
      for key in key_or_key_combination:
        if key not in state.enabled_evdev_keys:
          state.enabled_evdev_keys.append(key)
          state.dev.enable(key)

    # one or more changed to something not enabled yet to send using udev device? -> udev device has to be re-created
    if len(state.enabled_evdev_keys) > enabled_keys_count and reset_udev:
      reset_udev_device()


def enable_config_macro_capabilities(reset_udev=False):
    enabled_keys_count = len(state.enabled_evdev_keys)

    def enable_macro_keys(keys):
        if not isinstance(keys, list):
            if keys is not None:
                log.debug("Skipping invalid configuration macro keys %r", keys)
            return
        # The keys as named, and the ones that type their characters in this layout.
        enable_key([resolve_evdev_key(key) for key in keys if is_macro_key(key)])
        enable_key(resolve_evdev_keys([key for key in keys if is_macro_key(key)]))

    def process_macro(macro):
        for step in macro:
            if step.type in (StepType.KEYSTROKE, StepType.MEDIA, StepType.VOLUME, StepType.BRIGHTNESS, StepType.APP):
                enable_macro_keys(step.keys)
            if step.type is StepType.SCROLL:
                enable_key([EV_REL.REL_WHEEL, EV_REL.REL_WHEEL_HI_RES])
                if step.axis == "horizontal":
                    enable_key([EV_REL.REL_HWHEEL, EV_REL.REL_HWHEEL_HI_RES])
                enable_macro_keys(step.modifiers)
            elif step.type is StepType.VOLUME:
                enable_key([EV_KEY.KEY_VOLUMEUP, EV_KEY.KEY_VOLUMEDOWN])
            elif step.type is StepType.BRIGHTNESS:
                enable_key([EV_KEY.KEY_BRIGHTNESSUP, EV_KEY.KEY_BRIGHTNESSDOWN])
            elif step.type is StepType.MEDIA and step.direction is not None:
                enable_macro_keys([step.direction])

    def track_modifier_keys(names):
        # The keyboard listener follows these keys for the function's
        # variants with Ctrl, Shift or Alt held.
        for name in names if isinstance(names, list) else []:
            code = getattr(EV_KEY, name, None) if isinstance(name, str) else None
            if code is not None:
                state.modifiers.add(code)

    def scan_shortcuts(value):
        if isinstance(value, dict):
            macro = value.get("macro")
            if isinstance(macro, list) and all(isinstance(step, MacroStep) for step in macro):
                process_macro(macro)
            if isinstance(macro, list) or "treshold" in value:
                track_modifier_keys(value.get("modifier"))
            for nested_value in value.values():
                scan_shortcuts(nested_value)
        elif isinstance(value, list):
            for nested_value in value:
                scan_shortcuts(nested_value)

    scan_shortcuts(state.app_shortcuts)

    # Keys of the SpaceMouse buttons' macros and modifiers.
    if state.gui_config is not None:
        for macro in spacemouse_macros(state.gui_config):
            process_macro(macro)
        enable_macro_keys(sorted(spacemouse_modifier_keys(state.gui_config) | spacemouse_hold_keys(state.gui_config)))

    if reset_udev and state.udev and len(state.enabled_evdev_keys) > enabled_keys_count:
        # The action thread rebuilds the device: the dial keeps running
        # meanwhile and the actions queued after it use the new keys.
        worker.enqueue_action(reset_udev_device, required=True)


# necessary when are new keys enabled
def reset_udev_device():
    """Replace the virtual device by one with the keys enabled since."""
    # One rebuild at a time, so the newest capabilities always win.
    with state.uinput_rebuild_lock:
        new_device = state.dev.create_uinput_device()
        log.info("New device at {} ({})".format(new_device.devnode, new_device.syspath))

        # Sleep for a little bit so udev, libinput, Xorg, Wayland, ... all have
        # had a chance to see the device and initialize it. Until then events
        # keep going to the old device.
        sleep(0.5)

        with state.scroll_modifier_lock, state.uinput_lock:
            old_device, state.udev = state.udev, new_device
            # Keys held for zoom scrolling are released on the device that
            # pressed them; the next scroll step presses them on the new one.
            set_keys_held(state.scroll_modifiers_held, False, device=old_device)
            state.scroll_modifiers_held = []
            # Keys a SpaceMouse button still holds go down on the new device too.
            set_keys_held(list(state.spacemouse_applied_keys), True)
        close_virtual_device(old_device)


def close_virtual_device(device):
    """Remove a replaced virtual device at once.

    python-libevdev keeps devices in reference cycles: without this the old
    DialPad keyboard stayed until the garbage collector ran, and the desktop
    saw two of them.
    """
    uinput = getattr(device, "_uinput", None)
    if uinput is None:
        return
    # Later sends to it fail instead of reaching a destroyed device.
    device._uinput = None
    try:
        handle = uinput._uinput_device
        if handle is not None:
            uinput._uinput_device = None
            uinput._uinput_destroy(handle)
        log.info("Old virtual device removed")
    except Exception:
        log.debug("Could not remove the old virtual device now", exc_info=True)


def is_macro_key(name):
    """Whether resolve_evdev_key() finds a key (not a wheel or a constant) of this name."""
    try:
        return getattr(resolve_evdev_key(name), "type", None) == EV_KEY
    except MacroExecutionError:
        log.debug("Skipping invalid configuration macro key %r", name)
        return False


def shortcut_characters():
    """The keys of characters in this keyboard layout (driver/characters.py); empty when names are key positions."""
    if state.gui_config is not None and not state.gui_config.shortcuts_by_character:
        return {}
    return state.character_keys


def resolve_evdev_keys(names):
    """The keys to press for a shortcut or to hold, in press order."""
    return [
        resolve_evdev_key(key) if isinstance(key, str) else key
        for key in characters.chord(names, shortcut_characters())
    ]


def shortcut_key_name(key):
    """The name a shortcut has for a key that is held."""
    return characters.key_name(key, shortcut_characters())


def resolve_evdev_key(key):
    """The key of a name, wherever the keyboard layout has it."""
    try:
        if key.isdigit():
            return EV_KEY.codes[int(key)]
        return getattr(EV_KEY, key)
    except (AttributeError, IndexError, KeyError, ValueError) as error:
        raise MacroExecutionError("Unknown evdev key: %s" % key) from error


def set_keys_held(keys, pressed, device=None):
    if not keys:
        return
    with state.uinput_lock:
        target = device or state.udev
        if not target:
            return
        try:
            for key in (keys if pressed else reversed(keys)):
                target.send_events([
                    InputEvent(key, 1 if pressed else 0),
                    InputEvent(EV_SYN.SYN_REPORT, 0)
                ])
        except Exception as e:
            log.error(f"Error sending modifier event: {e}")


def release_scroll_modifiers(generation=None):
    with state.scroll_modifier_lock:
        # A newer scroll step re-armed the release; this timer is stale.
        if generation is not None and generation != state.scroll_modifier_generation:
            return
        keys, state.scroll_modifiers_held = state.scroll_modifiers_held, []
        # A key a SpaceMouse button still holds stays down.
        set_keys_held([key for key in keys if key not in state.spacemouse_held_keys], False)


def hold_scroll_modifiers(keys):
    """Keep ``keys`` pressed and postpone their release; True if newly pressed."""
    with state.scroll_modifier_lock:
        state.scroll_modifier_generation += 1
        generation = state.scroll_modifier_generation
        newly_pressed = False
        if keys != state.scroll_modifiers_held:
            set_keys_held([key for key in state.scroll_modifiers_held if key not in state.spacemouse_held_keys], False)
            set_keys_held(keys, True)
            state.scroll_modifiers_held = list(keys)
            newly_pressed = bool(keys)
    if keys:
        timer = threading.Timer(
            SCROLL_MODIFIER_RELEASE_SECONDS, release_scroll_modifiers, args=(generation,)
        )
        timer.daemon = True
        timer.start()
    return newly_pressed


def send_wheel(codes, notches, high_resolution):
    """Send one wheel step as a single input frame."""
    if not state.udev:
        log.error("Virtual device is not initialized. Cannot send scroll events.")
        return
    events = []
    if notches:
        events.append(InputEvent(codes[0], notches))
    events.append(InputEvent(codes[1], high_resolution))
    events.append(InputEvent(EV_SYN.SYN_REPORT, 0))
    with state.uinput_lock:
        try:
            state.udev.send_events(events)
        except Exception as e:
            log.error(f"Error sending scroll event: {e}")


def send_key_event(key_code, key_value=None, log_event=True):
    # Ctrl still held for zoom scrolling must not join this key, and the next zoom
    # step has to press it again. Before uinput_lock: that is the lock order.
    release_scroll_modifiers()
    with state.uinput_lock:
        _send_key_event(key_code, key_value, log_event)


def _send_key_event(key_code, key_value, log_event):
    if not state.udev:
        log.error("Virtual device is not initialized. Cannot send key events.")
        return

    try:
        if isinstance(key_code, list):
            if key_code and key_value:
                for c, v in zip(key_code, key_value):
                    if c.type == EV_REL:
                        state.udev.send_events([
                            InputEvent(c, v),
                            InputEvent(EV_SYN.SYN_REPORT, 0)
                        ])
            elif key_code:
                for c in key_code:
                    if c.type == EV_KEY:
                        state.udev.send_events([
                            InputEvent(c, 1),
                            InputEvent(EV_SYN.SYN_REPORT, 0)
                        ])
                for c in key_code:
                    if c.type == EV_KEY:
                        state.udev.send_events([
                            InputEvent(c, 0),
                            InputEvent(EV_SYN.SYN_REPORT, 0)
                        ])
        else:
            state.udev.send_events([
                InputEvent(key_code, 1),
                InputEvent(EV_SYN.SYN_REPORT, 0)
            ])
            state.udev.send_events([
                InputEvent(key_code, 0),
                InputEvent(EV_SYN.SYN_REPORT, 0)
         ])

        if log_event:
            log.info(f"Sent key {key_code, key_value}")

    except Exception as e:
        log.error(f"Error sending key event: {e}")
