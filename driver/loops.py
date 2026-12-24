"""The input loops: touchpad, physical ASUS Dial, mouse and SpaceMouse."""

import logging
import math
import os
import select
from itertools import chain
from time import monotonic as time, sleep

from libevdev import EV_ABS, EV_SYN, InputEvent, device

import physical_dial
from config.identity import SLUG
from dial_gesture import RotationTracker, select_dial_touch, slice_index, touch_angle
from driver import calibration, dial, keymap, pointer_hold, profile, publish, sources, spacemouse, updates, worker
from driver.state import state

log = logging.getLogger(SLUG)

# The input loops wake this often without an event: for updates from D-Bus and the
# other threads, and for the hold of the mouse's middle button.
INPUT_POLL_SECONDS = 0.05
# A finger this far outside the ring (in its radius) chooses nothing in the menu;
# lifting it nearer to the edge still does.
LEAVE_RADIUS = 1.15


def update_touch_slots(slots, current_slot, event):
    """Apply one multi-touch event to ``slots``; return the current slot."""
    if event.matches(EV_ABS.ABS_MT_SLOT):
        return event.value
    if event.matches(EV_ABS.ABS_MT_TRACKING_ID):
        slot = slots.setdefault(current_slot, {})
        if slot.get('tracking_id') != event.value:
            # Another finger. The kernel sends only what differs from the last touch
            # in this slot, so position and tool stay: without them it would start later.
            slot['tracking_id'] = event.value
            slot.pop('claimed', None)
        return current_slot
    for code, key in (
        (EV_ABS.ABS_MT_POSITION_X, 'x'),
        (EV_ABS.ABS_MT_POSITION_Y, 'y'),
        (EV_ABS.ABS_MT_TOOL_TYPE, 'tool'),
    ):
        if event.matches(code):
            slots.setdefault(current_slot, {})[key] = event.value
            break
    return current_slot


def physical_dial_state():
    return "mode=%s submenu=%r function=%r title=%r enabled=%s" % (
        "multi" if state.multi_app_mode else "single", state.submenu,
        state.title if state.center_activated else None, state.title, bool(state.dialpad),
    )


def physical_dial_event(steps, gesture, down=False):
    """One knob report, on the action thread, so state changes keep their order."""
    state.last_event_time = time()
    # The touch loop does not apply them while a knob is the dial. A press acts
    # on the application it began in: they wait until it is handled.
    updates.process_pending_driver_updates(gesture_idle=gesture is None and not down)
    if not state.dialpad:
        # The knob is always there, as on Windows: using it switches the dial on.
        log.debug("dial-debug: knob used while the dial was off, switching it on")
        dial.activate_dialpad()
        if not state.dialpad:
            return
    if publish.overlay_enabled():
        publish.send_to_socket({"touching": True})
    log.debug("dial-debug: steps=%d gesture=%s before: %s", steps, gesture, physical_dial_state())
    if steps:
        for _ in range(abs(steps)):
            dial.rotate_dial("clockwise" if steps > 0 else "counterclockwise")
    if gesture == "tap":
        dial.release_center(0.0, False)
    elif gesture == "hold":
        dial.go_back()
    log.debug("dial-debug: after: %s", physical_dial_state())


def physical_dial_rested():
    if publish.overlay_enabled():
        publish.send_to_socket({"touching": False})
    log.debug("dial-debug: knob rests, overlay may hide")


def listen_physical_dial_events():
    """Read the knob's hidraw node; its gestures run on the action thread, and so
    do updates from D-Bus while it rests. A node that is gone is looked for again."""
    # The knob counts as touched until it rests this long.
    REST_SECONDS = 0.4
    RETRY_SECONDS = 2

    fd = None
    search_at = 0
    last_problem = None
    button = physical_dial.DialButton()
    last_activity = None
    try:
        while not state.stop_threads:
            data = None
            try:
                if fd is None and time() >= search_at:
                    search_at = time() + RETRY_SECONDS
                    path = physical_dial.find_hidraw()
                    if path:
                        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                        log.info("Listening to the ASUS Dial at %s", path)
                readable, _, _ = select.select([fd] if fd is not None else [], [], [], INPUT_POLL_SECONDS)
                if readable:
                    data = os.read(fd, 64)
                    last_problem = None
            except BlockingIOError:
                continue
            except OSError as error:
                if str(error) != last_problem:
                    last_problem = str(error)
                    log.error(
                        "Cannot read the ASUS Dial: %s; trying again every %d s. Without permission: "
                        "run asus-turnpad-setup or install.sh again (udev rule), then restart the computer", error, RETRY_SECONDS,
                    )
                if fd is not None:
                    os.close(fd)
                    fd = None
                button = physical_dial.DialButton()
                continue

            now = time()
            if data is not None:
                log.debug("dial-debug: report %s", data.hex(" "))
                parsed = physical_dial.parse_report(data)
                if parsed is None:
                    log.debug("dial-debug: not a %d-byte knob report, ignored", physical_dial.REPORT_SIZE)
                    continue
                steps, down = parsed
                gesture = button.update(down, now)
                last_activity = now
                worker.enqueue_action(lambda steps=steps, gesture=gesture, down=down: physical_dial_event(steps, gesture, down))
            if button.poll(now, state.center_hold_time):
                worker.enqueue_action(lambda: physical_dial_event(0, "hold", True))
            # Once the actions are done: the queue has room, and nothing after
            # this shows the dial again.
            if button.down_since is None and state.action_queue.empty():
                if last_activity is not None and now - last_activity >= REST_SECONDS:
                    last_activity = None
                    worker.enqueue_action(physical_dial_rested)
                if updates.driver_updates_pending():
                    worker.enqueue_action(updates.process_pending_driver_updates)
    finally:
        if fd is not None:
            os.close(fd)


def on_corner(x, y):
    """Is this point on the corner icon that switches the dial?"""
    # The emulated dial can do without the corner (a shortcut switches it);
    # it then owns the whole touchpad while on.
    return (
        (state.emulation_corner or not state.emulation) and not state.physical_dial_path
        and state.max_x - state.top_right_icon_width <= x <= state.max_x
        # min_y: other makes' touchpads may not start at 0.
        and state.min_y <= y <= state.min_y + state.top_right_icon_height
    )


def dial_claims(x, y):
    """May a touch that starts here be the finger the dial follows? Asked once per
    touch, so one that is down while the dial goes on stays with the pointer; only
    the corner's own touch goes on as the dial."""
    if state.calibration is not None:
        return True
    if on_corner(x, y):
        return True
    if state.physical_dial_path:
        return False
    if state.emulation:
        return bool(state.dialpad)
    return bool(state.dialpad) and math.hypot(x - state.circle_center_x, y - state.circle_center_y) <= state.circle_diameter / 2


def listen_touchpad_events():
    DEBOUNCE_MS = 30
    SETTLE_FRAMES = 3
    # The overlay moves its finger dot without repainting, so small steps
    # cost almost nothing; at most one update per touch frame is sent.
    POINTER_STEP_DEGREES = 1

    log.info("Listening to touchpad events...")

    # Frame buffer state. The dial follows one finger (by its tracking id),
    # so a palm or a second hand elsewhere on the pad neither takes over the
    # dial nor hides the moment that finger lifts.
    slots = {}
    current_slot = 0
    finger_down = False
    dial_touch_id = None
    # The calibration the touches on the pad belong to.
    calibrating = None

    # Gesture state
    touch_start_time = None
    within_top_right_icon = False
    icon_activated = False
    last_slice = None
    center_button_triggered = False
    tap_disabled = False
    touching_sent = False
    coactivator_blocked = False
    center_enter_time = 0
    center_hold_fired = False
    last_pointer_angle = None
    state.title = None
    state.center_activated = False
    state.treshold = None
    first_touch_outside = None
    # Emulation: a touch that starts on the corner only switches the dial.
    corner_touch = False
    settle_counter = 0
    prev_finger_down = False
    rotation = RotationTracker(state.angle_hysteresis, DEBOUNCE_MS)
    resynchronised = False

    while not state.stop_threads:
        try:
            # What others ask for (D-Bus, saved settings, the inactivity time) does not
            # wait for the next touch. After lost events libevdev may hold some itself,
            # which select() cannot know.
            if not resynchronised and not select.select([state.fd_t], [], [], INPUT_POLL_SECONDS)[0]:
                if not state.physical_dial_path and updates.driver_updates_pending():
                    updates.process_pending_driver_updates(gesture_idle=not prev_finger_down)
                continue
            # The fingers may have moved or lifted among the lost events: a frame for that.
            frame = [InputEvent(EV_SYN.SYN_REPORT, 0)] if resynchronised else []
            resynchronised = False

            for event in chain(frame, state.d_t.events()):

                state.last_event_time = time()

                if event.matches(EV_SYN.SYN_REPORT):
                    # With a knob its thread applies them, never two threads at once.
                    if not state.physical_dial_path:
                        updates.process_pending_driver_updates(gesture_idle=not prev_finger_down)
                    rotation.hysteresis = state.angle_hysteresis
                    circle_radius = state.circle_diameter / 2
                    center_button_radius = state.center_button_diameter / 2
                    switched = state.calibration is not calibrating
                    if switched:
                        # It started or ended: a finger still down belongs to neither side.
                        calibrating = state.calibration
                        for slot in slots.values():
                            if 'claimed' in slot:
                                slot['claimed'] = False
                    # Frame completed — process gesture logic once per frame
                    picked = select_dial_touch(slots, dial_touch_id, dial_claims)
                    if picked is not None and dial_touch_id is not None and picked[0] != dial_touch_id:
                        # The followed finger lifted while another one touched
                        # the dial: finish this touch first, start the next
                        # one on the following frame.
                        picked = None
                    # Lost without a lift, to a palm or a calibration: nothing is chosen.
                    # After a calibration's start the first frame of a still finger is its lift.
                    touch_lost = picked is None and dial_touch_id is not None and (switched or any(
                        slot.get('tracking_id') == dial_touch_id for slot in slots.values()))
                    if picked is None:
                        dial_touch_id = None
                        touch_x = None
                        touch_y = None
                        finger_down = False
                    else:
                        dial_touch_id, touch_x, touch_y = picked
                        finger_down = True

                    if finger_down and not prev_finger_down:
                        coactivator_blocked = False
                        touch_start_time = time()
                        within_top_right_icon = False
                        icon_activated = False
                        last_slice = None
                        rotation.reset()
                        corner_touch = state.emulation and on_corner(touch_x, touch_y)
                        log.debug("Finger detected.")

                    if finger_down:
                        settle_counter += 1
                    else:
                        settle_counter = 0

                    if state.calibration is not None and not touching_sent:
                        # Calibration owns the touchpad: no activation and no
                        # dial actions while the circles are traced. A gesture
                        # it interrupted ends below first.
                        calibration.calibration_frame(touch_x, touch_y, finger_down, prev_finger_down)
                        prev_finger_down = finger_down
                        continue

                    if touch_x is not None and touch_y is not None and finger_down:
                        # Phase 1: top-right icon activation
                        if on_corner(touch_x, touch_y):
                            if not within_top_right_icon:
                                log.debug("Touch entered top-right icon bounds.")
                            within_top_right_icon = True

                            if touch_start_time and not icon_activated and not coactivator_blocked:
                                if (time() - touch_start_time) >= state.activation_time:
                                    if state.dialpad or (not state.dialpad and keymap.are_modifier_keys_pressed(state.coactivator_keys)):
                                        dial.toggle_top_right_icon(state.dialpad)
                                        icon_activated = True
                                    else:
                                        log.debug("DialPad activation blocked: co-activator key(s) not pressed: %s", " ".join(state.coactivator_keys))
                                        coactivator_blocked = True
                        else:
                            if within_top_right_icon:
                                log.debug("Touch left top-right icon bounds. Canceling the action.")
                            within_top_right_icon = False
                            touch_start_time = None
                            icon_activated = False

                        # Calculate distance and angle for circle-based detection
                        dx = (touch_x - state.circle_center_x) * state.x_scale
                        dy = touch_y - state.circle_center_y
                        distance = math.sqrt(dx**2 + dy**2)
                        angle = touch_angle(dx, dy)

                        # The emulated dial has no ring edge: the whole
                        # touchpad is the ring, except a touch on the corner.
                        if state.physical_dial_path:
                            on_dial = False
                        elif state.emulation:
                            on_dial = state.dialpad and not corner_touch
                        else:
                            on_dial = distance <= circle_radius and state.dialpad

                        if on_dial:

                            first_touch_outside = True

                            # The emulated dial keeps the pointer off while on.
                            if not tap_disabled and not state.emulation:
                                pointer_hold.hold()
                                tap_disabled = True

                            if not touching_sent:
                                touching_sent = True
                                if publish.overlay_enabled():
                                    publish.send_to_socket({"touching": True})

                            if distance < center_button_radius:

                                # The ring reference restarts after the centre
                                # so returning to the ring cannot jump.
                                rotation.reset()
                                if last_pointer_angle is not None:
                                    last_pointer_angle = None
                                    publish.send_details(pointer=-1)

                                # Holding the centre inside a function goes
                                # back to the menu without lifting the finger.
                                if (
                                    center_button_triggered
                                    and state.multi_app_mode
                                    and (state.center_activated or state.submenu)
                                    and not center_hold_fired
                                    and time() - center_enter_time >= state.center_hold_time
                                ):
                                    center_hold_fired = True
                                    dial.leave_function()

                                if not center_button_triggered:

                                    log.debug("Touch detected in center button area. Title is: %s", state.title)

                                    if state.title:
                                        if publish.overlay_enabled():
                                            publish.send_to_socket({"input": "center", "value": 1, "title": state.title})
                                        center_enter_time = time()
                                        center_hold_fired = False

                                        center_button_triggered = True
                                        icon_activated = True
                            else:

                                if publish.show_pointer_enabled() and (
                                    last_pointer_angle is None
                                    or abs((angle - last_pointer_angle + 180) % 360 - 180) >= POINTER_STEP_DEGREES
                                ):
                                    last_pointer_angle = angle
                                    publish.send_details(pointer=round(angle, 1))

                                if center_button_triggered:
                                    center_button_triggered = False
                                    center_hold_fired = False
                                    icon_activated = False
                                    center_enter_time = 0
                                    if publish.overlay_enabled():
                                        publish.send_to_socket({"input": "center", "value": 0, "title": state.title})
                                    log.debug("Touch ended in center button area.")

                                if state.multi_app_mode and state.submenu and not state.center_activated:
                                    # A group's list: turning moves the
                                    # highlight, the centre chooses.
                                    if settle_counter >= SETTLE_FRAMES:
                                        moved = rotation.update(
                                            angle, time(),
                                            max(2, dial.SUBMENU_STEP_DEGREES / profile.profile_float("sensitivity")),
                                        )
                                        if moved is not None:
                                            dial.move_submenu_highlight(moved[0])
                                elif state.multi_app_mode and not state.center_activated:

                                    current_slice_idx = slice_index(
                                        angle,
                                        max(len(state.multi_app_mode_titles), state.slices_minimum_count),
                                    )

                                    if current_slice_idx != last_slice:
                                        log.debug(
                                            "TOUCH x=%d y=%d | center x=%d y=%d | angle=%.1f° | slice=%d",
                                            touch_x, touch_y,
                                            state.circle_center_x, state.circle_center_y,
                                            angle,
                                            current_slice_idx,
                                        )

                                        dial.highlight_menu_slice(current_slice_idx)

                                        last_slice = current_slice_idx
                                elif settle_counter >= SETTLE_FRAMES:

                                    dial.turn_selected_function(rotation, angle)
                        else:
                            rotation.reset()
                            if first_touch_outside:
                                log.debug("Touch outside the circle for first time. Ignoring.")
                                first_touch_outside = None
                            # touching_sent: this touch was on the dial before.
                            if touching_sent and distance > circle_radius * LEAVE_RADIUS and dial.menu_is_highlighted():
                                last_slice = None
                                last_pointer_angle = None
                                dial.clear_menu_highlight()

                    elif not finger_down and prev_finger_down:
                        # Finger lifted — handle release cleanup
                        within_top_right_icon = False
                        icon_activated = False
                        last_slice = None
                        rotation.reset()

                        duration_held = time() - center_enter_time
                        if last_pointer_angle is not None:
                            last_pointer_angle = None
                            publish.send_details(pointer=-1)
                        if touch_lost:
                            if dial.menu_is_highlighted():
                                dial.clear_menu_highlight()
                        elif center_button_triggered:
                            dial.release_center(duration_held, center_hold_fired)
                        elif dial.menu_is_highlighted():
                            # A tap on an outer menu sector selects it
                            # directly; in a list, lifting after turning
                            # only leaves the highlight where it is.
                            dial.select_multifunction_segment()

                        if center_button_triggered and publish.overlay_enabled():
                            publish.send_to_socket({"input": "center", "value": 0, "title": state.title})

                        center_button_triggered = False
                        center_hold_fired = False
                        center_enter_time = 0

                        dial.show_menu_after_gesture()

                        if touching_sent:
                            touching_sent = False
                            if publish.overlay_enabled():
                                publish.send_to_socket({"touching": False})

                        if tap_disabled:
                            # A calibration that began meanwhile holds it itself.
                            if state.calibration is None:
                                pointer_hold.release()
                            tap_disabled = False

                        # Configuration and focus changes that came while the
                        # finger was on the dial apply now, between gestures.
                        updates.process_pending_driver_updates()

                    prev_finger_down = finger_down
                    if finger_down:
                        # A finger lying still sends no next frame that would say so.
                        state.gesture_running = True

                elif event.matches(EV_ABS):
                    current_slot = update_touch_slots(slots, current_slot, event)

        except device.EventsDroppedException:
            # The kernel buffer overflowed; resynchronise this device and keep
            # the gesture state instead of restarting the listener.
            log.debug("Touchpad events dropped; resynchronising")
            # A plain sync drains libevdev's resync queue and ends. With
            # force=True every call starts a new sync, so the loop never
            # finished and the driver stopped reacting to touches.
            # The sync events describe the fingers currently on the pad.
            for sync_event in state.d_t.sync():
                if sync_event.matches(EV_ABS):
                    current_slot = update_touch_slots(slots, current_slot, sync_event)
            settle_counter = 0
            rotation.reset()
            resynchronised = True
        except Exception:
            # The touchpad is gone, for example.
            log.exception("Error in listen_touchpad_events")
            break


def listen_input_sources():
    """The input loop of the mouse dial and the SpaceMouse mode, on the main
    thread like the touch loop: one select over the devices that are there.
    Each source finds its device again when it is unplugged or spacenavd
    restarts."""
    state.title = None
    state.center_activated = False
    state.treshold = None

    center = sources.CenterGesture()
    connected = state.input_sources
    connected.clear()
    if state.mouse_mode:
        connected.append(sources.MouseSource(center))
    if state.spacemouse_mode:
        connected.append(spacemouse.SpaceMouseSource(center))
    touching_sent = False
    # What the heading or the highlight means: it starts again when this changes.
    last_context = None

    while not state.stop_threads:
        try:
            now = time()
            for source in connected:
                if not source.connected:
                    try:
                        source.search(now)
                    except OSError as error:
                        source.lost(error)

            handles = [handle for source in connected for handle in source.handles]
            if handles:
                readable, _, _ = select.select(handles, [], [], INPUT_POLL_SECONDS)
            else:
                # Updates from D-Bus (focus, configuration, Toggle) still apply.
                sleep(INPUT_POLL_SECONDS)
                readable = []

            now = time()
            for source in connected:
                if not source.connected:
                    continue
                try:
                    source.process(readable, now)
                except OSError as error:
                    source.lost(error)

            if not state.dialpad:
                center.reset()

            # A fresh start when the dial turns on and after entering or
            # leaving a function or a list.
            context = (
                bool(state.dialpad), bool(state.center_activated), state.submenu,
                state.title if state.center_activated else None,
            )
            if context != last_context:
                last_context = context
                for source in connected:
                    source.context_changed()

            # The overlay stays up while the dial is on.
            if bool(state.dialpad) != touching_sent:
                touching_sent = bool(state.dialpad)
                if publish.overlay_enabled():
                    publish.send_to_socket({"touching": touching_sent})

            for source in connected:
                if source.connected:
                    try:
                        source.sync(bool(state.dialpad))
                    except OSError as error:
                        source.lost(error)

            # Configuration and focus changes wait for the centre button.
            updates.process_pending_driver_updates(gesture_idle=not any(source.center_held for source in connected))

        except Exception:
            log.exception("Error in listen_input_sources")
            break
