import copy
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import gi

gi.require_version("Adw", "1")
gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import Adw, Gio, GLib, Gtk

from config.identity import APP_ID, APP_NAME, DBUS_INTERFACE, DBUS_NAME, DBUS_PATH, DRIVER_SERVICE
from config.migrate import migrate_old_format
from config.schema import (
    CONFIG_FILE,
    ConfigError,
    DialPadConfig,
    Profile,
    load_config,
    save_config,
    set_config_aside,
)
from config.skins import load_skins
from config_app import hardware as hw
from config_app import screen_page as sp
from config_app.app_menu import add_actions
from config_app.commandline import parse as parse_command_line
from config_app.driver_watch import DriverWatch
from config_app.function_dialogs import FunctionDialogs
from config_app.how_to import show_how_to
from config_app.page_actions import ActionsPage
from config_app.page_behaviour import BehaviourPage
from config_app.page_calibration import CalibrationPage
from config_app.page_driver import DriverPage
from config_app.page_look import LookPage
from config_app.page_profiles import ProfilesPage
from config_app.page_screen import ScreenPage
from config_app.page_spacemouse import SpaceMousePage
from config_app.spacemouse_ui import SpaceMouseExtras
from config_app.stored_config import StoredConfig
from config_app.widgets import _load_proart_style
from config_app.window import MainWindow
from layout_detect import detect_layout

# Without a DialPad touchpad the driver kept failing until now; a unit past its
# start limit only starts again after reset-failed. A driver that dies at once
# still counts as started, so it is looked at a moment later. One process for all,
# so it also ends well when the window closes meanwhile.
RESTART_SCRIPT = """
systemctl --user reset-failed "$0"
systemctl --user restart "$0" && sleep 2 && exec systemctl --user is-active --quiet "$0"
"""

# The PX13 touchpad range; replaced by the driver's report when available.
DEFAULT_TOUCHPAD = (4010, 2443)


class Application(
    ActionsPage, FunctionDialogs, ProfilesPage, LookPage, BehaviourPage, CalibrationPage,
    SpaceMousePage, SpaceMouseExtras, ScreenPage, DriverPage, Adw.Application,
):
    # (name, title, icon, builder) of the pages in the sidebar's order.
    PAGES = (
        ("actions", "Dial Controls", "input-dialpad-symbolic", "_build_actions_page"),
        ("profiles", "Apps & Profiles", "applications-graphics-symbolic", "_build_profiles_page"),
        ("look", "Skins", "preferences-desktop-appearance-symbolic", "_build_look_page"),
        ("device", "Behaviour", "preferences-system-symbolic", "_build_behaviour_page"),
        ("calibration", "Calibration", "find-location-symbolic", "_build_calibration_page"),
        ("spacemouse", "SpaceMouse", "input-gaming-symbolic", "_build_spacemouse_page"),
        ("screen", "Screen", "video-display-symbolic", "_build_screen_page"),
        ("diagnostics", "Driver", "utilities-terminal-symbolic", "_build_diagnostics_page"),
    )

    def __init__(self):
        # HANDLES_COMMAND_LINE: a second launch (--add-profile from the driver's
        # notification) is forwarded to the window that is open.
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.config: DialPadConfig | None = None
        self._save_source = 0
        # A save that failed: the next one or closing the window tries again,
        # and restarts the driver when the change needed that.
        self._unsaved = False
        self._restart_due = False
        self._restart_source = 0
        # config.json as this window knows it, and the question about somebody else's change of it.
        self._stored = StoredConfig()
        self._change_question = None
        self._window = None
        # The dialog about a config.json that cannot be read, while it is open.
        self._config_problem = None
        self._view_stack = None
        self._profiles_box = None
        self._actions_box = None
        self._actions_heading = None
        self._actions_subtitle = None
        self._profile_dropdown = None
        self._profile_dropdown_handler = 0
        self._selected_profile: Profile | None = None
        self._preview_title = None
        self._dial_preview = None
        self._skins = {}
        self._skin_gallery = None
        self._skin_cards = {}
        self._style_rows = {}
        self._color_scheme = None
        self._driver_watch = None
        self._diagnostics_rows = {}
        self._dial_state_row = None
        self._session_bus = None
        self._calibration_preview = None
        self._touchpad_size = DEFAULT_TOUCHPAD
        self._geometry_rows = {}
        self._calibration_row = None
        self._calibration_start = None
        self._calibration_cancel = None
        self._calibration_points = []
        self._calibration_signal = 0
        self._calibration_keep = None
        self._calibration_revert = None
        # Geometry before a guided measurement, kept until the user keeps or
        # reverts the result: (TouchGeometry, device_name).
        self._calibration_backup = None
        # SpaceMouse page: the profile whose buttons are edited (None = all
        # applications), its widgets and the "press a button" listener.
        self._sm_scope: Profile | None = None
        self._sm_group = None
        self._sm_scope_row = None
        self._sm_scope_handler = 0
        self._sm_rows = {}
        self._sm_identify_row = None
        self._sm_probe = None
        self._sm_extra_buttons = set()
        self._sm_keys_box = None
        self._sm_device = ""
        self._sm_status_row = None
        self._init_spacemouse_extras()
        # Screen page: the profile edited (None = all applications), the
        # SpaceMouse screens found, the preview and the containers that are
        # filled again when something they show changes.
        self._screen_scope: Profile | None = None
        self._screen_scope_row = None
        self._screen_scope_handler = 0
        self._screen_present = []
        self._screen_page = None
        self._screen_status_rows = {}
        self._screen_look_box = None
        self._screen_pages_box = None
        self._screen_app_box = None
        self._screen_page_buttons = {}
        self._screen_preview = None
        self._screen_preview_frame = None
        self._screen_preview_note = None
        self._screen_preview_title = None
        self._screen_preview_page = "keys"
        self._screen_preview_source = 0
        self._screen_monitor = None
        self._screen_reload_source = 0
        # Fields of config.screen changed here and not saved yet (see screen_page.ScreenSync).
        self._screen_sync = sp.ScreenSync()
        # The pages (a stable Adw.Bin per page, so a page can be built again
        # after the configuration was replaced) and which of them fit the hardware.
        self._page_bins = {}
        self._view_pages = {}
        self._found = hw.Detected()
        self._driver_status = None
        self._app_settings = dict(hw.APP_SETTINGS_DEFAULTS)
        self._mouse_picker = None
        self._openers_group = None
        self._setup_assistant = None

    # --- lifecycle --------------------------------------------------------

    def do_activate(self):
        if self._window is not None:
            self._window.present()
            return

        if self._config_problem is not None:
            return
        first_start = not CONFIG_FILE.exists()
        if not first_start:
            try:
                self.config = load_config()
            except (OSError, ValueError) as error:
                self._show_config_problem(error)
                return
        else:
            self.config = migrate_old_format(layout_name=self._detect_layout(), config_dir=CONFIG_FILE.parent)
        self._stored.remember()
        self._selected_profile = self._default_profile()
        self._skins = load_skins()
        self._watch_system_style()

        _load_proart_style()
        self._app_settings = hw.load_app_settings()
        self._found = hw.detect()
        self._build_pages()
        self._driver_watch = DriverWatch(self._restart_driver, self._refresh_diagnostics)
        self._window = MainWindow(self, self._view_stack, self._driver_watch.banner)
        add_actions(self, lambda: show_how_to(self._window, self.config, self._found))
        self._window.connect("notify::is-active", self._on_window_active)
        self._refresh_all()
        if first_start:
            # Now that a home that cannot be written has a window to say so in.
            self._store_config()
        self._watch_config_file()
        self._window.present()
        self._watch_driver()
        self._refresh_diagnostics()
        if not self.config.setup_done:
            # First run: after the window is up.
            GLib.idle_add(lambda: self._show_setup_assistant() or GLib.SOURCE_REMOVE)

    def _build_pages(self):
        self._view_stack = Adw.ViewStack(hexpand=True)
        for name, page_title, icon_name, builder in self.PAGES:
            bin_ = Adw.Bin()
            bin_.set_child(getattr(self, builder)())
            page = self._view_stack.add_titled(bin_, name, page_title)
            page.set_icon_name(icon_name)
            self._page_bins[name] = bin_
            self._view_pages[name] = page
        self._screen_page = self._view_pages["screen"]
        self._update_page_visibility()
        self._view_stack.connect("notify::visible-child", self._on_visible_page_changed)

    def _watch_driver(self):
        self._driver_watch.start()

    def _show_config_problem(self, error):
        """Say why config.json cannot be read; the file stays as it is until the user chooses."""
        dialog = Adw.AlertDialog(
            heading="The settings cannot be read",
            body=f"{CONFIG_FILE}\n\n{error}\n\nCorrect the file and open {APP_NAME} again, or start with "
            "the default settings; the file is kept under another name then.",
        )
        dialog.add_response("close", "Close")
        dialog.add_response("defaults", "Start with defaults")
        dialog.set_default_response("close")
        dialog.set_close_response("close")
        self._config_problem = dialog
        # Without a window of its own yet the application would end.
        self.hold()

        def respond(_dialog, response):
            self._config_problem = None
            if response == "defaults":
                try:
                    backup = set_config_aside()
                except OSError as failure:
                    self._show_config_problem(failure)
                else:
                    self.activate()
                    self._toast(f"The previous settings are in {backup.name}")
            self.release()

        dialog.connect("response", respond)
        dialog.present(self._window)

    def do_command_line(self, command_line):
        """--add-profile APP_ID: open Apps & Profiles and add a profile for that application."""
        add_profile, error = parse_command_line(command_line.get_arguments()[1:])
        if error:
            command_line.printerr_literal(f"{error}\nUsage: main.py [--add-profile APP_ID]\n")
            return 2
        self.activate()
        if add_profile and self.config is not None:
            self._add_profile_for_app_id(add_profile)
        return 0

    def _detect_layout(self):
        """Return the layout the installed driver runs with (geometry differs per model)."""
        connection = self._get_session_bus()
        if connection is not None:
            try:
                reply = connection.call_sync(
                    DBUS_NAME, DBUS_PATH, DBUS_INTERFACE, "GetStatus", None,
                    GLib.VariantType.new("(a{sv})"), Gio.DBusCallFlags.NONE, 1500, None,
                )
                layout = reply.unpack()[0].get("layout")
                if layout:
                    return str(layout)
            except GLib.Error:
                pass
        # The service passes the layout as the first argument of dialpad.py.
        for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                args = cmdline.read_bytes().split(b"\0")
            except OSError:
                continue
            for index, arg in enumerate(args[:-1]):
                if arg.endswith(b"dialpad.py") and args[index + 1] not in (b"", b"auto"):
                    return args[index + 1].decode(errors="ignore")
        return detect_layout(PROJECT_ROOT / "layouts")

    def do_shutdown(self):
        self._stop_spacemouse_probe()
        if self._driver_watch is not None:
            self._driver_watch.stop()
        # Nobody can be asked any more: what was changed in this window is saved.
        self._stored.remember()
        for source in (self._screen_preview_source, self._screen_reload_source):
            if source:
                GLib.source_remove(source)
        self._screen_preview_source = self._screen_reload_source = 0
        if self._screen_monitor is not None:
            self._screen_monitor.cancel()
            self._screen_monitor = None
        if self._calibration_cancel is not None and self._calibration_cancel.get_visible():
            # The driver would go on measuring, with the pointer off.
            self._call_driver("CancelCalibration")
        # A measurement nobody kept is not accepted: the driver goes back too.
        if self._calibration_backup is not None and self.config is not None:
            geometry, self.config.device_name = self._calibration_backup
            self.config.geometry = copy.copy(geometry)
            self._calibration_backup = None
            self._schedule_save()
        if self._restart_source:
            # A setting waits for its delayed restart: save and restart now.
            GLib.source_remove(self._restart_source)
            self._restart_source = 0
            self._restart_driver()
        if self._save_source or self._unsaved:
            if self._save_source:
                GLib.source_remove(self._save_source)
            self._save_config()
        # Send the calls to the driver before the process ends.
        if self._session_bus is not None:
            try:
                self._session_bus.flush_sync(None)
            except GLib.Error:
                pass
        Adw.Application.do_shutdown(self)

    def _toast(self, text, *, undo=None):
        """Show ``text``; ``undo`` is called when the user takes the change back."""
        if self._window is not None:
            self._window.toast(text, undo)

    def _schedule_save(self):
        if self._save_source:
            GLib.source_remove(self._save_source)
        self._save_source = GLib.timeout_add(400, self._save_config)

    def _save_config(self):
        self._save_source = 0
        if self._restart_due:
            self._restart_driver()
        elif self.config is not None and self._store_config():
            self._call_driver("ReloadConfig", callback=self._on_reload_reply)
        return GLib.SOURCE_REMOVE

    def _store_config(self):
        """Write config.json now, instead of a save that waits; returns whether it was written."""
        if self._save_source:
            GLib.source_remove(self._save_source)
            self._save_source = 0
        if self._outside_change_waits():
            self._unsaved = True
            return False
        # The screen service may have saved its settings since this window read them.
        self._adopt_screen_from_disk()
        try:
            save_config(self.config)
        except OSError as error:
            self._unsaved = True
            self._toast(f"The settings could not be saved: {error.strerror or error}")
            return False
        self._stored.remember()
        self._unsaved = False
        self._screen_sync.clear()
        return True

    def _on_reload_reply(self, connection, result, *_user_data, success=None, unreachable=None):
        """Tell why when the driver refused the saved file (it keeps its settings)."""
        try:
            (accepted,) = connection.call_finish(result).unpack()
        except (GLib.Error, AttributeError):
            # No driver on the bus: it reads the file when it starts.
            if unreachable:
                self._toast(unreachable)
            return
        if accepted:
            if success:
                self._toast(success)
            self._refresh_diagnostics()
            return

        def refused(status_connection, status_result, *_args):
            try:
                status = status_connection.call_finish(status_result).unpack()[0]
                error = str(self._unpack_dbus_value(status.get("config_error")) or "")
            except (GLib.Error, AttributeError, IndexError):
                error = ""
            self._toast(f"The driver kept its previous settings: {error}" if error
                        else "The driver kept its previous settings")
            self._refresh_diagnostics()

        self._call_driver("GetStatus", "(a{sv})", refused)

    def _get_session_bus(self):
        if self._session_bus is not None:
            return self._session_bus
        try:
            self._session_bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error:
            return None
        return self._session_bus

    def _call_driver(self, method, reply="(b)", callback=None):
        connection = self._get_session_bus()
        if connection is None:
            if callback is not None:
                callback(None, None)
            return
        connection.call(
            DBUS_NAME,
            DBUS_PATH,
            DBUS_INTERFACE,
            method,
            None,
            GLib.VariantType.new(reply),
            Gio.DBusCallFlags.NONE,
            3000,
            None,
            callback,
        )

    def _changed(self, rebuild=True):
        """Persist the configuration and refresh what depends on it."""
        if rebuild:
            self._refresh_all()
        elif self._dial_preview is not None:
            self._dial_preview.queue_draw()
        self._schedule_save()

    def _set_config(self, section, attribute, value):
        target = getattr(self.config, section)
        if getattr(target, attribute) != value:
            setattr(target, attribute, value)
            if section == "geometry" and self._calibration_preview is not None:
                self._calibration_preview.queue_draw()
            self._schedule_save()

    def _spawn(self, argv, failed, finished=None):
        """Run a program without waiting; ``finished(ok)`` when it ends."""
        try:
            process = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            self._toast(failed)
            return

        def done(process, result):
            try:
                ok = process.wait_check_finish(result)
            except GLib.Error:
                ok = False
            if finished is not None:
                finished(ok)

        process.wait_check_async(None, done)

    def _restart_driver_soon(self):
        """Restart the driver for a setting it reads at start, once the changes stop."""
        if self._restart_source:
            GLib.source_remove(self._restart_source)

        def restart():
            self._restart_source = 0
            self._restart_driver()
            return GLib.SOURCE_REMOVE

        self._restart_source = GLib.timeout_add(900, restart)

    def _restart_driver(self):
        self._restart_due = not self._store_config()
        if self._restart_due:
            return
        failed = f"{DRIVER_SERVICE} did not start: the diagnostic report on the Driver page says more"

        def finished(ok):
            self._toast("Driver restarted" if ok else failed)
            self._refresh_diagnostics()

        self._spawn(["sh", "-c", RESTART_SCRIPT, DRIVER_SERVICE], failed, finished)

    def _reload_driver(self):
        if not self._store_config():
            return

        def done(connection, result):
            self._on_reload_reply(
                connection, result,
                success="The driver takes the configuration", unreachable="Driver is not reachable over D-Bus",
            )

        self._call_driver("ReloadConfig", callback=done)

    @staticmethod
    def _unpack_dbus_value(value):
        return value.unpack() if isinstance(value, GLib.Variant) else value

    # --- profile helpers ----------------------------------------------------

    def _default_profile(self):
        if self.config is None:
            return None
        for profile in self.config.profiles:
            if profile.app_id is None:
                return profile
        return self.config.profiles[0] if self.config.profiles else None

    def _current_profile(self):
        if self.config is None:
            return None
        # The object itself: a copy of a profile is equal to it.
        if any(profile is self._selected_profile for profile in self.config.profiles):
            return self._selected_profile
        self._selected_profile = self._default_profile()
        return self._selected_profile

    def _select_profile(self, profile, show=True):
        self._selected_profile = profile
        self._preview_title = None
        self._refresh_all()
        if show and self._view_stack is not None:
            self._view_stack.set_visible_child_name("actions")

    def _refresh_all(self):
        self._refresh_profiles_page()
        self._rebuild_actions_page()
        self._refresh_spacemouse_page()
        self._refresh_screen_page()

    def _on_visible_page_changed(self, stack, _param):
        name = stack.get_visible_child_name()
        if name != "spacemouse":
            self._stop_spacemouse_probe()
        if name == "actions":
            self._rebuild_actions_page()
        elif name == "device":
            # What it explains depends on the modes and the hardware.
            self._rebuild_page(name)
        elif name in ("diagnostics", "spacemouse"):
            self._refresh_diagnostics()
        elif name == "screen":
            self._adopt_screen_from_disk()
            self._refresh_screen_presence()
            self._refresh_screen_status()
            self._fill_screen_app()
            self._queue_screen_preview()

    def _scrolled_content(self, content, width=760):
        clamp = Adw.Clamp()
        clamp.set_maximum_size(width)
        clamp.set_child(content)
        # Sideways only in a window narrower than the page (half a small screen, large text).
        return Gtk.ScrolledWindow(child=clamp)

    @staticmethod
    def _page_box():
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        content.set_margin_top(18)
        content.set_margin_bottom(36)
        content.set_margin_start(12)
        content.set_margin_end(12)
        return content

    # Changes of other programs (the screen service saves quick settings) ----------------

    def _watch_config_file(self):
        try:
            self._screen_monitor = Gio.File.new_for_path(str(CONFIG_FILE)).monitor_file(Gio.FileMonitorFlags.NONE, None)
        except GLib.Error:
            self._screen_monitor = None
            return
        self._screen_monitor.connect("changed", self._on_config_file_changed)

    def _on_config_file_changed(self, _monitor, _file, _other, event):
        if event not in (
            Gio.FileMonitorEvent.CHANGES_DONE_HINT, Gio.FileMonitorEvent.CREATED,
            Gio.FileMonitorEvent.RENAMED, Gio.FileMonitorEvent.MOVED_IN,
        ):
            return
        if self._screen_reload_source:
            GLib.source_remove(self._screen_reload_source)
        self._screen_reload_source = GLib.timeout_add(400, self._on_config_file_settled)

    def _on_config_file_settled(self):
        self._screen_reload_source = 0
        self._adopt_outside_change()
        return GLib.SOURCE_REMOVE

    def _adopt_outside_change(self):
        """Take what another program saved. Fields of the ``screen`` section changed in this
        window and not saved yet stay as they are (they are written with the next save)."""
        try:
            changed = self._stored.outside_change()
        except ConfigError:
            changed = None  # somebody is still editing the file; the next save looks again
        if changed is None:
            self._adopt_screen_from_disk()
        elif not (self._save_source or self._unsaved or self._restart_source or self._calibration_backup
                  or self._window.get_visible_dialog()):
            # Nothing here waits to be saved and no editor holds the old settings.
            self._stored.remember()
            self._use_config(changed)
            self._toast("Another program changed the settings: they were read again")

    def _outside_change_waits(self):
        """Whether the file has changes of another program that a save would delete;
        the user is asked then."""
        try:
            changed = self._stored.outside_change()
        except ConfigError:
            try:
                backup = set_config_aside()
            except OSError:
                return False  # the save fails as well and says why
            self._toast(f"The settings file could not be read any more; it is kept as {backup.name}")
            return False
        if changed is not None and self._change_question is None:
            self._ask_about_change(changed)
        return changed is not None

    def _ask_about_change(self, changed):
        dialog = Adw.AlertDialog(
            heading="Another program changed the settings",
            body=f"{CONFIG_FILE}\n\nThe file was changed while this window had changes of its own. "
            "Only one of the two can be kept.",
        )
        dialog.add_response("file", "Use the file")
        dialog.add_response("window", "Keep my changes")
        # Closing it decides nothing: the next change asks again.
        dialog.set_close_response("later")
        self._change_question = dialog

        def respond(_dialog, response):
            self._change_question = None
            if response == "later":
                return
            self._stored.remember()
            if response == "window":
                self._save_config()
                return
            # Editors that are open hold the settings given up.
            while (editor := self._window.get_visible_dialog()) is not None:
                editor.force_close()
            self._unsaved = self._restart_due = False
            self._calibration_backup = None
            self._screen_sync.clear()
            self._use_config(changed)

        dialog.connect("response", respond)
        dialog.present(self._window)

    def _use_config(self, config):
        """Replace all settings of the window."""
        self.config = config
        self._rebuild_all_pages()

    def _adopt_screen_from_disk(self):
        """Read ``config.screen`` from the file again, keeping what this window changed.
        Returns whether the settings changed (the page is filled again then)."""
        if self.config is None:
            return False
        stored = sp.read_screen(CONFIG_FILE)
        if stored is None:
            return False
        adopted = self._screen_sync.adopt(self.config.screen, stored)
        if adopted is None:
            return False
        self.config.screen = adopted
        self._fill_screen_look()
        self._fill_screen_pages()
        self._fill_screen_app()
        self._queue_screen_preview()
        self._refresh_screen_presence()
        return True

    def _on_window_active(self, window, _param):
        if window.is_active():
            self._adopt_outside_change()

    def _update_page_visibility(self):
        """Show the pages that can do something with this computer's hardware
        (see hardware.page_visibility); the page being looked at stays."""
        if self.config is None or not self._view_pages:
            return
        shown = hw.page_visibility(
            self.config, self._found, self._driver_status, self._app_settings["show_all_pages"],
        )
        current = self._view_stack.get_visible_child_name() if self._view_stack is not None else None
        for name, show in shown.items():
            page = self._view_pages.get(name)
            if page is not None and page.get_visible() != show and (show or name != current):
                page.set_visible(show)
        self._refresh_screen_presence()

    # --- Pages built again ------------------------------------------------------------------

    def _rebuild_page(self, name):
        """Build a page again from the configuration: after something other than
        the page changed what its widgets show."""
        bin_ = self._page_bins.get(name)
        builder = next((entry[3] for entry in self.PAGES if entry[0] == name), None)
        if bin_ is None or builder is None:
            return
        if name == "spacemouse":
            self._stop_spacemouse_probe()
        bin_.set_child(getattr(self, builder)())

    def _rebuild_all_pages(self):
        """All pages, after ``self.config`` was replaced."""
        self._stop_spacemouse_probe()
        self._selected_profile = self._default_profile()
        self._sm_scope = None
        self._sm_layer = None
        self._screen_scope = None
        self._preview_title = None
        self._sm_extra_buttons = set()
        for entry in self.PAGES:
            self._rebuild_page(entry[0])
        self._refresh_all()
        self._refresh_diagnostics()
        self._update_page_visibility()


def main():
    app = Application()
    return app.run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
