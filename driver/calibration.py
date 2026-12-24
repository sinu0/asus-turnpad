"""Guided calibration: whole touch frames for dial_gesture.CalibrationSession."""

import logging
from time import monotonic as time

from config.identity import SLUG
from dial_gesture import CalibrationSession
from driver import pointer_hold
from driver.state import state

log = logging.getLogger(SLUG)


def emit_calibration_state(point=None):
    if state.calibration is None or not state.dbus_service:
        return
    progress = state.calibration.state()
    progress["layout"] = state.model or ""
    progress["touchpad_max_x"] = int(state.max_x)
    progress["touchpad_max_y"] = int(state.max_y)
    if point is not None:
        progress["point"] = [int(point[0]), int(point[1])]
    state.calibration_last_emit = time()
    try:
        state.dbus_service.emit_calibration_progress(progress)
    except Exception:
        log.exception("Failed to emit calibration progress")


def start_calibration():
    """Collect raw touches instead of dial gestures until both circles are traced."""
    state.calibration = CalibrationSession(time())
    # Keep the pointer still while the user traces the printed circles.
    pointer_hold.hold()
    log.info("Guided calibration started")
    emit_calibration_state()


def stop_calibration(cancelled=False):
    if state.calibration is None:
        return
    if cancelled:
        state.calibration.cancelled = True
        state.calibration.message = "Calibration cancelled"
    emit_calibration_state()
    log.info("Guided calibration %s", "cancelled" if cancelled else "finished: %s" % state.calibration.result())
    state.calibration = None
    pointer_hold.release()


def calibration_expired():
    return state.calibration is not None and state.calibration.expired(time())


def end_expired_calibration():
    """The settings app that started it may be gone: the pointer must come back without a touch."""
    if calibration_expired():
        state.calibration.error = "Calibration timed out"
        stop_calibration(cancelled=True)


def calibration_frame(touch_x, touch_y, finger_down, prev_finger_down):
    """Feed one touch frame to the calibration session."""
    end_expired_calibration()
    if state.calibration is None:
        return
    if finger_down and touch_x is not None and touch_y is not None:
        if state.calibration.add_point(touch_x, touch_y) and time() - state.calibration_last_emit > 0.05:
            emit_calibration_state(point=(touch_x, touch_y))
    # Without a point it is the touch that was there when the calibration began.
    elif prev_finger_down and not finger_down and state.calibration.points:
        state.calibration.finish_stroke()
        if state.calibration.done:
            stop_calibration()
        else:
            emit_calibration_state()
