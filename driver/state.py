"""What the driver knows and shares between its threads: one object, ``state``.

The input loop (loops.py) owns the dial: it opens menus, selects functions and
applies new configurations. Other threads leave what they want in the
``pending_*`` fields under ``driver_state_lock``; the loop picks it up between
gestures (updates.py). Nothing is opened or read here: main() in dialpad.py
fills in what belongs to this computer.
"""

import configparser
import queue
import threading
from typing import Any

from dial_gesture import DEFAULT_HYSTERESIS
from spacemouse_dial import MuteLease

ACTION_QUEUE_SIZE = 32


class State:
    def __init__(self):
        self._start()
        self._devices()
        self._configuration()
        self._dial()
        self._applications()
        self._requests()
        self._virtual_device()
        self._keymap()

    def _start(self):
        self.xdg_session_type = None
        # The DialPad's layout, named after the laptop model.
        self.model = None
        # The table does not list this laptop, so the layout above is the usual one.
        self.layout_guessed = False
        self.stop_threads = False
        # The service is being stopped (SIGTERM), the driver did not fail.
        self.stopping = False
        # Nobody of ours is at this session: it is locked, or another user's is in front.
        # The dial stays off then (desktop/login_session.py tells, on the D-Bus service's thread).
        self.session_away = False
        self.login_session = None
        # The legacy window's Unix socket and the D-Bus service.
        self.sock = None
        self.dbus_service = None
        # Orders the snapshots publish_driver_state() hands to the D-Bus service; nothing else is taken under it.
        self.driver_state_publish_lock = threading.Lock()
        # Actions (macros, shell commands, value queries) can take tens of
        # milliseconds. They run on one worker thread in order, so the touchpad
        # loop never stalls and the dial stays smooth.
        self.action_queue = queue.Queue(maxsize=ACTION_QUEUE_SIZE)

    def _devices(self):
        # Which input is the dial, decided once at the start (hardware.choose_modes()).
        self.mouse_mode = False
        self.emulation = False
        self.spacemouse_wanted = False
        self.spacemouse_mode = False
        self.physical_dial_path = None
        # No touchpad is read: the mouse, the SpaceMouse or the knob works alone.
        self.touchpad_free = False

        # The touchpad: number of its event node, name, I2C bus and address,
        # hidraw node (None: I2C is used), open file and libevdev device.
        self.touchpad = None
        self.touchpad_name = None
        self.device_id = None
        self.device_addr = None
        self.hidraw_path = None
        self.hidraw_worked = False
        self.fd_t = None
        self.d_t = None
        self.abs_x = self.abs_y = None
        self.min_x = self.max_x = self.min_y = self.max_y = 0
        # Brightness of the DialPad light (backlight.py); None keeps the firmware's.
        self.keyboard_backlight = None

        # Switching the touchpad's pointer off and on.
        self.touchpad_events_lock = threading.RLock()
        # The ways this desktop has (desktop/touchpad_events.py), in the order to try.
        self.touchpad_switches = []
        # When a way that failed is tried again.
        self.touchpad_switch_rests = {}
        self.touchpad_off = False
        # (way, setting before the driver switched it off), until the desktop has it back.
        self.touchpad_before = None
        self.touchpad_retry = None

        # The mouse dial's and SpaceMouse's sources (listen_input_sources), for GetStatus and cleanup().
        self.input_sources = []
        self.mouse_device = None
        self.mouse_file = None
        # The mouse's keyboard part, when the toggle key comes from there; never grabbed.
        self.mouse_key_device = None
        # Why the mouse could not be opened, logged once and not at every try.
        self.mouse_open_error = ""
        self.mouse_grabbed = False
        # The loop grabs, the action thread and cleanup() may release.
        self.mouse_lock = threading.Lock()
        # Control "mute:MS": another program (the SpacePilot screen's game) asks to silence the
        # other spacenavd clients for a while; the SpaceMouse source reads it every pass.
        self.spacemouse_mute = MuteLease()

    def _configuration(self):
        # The dialpad_dev file of the config dir.
        self.config_file_dir = ""
        self.config_file_path = None
        # Which version of it the driver last read or wrote (config_file.file_version()).
        self.config_file_seen = None
        self.config = configparser.ConfigParser()
        self.config_lock = threading.Lock()
        self.config_watcher = None
        # config.json (None without one) and the shortcuts made from it, else from the default functions.
        self.gui_config = None
        self.app_shortcuts = {}
        # The applied config.json (first characters of its SHA-256), why a newer one
        # was not applied, and whether one waits for the finger to lift (GetStatus).
        self.config_status = {"revision": "", "error": "", "pending": False}

        self.circle_diameter = 0
        self.center_button_diameter = 0
        self.circle_center_x = 0
        self.circle_center_y = 0
        self.top_right_icon_width = 0
        self.top_right_icon_height = 0
        self.emulation_corner = True
        # Touchpads whose axes differ in resolution: x distances times this.
        self.x_scale = 1.0

        self.angle_hysteresis = DEFAULT_HYSTERESIS
        self.center_hold_time = 0.5
        self.activation_time = 1.0
        self.default_treshold = 90
        self.slices_minimum_count = 4
        self.disable_due_inactivity_time = 120
        self.socket_enabled = False
        self.socket_send_progress_above_treshold = 120
        self.coactivator_keys = None

    def _dial(self):
        self.dialpad = False
        # time.monotonic() of the last use of the dial; 0 = never. A wall clock that is set
        # back would keep it on, and stop turning until it has caught up.
        self.last_event_time = 0
        # A finger, a button or the knob is in the middle of a gesture
        # (process_pending_driver_updates() was last called with gesture_idle False).
        self.gesture_running = False

        self.multi_app_mode = None
        self.multi_app_mode_titles = None
        self.multi_app_mode_icons = None
        # The selected function, and the highlighted one while the menu is open.
        self.title = None
        self.center_activated = False
        self.treshold = None
        # A group's list beside the dial: the group while its list is open or one of
        # its functions is selected, and the highlighted function of the list.
        self.submenu = None
        self.submenu_index = 0
        # Function last used per application, restored like the ASUS Dial does:
        # (group, function), group None for a function of the radial menu itself.
        self.last_function_by_app = {}

        # Guided calibration, run on the touch thread.
        self.calibration = None
        self.calibration_last_emit = 0

    def _applications(self):
        # Asks the desktop for the focused window (desktop/active_window.py).
        self.active_window = None
        self.window_binary = None
        self.window_title = None
        # The focused window's title as a push (SetActiveWindow) delivered it;
        # None = no push, the polled window_title counts.
        self.pushed_window_title = None
        # The Shell, KWin's script or a desktop backend named the focused application:
        # AT-SPI, which spells the names in its own way, is not asked any more.
        self.focus_known = False
        # The Shell or KWin's script pushes it: the polled one does not count.
        self.focus_pushed = False
        # The application AT-SPI named last.
        self.last_app = None

        # The application's profile, its shortcuts and the context in force ("" = the plain profile).
        self.app_name = None
        self.app_specific_shortcuts = {}
        self.context_name = ""

        # The app link server (app_link.py), None when it did not start.
        self.app_link = None
        # The last thing worth telling the user on a device screen: a command that could
        # not run. "until" is when it stops counting for the DriverState.
        self.app_notice: dict[str, Any] = {"id": 0, "text": "", "until": 0.0}
        # The once-per-application offer of a ready profile (app_suggest.py): the pack on offer and until when.
        self.suggester = None
        self.suggestion_shown = ("", 0.0)
        # KDE Plasma: a KWin script pushes the focused application (desktop/kwin_script.py).
        self.kde_script = None
        self.kde_script_closed = False

    def _requests(self):
        """What other threads want, under ``driver_state_lock``."""
        self.driver_state_lock = threading.RLock()
        # The focused application; "" when nothing names one.
        self.pending_active_application = None
        # Its window's title, applied together with it.
        self.pending_window_title = None
        self.pending_window_title_set = False
        # A configuration that ReloadConfig read and checked: (config, shortcuts,
        # revision) from read_gui_config().
        self.pending_config_reload = False
        self.pending_gui_config = None
        # A file in the config dir changed (the config watcher's thread noticed).
        self.pending_file_reload = False
        # The app link's context changed (its thread asks the input loop to look again).
        self.pending_context_refresh = False
        self.pending_calibration = None
        # Commands from other programs (the D-Bus method Control, e.g. the keys of a
        # SpaceMouse screen): parsed tuples (see dialpad_dbus.parse_control).
        self.pending_controls = []

    def _virtual_device(self):
        # The device's description, and the uinput device made from it.
        self.dev = None
        self.udev = None
        self.enabled_evdev_keys = []
        # Sends to the virtual device and its replacement (reset_udev_device) are
        # serialised, so a key's press and release always reach the same device.
        self.uinput_lock = threading.RLock()
        self.uinput_rebuild_lock = threading.Lock()

        # Keys held for scroll steps (Ctrl + wheel = zoom) stay pressed while the
        # dial keeps turning, like a hand holding Ctrl on a mouse. Releasing them
        # after every notch let applications that smooth scrolling (Firefox) see
        # part of the wheel motion without Ctrl, so they zoomed and scrolled.
        self.scroll_modifier_lock = threading.Lock()
        self.scroll_modifiers_held = []
        self.scroll_modifier_generation = 0

        # Keys that SpaceMouse modifier buttons hold; the scroll steps' own holding of
        # Ctrl must not let go of them.
        self.spacemouse_held_keys = set()
        # The keys the SpaceMouse buttons want down (written on the input thread), and
        # the ones the action thread has pressed on the virtual keyboard for them.
        self.spacemouse_key_lock = threading.Lock()
        self.spacemouse_target_keys = []
        self.spacemouse_applied_keys = []

    def _keymap(self):
        self.display = None
        self.display_var = None
        self.xkb_conn = None
        self.display_wayland = None
        self.display_wayland_var = None
        self.keyboard_state = None
        self.keymap_loaded = False
        # wl_seat -> its wl_keyboard, None while it has no keyboard.
        self.wayland_keyboards = {}
        # The keymap is compiled from layout names instead of read from the compositor.
        self.keymap_from_names = False
        # GNOME's input sources, as last seen on Wayland.
        self.gnome_sources = None
        # The layout the X server has, as GNOME's input sources name it.
        self.gnome_current_layout = None
        # Which layout of the Wayland keymap is in use, when GNOME or KWin told.
        self.layout_index = None
        self.keysym_name_associated_to_evdev_key_reflecting_current_layout = None
        # The keys that type a character in the layout in use (driver/characters.py).
        # Replaced, never changed: other threads read it.
        self.character_keys = {}

        # Followed on every keyboard, and the ones held now.
        self.modifiers = set()
        self.coactivator_modifiers = set()
        self.active_modifiers = frozenset()


state = State()
