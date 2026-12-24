"""What other programs ask of the driver: the D-Bus methods and the app link."""

import json
import logging
import threading
from time import monotonic as time, sleep

import app_suggest
from app_link import AppLink
from config.identity import SLUG
from config.schema import CONFIG_DIR
from desktop import kwin_script
from desktop.login_session import LoginSession
from dialpad_dbus import DialPadDBusService, parse_control
from driver import config_sync, publish, spacemouse, window
from driver.state import state

log = logging.getLogger(SLUG)

PENDING_CONTROLS_MAX = 32
# How often to ask whether the D-Bus service, which goes on trying by itself, runs by now.
DBUS_POLL_SECONDS = 2
# Longer application ids and window titles are cut: any program can send them.
WINDOW_TEXT_MAX = 300


def normalized_app(app_id):
    return str(app_id or "")[:WINDOW_TEXT_MAX].strip().lower()


def on_dbus_active_application(app_id):
    state.focus_known = state.focus_pushed = True
    normalized_app_id = normalized_app(app_id)
    with state.driver_state_lock:
        state.pending_active_application = normalized_app_id or None
        if normalized_app_id:
            # This caller knows no title: the polled one counts again.
            state.pending_window_title = None
            state.pending_window_title_set = True


def on_dbus_active_window(app_id, window_title_text):
    """SetActiveWindow: the focused application and the window's title (a KWin
    script that follows caption changes, the Shell extension)."""
    state.focus_known = state.focus_pushed = True
    normalized_app_id = normalized_app(app_id)
    with state.driver_state_lock:
        state.pending_active_application = normalized_app_id or None
        if normalized_app_id:
            state.pending_window_title = str(window_title_text or "")[:WINDOW_TEXT_MAX]
            state.pending_window_title_set = True


def on_dbus_app_commands(app):
    """GetAppCommands: the catalog of the linked application as JSON."""
    if state.app_link is None:
        return json.dumps({"app": str(app), "name": "", "version": "", "connected": False, "context": {}, "commands": []})
    return json.dumps(state.app_link.commands(str(app)))


def on_dbus_reload_config():
    """Read and check config.json now; the touch loop applies it between gestures.

    False when the file cannot be used: the driver keeps what it runs and
    GetStatus() says why in config_error.
    """
    try:
        prepared = config_sync.read_gui_config()
    except Exception as error:
        log.error("config.json not applied, keeping the running configuration: %s", error)
        with state.driver_state_lock:
            state.config_status["error"] = str(error)
        return False

    with state.driver_state_lock:
        state.pending_gui_config = prepared
        state.pending_config_reload = True
        state.config_status.update(error="", pending=True)
    return True


def on_dbus_start_calibration():
    # An emulated dial has no printed ring to trace, a mouse, SpaceMouse or knob no DialPad.
    if state.emulation or state.touchpad_free or state.physical_dial_path:
        return False
    with state.driver_state_lock:
        state.pending_calibration = "start"
    return True


def on_dbus_cancel_calibration():
    with state.driver_state_lock:
        state.pending_calibration = "cancel"
    return True


def queue_control(command):
    """Leave a parsed command (dialpad_dbus.parse_control) for the input loop."""
    with state.driver_state_lock:
        if len(state.pending_controls) >= PENDING_CONTROLS_MAX:
            del state.pending_controls[0]
        state.pending_controls.append(command)


def on_dbus_toggle():
    queue_control(("toggle", None))
    return True


def on_dbus_control(command):
    """Queue a dial command (D-Bus Control) for the input loop. True when it
    was understood, not when it changed anything; a command for a button that
    does nothing a command can do is not understood."""
    parsed = parse_control(command)
    if parsed is None:
        return False
    if parsed[0] == "button" and spacemouse.control_button_action(parsed[1], spacemouse.active_layer()) is None:
        return False
    if parsed[0] == "mute":
        # A lease, not a command for the input loop: it must not wait for a gesture.
        state.spacemouse_mute.grant(parsed[1], time())
        return True
    queue_control(parsed)
    return True


def on_session_change(away):
    """The session was locked or left, or its user is back."""
    state.session_away = away
    log.info("The session is locked or not in front: the dial stays off" if away else "The user is back at the session")
    if away:
        queue_control(("dial-off", None))


def follow_login_session():
    """Its changes arrive in the D-Bus service's main loop."""
    state.login_session = LoginSession(on_session_change)


def init_dbus():
    try:
        service = DialPadDBusService(
            on_active_application=on_dbus_active_application,
            on_reload_config=on_dbus_reload_config,
            on_start_calibration=on_dbus_start_calibration,
            status_provider=publish.get_dbus_status,
            on_cancel_calibration=on_dbus_cancel_calibration,
            on_toggle=on_dbus_toggle,
            on_control=on_dbus_control,
            driver_state_provider=publish.driver_state,
            on_active_window=on_dbus_active_window,
            on_app_commands=on_dbus_app_commands,
        )
    except Exception:
        log.exception("Failed to create the DialPad D-Bus service")
        return

    state.dbus_service = service

    def start_service():
        try:
            while not service.start():
                if state.stop_threads:
                    return
                sleep(DBUS_POLL_SECONDS)
        except Exception:
            log.exception("Failed to start the DialPad D-Bus service")
            return
        # The service owns its name now: KWin's script can report to it.
        if kwin_script.is_kde():
            kwin_script.watch_kwin(window.start_kwin_script)

    try:
        threading.Thread(
            target=start_service,
            name="dialpad-dbus-startup",
            daemon=True,
        ).start()
    except Exception:
        state.dbus_service = None
        log.exception("Failed to schedule DialPad D-Bus startup")


def on_app_link_change(kind):
    """The link server's thread: an application came, went or changed its mode.
    The profile contexts are looked at again by the input loop."""
    if kind in ("hello", "context", "gone"):
        with state.driver_state_lock:
            state.pending_context_refresh = True
    publish.publish_driver_state()


def on_app_link_result(app, command_id, ok, error):
    if ok:
        log.debug("%s ran %s", app, command_id)
    else:
        publish.set_app_notice("%s: %s failed%s" % (app, command_id, ": " + error if error else ""))


def start_app_link():
    if state.suggester is None:
        try:
            state.suggester = app_suggest.Suggester(CONFIG_DIR / "suggested.json")
        except Exception:
            log.exception("The profile offers are off")
    link = AppLink(on_change=on_app_link_change, on_result=on_app_link_result)
    if link.start():
        state.app_link = link


def stop_app_link():
    link, state.app_link = state.app_link, None
    if link is not None:
        link.stop()
