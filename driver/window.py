"""The focused application: finding it, its profile and context, and the offer of a ready profile."""

import logging
import os
import sys
import threading
from time import monotonic, sleep

import launch
from config.identity import APP_ID, SLUG
from config.legacy_adapter import shortcuts_for_context
from desktop import kwin_script, notifications
from driver import actions, dial, profile, publish
from driver.state import state

PYATSPI_AVAILABLE = False
try:
    import pyatspi
    PYATSPI_AVAILABLE = True
except Exception:
    pass

log = logging.getLogger(SLUG)

GENERIC_DESKTOP_ID_WORDS = {"studio", "desktop", "app", "editor", "client", "player", "viewer"}
SUGGESTION_SECONDS = 20


def get_active_window():
    return state.active_window.query()


def profile_matches_window(profile_id, value):
    """Match a desktop id as well as the human app name supplied by AT-SPI."""
    if not value:
        return False
    profile_id = str(profile_id).lower()
    value = str(value).lower()
    stem = profile_id.removesuffix(".desktop")
    candidates = {profile_id, stem}
    # GNOME Shell gives ``org.darktable.darktable.desktop``, while
    # PyAT-SPI commonly supplies just ``Darktable``.  The final desktop-id
    # component is the stable bridge between the two forms.
    # A generic last component ("com.obsproject.Studio") would also match
    # unrelated apps such as LM Studio; the vendor part is used instead.
    if "." in stem:
        parts = stem.split(".")
        last_component = parts[-1]
        if last_component in GENERIC_DESKTOP_ID_WORDS and len(parts) >= 3:
            last_component = parts[-2]
        if len(last_component) >= 3 and last_component not in GENERIC_DESKTOP_ID_WORDS:
            candidates.add(last_component)
    return any(candidate and candidate in value for candidate in candidates)


def profile_exists_for_window(window_id):
    """Whether any profile of the configuration (an empty one too, which the shortcut
    sets leave out) is selected for this application."""
    if state.gui_config is None or not window_id:
        return False
    return any(
        profile.app_id and profile_matches_window(profile.app_id, window_id)
        for profile in state.gui_config.profiles
    )


def profile_for_window(window_id):
    """The key in app_shortcuts for this application: the profile with exactly its id,
    else the first one that matches part of it, "none" without either."""
    profile_ids = [profile_id for profile_id in list(state.app_shortcuts) if profile_id != "none"]
    exact = str(window_id).lower().removesuffix(".desktop")
    for profile_id in profile_ids:
        if profile_id.lower().removesuffix(".desktop") == exact:
            return profile_id
    return next((profile_id for profile_id in profile_ids if profile_matches_window(profile_id, window_id)), "none")


def polled_application(info):
    """The name of the application in a poll's answer (desktop.active_window.WindowInfo):
    its id, or the path of its program where only that selects a profile (a layout file
    names paths, and visual-studio-code.desktop calls its windows "code")."""
    if profile_for_window(info.app_id) == "none" and profile_for_window(info.binary) != "none":
        return info.binary
    return info.app_id or info.binary


def is_multifunction(app_config):

    standard_keys = {"center", "clockwise", "counterclockwise"}

    non_standard_keys = []
    non_standard_keys_icons = []

    for key, value in app_config.items():
        if key in standard_keys or str(key).startswith("_"):
            continue

        non_standard_keys.append(key)

        # Keep icons index-aligned with titles; segments without an icon
        # get an empty entry instead of shifting the following icons.
        icon = ""
        if isinstance(value, dict):
            icon = value.get("icon") or ""
            icons = value.get("icons")
            if icons and value.get("value"):
                try:
                    icon = icons[actions.get_current_value(value)]
                except (KeyError, IndexError, TypeError):
                    pass
        non_standard_keys_icons.append(icon)

    return bool(len(non_standard_keys)), non_standard_keys, non_standard_keys_icons


def select_profile_context(window_binary_local, shortcuts):
    """(context name, shortcuts) in force for the profile ``shortcuts``: its first
    context that matches the window's title (a pushed one, else the polled one) and
    the mode the linked application reports; the plain profile when none does."""
    if not isinstance(shortcuts, dict) or not shortcuts.get("_contexts"):
        return "", shortcuts
    window_title_now = state.pushed_window_title if state.pushed_window_title is not None else state.window_title
    link = state.app_link
    mode = link.context_for(window_binary_local).get("mode", "") if link is not None else ""
    return shortcuts_for_context(shortcuts, window_title_now, mode)


def window_was_changed(window_binary_local, force=False):
    # GNOME's fallback window query exposes a title but no application id.
    # Once the Shell extension has supplied an id over D-Bus, treating that
    # empty fallback as a new window would immediately replace an
    # application-specific profile (for example Darktable) with "none".
    if state.xdg_session_type == "wayland" and window_binary_local is None and state.window_binary is not None:
        return

    app_name_local = profile_for_window(window_binary_local)
    context_local, state.app_specific_shortcuts = select_profile_context(window_binary_local, state.app_shortcuts[app_name_local])
    multi_app_mode_local, multi_app_mode_titles_local, multi_app_mode_icons_local = is_multifunction(state.app_specific_shortcuts)

    update = False

    focus_changed = window_binary_local != state.window_binary
    if focus_changed:
        state.window_binary = window_binary_local
        update = True

    app_name_changed = app_name_local != state.app_name
    if app_name_changed:
        state.app_name = app_name_local
        update = True

    # A context of the same profile changes the buttons and what DriverState
    # says; the dial starts again only when its menu differs (checked below).
    if context_local != state.context_name:
        state.context_name = context_local
        log.info("Profile context: %s", context_local or "(none)")
        publish.publish_driver_state()

    if focus_changed and not force and app_name_local == "none" and window_binary_local:
        suggest_profile(window_binary_local)

    if multi_app_mode_local != state.multi_app_mode:
        state.multi_app_mode = multi_app_mode_local
        update = True

    padded_titles = profile.pad_to_minimum(multi_app_mode_titles_local, state.slices_minimum_count)
    if padded_titles != state.multi_app_mode_titles:
        state.multi_app_mode_titles = padded_titles
        update = True

    padded_icons = profile.pad_to_minimum(multi_app_mode_icons_local, state.slices_minimum_count)
    if padded_icons != state.multi_app_mode_icons:
        state.multi_app_mode_icons = padded_icons
        update = True

    if not update and not force:
        return

    # The window watcher starts before the touch-event loop creates its
    # gesture state, so treat that early state as "menu active".
    current_title = state.title
    selected = state.center_activated
    if state.multi_app_mode and app_name_changed is False and (not state.submenu or profile.is_group(state.submenu)):
        if state.submenu and not selected:
            # Configuration reload with a group's list open: keep it open.
            dial.show_submenu()
            return
        if selected and current_title in (profile.submenu_titles() if state.submenu else state.multi_app_mode_titles):
            # Configuration reload: keep the selected function, refresh its look.
            dial.send_function_details(current_title)
            return

    dial.show_initial_function_state()


def apply_polled_window(window_binary_local):
    """The poll's answer (check_window thread). It waits for the input loop like the
    pushes from D-Bus, so lifting the finger acts on the application it began in.
    Once those come, only they name it: two sources name the same window differently.
    A push without a title leaves that to the poll. False when it has to be given again."""
    with state.driver_state_lock:
        if state.focus_pushed:
            if state.pushed_window_title is None:
                state.pending_context_refresh = True
            return True
        # An answer without an application must not replace a change that waits.
        if not window_binary_local and state.pending_active_application is not None:
            return False
        state.pending_active_application = window_binary_local or ""
        return True


def check_window():
    handed_over = None
    while not state.stop_threads:
        info = get_active_window()
        window_binary_local = polled_application(info)
        if window_binary_local:
            state.focus_known = True
        # Where nothing here names the application, the one from AT-SPI stays.
        if state.focus_known or state.last_app is None:
            state.window_title = info.title
            answer = (window_binary_local, info.title)
            # The same answer again would only wake the input loop.
            if answer != handed_over and apply_polled_window(window_binary_local):
                handed_over = answer
        # A notice or a profile offer ends by time, without an event.
        publish.publish_driver_state()
        # Once the desktop pushes the window, at most its title is still read here.
        sleep(2 if state.focus_pushed else 0.5)


def _extract_app_info(acc):
    try:
        app = acc.getApplication()
        app_name = app.name if app else None
        title = acc.name
        return app_name, title
    except Exception:
        return None, None


def on_window_activated(event):
    """AT-SPI: the fallback where neither a push nor a desktop backend names the
    focused application."""
    if state.focus_known:
        return
    try:
        # only activation event
        if event.detail1 != 1:
            return

        acc = event.source
        app_name_local, state.window_title = _extract_app_info(acc)

        if not app_name_local:
            return

        # deduplication
        if app_name_local == state.last_app:
            return

        state.last_app = app_name_local

        with state.driver_state_lock:
            state.pending_active_application = app_name_local.strip().lower()
    except Exception:
        # The window may be gone already.
        log.debug("Accessibility event not read", exc_info=True)


def accessibility_bus_reachable(timeout_ms=500):
    """Whether the accessibility bus answers. pyatspi aborts the whole process
    (a GLib error, not an exception) when it cannot reach that bus, e.g. when
    at-spi-bus-launcher's bus is gone, so it is asked first: the address from
    AT_SPI_BUS_ADDRESS or org.a11y.Bus, then a connection to it."""
    try:
        from gi.repository import Gio, GLib

        address = os.environ.get("AT_SPI_BUS_ADDRESS", "")
        if not address:
            # Own connections: the shared session bus exits the process when it goes away.
            flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
            session_address = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
            session = Gio.DBusConnection.new_for_address_sync(session_address, flags, None, None)
            try:
                reply = session.call_sync(
                    "org.a11y.Bus", "/org/a11y/bus", "org.a11y.Bus", "GetAddress", None,
                    GLib.VariantType("(s)"), Gio.DBusCallFlags.NONE, timeout_ms, None,
                )
                address = reply.unpack()[0]
            finally:
                session.close_sync(None)
        flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
        Gio.DBusConnection.new_for_address_sync(address, flags, None, None).close_sync(None)
        return True
    except Exception as error:
        log.info("Accessibility bus not reachable, focused windows are found another way: %s", error)
        return False


def connect_pyatspi():
    """The accessible desktop, or None: only with one its events are followed."""
    try:
        if PYATSPI_AVAILABLE and accessibility_bus_reachable():
            return pyatspi.Registry.getDesktop(0)
    except Exception:
        pass
    return None


def check_window_pyatspi():
    pyatspi.Registry.registerEventListener(
        on_window_activated,
        "object:state-changed:active",
    )

    # Its default adds an idle callback to the loop of the D-Bus service that sleeps
    # 10 ms at a time; PyGObject lets the other threads run without it.
    pyatspi.Registry.start(gil=False)


def start_kwin_script():
    """Load the KWin script that reports the focused application (Plasma on
    Wayland only: on KDE X11 the x11 polling backend answers with the binary
    path, and a second source with desktop ids would fight it)."""
    if not kwin_script.is_kde() or state.xdg_session_type != "wayland" or state.kde_script_closed:
        return
    if kwin_script.script_path() is None:
        log.warning("No XDG_RUNTIME_DIR for the KWin script; the focused application is polled instead")
        return
    try:
        script = kwin_script.KWinScript(kwin_script.GioBus())
        script.load()
    except Exception as error:
        log.warning("Could not load the KWin script for the focused application (%s); polling instead", error)
        return
    state.kde_script = script
    if state.kde_script_closed:
        # The driver was stopped while the script was loading.
        stop_kwin_script()


def stop_kwin_script():
    state.kde_script_closed = True
    script, state.kde_script = state.kde_script, None
    if script is not None:
        try:
            script.unload()
        except Exception as error:
            log.debug("Could not unload the KWin script: %s", error)


def suggest_profile(window_id):
    """An application with a ready-made pack but no profile got the focus: offer
    the profile once per application (a notification with a button, and the
    DriverState "suggest" for the screens)."""
    if state.suggester is None or state.gui_config is None:
        return
    suggestion = state.suggester.consider(window_id, profile_exists_for_window(window_id))
    if suggestion is None:
        return
    log.info("Offering the ready profile %s for %s", suggestion.pack, suggestion.window_id)
    state.suggestion_shown = (suggestion.pack, monotonic() + SUGGESTION_SECONDS)
    threading.Thread(target=send_profile_offer, args=(suggestion,), name="dialpad-offer", daemon=True).start()


def send_profile_offer(suggestion):
    try:
        notifications.ActionNotifier().notify(
            "Ready profile for %s" % suggestion.pack,
            "Turnpad has a dial menu and buttons for %s. Create the profile?" % suggestion.pack,
            [("default", "Create profile"), ("create", "Create profile")],
            lambda _key: open_add_profile(suggestion),
            icon=APP_ID,
        )
    except Exception as error:
        log.info("No notification for the profile offer (%s)", error)
        state.suggester.unsent(suggestion)


def open_add_profile(suggestion):
    """The settings app, asked to add the profile (it starts the pack flow)."""
    program = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config_app", "main.py")
    argv = [sys.executable or "python3", program, "--add-profile=" + suggestion.app_id]
    threading.Thread(target=launch.run, args=(argv,), name="dialpad-settings", daemon=True).start()
