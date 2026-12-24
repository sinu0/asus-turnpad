"""Input devices other than the touchpad: what they share, and the mouse."""

import logging
import os
from time import monotonic as time

from libevdev import Device, EV_KEY, EV_REL, device

from config.identity import SLUG
from dial_gesture import RotationTracker, slice_index
from mouse_dial import MouseDial, MousePointer, find_mouse
from driver import dial, profile, publish
from driver.state import state

log = logging.getLogger(SLUG)

# Mouse dial: the mouse is looked for every MOUSE_RETRY_SECONDS (a wireless
# receiver may not be plugged in yet, or goes away).
MOUSE_RETRY_SECONDS = 2


class CenterGesture:
    """The centre button of an input source (the mouse's middle or left
    button, the SpaceMouse cap's push): a press counts when an entry is
    highlighted, like a finger on the centre."""

    def __init__(self):
        self.pressed = False
        # Called after a release with whether it opened a group's list.
        self.settled = []

    def press(self):
        if state.title:
            if publish.overlay_enabled():
                publish.send_to_socket({"input": "center", "value": 1, "title": state.title})
            self.pressed = True

    def hold(self):
        if self.pressed and state.multi_app_mode and (state.center_activated or state.submenu):
            dial.leave_function()

    def release(self, duration, hold_fired):
        if not self.pressed:
            return
        list_before = state.submenu
        dial.release_center(duration, hold_fired)
        if publish.overlay_enabled():
            publish.send_to_socket({"input": "center", "value": 0, "title": state.title})
        self.pressed = False
        dial.show_menu_after_gesture()
        opened_list = bool(state.submenu) and not list_before
        for listener in self.settled:
            listener(opened_list)

    def reset(self):
        self.pressed = False

    def apply(self, action):
        """Run a MouseDial centre action; False if it is not one."""
        if action.kind == "center_press":
            self.press()
        elif action.kind == "center_hold":
            self.hold()
        elif action.kind == "center_release":
            self.release(action.duration, action.hold_fired)
        else:
            return False
        return True


class InputSource:
    """One device that drives the dial from the main thread's select loop
    (listen_input_sources): it finds its device, reads it and looks for it
    again when it is gone."""

    name = ""
    # The file object to select on; None while the device is not there.
    handle = None
    center_held = False

    def __init__(self, center):
        self.center = center
        self.next_search = 0
        self.reported_missing = False

    @property
    def connected(self):
        return self.handle is not None

    def search(self, now):
        """Look for the device, at most every MOUSE_RETRY_SECONDS."""

    def process(self, readable, now):
        """Handle what the device sent (readable: the files select found ready)."""

    def sync(self, dial_on):
        """Follow the dial's state (grab the mouse, mute other clients)."""

    def context_changed(self):
        """The dial turned on or off, or a function or list was entered or left."""

    def lost(self, error):
        """The device went away."""

    def close(self):
        """Let the device go, as it was."""


def mouse_toggle_key():
    """The configured toggle key as an evdev code (KEY_F13 if it is unknown)."""
    name = state.gui_config.mouse.toggle_key if state.gui_config is not None else "KEY_F13"
    key = getattr(EV_KEY, name, None)
    if key is None or not isinstance(key, type(EV_KEY.KEY_F13)):
        log.error("Mouse dial: unknown toggle key %s, using KEY_F13", name)
        key = EV_KEY.KEY_F13
    return key


def set_mouse_grab(owns):
    """Keep the pointer, the clicks and the wheel from the desktop while the dial is on."""
    with state.mouse_lock:
        if state.mouse_device is None or owns == state.mouse_grabbed:
            return
        try:
            if owns:
                state.mouse_device.grab()
            else:
                state.mouse_device.ungrab()
        except Exception:
            log.warning("Could not %s the mouse", "grab" if owns else "release", exc_info=True)
        # Not tried again every poll; a mouse someone else grabbed stays theirs.
        state.mouse_grabbed = owns


def close_mouse():
    """Let the mouse go (ungrabbed) after the dial or the device is gone."""
    with state.mouse_lock:
        if state.mouse_device is not None and state.mouse_grabbed:
            try:
                state.mouse_device.ungrab()
            except Exception:
                pass
        state.mouse_grabbed = False
        state.mouse_device = None
        if state.mouse_file is not None:
            try:
                state.mouse_file.close()
            except Exception:
                pass
            state.mouse_file = None


def open_mouse(key_code):
    """Open the configured mouse if it is there; False when it is not."""
    try:
        with open("/proc/bus/input/devices", "r") as devices:
            node = find_mouse(devices.read(), state.gui_config.mouse.device, key_code)
    except OSError:
        return False
    if node is None:
        return False
    handle = None
    try:
        handle = open("/dev/input/" + node, "rb")
        os.set_blocking(handle.fileno(), False)
        opened = Device(handle)
    except Exception as error:
        log.warning("Can not open the mouse /dev/input/%s: %s", node, error)
        if handle is not None:
            handle.close()
        return False
    with state.mouse_lock:
        state.mouse_file = handle
        state.mouse_device = opened
        state.mouse_grabbed = False
    log.info('Mouse dial: using "%s" (%s)', opened.name, node)
    return True


class MouseSource(InputSource):
    """The mouse: the toggle key switches the dial, the wheel turns it, the
    middle and left buttons are the centre (left: select, middle: also hold to
    go back), the right button goes back, and with config mouse.motion the
    direction the mouse moves is the dial's angle (see MouseDial, MousePointer)."""

    name = "mouse"
    # Same rule as the touch loop: at most one finger dot update per step.
    POINTER_STEP_DEGREES = 1

    def __init__(self, center):
        super().__init__(center)
        settings = state.gui_config.mouse if state.gui_config is not None else None
        self.motion = bool(settings is not None and settings.motion)
        self.toggle_key = mouse_toggle_key()
        self.mouse = MouseDial(state.center_hold_time)
        self.pointer = MousePointer(settings.motion_radius if settings is not None else 300)
        self.rotation = RotationTracker(state.angle_hysteresis, 30)
        self.last_slice = None
        self.last_pointer_angle = None
        self.reported_missing = False
        log.info(
            "Mouse dial: toggle key %s, motion %s",
            self.toggle_key.name, "on" if self.motion else "off",
        )

    @property
    def handle(self):
        return state.mouse_file if state.mouse_device is not None else None

    @property
    def connected(self):
        return state.mouse_device is not None

    @property
    def center_held(self):
        return self.mouse.center_held

    def search(self, now):
        if now < self.next_search:
            return
        self.next_search = now + MOUSE_RETRY_SECONDS
        if open_mouse(self.toggle_key.value):
            self.reported_missing = False
            self.mouse.set_active(state.dialpad)
        elif not self.reported_missing:
            self.reported_missing = True
            log.warning(
                'No mouse with %s and a wheel found%s; looking again every %d s',
                self.toggle_key.name,
                f' named "{state.gui_config.mouse.device}"' if state.gui_config.mouse.device else "",
                MOUSE_RETRY_SECONDS,
            )

    def context_changed(self):
        """No heading yet (the hand has to travel again), no finger dot."""
        self.pointer.reset()
        self.rotation.reset()
        self.last_slice = None
        if self.last_pointer_angle is not None:
            self.last_pointer_angle = None
            publish.send_details(pointer=-1)

    def follow_motion(self):
        """The hand's heading as a finger's angle: the sector it points to, a
        list's highlight or the selected function's turning."""
        pointer, rotation = self.pointer, self.rotation
        if pointer.in_dead_zone:
            # Like a finger in the centre button.
            rotation.reset()
            if self.last_pointer_angle is not None:
                self.last_pointer_angle = None
                publish.send_details(pointer=-1)
            return
        angle = pointer.angle()
        rotation.hysteresis = state.angle_hysteresis
        if pointer.jumped:
            # The hand reversed: a new reference, not a turn that fires actions.
            # (In the menu a jump just picks the new sector.)
            rotation.reset()
        if publish.show_pointer_enabled() and (
            self.last_pointer_angle is None
            or abs((angle - self.last_pointer_angle + 180) % 360 - 180) >= self.POINTER_STEP_DEGREES
        ):
            self.last_pointer_angle = angle
            publish.send_details(pointer=round(angle, 1))
        if state.multi_app_mode and state.submenu and not state.center_activated:
            moved = rotation.update(angle, time(), max(2, dial.SUBMENU_STEP_DEGREES / profile.profile_float("sensitivity")))
            if moved is not None:
                dial.move_submenu_highlight(moved[0])
        elif state.multi_app_mode and not state.center_activated:
            slice_idx = slice_index(angle, max(len(state.multi_app_mode_titles or []), state.slices_minimum_count))
            if slice_idx != self.last_slice:
                self.last_slice = slice_idx
                dial.highlight_menu_slice(slice_idx)
        else:
            dial.turn_selected_function(rotation, angle)

    def handle_action(self, action):
        if self.center.apply(action):
            return
        if action.kind == "toggle":
            dial.toggle_top_right_icon(state.dialpad)
            self.mouse.set_active(state.dialpad)
        elif action.kind == "rotate":
            dial.rotate_dial(action.direction)
        elif action.kind == "back":
            dial.go_back()

    def process(self, readable, now):
        mouse = self.mouse
        mouse.hold_time = state.center_hold_time
        # The dial can also be switched over D-Bus or by the inactivity timer.
        mouse.set_active(state.dialpad)

        moved_x = moved_y = 0
        if self.handle in readable:
            events = []
            try:
                for event in state.mouse_device.events():
                    events.append(event)
            except device.EventsDroppedException:
                log.debug("Mouse events dropped; resynchronising")
                for _ in state.mouse_device.sync():
                    pass
            for event in events:
                state.last_event_time = time()
                if event.matches(self.toggle_key):
                    actions = mouse.toggle_key(event.value)
                elif event.matches(EV_REL.REL_WHEEL):
                    # REL_WHEEL_HI_RES is ignored: one notch, one step.
                    actions = mouse.wheel(event.value)
                elif event.matches(EV_KEY.BTN_MIDDLE):
                    actions = mouse.middle(event.value, time())
                elif event.matches(EV_KEY.BTN_LEFT):
                    actions = mouse.left(event.value, time())
                elif event.matches(EV_KEY.BTN_RIGHT):
                    actions = mouse.right(event.value)
                elif event.matches(EV_REL.REL_X):
                    moved_x += event.value
                    continue
                elif event.matches(EV_REL.REL_Y):
                    moved_y += event.value
                    continue
                else:
                    continue
                for action in actions:
                    self.handle_action(action)
                    mouse.set_active(state.dialpad)

        for action in mouse.tick(time()):
            self.handle_action(action)

        if self.motion and state.dialpad and (moved_x or moved_y):
            self.pointer.move(moved_x, moved_y)
            self.follow_motion()

    def sync(self, dial_on):
        # Grab after the toggle key is released: the desktop saw it go
        # down and must see it go up (and the other way round).
        if dial_on != state.mouse_grabbed and not self.mouse.toggle_down:
            set_mouse_grab(dial_on)

    def lost(self, error):
        log.warning("Lost the mouse (%s); looking for it again", error)
        close_mouse()
        self.mouse.set_active(False)
        self.mouse.toggle_down = False
        self.center.reset()
        self.next_search = time() + MOUSE_RETRY_SECONDS

    def close(self):
        close_mouse()
