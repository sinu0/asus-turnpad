"""What functions do (keys, macros, commands, app steps) and the values they show, on the action thread."""

import logging
import os
import signal
import subprocess
from time import sleep

from libevdev import EV_KEY, EV_REL

import launch
from app_link import BUSY, NO_CLIENT, SENT, UNKNOWN_COMMAND
from config.identity import SLUG
from config.runtime import MacroExecutionError, MacroExecutor
from config.schema import StepType
from driver import profile, publish, virtual_device, worker
from driver.state import state

log = logging.getLogger(SLUG)

# A value command that hangs must not hold up the actions behind it.
VALUE_COMMAND_SECONDS = 2


def get_current_value(shortcut_entry):
    value = shortcut_entry.get("value")
    if value:
        try:
            # A session of its own: what the shell started ends with it.
            with subprocess.Popen(value, shell=True, stdout=subprocess.PIPE, start_new_session=True) as process:
                try:
                    output, _ = process.communicate(timeout=VALUE_COMMAND_SECONDS)
                except BaseException:
                    os.killpg(process.pid, signal.SIGKILL)
                    raise
            if process.returncode:
                raise subprocess.CalledProcessError(process.returncode, value)
            # A pipeline succeeds without the program that knows the value: no output, no value.
            return output.decode().strip() or None
        except Exception as e:
            log.debug(f"Failed to get value for shortcut: {e}")
            return None
    return None


def get_current_value_unit(shortcut_entry):
    value = shortcut_entry.get("unit")
    return value


def function_is_shown(function_title):
    """Is it still the selected one? The dial may have moved on while its command ran."""
    return state.title == function_title and bool(state.center_activated or not state.multi_app_mode)


def send_function_value(shortcuts, function_title):
    """Query a function's current value off the touch thread and show it."""
    value = get_current_value(shortcuts)
    if publish.overlay_enabled() and value is not None and function_is_shown(function_title):
        publish.send_to_socket({
            "value": value,
            "unit": get_current_value_unit(shortcuts),
            "title": function_title,
        })


def execute_command(command, wait=launch.WAIT_SECONDS):
    # A program started this way keeps running without blocking the dial.
    launch.run_shell(command, wait)


def run_app_command(command, fallback_keys=None):
    """An app step (action thread): ask the focused application's add-on to run
    ``command``. Without a connected add-on, or when it does not know the command,
    the fallback keys are pressed; without those the failure is logged and shown
    on the screens. True when the command was handed to the add-on."""
    outcome, linked = state.app_link.run(state.window_binary, command) if state.app_link is not None else (NO_CLIENT, "")
    if outcome == SENT:
        return True
    keys = [key for key in fallback_keys or [] if isinstance(key, str) and key]
    if keys:
        resolved = [virtual_device.resolve_evdev_key(key) for key in keys]
        virtual_device.send_key_event(resolved[0] if len(resolved) == 1 else resolved)
        log.debug("%s: %s -> shortcut %s", outcome, command, "+".join(keys))
        return False
    if outcome == UNKNOWN_COMMAND:
        publish.set_app_notice("%s does not know the command %s" % (linked or "The application", command))
    elif outcome == BUSY:
        publish.set_app_notice("%s is busy: %s skipped" % (linked or "The application", command))
    else:
        publish.set_app_notice("No Turnpad add-on connected: %s skipped" % command)
    return False


def execute_config_macro(steps, scroll_multiplier=1, last_wait=launch.WAIT_SECONDS):
    """Run a macro; ``last_wait``: how long to wait for a program its last step starts."""
    wait = launch.WAIT_SECONDS

    def send_keys(keys):
        resolved_keys = [virtual_device.resolve_evdev_key(key) for key in keys]
        virtual_device.send_key_event(resolved_keys[0] if len(resolved_keys) == 1 else resolved_keys)

    def scroll(direction, value, axis=None, held=None):
        sign = 1 if direction.lower() in ("clockwise", "up", "right") else -1
        multiplier = max(0.25, min(float(scroll_multiplier), 24))
        high_resolution = int(round(sign * abs(value) * multiplier))
        if high_resolution == 0:
            return
        # Whole notches for applications without high-resolution support.
        notches = int(high_resolution / 120)
        if axis == "horizontal":
            codes = [EV_REL.REL_HWHEEL, EV_REL.REL_HWHEEL_HI_RES]
        else:
            codes = [EV_REL.REL_WHEEL, EV_REL.REL_WHEEL_HI_RES]
        held_keys = [virtual_device.resolve_evdev_key(key) for key in held or []]
        if virtual_device.hold_scroll_modifiers(held_keys):
            # Let the compositor register the modifier before the wheel.
            sleep(0.02)
        virtual_device.send_wheel(codes, notches, high_resolution)

    def volume(direction, value):
        key = EV_KEY.KEY_VOLUMEUP if direction.lower() in ("up", "clockwise") else EV_KEY.KEY_VOLUMEDOWN
        for _ in range(max(1, min(abs(value), 20))):
            virtual_device.send_key_event(key)

    def brightness(direction, value):
        key = EV_KEY.KEY_BRIGHTNESSUP if direction.lower() in ("up", "clockwise") else EV_KEY.KEY_BRIGHTNESSDOWN
        for _ in range(max(1, min(abs(value), 20))):
            virtual_device.send_key_event(key)

    def media(value):
        send_keys([value] if isinstance(value, str) else value)

    def run_program(program, args):
        # Returns once the program ended or after a short wait (launch.py).
        launch.run([program, *args], wait)

    try:
        executor = MacroExecutor(
            send_keys=send_keys,
            scroll=scroll,
            media=media,
            brightness=brightness,
            volume=volume,
            run_program=run_program,
            run_shell=lambda script: execute_command(script, wait),
            sleep=sleep,
            run_app=run_app_command,
        )
        executor.execute(steps[:-1])
        wait = last_wait
        executor.execute(steps[-1:])
    except MacroExecutionError as error:
        log.error("Configuration macro failed: %s", error)
    except Exception:
        log.exception("Configuration macro execution failed")


def emulate_shortcuts(app_shortcuts, touch_input, event_code, active_modifiers, duration_held=0, scroll_multiplier=1,
                      last_wait=launch.WAIT_SECONDS):

    matched_shortcuts = app_shortcuts.get(touch_input, [])
    if not isinstance(matched_shortcuts, list):
        matched_shortcuts = [matched_shortcuts]

    for shortcut in profile.shortcuts_for_modifiers(matched_shortcuts, active_modifiers):
        key_code = shortcut.get("key")
        key_value = shortcut.get("value")
        command = shortcut.get("command")
        trigger_mode = shortcut.get("trigger", "release")
        modifier = shortcut.get("modifier")
        required_duration = shortcut.get("duration", 0)  # Default to 0 (immediate)

        if duration_held is None or duration_held >= required_duration:
            if (trigger_mode == "immediate" and event_code) or\
                (trigger_mode == "release" and not event_code) or\
                (touch_input == "center"):

                if "macro" in shortcut:
                    execute_config_macro(shortcut["macro"], scroll_multiplier, last_wait)
                    if any(
                        getattr(step, "type", None) is StepType.SCROLL
                        for step in shortcut["macro"]
                    ):
                        log.debug("Executed accelerated scroll macro")
                    else:
                        log.info("Executed configuration macro with modifier %s", modifier)
                    return shortcut

                if key_code:
                    virtual_device.send_key_event(key_code, key_value)
                if command:
                    execute_command(command, last_wait)

                log.info(f"Executed shortcut: {key_code} with value {key_value} with modifier {modifier} (Held for {duration_held:.2f}s)")
                return shortcut # Stop after first valid shortcut
        elif (trigger_mode == "immediate" and event_code) or (trigger_mode == "release" and not event_code):
            log.info(f"Shortcut {key_code} with value {key_value} requires {required_duration}s, but was held for {duration_held:.2f}s")

    return None


def run_rotation_action(shortcuts, direction, modifiers, scroll_multiplier, function_title, show_value, value_source=None):
    if not state.dialpad:
        # It was switched off while this step waited behind a slow command.
        return
    shortcut = emulate_shortcuts(
        shortcuts,
        direction,
        1,
        modifiers,
        scroll_multiplier=scroll_multiplier,
    )
    if not shortcut or not show_value or not publish.overlay_enabled():
        return

    value_source = value_source if value_source is not None else shortcuts
    value = get_current_value(shortcut)
    unit = get_current_value_unit(shortcut)
    if value is None:
        value = get_current_value(value_source)
    if unit is None:
        unit = get_current_value_unit(value_source)

    if function_is_shown(function_title):
        shown = {} if value is None else {"value": value, "unit": unit}
        publish.send_to_socket({"input": direction, "title": shortcut.get("title", function_title), **shown})


def queue_rotation_action(shortcuts, direction, scroll_multiplier, function_title, show_value, value_source):
    """One turning step of the selected function, run on the action thread."""
    modifiers = set(state.active_modifiers)
    worker.enqueue_action(
        lambda: run_rotation_action(shortcuts, direction, modifiers, scroll_multiplier, function_title, show_value, value_source)
    )


def run_center_action(shortcuts, modifiers, duration_held, function_title):
    shortcut = emulate_shortcuts(
        shortcuts,
        "center",
        0,
        modifiers,
        duration_held,
    )
    if not shortcut:
        return
    selected_shortcuts = shortcuts.get(function_title, {})
    command = (
        selected_shortcuts.get("command")
        if isinstance(selected_shortcuts, dict)
        else None
    )
    if command:
        execute_command(command)


def run_menu_action(selected_shortcuts, modifiers, selected_title):
    """A launcher: nothing follows it that needs the program to have ended, so the
    next action does not wait for its window. Turning steps do wait: a command that
    reads, changes and writes a value must not run twice at once."""
    if emulate_shortcuts(selected_shortcuts, "center", 0, modifiers, last_wait=0):
        log.info("Executed DialPad menu action %s", selected_title)


def run_function_center_action(selected_shortcuts, modifiers, selected_title):
    if emulate_shortcuts(selected_shortcuts, "center", 0, modifiers):
        log.info("Executed centre action of %s", selected_title)
        send_function_value(selected_shortcuts, selected_title)
