"""Input devices other than the touchpad: what they share, and the mouse."""

import logging
import os
from time import monotonic as time

from libevdev import Device, EV_KEY, EV_REL, device

from config.identity import SLUG
from dial_gesture import RotationTracker, slice_index
from keyboards import input_devices_text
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
    # The dial is on because of this device, and the mouse stays a mouse meanwhile.
    opened_dial = False

    def __init__(self, center):
        self.center = center
        self.next_search = 0
        self.reported_missing = False

    @property
    def handle(self):
        """The file object to select on; None while the device is not there."""
        return None

    @property
    def center_held(self):
        return False

    @property
    def connected(self):
        return self.handle is not None

    @property
    def handles(self):
        """Everything of the device to select on."""
        return [self.handle] if self.connected else []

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
        if state.mouse_key_device is not None:
            state.mouse_key_device.fd.close()
            state.mouse_key_device = None


def configured_mouse(key_code):
    """The MouseNodes of the configured mouse, None while it is not there."""
    try:
        return find_mouse(input_devices_text(), state.gui_config.mouse.device, key_code)
    except OSError:
        return None


def open_event_node(node):
    """The evdev device "/dev/input/<node>", read without blocking."""
    handle = open("/dev/input/" + node, "rb")
    try:
        os.set_blocking(handle.fileno(), False)
        return Device(handle)
    except Exception:
        handle.close()
        raise


def open_mouse(nodes):
    """Open a mouse from configured_mouse(); False when that fails."""
    names = list(dict.fromkeys(node for node in nodes if node is not None))
    opened = []
    try:
        for node in names:
            opened.append(open_event_node(node))
    except Exception as error:
        reason = f"/dev/input/{node}: {error}"
        if reason != state.mouse_open_error:
            log.warning("Can not open the mouse %s", reason)
        state.mouse_open_error = reason
        for part in opened:
            part.fd.close()
        return False
    state.mouse_open_error = ""
    mouse = opened[0]
    with state.mouse_lock:
        state.mouse_file = mouse.fd
        state.mouse_device = mouse
        state.mouse_key_device = opened[1] if len(opened) > 1 else None
        state.mouse_grabbed = False
    log.info('Mouse dial: using "%s" (%s)', mouse.name, ", ".join(names))
    return True


def read_events(source):
    """What an evdev device sent, with the changes that got lost in an overflow."""
    events = []
    try:
        for event in source.events():
            events.append(event)
    except device.EventsDroppedException:
        log.debug("Mouse events dropped; resynchronising")
        events.extend(source.sync())
    return events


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
        # The MouseNodes without the toggle key that the last search found.
        self.keyless_mouse = None
        # Keys and buttons the mouse holds down now.
        self.pressed = set()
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
    def handles(self):
        key_device = state.mouse_key_device
        return super().handles + ([key_device.fd] if key_device is not None else [])

    @property
    def center_held(self):
        return self.mouse.center_held

    @property
    def drives(self):
        """Whether the mouse acts as the dial: while it is on, but not when the
        SpaceMouse opened it (one hand on each: the pointer is still needed)."""
        return bool(state.dialpad) and not any(source.opened_dial for source in state.input_sources)

    def search(self, now):
        if now < self.next_search:
            return
        self.next_search = now + MOUSE_RETRY_SECONDS
        found = configured_mouse(self.toggle_key.value)
        if found is not None and found.key is None and found != self.keyless_mouse:
            # Just plugged in, perhaps: the part with the key may appear a moment later.
            self.keyless_mouse = found
            return
        self.keyless_mouse = None
        if found is not None and open_mouse(found):
            self.reported_missing = False
            if found.key is None:
                log.warning("The mouse does not send %s: switch the dial with a keyboard shortcut", self.toggle_key.name)
            self.mouse.set_active(self.drives)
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
            self.mouse.set_active(self.drives)
        elif action.kind == "rotate":
            dial.rotate_dial(action.direction)
        elif action.kind == "back":
            dial.go_back()

    def read(self, readable):
        """The new events: all of the mouse, only the toggle key of its keyboard part."""
        events = read_events(state.mouse_device) if self.handle in readable else []
        key_device = state.mouse_key_device
        if key_device is not None and key_device.fd in readable:
            events += [event for event in read_events(key_device) if event.matches(self.toggle_key)]
        return events

    def process(self, readable, now):
        mouse = self.mouse
        mouse.hold_time = state.center_hold_time
        # The dial can also be switched over D-Bus or by the inactivity timer.
        mouse.set_active(self.drives)

        moved_x = moved_y = 0
        for event in self.read(readable):
            state.last_event_time = now
            if event.matches(EV_KEY) and event.value:
                self.pressed.add(event.code)
            else:
                self.pressed.discard(event.code)
            if event.matches(self.toggle_key):
                actions = mouse.toggle_key(event.value)
            elif event.matches(EV_REL.REL_WHEEL):
                # REL_WHEEL_HI_RES is ignored: one notch, one step.
                actions = mouse.wheel(event.value)
            elif event.matches(EV_KEY.BTN_MIDDLE):
                actions = mouse.middle(event.value, now)
            elif event.matches(EV_KEY.BTN_LEFT):
                actions = mouse.left(event.value, now)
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
                mouse.set_active(self.drives)

        for action in mouse.tick(now):
            self.handle_action(action)

        if self.motion and self.drives and (moved_x or moved_y):
            self.pointer.move(moved_x, moved_y)
            self.follow_motion()

    def sync(self, dial_on):
        # Only with every key and button up: what the desktop saw go down (the
        # toggle key, a drag) it must see go up, and the other way round.
        owns = dial_on and self.drives
        if owns != state.mouse_grabbed and not self.pressed:
            set_mouse_grab(owns)

    def lost(self, error):
        log.warning("Lost the mouse (%s); looking for it again", error)
        close_mouse()
        self.mouse.set_active(False)
        self.pressed.clear()
        self.center.reset()
        self.next_search = time() + MOUSE_RETRY_SECONDS

    def close(self):
        close_mouse()
