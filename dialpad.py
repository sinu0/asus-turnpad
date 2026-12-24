#!/usr/bin/env python3
"""The driver: ``dialpad.py [layout] [config dir]``. This file starts and stops
it, the package driver/ does the work."""

import glob
import importlib
import logging
import os
import signal
import sys
import threading

import layout_detect
from backlight import KeyboardBacklight
from config.identity import SLUG
from desktop.active_window import ActiveWindow, Context as ActiveWindowContext
from dir_watch import DirectoryWatcher
from spacenav_client import RestoreFile
from driver import (
    config_file,
    config_sync,
    dial,
    hardware,
    keymap,
    loops,
    publish,
    remote,
    sources,
    spacemouse,
    virtual_device,
    window,
    worker,
)
from driver.state import state

log = logging.getLogger(SLUG)


def stderr_is_journal():
    """systemd names the stream; a terminal can inherit the name of another program's, so compare."""
    try:
        entry = os.fstat(2)
    except OSError:
        return False
    return os.environ.get('JOURNAL_STREAM') == f'{entry.st_dev}:{entry.st_ino}'


def setup_logging():
    """To stderr and, with python-systemd, to the journal; as a service only once to the journal."""
    level = os.environ.get('LOG', 'INFO')
    try:
        from systemd.journal import JournalHandler
        journal = JournalHandler()
    except Exception:
        journal = None
    if journal and stderr_is_journal():
        logging.getLogger().setLevel(level)
    else:
        logging.basicConfig(
            format='%(asctime)s %(levelname)s %(message)s',
            level=level
        )
    if journal:
        logging.getLogger().addHandler(journal)


def newest_xauth_file(pattern='/tmp/xauth_*'):
    """The newest of these files that belongs to the user (anyone can put one into /tmp), or None."""
    own = []
    for path in glob.glob(pattern):
        try:
            entry = os.lstat(path)
        except OSError:
            continue
        if entry.st_uid == os.getuid():
            own.append((entry.st_mtime, path))
    return max(own)[1] if own else None


def load_layout(model):
    """Load the DialPad's layout; packages start the driver without knowing the laptop."""
    if model in (None, "", layout_detect.AUTO):
        model = layout_detect.detect_layout(os.path.join(os.path.dirname(os.path.abspath(__file__)), "layouts"))
        log.info("Layout detected for this laptop: %s", model)
    try:
        model_layout = importlib.import_module('layouts.' + model)
    except Exception:
        layouts_dir = "layouts"
        available_layouts = [os.path.splitext(f)[0] for f in os.listdir(layouts_dir) if f.endswith(".py")]

        log.error(
            f"DialPad layout *.py from dir '{layouts_dir}' is required as first argument. "
            f"Re-run install script or add missing first argument. "
            f"Available layouts: {', '.join(available_layouts)}"
        )
        sys.exit(1)

    state.model = model
    for name in ("circle_diameter", "center_button_diameter", "circle_center_x", "circle_center_y",
                 "top_right_icon_width", "top_right_icon_height"):
        setattr(state, name, getattr(model_layout, name, 0))
    state.app_shortcuts = state.legacy_app_shortcuts = getattr(model_layout, "app_shortcuts", {})


def start_thread(target, name=None):
    threading.Thread(target=target, name=name, daemon=True).start()


def prepare():
    """Find the session, the configuration and the devices; ends the driver without them."""
    xauth_file = newest_xauth_file()
    if xauth_file:
        os.environ['XAUTHORITY'] = xauth_file
        log.info("X11 has xauth file in /tmp folder with filename changed each boot, currently {}".format(os.environ['XAUTHORITY']))

    state.xdg_session_type = os.environ.get('XDG_SESSION_TYPE')
    if not state.xdg_session_type:
        log.error("XDG session type is not set. Exiting.")
        sys.exit(1)
    keymap.connect_display()

    load_layout(sys.argv[1] if len(sys.argv) > 1 else None)
    # Without a config dir -> to ./ because the config watcher needs a folder (nor nothing = "")
    state.config_file_dir = os.path.join((sys.argv[2] if len(sys.argv) > 2 else "") or "./", "")
    os.makedirs(state.config_file_dir, exist_ok=True)
    state.config_file_path = state.config_file_dir + config_file.CONFIG_FILE_NAME
    config_sync.load_gui_shortcuts()

    hardware.find_touchpad(hardware.choose_modes())
    hardware.open_touchpad_bus()
    hardware.open_touchpad()
    if state.emulation:
        hardware.apply_emulated_geometry()
    state.touchpad_off_file = RestoreFile(hardware.TOUCHPAD_OFF_FILE)
    if hardware.QDBUS is None:
        state.qdbus_failure_count = hardware.qdbus_max_failure_count

    # Desktop-specific lookups of the focused window live in desktop/active_window.py.
    state.active_window = ActiveWindow(ActiveWindowContext(
        session_type=state.xdg_session_type,
        x11_display=lambda: state.display,
        qdbus=hardware.QDBUS,
    ))


def run():
    """Start everything and stay in an input loop until the driver is stopped."""
    publish.init_socket()

    # A SpaceMouse run that was killed may have left spacenavd muted: undo it
    # now, whether or not SpaceMouse mode is on any more.
    spacemouse.restore_spacenav_at_start()

    # D-Bus startup runs independently so an unavailable session bus cannot delay the driver.
    remote.init_dbus()
    remote.start_app_link()
    remote.follow_login_session()

    # The keyboard brightness key also dims or brightens the DialPad light;
    # changes arrive in the D-Bus service's main loop.
    state.keyboard_backlight = KeyboardBacklight(on_change=lambda _level: worker.enqueue_action(hardware.apply_backlight))
    if state.dialpad:
        worker.enqueue_action(hardware.apply_backlight)

    keymap.initialize_virtual_device()

    # Before the keymap listeners start: they end the driver with it.
    signal.signal(signal.SIGUSR1, stop_on_keymap_loss)

    if state.xdg_session_type == "wayland" and state.display_wayland and keymap.PYWAYLAND_AVAILABLE:
        start_thread(keymap.load_keymap_listener_wayland)
    elif state.xdg_session_type != "x11":
        keymap.load_keymap_from_rule_names()
        if keymap.PYWAYLAND_AVAILABLE:
            start_thread(keymap.wait_for_wayland)

    if state.xdg_session_type == "x11" and state.display and keymap.X11_LIBS_AVAILABLE:

        # when is the driver starting event is not received
        keymap.load_evdev_keys_for_x11()

        start_thread(keymap.load_keymap_listener_x11)

    keymap.wait_for_keymap()

    hardware.restore_touchpad_at_start()
    # A stopped service must not leave the touchpad switched off or the mouse grabbed.
    signal.signal(signal.SIGTERM, stop_on_sigterm)

    if state.emulation or state.touchpad_free:
        # The emulated dial takes the whole touchpad and the mouse dial the
        # mouse: never start with it on.
        with state.config_lock:
            config_file.read_config_file()
            config_file.config_set(config_file.CONFIG_ENABLED, False, already_has_lock=True)

    # Load config values
    config_sync.load_all_config_values()
    config_sync.apply_gui_settings()
    with state.config_lock:
        config_file.config_save()

    # check changes in config values; the save above happened before the
    # watch exists, so it is not read back
    state.config_watcher = DirectoryWatcher(
        os.path.abspath(state.config_file_dir), config_sync.check_config_values_changes, config_file.config_dir_event)
    try:
        state.config_watcher.start()
    except Exception:
        log.exception("Cannot watch the config dir %s; changes apply after a restart", state.config_file_dir)
        state.config_watcher = None

    start_thread(keymap.listen_keyboard_events)
    start_thread(keymap.check_gnome_layout)

    desktop_by_pyatspi = window.connect_pyatspi()

    # The default menu is there at once; the first answer may take a while.
    window.window_was_changed(None)

    start_thread(window.check_window)
    if desktop_by_pyatspi:
        start_thread(window.check_window_pyatspi)
    start_thread(worker.action_worker, name="dialpad-actions")

    # The knob, touchpad, mouse or SpaceMouse listener runs on the main thread;
    # with a knob the touchpad's listener goes on beside it.
    if state.physical_dial_path and not state.touchpad_free:
        start_thread(loops.listen_physical_dial_events, name="dialpad-knob")

    if state.mouse_mode or state.spacemouse_mode:
        loops.listen_input_sources()
    elif state.touchpad_free:
        loops.listen_physical_dial_events()
    else:
        loops.listen_touchpad_events()


def stop_on_sigterm(_signal, _frame):
    """Leave the input loop, so cleanup() switches the dial off and the touchpad on."""
    state.stopping = True
    sys.exit(0)


def stop_on_keymap_loss(_signal, _frame):
    """SIGUSR1: a keymap listener lost the display. Leave through cleanup() as a
    failure, so systemd starts the driver again."""
    sys.exit(1)


def cleanup():
    # The session's end can lose the display and stop the service at once: neither
    # signal may break off the clean up.
    for number in (signal.SIGTERM, signal.SIGUSR1):
        signal.signal(number, lambda *_: None)

    log.info("Clean up started")

    # Never leave a held Ctrl behind (Ctrl + wheel zoom).
    try:
        virtual_device.release_scroll_modifiers()
    except Exception:
        log.exception("Failed to release scroll modifiers")

    # try deactivate first
    try:
        if state.dialpad:

            state.dialpad = False
            # A dial that was on when the service stopped is on again after a restart.
            dial.deactivate_dialpad(stay_enabled=state.stopping)
            log.info("DialPad deactivated")

        # The finger may be on the dial, and the action thread may not get to it
        # before the driver exits.
        if state.touchpad_switched_off:
            hardware.set_touchpad_prop_send_events(1)

        # then clean up
        state.stop_threads=True
        try:
            state.action_queue.put_nowait(None)
        except Exception:
            pass

        if state.fd_t is not None:
            state.fd_t.close()
        window.stop_kwin_script()
        remote.stop_app_link()
        for source in state.input_sources:
            try:
                source.close()
            except Exception:
                log.exception("Failed to close the %s", source.name)
        sources.close_mouse()

        if state.display_wayland:
            state.display_wayland.disconnect()

        if state.display:
            try:
                state.display.close()
            # because may be already closed (e.g. closed connection by server in load_keymap_listener_x11)
            except Exception:
                pass

        try:
            if state.xkb_conn is not None:
                state.xkb_conn.disconnect()
        except Exception:
            pass

        if state.config_watcher:
            state.config_watcher.close()
            log.info("check_config_values_changes: watching config file ended")

        if state.sock:
            state.sock.close()

        if os.path.exists(publish.SOCKET_PATH):
            os.unlink(publish.SOCKET_PATH)

        log.info("Clean up finished")
    except Exception:
        log.exception("Clean up error")
        pass
    finally:
        if state.dbus_service:
            try:
                state.dbus_service.stop()
            except Exception:
                log.exception("Failed to stop the DialPad D-Bus service")
            state.dbus_service = None


def main():
    setup_logging()
    prepare()
    try:
        run()
    except Exception:
        log.exception("Listening touchpad events unexpectedly failed")
    finally:
        cleanup()
        log.info("Exiting")
        sys.exit(0 if state.stopping else 1)


if __name__ == "__main__":
    main()
