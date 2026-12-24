"""The pointer stands still while a finger is on the dial: the touchpad is off for that time.

desktop/touchpad_events.py knows how to switch it on each desktop. This module
knows when, and gives back the setting the user had, also after a crash.
"""

import logging
import os
import threading
from time import monotonic

from config.identity import SLUG
from driver import worker
from driver.state import state
from restore_file import RestoreFile

log = logging.getLogger(SLUG)

# Survives a reboot, as the desktop's setting does.
STATE_DIR = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), SLUG)
# After a failure; one hiccup must not end the switching for the whole session.
RETRY_SECONDS = 10


def restore_file(switch):
    """There while the touchpad is switched off, with the setting to give back, so
    the next start can do it after a crash or a power cut. One per way: what GNOME
    keeps on disk is no setting of another desktop."""
    return RestoreFile(os.path.join(STATE_DIR, f"touchpad-off-{switch.name}.json"))


def ask(switch, action, *values):
    """What ``action`` of the switch returns; None when it fails, and while it rests after that."""
    if monotonic() < state.touchpad_switch_rests.get(switch.name, 0):
        return None
    try:
        return action(*values)
    except Exception as error:
        log.debug("Switching the touchpad through %s failed: %s", switch.name, error)
        state.touchpad_switch_rests[switch.name] = monotonic() + RETRY_SECONDS
        return None


def hold():
    """Switch the touchpad off; nothing changes when the user has it off already."""
    with state.touchpad_events_lock:
        state.touchpad_off = True
        if state.touchpad_before is None:
            state.touchpad_before = remember_setting()
        if state.touchpad_before is not None:
            switch, _before = state.touchpad_before
            ask(switch, switch.write, switch.OFF)


def remember_setting():
    """(way, setting) of the first way that answers; None when the touchpad is off or nothing can switch it."""
    for switch in state.touchpad_switches:
        before = ask(switch, switch.read)
        if before == switch.OFF:
            return None
        if before is not None:
            # Not fsynced: this runs at every touch.
            restore_file(switch).save({"value": before})
            return switch, before
    return None


def release():
    """Give the touchpad back its setting."""
    with state.touchpad_events_lock:
        state.touchpad_off = False
        if state.touchpad_before is not None:
            switch, before = state.touchpad_before
            ask(switch, switch.write, before)
            # Asking whether it arrived may take a while.
            worker.enqueue_action(confirm_release, required=True)


def confirm_release():
    """Forget the setting once the desktop has it back, else try again later."""
    with state.touchpad_events_lock:
        if state.touchpad_off or state.touchpad_before is None:
            return
        switch, before = state.touchpad_before
    try:
        done = switch.holds(before)
    except Exception as error:
        log.debug("Asking %s for the touchpad failed: %s", switch.name, error)
        done = False
    with state.touchpad_events_lock:
        if state.touchpad_off or state.touchpad_before is None:
            return
        if done:
            state.touchpad_before = None
            restore_file(switch).clear()
        elif state.touchpad_retry is None:
            log.warning("The touchpad did not switch back on, trying again in %s s", RETRY_SECONDS)
            state.touchpad_retry = threading.Timer(RETRY_SECONDS, retry_release)
            state.touchpad_retry.daemon = True
            state.touchpad_retry.start()


def retry_release():
    with state.touchpad_events_lock:
        state.touchpad_retry = None
        if not state.touchpad_off:
            release()


def restore_at_start():
    """Undo what a killed run left behind, but not what the user switched off."""
    for switch in state.touchpad_switches:
        saved = restore_file(switch).load()
        if saved is not None:
            log.info("The last run left the touchpad off, switching it on")
            state.touchpad_before = (switch, saved.get("value", switch.ON))
            release()
            # At once: this start may fail and end the driver before the action thread runs.
            confirm_release()
            return


def restore_at_exit():
    """The finger may be on the dial, and the action thread may not get to it any more."""
    if state.touchpad_before is not None:
        release()
        confirm_release()
