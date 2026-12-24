"""What the driver tells others: the on-screen dial, GetStatus and DriverState."""

import json
import logging
import socket
from time import monotonic, time

from config.identity import SLUG, socket_path
from config.schema import MODIFIER_KEYS as SCHEMA_MODIFIER_KEYS
from driver import profile, virtual_device
from driver.state import state

log = logging.getLogger(SLUG)

SOCKET_PATH = socket_path()
# How long a notice counts for the DriverState.
APP_NOTICE_SECONDS = 6


def init_socket():
    try:
        state.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        # A window that hangs must not hold up the dial: its messages are dropped.
        state.sock.setblocking(False)
        log.info("DialPad socket initialized at %s", SOCKET_PATH)

    except Exception as e:
        log.error("Failed to initialize socket: %s", e)
        state.sock = None


def overlay_enabled():
    """Overlay state is wanted by the D-Bus overlay or the socket overlay.

    The GNOME extension listens on D-Bus, so it must not depend on the
    original driver's ``socket_enabled`` switch, which only concerns the
    Unix socket of the PySide overlay.
    """
    return state.dbus_service is not None or bool(state.socket_enabled)


def send_to_socket(payload: dict):
    if state.dbus_service:
        try:
            state.dbus_service.emit_overlay_state(payload)
        except Exception:
            log.exception("Failed to emit DialPad D-Bus overlay state")
        # Profile, dial, group and function changes all pass here.
        publish_driver_state()

    # Presentation details are D-Bus only; the legacy socket overlay does not
    # understand them.
    if not state.sock or not state.socket_enabled or set(payload) <= {"details"}:
        return
    payload = {key: value for key, value in payload.items() if key != "details"}

    msg = {
        "ts": time(),
        **payload
    }

    try:
        state.sock.sendto(
            (json.dumps(msg) + "\n").encode("utf-8"),
            SOCKET_PATH
        )
    except OSError:
        # The legacy window is not running, or its queue is full.
        pass


def send_details(**details):
    if overlay_enabled():
        send_to_socket({"details": details})


def show_pointer_enabled():
    overlay = getattr(state.gui_config, "overlay", None)
    return bool(getattr(overlay, "show_pointer", True)) and bool(overlay_enabled())


def get_dbus_status():
    with state.driver_state_lock:
        config_state = dict(state.config_status)
    return {
        "enabled": bool(state.dialpad),
        "application": state.app_name or "",
        "session_type": state.xdg_session_type or "",
        "layout": state.model or "",
        "selected_function": (
            state.title or ""
            if state.center_activated
            else ""
        ),
        "menu_active": bool(
            state.multi_app_mode and not state.center_activated
        ),
        "submenu": state.submenu or "",
        "profile": str(profile.profile_meta().get("name") or ""),
        "mode": "multi" if state.multi_app_mode else "single",
        "touchpad_max_x": int(state.max_x or 0),
        "touchpad_max_y": int(state.max_y or 0),
        "calibrating": state.calibration is not None,
        "emulation": bool(state.emulation),
        "mouse": bool(state.mouse_mode),
        "mouse_device": getattr(state.mouse_device, "name", "") or "",
        "spacemouse": any(source.name == "spacemouse" and source.connected for source in state.input_sources),
        "spacemouse_device": next(
            (source.device_name for source in state.input_sources if source.name == "spacemouse" and source.connected), ""
        ),
        "touchpad": state.touchpad_name or "",
        "config_revision": config_state["revision"],
        "config_error": config_state["error"],
        "config_pending": config_state["pending"],
    }


def driver_state():
    """What other programs (the SpaceMouse screen) follow, as the DriverState
    signal carries it. Read-only; callable from any thread. It takes no lock:
    publish_driver_state() is called with driver_state_lock held, and the
    D-Bus thread calls this for GetDriverState."""
    config_revision = state.config_status["revision"]
    held = [virtual_device.shortcut_key_name(key) for key in list(state.spacemouse_applied_keys)]
    modifiers = []
    for name, keys in SCHEMA_MODIFIER_KEYS.items():
        if keys[0] in held:
            modifiers.append(name)
            held.remove(keys[0])
    spacemouse_source = next((source for source in state.input_sources if source.name == "spacemouse" and source.connected), None)
    return {
        "profile": str(profile.profile_meta().get("name") or ""),
        "app": state.window_binary or "",
        "dial": bool(state.dialpad),
        "mode": "multi" if state.multi_app_mode else "single",
        "group": state.submenu or "",
        "function": (state.title or "") if state.center_activated else "",
        "modifiers": modifiers,
        "keys_held": held,
        "spacemouse": spacemouse_source is not None,
        "spacemouse_device": spacemouse_source.device_name if spacemouse_source is not None else "",
        "layer": spacemouse_source.layers.active if spacemouse_source is not None else "",
        "motion": dict(spacemouse_source.motion_shown) if spacemouse_source is not None else {
            "sensitivity": 1.0, "rotation": True, "translation": True,
        },
        "config_revision": config_revision,
        "app_link": state.app_link is not None and state.app_link.connected(state.window_binary),
        "app_context": state.app_link.context_for(state.window_binary) if state.app_link is not None else {},
        "context": state.context_name,
        "suggest": state.suggestion_shown[0] if monotonic() < state.suggestion_shown[1] else "",
        "notice": app_notice_state(),
    }


def app_notice_state():
    """The last notice while it counts ({id, text}), else {}."""
    if state.app_notice["text"] and monotonic() < state.app_notice["until"]:
        return {"id": state.app_notice["id"], "text": state.app_notice["text"]}
    return {}


def set_app_notice(text):
    """Tell the screens something that did not work (DriverState "notice")."""
    log.info("%s", text)
    state.app_notice = {"id": state.app_notice["id"] + 1, "text": str(text), "until": monotonic() + APP_NOTICE_SECONDS}
    publish_driver_state()


def publish_driver_state():
    """Tell the D-Bus service the current driver state; it sends the signal
    only when the state differs from the last one, so calling this often is cheap.
    Computing and handing over happen under one lock, so an older snapshot
    cannot arrive after a newer one."""
    if not state.dbus_service:
        return
    try:
        with state.driver_state_publish_lock:
            state.dbus_service.emit_driver_state(driver_state())
    except Exception:
        log.exception("Failed to publish the driver state")
