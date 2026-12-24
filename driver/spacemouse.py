"""The SpaceMouse: its buttons, layers and cap, and what it changes in spacenavd."""

import logging
import os
from time import monotonic as time

from config.identity import SLUG
from config.schema import (
    CONFIG_DIR,
    MODIFIER_KEYS as SCHEMA_MODIFIER_KEYS,
    effective_motion,
    merge_spacemouse_buttons,
    merge_spacemouse_layers,
    spacemouse_binds,
    spacemouse_buttons_for,
)
from dial_gesture import RotationTracker, slice_index
from mouse_dial import MouseDial
from restore_file import RestoreFile
from spacemouse_dial import ButtonMachine, LayerState, ListStepper, MotionSession, SpaceCap, motion_neutral, motion_values
from spacenav_client import (
    DEV_REMOVED,
    EVMASK_DEV,
    EVMASK_RAWAXIS,
    EVMASK_RAWBUTTON,
    SpacenavClient,
    UEV_DEV,
    UEV_MOTION,
    UEV_PRESS,
    UEV_RAWAXIS,
    UEV_RAWBUTTON,
    UEV_RELEASE,
    socket_candidates,
)
from driver import actions, dial, profile, publish, sources, virtual_device, worker
from driver.state import state

log = logging.getLogger(SLUG)

# What a SpaceMouse run changed in spacenavd (muted, hidden buttons), kept so a
# crash can be undone at the next start; an unused button index to hide buttons on.
SPACENAV_RESTORE_FILE = str(CONFIG_DIR / "spacenav-restore.json")
SPACENAV_UNUSED_BUTTON = 63


def spacemouse_layer_maps():
    """The button layers in force: the global ones with the current profile's
    over them, per layer (name -> button map)."""
    layers = {}
    if state.gui_config is not None:
        layers = {name: dict(buttons) for name, buttons in state.gui_config.spacemouse.layers.items()}
    profile_layers = profile.profile_meta().get("spacemouse_layers")
    if isinstance(profile_layers, dict) and profile_layers:
        layers = merge_spacemouse_layers(layers, profile_layers)
    return layers


def spacemouse_effective_buttons(layer=""):
    """The map in force: the global one with the current profile's buttons over it
    (a profile's binding replaces the global one of that button, ``none`` included;
    an entry that only has a label just names the binding below it). With a
    ``layer`` active, that layer's buttons lie over the result in the same way."""
    buttons = {}
    if state.gui_config is not None:
        source = spacemouse_source()
        buttons.update(spacemouse_buttons_for(state.gui_config, source.device_name if source is not None else ""))
    profile_buttons = profile.profile_meta().get("spacemouse_buttons")
    if isinstance(profile_buttons, dict):
        buttons = merge_spacemouse_buttons(buttons, profile_buttons)
    if layer:
        layer_buttons = spacemouse_layer_maps().get(layer)
        if layer_buttons:
            buttons = merge_spacemouse_buttons(buttons, layer_buttons)
    return buttons


def spacemouse_binding(index, layer=""):
    """The actions of a SpaceMouse button: the profile's, else the global map's,
    with the active ``layer`` over both."""
    return spacemouse_effective_buttons(layer).get(str(index))


def spacemouse_bound_buttons():
    """Every button Turnpad acts on with the current profile: in the base map or in
    any of the layers (those are hidden from other programs with hide_buttons)."""
    bound = {int(key) for key, binding in spacemouse_effective_buttons().items() if spacemouse_binds(binding)}
    for layer in spacemouse_layer_maps():
        bound.update(int(key) for key, binding in spacemouse_effective_buttons(layer).items() if spacemouse_binds(binding))
    return bound


def spacemouse_source():
    """The connected SpaceMouse source of the input loop, if any."""
    return next(
        (source for source in state.input_sources if source.name == "spacemouse" and source.connected),
        None,
    )


def active_layer():
    """The name of the button layer in use, "" for the base map."""
    source = spacemouse_source()
    return source.layers.active if source is not None else ""


def spacemouse_action_keys(action):
    """The virtual keyboard keys a modifier or key_hold action holds, in press order."""
    names = []
    if action.type == "modifier" and action.modifier in SCHEMA_MODIFIER_KEYS:
        names = SCHEMA_MODIFIER_KEYS[action.modifier][:1]
    elif action.type == "key_hold":
        names = action.keys or []
    return virtual_device.resolve_evdev_keys([name for name in names if virtual_device.is_macro_key(name)])


def run_spacemouse_action(action):
    """Run one SpaceMouse action (a modifier is held by the input loop)."""
    kind = action.type
    if kind in ("macro", "app"):
        steps = action.steps()
        if steps:
            worker.enqueue_action(lambda: actions.execute_config_macro(steps))
    elif kind == "dial":
        dial.toggle_top_right_icon(state.dialpad)
    elif kind in ("group", "function"):
        if not state.dialpad:
            dial.toggle_top_right_icon(state.dialpad)
        if kind == "group":
            dial.open_group_list(action.group)
        else:
            dial.enter_named_function(action.function, action.slot)
    elif kind == "select":
        dial.tap_center()
    elif kind == "back":
        dial.go_back()


def control_button_action(index, layer=""):
    """The press action Control's ``button:INDEX`` runs: the effective binding's
    press (in the active ``layer``), unless it only holds keys or leaves the button
    alone; a hold layer has no button to hold."""
    binding = spacemouse_binding(index, layer)
    action = binding.press if binding is not None else None
    if action is None or action.type in ("none", "modifier", "key_hold"):
        return None
    if action.type == "layer" and action.layer_mode in (None, "hold"):
        return None
    return action


def reconcile_spacemouse_keys():
    """Press and release the virtual keyboard's keys until they are the keys the
    buttons want. It always works from the newest wish, so jobs that run late,
    twice or out of order (the overflow thread of a full action queue) still end
    right and never leave a key stuck."""
    with state.spacemouse_key_lock:
        target = list(state.spacemouse_target_keys)
        release = [key for key in state.spacemouse_applied_keys if key not in target]
        press = [key for key in target if key not in state.spacemouse_applied_keys]
        # A key scroll steps are holding too (zoom) stays down for them; they let go of it.
        virtual_device.set_keys_held([key for key in release if key not in state.scroll_modifiers_held], False)
        for key in release:
            state.spacemouse_applied_keys.remove(key)
        virtual_device.set_keys_held(press, True)
        state.spacemouse_applied_keys.extend(press)
    publish.publish_driver_state()


def own_sensitivity(value):
    """What to give back when spacenavd says ``value``: 0 is no setting of its own but
    a mute somebody left behind, the original is lost then."""
    return value or 1.0


def restore_spacenav_leftovers(client, restore):
    """Undo what a run that was killed left in spacenavd: other programs muted
    (sensitivity 0) or buttons hidden. The restore file says what it was; False
    (and the file stays) when spacenavd did not take everything back."""
    saved = restore.load()
    if not saved or client.proto < 1:
        return True
    pid = client.daemon_pid()
    if saved.get("pid", pid) != pid:
        # spacenavd was started again since: it has its own settings, perhaps new ones.
        restore.clear()
        return True
    done = True
    sensitivity = saved.get("sensitivity")
    if isinstance(sensitivity, (int, float)):
        current = client.get_sensitivity()
        if current is None:
            done = False
        elif current == 0.0:
            done = client.set_sensitivity(own_sensitivity(float(sensitivity)))
            log.info("SpaceMouse: restored spacenavd's sensitivity %s", sensitivity)
    button_map = saved.get("bnmap")
    if isinstance(button_map, dict):
        for button, mapped in button_map.items():
            try:
                done = client.set_button_map(int(button), int(mapped)) and done
            except (TypeError, ValueError):
                pass
    motion = saved.get("motion")
    if isinstance(motion, dict):
        try:
            sens = own_sensitivity(float(motion["sens"]))
            axis = [float(value) for value in motion["axis"]]
            invert = [bool(value) for value in motion["invert"]]
        except (KeyError, TypeError, ValueError):
            sens = None
        if sens is not None and len(axis) == 6 and len(invert) == 6:
            done = client.set_sensitivity(sens) and done
            done = client.set_axis_sensitivity(axis) and done
            done = client.set_invert(invert) and done
            log.info("SpaceMouse: restored spacenavd's motion settings")
    if done:
        restore.clear()
    return done


def restore_spacenav_at_start():
    """At driver start, also with SpaceMouse mode off (it may have been on when
    the driver died): a short, non-blocking visit to spacenavd if there is
    something to give back. The file stays when spacenavd is not there."""
    restore = RestoreFile(SPACENAV_RESTORE_FILE)
    if not SPACENAV_RESTORE_FILE or restore.load() is None:
        return
    client = SpacenavClient()
    try:
        configured = state.gui_config.spacemouse.socket if state.gui_config is not None else ""
        try:
            with open("/etc/spnavrc", "r") as rc:
                spnavrc = rc.read()
        except OSError:
            spnavrc = ""
        if client.connect(socket_candidates(configured, os.environ, spnavrc)):
            restore_spacenav_leftovers(client, restore)
    except OSError as error:
        log.warning("Could not give spacenavd back what the last run changed: %s", error)
    finally:
        client.close()


class SpaceMouseSource(sources.InputSource):
    """A 3Dconnexion SpaceMouse through spacenavd (spacenav_client.py): its
    raw buttons and axes arrive whatever spacenavd's configuration is. Buttons
    run their actions (ButtonMachine), tilt picks, twist turns, a push on the
    cap is the centre button (SpaceCap)."""

    name = "spacemouse"

    def __init__(self, center):
        super().__init__(center)
        settings = state.gui_config.spacemouse
        self.settings = settings
        self.client = SpacenavClient()
        self.cap = SpaceCap(
            settings.axis_max, settings.tilt_axes, settings.tilt_invert, settings.twist_axis,
            settings.twist_invert, settings.twist_speed, settings.push_axis, settings.push_invert,
        )
        self.buttons = ButtonMachine(settings.hold_ms)
        self.push = MouseDial(state.center_hold_time)
        self.rotation = RotationTracker(state.angle_hysteresis, 30)
        self.stepper = ListStepper()
        self.restore = RestoreFile(SPACENAV_RESTORE_FILE)
        self.restore_tries = 0
        self.device_name = ""
        self.muted = False
        self.saved_sensitivity = None
        self.hidden = {}
        self.held_keys = []
        # How many buttons hold each key down right now.
        self.held_counts = {}
        # The keys each button pressed.
        self.button_keys = {}
        self.hidden_for = None
        # Buttons physically down now, and the ones whose mapping waits for their release.
        self.physical_down = set()
        self.deferred_buttons = set()
        self.last_slice = None
        self.last_pointer_angle = None
        # Button layers, and the cap's motion in spacenavd (see sync_motion()).
        self.layers = LayerState()
        self.layer_key = None
        self.motion_sessions = {}
        self.motion_original = None
        self.motion_applied = None
        self.motion_shown = {"sensitivity": 1.0, "rotation": True, "translation": True}
        center.settled.append(self.center_settled)
        log.info("SpaceMouse mode: looking for spacenavd")

    def center_settled(self, opened_list):
        """A push on the cap chose something: the button that opened the menu has
        nothing left to select (it would select twice, or not close the dial).
        A group's list that just opened keeps its opener."""
        if not opened_list:
            self.buttons.clear_opener()

    @property
    def handle(self):
        return self.client.sock

    @property
    def connected(self):
        return self.client.connected

    @property
    def center_held(self):
        return self.push.center_held or self.buttons.gesture_active

    def search(self, now):
        if now < self.next_search:
            return
        self.next_search = now + sources.MOUSE_RETRY_SECONDS
        try:
            with open("/etc/spnavrc", "r") as rc:
                spnavrc = rc.read()
        except OSError:
            spnavrc = ""
        if not self.client.connect(socket_candidates(self.settings.socket, os.environ, spnavrc)):
            if not self.reported_missing:
                self.reported_missing = True
                log.warning("spacenavd is not reachable; looking again every %d s", sources.MOUSE_RETRY_SECONDS)
            return
        self.reported_missing = False
        client = self.client
        self.cap.reset()
        self.buttons = ButtonMachine(self.settings.hold_ms)
        self.push.set_active(False)
        try:
            self.negotiate()
        except OSError as error:
            # The daemon went away right after connecting: not a reason to stop the driver.
            self.lost(error)
            return
        log.info("SpaceMouse: connected to spacenavd (protocol %d)%s", client.proto,
                 f', device "{self.device_name}"' if self.device_name else "")

    def negotiate(self):
        """Requests after connecting; OSError when the daemon is gone."""
        client = self.client
        self.give_back_leftovers()
        if client.proto >= 1:
            client.send_name("Turnpad")
            if not client.set_evmask(EVMASK_RAWAXIS | EVMASK_RAWBUTTON | EVMASK_DEV):
                log.warning("spacenavd refused the raw event mask; the SpaceMouse may not work")
            self.read_device_name()
            self.hidden_for = None  # sync() hides what the profile binds
        else:
            self.device_name = ""
            log.warning(
                "spacenavd speaks protocol 0 (old): no raw events, so spacenavd's own button "
                "mapping and dead zones apply, and other programs are not muted"
            )

    def read_device_name(self):
        """The name of the SpaceMouse that is plugged in, "" without one."""
        self.device_name = " ".join((self.client.device_name() or "").split())

    def give_back_leftovers(self):
        """A previous run that crashed may have left other programs muted or buttons hidden."""
        if restore_spacenav_leftovers(self.client, self.restore):
            self.restore_tries = 0
            return
        # Going on would read the leftovers as spacenavd's own settings: connect again.
        self.restore_tries += 1
        if self.restore_tries < 5:
            raise OSError("it did not take back what the last run changed")
        log.warning("spacenavd does not take back what the last run changed; going on without that")

    def sync_hidden_buttons(self):
        """With hide_buttons: map exactly the buttons the current profile binds to an
        unused one (other programs do not see them; Turnpad still gets them as
        raw buttons) and give the others back. Called when the profile or the
        configuration changes."""
        if self.client.proto < 1 or state.gui_config is None:
            return
        wanted = set()
        if state.gui_config.spacemouse.hide_buttons:
            wanted = spacemouse_bound_buttons()
        # A button that is down now keeps its mapping until it is up: changing it
        # mid-press would leave the press or the release with the wrong client.
        self.deferred_buttons = {
            button for button in (set(self.hidden) ^ wanted) if button in self.physical_down
        }
        for button in sorted(set(self.hidden) - wanted - self.deferred_buttons):
            if self.client.set_button_map(button, self.hidden[button]):
                del self.hidden[button]
        originals = {}
        for button in sorted(wanted - set(self.hidden) - self.deferred_buttons):
            mapped = self.client.get_button_map(button)
            if mapped is not None:
                # Already hidden (by a run that left it so): its own button is what to give back.
                originals[button] = button if mapped == SPACENAV_UNUSED_BUTTON else mapped
        # The originals go into the restore file before a mapping changes.
        self.hidden.update(originals)
        self.save_restore()
        refused = [button for button in originals if not self.client.set_button_map(button, SPACENAV_UNUSED_BUTTON)]
        if refused:
            for button in refused:
                del self.hidden[button]
            self.save_restore()

    def save_restore(self):
        data = {}
        if self.muted and self.saved_sensitivity is not None:
            data["sensitivity"] = self.saved_sensitivity
        if self.hidden:
            data["bnmap"] = {str(button): mapped for button, mapped in self.hidden.items()}
        if self.motion_original is not None:
            data["motion"] = self.motion_original
        if data:
            data["pid"] = self.client.daemon_pid()
            self.restore.save(data)
        else:
            self.restore.clear()

    def mute(self):
        """Silence the other spacenavd clients while the dial is on (global sensitivity 0)."""
        sensitivity = self.client.get_sensitivity()
        if sensitivity is None:
            return
        self.saved_sensitivity = own_sensitivity(sensitivity)
        self.muted = True
        self.save_restore()
        self.client.set_sensitivity(0.0)

    def unmute(self):
        if self.saved_sensitivity is not None:
            self.client.set_sensitivity(self.saved_sensitivity)
        self.muted = False
        self.saved_sensitivity = None
        self.save_restore()

    # --- the cap's motion for other programs -------------------------------------

    def motion_base(self):
        """The configured motion of the current profile, before the session's changes."""
        return effective_motion(state.gui_config.spacemouse.motion, profile.profile_meta().get("spacemouse_motion"))

    def motion_target(self):
        base = self.motion_base()
        session = self.motion_sessions.get(state.app_name or "")
        return session.apply(base) if session is not None else base

    def motion_action(self, action):
        """A motion button: change the session of the focused application."""
        if state.gui_config is None:
            return
        session = self.motion_sessions.setdefault(state.app_name or "", MotionSession())
        session.act(action.motion, self.motion_base())

    def read_motion(self):
        """What spacenavd has now (its own configuration), or None."""
        # Muted, the global sensitivity is 0: the value to give back is the saved one.
        sens = self.saved_sensitivity if self.muted else self.client.get_sensitivity()
        axis = self.client.get_axis_sensitivity()
        invert = self.client.get_invert()
        if sens is None or axis is None or invert is None:
            return None
        return {"sens": own_sensitivity(sens), "axis": axis, "invert": [1 if flag else 0 for flag in invert]}

    def push_motion(self, sens, axis, invert):
        """Set spacenavd's sensitivity, axis sensitivities and inversion; True when it took all."""
        if self.muted:
            # The other programs stay silent: the value to give back at unmute is the new one.
            self.saved_sensitivity = sens
            self.save_restore()
            done = True
        else:
            done = self.client.set_sensitivity(sens)
        done = self.client.set_axis_sensitivity(axis) and done
        return self.client.set_invert(invert) and done

    def sync_motion(self):
        """Make spacenavd's motion settings those of the focused application
        (profile over the global motion, then the session's changes). Nothing
        is touched while the effective motion is spacenavd's own; before the
        first change its values go into the restore file, and they are given
        back when the motion is neutral again, on exit and at the next start."""
        if self.client.proto < 1 or state.gui_config is None:
            return
        target = self.motion_target()
        self.motion_shown = {
            "sensitivity": round(target["sensitivity"], 2),
            "rotation": target["rotation"],
            "translation": target["translation"],
        }
        if target == self.motion_applied:
            return
        # Whatever happens, this target is not tried again until something changes.
        self.motion_applied = target
        neutral = motion_neutral(target)
        if self.motion_original is None:
            if neutral:
                return
            original = self.read_motion()
            if original is None:
                log.warning("spacenavd did not tell its motion settings; leaving them alone")
                return
            self.motion_original = original
            self.save_restore()
        sens, axis, invert = motion_values(self.motion_original, target)
        done = self.push_motion(sens, axis, invert)
        if neutral and done:
            self.motion_original = None
            self.save_restore()
        elif not done:
            log.warning("spacenavd refused part of the motion settings")

    def restore_motion(self):
        """Give spacenavd its own motion settings back; True when it took them."""
        original = self.motion_original
        if original is None:
            return True
        done = self.client.set_sensitivity(original["sens"])
        done = self.client.set_axis_sensitivity(original["axis"]) and done
        return self.client.set_invert(original["invert"]) and done

    # --- layers ---------------------------------------------------------------------

    def layer_action(self, index, action):
        """A layer button that is not a hold (a hold goes through the button machine)."""
        if action.layer and action.layer_mode in ("latch", "toggle"):
            self.layers.activate(index, action.layer, action.layer_mode)

    def run_state_action(self, index, action):
        """Layer and motion actions that Control's ``button:INDEX`` triggers."""
        if action.type == "layer":
            self.layer_action(index, action)
        elif action.type == "motion":
            self.motion_action(action)

    def context_changed(self):
        self.rotation.reset()
        self.stepper.reset()
        self.last_slice = None
        if self.last_pointer_angle is not None:
            self.last_pointer_angle = None
            publish.send_details(pointer=-1)

    def hold_key(self, index, action, pressed):
        """Hold or release what a modifier or key_hold action keeps down. A key
        that two buttons hold goes down with the first and up with the last."""
        if pressed:
            keys = self.button_keys[index] = spacemouse_action_keys(action)
        else:
            # Not looked up again: the keyboard layout may have changed meanwhile.
            keys = self.button_keys.pop(index, [])
        for key in keys:
            count = self.held_counts.get(key, 0)
            if pressed:
                self.held_counts[key] = count + 1
            elif count > 1:
                self.held_counts[key] = count - 1
            else:
                self.held_counts.pop(key, None)
        self.want_keys()

    def want_keys(self):
        """Tell the action thread which keys the buttons hold now."""
        self.held_keys = list(self.held_counts)
        with state.spacemouse_key_lock:
            state.spacemouse_target_keys[:] = self.held_keys
        state.spacemouse_held_keys.intersection_update(self.held_keys)
        state.spacemouse_held_keys.update(self.held_keys)
        worker.enqueue_action(reconcile_spacemouse_keys, required=True)

    def run_buttons(self, actions):
        was_on = bool(state.dialpad)
        self.run_button_actions(actions)
        if state.dialpad and not was_on:
            self.opened_dial = True

    def run_button_actions(self, actions):
        for item in actions:
            if item.kind == "action":
                if item.action.type in ("layer", "motion"):
                    self.run_state_action(item.index, item.action)
                    continue
                run_spacemouse_action(item.action)
                if item.action.type in ("select", "back"):
                    self.buttons.clear_opener()
            elif item.kind == "hold_down":
                self.hold_key(item.index, item.action, True)
            elif item.kind == "hold_up":
                self.hold_key(item.index, item.action, False)
            elif item.kind == "layer_down":
                self.layers.hold_down(item.index, item.action.layer)
            elif item.kind == "layer_up":
                self.layers.hold_up(item.index)
            elif item.kind == "select":
                dial.tap_center()
            elif item.kind == "close":
                if state.dialpad:
                    dial.toggle_top_right_icon(state.dialpad)

    def button(self, index, pressed, now):
        state.last_event_time = time()
        dial_on = bool(state.dialpad)
        if pressed:
            self.physical_down.add(index)
        else:
            self.physical_down.discard(index)
            if index in self.deferred_buttons:
                # A mapping change that waited for this button to come up.
                self.hidden_for = None
        if pressed:
            # The button that switched a latch or toggle layer on switches it off again.
            if self.layers.preempt(index):
                return
            binding = spacemouse_binding(index, self.layers.active)
            # A latched layer is for this one press.
            self.layers.consume()
            if binding is None or state.session_away:
                return
            self.run_buttons(self.buttons.press(index, now, binding, dial_on))
        else:
            self.run_buttons(self.buttons.release(index, now, dial_on))

    def axis(self, index, value, now):
        change = self.cap.set_axis(index, value)
        if change == "push":
            actions = self.push.middle(1, now)
        elif change == "release":
            actions = self.push.middle(0, now)
        else:
            return
        for action in actions:
            self.center.apply(action)

    def follow_cap(self, now):
        """Tilt and twist as a finger's angle would drive the dial."""
        cap, rotation = self.cap, self.rotation
        angle = cap.tilt_angle()
        if angle is None:
            if self.last_pointer_angle is not None:
                self.last_pointer_angle = None
                publish.send_details(pointer=-1)
        else:
            state.last_event_time = time()
            if publish.show_pointer_enabled() and (
                self.last_pointer_angle is None
                or abs((angle - self.last_pointer_angle + 180) % 360 - 180) >= 1
            ):
                self.last_pointer_angle = angle
                publish.send_details(pointer=round(angle, 1))

        in_menu = state.multi_app_mode and not state.center_activated
        if in_menu and state.submenu:
            direction, fraction = cap.list_direction()
            step = self.stepper.update(direction, fraction, now)
            if step and dial.move_submenu_highlight("clockwise" if step > 0 else "counterclockwise") and state.title:
                self.buttons.note_highlight()
        elif in_menu:
            self.stepper.reset()
            if angle is not None:
                slice_idx = slice_index(angle, max(len(state.multi_app_mode_titles or []), state.slices_minimum_count))
                if slice_idx != self.last_slice:
                    self.last_slice = slice_idx
                    dial.highlight_menu_slice(slice_idx)
                    if state.title:
                        self.buttons.note_highlight()
            else:
                # Back in the dead zone: tilting to the same sector again highlights it again.
                self.last_slice = None

        if cap.tick(now):
            state.last_event_time = time()
            rotation.hysteresis = state.angle_hysteresis
            if in_menu:
                moved = rotation.update(cap.twist_angle, now, max(2, dial.SUBMENU_STEP_DEGREES / profile.profile_float("sensitivity")))
                if moved is not None:
                    dial.rotate_dial(moved[0])
                    # The twist moved the highlight: a tilt to the sector it left must act.
                    self.last_slice = None
                    if state.title:
                        self.buttons.note_highlight()
            else:
                dial.turn_selected_function(rotation, cap.twist_angle)
        else:
            rotation.reset()

    def process(self, readable, now):
        self.push.hold_time = state.center_hold_time
        self.push.set_active(state.dialpad)
        proto0 = self.client.proto < 1
        for event in self.client.read_events():
            if event.type == UEV_RAWAXIS:
                self.axis(event.data[0], event.data[1], now)
            elif event.type == UEV_RAWBUTTON:
                self.button(event.data[0], bool(event.data[1]), now)
            elif event.type == UEV_DEV:
                if event.data[0] == DEV_REMOVED:
                    log.info("SpaceMouse unplugged")
                    self.let_go()
                self.read_device_name()
            elif proto0 and event.type in (UEV_PRESS, UEV_RELEASE):
                self.button(event.data[0], event.type == UEV_PRESS, now)
            elif proto0 and event.type == UEV_MOTION:
                for axis_index in range(6):
                    self.axis(axis_index, event.data[axis_index], now)
        self.run_buttons(self.buttons.tick(now, bool(state.dialpad)))
        if state.dialpad:
            self.follow_cap(now)
        for action in self.push.tick(now):
            self.center.apply(action)

    def sync(self, dial_on):
        if not dial_on:
            self.opened_dial = False
            self.buttons.dial_off()
        # The profile (focus) or the configuration changed: hide what it binds.
        meta = profile.profile_meta()
        buttons_key = (
            state.app_name, id(state.gui_config), id(meta.get("spacemouse_buttons")), id(meta.get("spacemouse_layers")),
            self.device_name,  # its keys decide the default map
        )
        if buttons_key != self.hidden_for:
            self.hidden_for = buttons_key
            self.sync_hidden_buttons()
        # Another profile (or context) or a new configuration: a latched or toggled layer ends.
        layer_key = (id(state.gui_config), id(meta) if meta else 0)
        if layer_key != self.layer_key:
            if self.layer_key is not None:
                self.layers.clear_sticky()
            self.layer_key = layer_key
        if self.client.proto >= 1:
            # While the dial is on (with mute_others) or a Control "mute:MS" lease runs.
            wanted = state.spacemouse_mute.wanted(dial_on, self.settings.mute_others, time())
            if wanted and not self.muted:
                self.mute()
            elif not wanted and self.muted:
                self.unmute()
            self.sync_motion()

    def release_keys(self, queued=False):
        """Let go of the modifier keys the buttons hold. ``queued``: through the
        action thread, after the presses it may still have waiting."""
        self.held_counts = {}
        self.button_keys = {}
        self.want_keys()
        if not queued:
            reconcile_spacemouse_keys()

    def let_go(self):
        """The cap is centred and every button up: spacenavd sends no such events
        for a device that went away."""
        self.cap.reset()
        self.release_keys(queued=True)
        self.buttons.release_all()
        self.layers.clear()
        self.physical_down = set()
        self.deferred_buttons = set()
        self.hidden_for = None
        self.opened_dial = False
        self.push.set_active(False)
        self.center.reset()

    def lost(self, error):
        log.warning("Lost spacenavd (%s); looking for it again", error)
        self.let_go()
        self.client.close()
        self.muted = False
        self.saved_sensitivity = None
        self.hidden = {}
        # What was changed in spacenavd stays in the restore file for the next connection.
        self.motion_original = None
        self.motion_applied = None
        self.next_search = time() + sources.MOUSE_RETRY_SECONDS

    def close(self):
        self.release_keys()
        if self.client.connected and self.client.proto >= 1:
            try:
                if self.muted:
                    self.unmute()
                if self.restore_motion():
                    self.motion_original = None
                # What cannot be given back stays in the restore file for the next start.
                self.hidden = {
                    button: mapped for button, mapped in self.hidden.items()
                    if not self.client.set_button_map(button, mapped)
                }
                self.save_restore()
            except OSError:
                pass
        self.client.close()
