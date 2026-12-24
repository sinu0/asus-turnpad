"""SpaceMouse mode in the driver: the actions on the dial's state, and the
input loop with the SpaceMouse (against a fake spacenavd) and the mouse
together, without hardware."""

import os
import select as real_select
import socket
import struct
import sys
import tempfile
import types
import unittest

from libevdev import EV_KEY, EV_REL, InputEvent

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import spacenav_client as proto  # noqa: E402
from config.presets import brightness, mute, tracks, vertical_scroll, volume, zoom_wheel  # noqa: E402
from config.schema import (  # noqa: E402
    DialPadConfig, Profile, Segment, SpaceMouseAction, SpaceMouseButton, SpaceMouseConfig, default_spacemouse_buttons,
    spacemouse_binds,
)
from driver import (  # noqa: E402
    actions, dial, loops, profile, sources, spacemouse, updates, virtual_device, window,
)
from driver.state import state  # noqa: E402
from fake_spacenavd import FakeSpacenavd  # noqa: E402
from restore_file import RestoreFile  # noqa: E402
from tests.driver_case import DialCase, set_state  # noqa: E402
from tests.test_driver_state import MenuCase, last_state  # noqa: E402
from tests.test_mouse_dial import FakeFile, FakeMouse  # noqa: E402


def axis(index, value):
    return proto.pack_event(proto.UEV_RAWAXIS, index, value)


def button(index, pressed):
    return proto.pack_event(proto.UEV_RAWBUTTON, index, 1 if pressed else 0)


class SpaceMouseTestCase(DialCase):
    """The driver's input loop with a SpaceMouse, around recorded effects (``self.loop``)."""

    # Run every queued action before the next pass of the loop (the action thread keeps up).
    autorun = False

    def setUp(self):
        super().setUp()
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.restore_path = os.path.join(self.directory.name, "spacenav-restore.json")

    def start_server(self, **kwargs):
        server = FakeSpacenavd(self.directory.name, **kwargs)
        self.addCleanup(server.stop)
        return server

    def config(self, server, **kwargs):
        config = DialPadConfig()
        config.spacemouse = SpaceMouseConfig(enabled=True, socket=server.path, **kwargs)
        config.profiles = [
            Profile(name="Default", segments=[volume(), vertical_scroll()]),
            Profile(name="Krita", app_id="org.kde.krita.desktop", segments=[
                zoom_wheel(), volume(), tracks(),
            ]),
            Profile(
                name="Files", app_id="org.gnome.Nautilus.desktop",
                segments=[
                    vertical_scroll(),
                    Segment(
                        title="Display", color="#f4c95d",
                        items=[brightness(), mute(), volume()],
                    ),
                ],
            ),
        ]
        return config

    def load(self, config, app="org.kde.krita.desktop"):
        self.load_dial(config)
        self.loop = loop = types.SimpleNamespace(
            autorun=self.autorun, clock=1000.0, steps=[], failures=[], calls=[], held=[], macros=[], rotations=[],
        )

        def tick(seconds):
            """One pass of the loop: time moves on, the next scripted step runs."""
            loop.clock += seconds
            if not loop.steps:
                state.stop_threads = True
                return False
            step = loop.steps.pop(0)
            try:
                step()
            except AssertionError as error:
                loop.failures.append(error)
            if loop.autorun:
                # The action thread keeps up: every queued job has run before the next pass.
                self.run_queue()
            return True

        def select_(handles, _write, _error, timeout):
            return (list(handles) if tick(timeout) else []), [], []

        def toggle(current):
            loop.calls.append("toggle")
            state.dialpad = not current
            if state.dialpad:
                dial.show_initial_function_state()
            else:
                dial.reset_center()

        set_state(gui_config=config, spacemouse_mode=True)
        self.replace_everywhere(time=lambda: loop.clock, sleep=tick)
        self.replace(loops, select=types.SimpleNamespace(select=select_))
        # Never the real spacenavd of this computer: only the socket the test names.
        self.replace(spacemouse, SPACENAV_RESTORE_FILE=self.restore_path,
                     socket_candidates=lambda configured, _environ, _rc: [configured])
        self.replace(sources, configured_mouse=lambda _code: None)
        self.replace(dial, toggle_top_right_icon=toggle)
        self.replace(profile, shortcut_has_scroll_action=lambda _shortcuts, _direction: False)
        self.replace(
            actions,
            run_rotation_action=lambda *args: loop.rotations.append(args),
            run_function_center_action=lambda *args: loop.calls.append(("center action", args[2])),
            run_center_action=lambda *args: loop.calls.append(("single center", state.title)),
            execute_config_macro=loop.macros.append,
        )
        self.replace(virtual_device, set_keys_held=lambda keys, pressed, device=None: (
            bool(keys) and loop.held.append((tuple(key.name for key in keys), pressed))))
        self.replace(updates, process_pending_driver_updates=lambda gesture_idle=True: None)
        window.window_was_changed(app)
        state.dialpad = False
        dial.reset_center()
        self.sent.clear()
        self.queued.clear()
        self.addCleanup(self.close_sources)

    def close_sources(self):
        for source in state.input_sources:
            try:
                source.client.close()
            except AttributeError:
                pass

    def run_queue(self):
        while self.queued:
            self.queued.pop(0)()

    def run_steps(self, *steps):
        # Sources of an earlier run in the same test: their sockets are done with.
        for old in list(state.input_sources):
            if hasattr(old, "client"):
                old.client.close()
        self.loop.steps = list(steps)
        state.stop_threads = False
        loops.listen_input_sources()
        if self.loop.failures:
            raise self.loop.failures[0]

    def source(self, name="spacemouse"):
        return next(source for source in state.input_sources if source.name == name)

    def deliver(self, server, *events):
        """Send events and wait until they are readable on the client's socket."""
        server.send(b"".join(events))
        real_select.select([self.source().client.sock], [], [], 1.0)

    def pump(self, count=1):
        return [lambda: None] * count


class ActionTest(MenuCase):
    """The actions on the dial's state (the driver's state functions)."""

    def prepare(self, app_id):
        self.toggled = []
        state.gui_config = None

        def toggle(current):
            self.toggled.append(current)
            state.dialpad = not current
            if state.dialpad:
                dial.show_initial_function_state()

        self.replace(dial, toggle_top_right_icon=toggle)
        self.replace(actions, execute_config_macro=lambda steps: self.macros.append(steps))
        self.macros = []
        self.focus(app_id)
        state.dialpad = False
        dial.reset_center()
        self.sent.clear()
        self.queued.clear()

    def act(self, kind, **kwargs):
        spacemouse.run_spacemouse_action(SpaceMouseAction(kind, **kwargs))

    def test_dial_toggles(self):
        self.prepare("org.kde.krita.desktop")
        self.act("dial")
        self.assertTrue(state.dialpad)
        self.assertEqual(last_state(self.sent)["title"], "Menu")
        self.act("dial")
        self.assertFalse(state.dialpad)
        self.assertEqual(self.toggled, [False, True])

    def test_function_by_menu_place_switches_the_dial_on_and_enters_it(self):
        self.prepare("org.kde.krita.desktop")
        self.act("function", slot=1)
        self.assertTrue(state.dialpad)
        self.assertTrue(state.center_activated)
        self.assertEqual(state.title, "Volume")

    def test_function_by_name_also_inside_a_group(self):
        self.prepare("org.gnome.Nautilus.desktop")
        self.act("function", function="Mute")
        self.assertEqual((state.submenu, state.title), ("Display", "Mute"))
        self.assertTrue(state.center_activated or self.queued)  # a launcher-like function may just run
        self.act("back")

    def test_slot_with_a_group_opens_its_list(self):
        self.prepare("org.gnome.Nautilus.desktop")
        self.act("function", slot=1)
        self.assertEqual(state.submenu, "Display")
        self.assertFalse(state.center_activated)

    def test_group_action_opens_the_first_or_the_named_group(self):
        self.prepare("org.gnome.Nautilus.desktop")
        self.act("group")
        self.assertTrue(state.dialpad)
        self.assertEqual((state.submenu, state.title), ("Display", "Brightness"))
        self.act("back")
        self.assertIsNone(state.submenu)
        self.act("group", group="Display")
        self.assertEqual(state.submenu, "Display")

    def test_unknown_targets_do_nothing(self):
        self.prepare("org.gnome.Nautilus.desktop")
        self.act("group", group="Nope")
        self.assertIsNone(state.submenu)
        self.act("function", function="Nope")
        self.assertFalse(state.center_activated)
        self.act("function", slot=40)
        self.assertFalse(state.center_activated)

    def test_group_without_groups(self):
        self.prepare("org.kde.krita.desktop")
        self.act("group")
        self.assertTrue(state.dialpad)
        self.assertIsNone(state.submenu)

    def test_select_taps_the_highlighted_entry_and_back_leaves(self):
        self.prepare("org.kde.krita.desktop")
        self.act("dial")
        self.assertFalse(dial.tap_center())  # nothing highlighted
        dial.highlight_menu_slice(0)
        self.act("select")
        self.assertTrue(state.center_activated)
        self.act("back")
        self.assertFalse(state.center_activated)
        self.act("back")  # in the plain menu: nothing
        self.assertTrue(state.dialpad)

    def test_macro_runs_on_the_action_thread(self):
        self.prepare("org.kde.krita.desktop")
        self.act("macro", keys=["KEY_LEFTCTRL", "KEY_Z"])
        self.assertEqual(self.macros, [])
        self.run_queue_now()
        self.assertEqual([[step.keys for step in steps] for steps in self.macros], [[["KEY_LEFTCTRL", "KEY_Z"]]])
        self.act("macro")  # nothing to run
        self.assertEqual(self.queued, [])

    def run_queue_now(self):
        while self.queued:
            self.queued.pop(0)()

    def test_label_only_entries_keep_the_binding_below(self):
        self.prepare("org.kde.krita.desktop")
        config = DialPadConfig()
        config.spacemouse.buttons = {"5": SpaceMouseButton(press=SpaceMouseAction("dial"))}
        state.gui_config = config
        state.app_specific_shortcuts["_meta"]["spacemouse_buttons"] = {
            "5": SpaceMouseButton(label="Dial"),
            "6": SpaceMouseButton(label="Nothing below"),
        }
        effective = spacemouse.spacemouse_effective_buttons()
        self.assertEqual(effective["5"].press.type, "dial")
        self.assertEqual(effective["5"].label, "Dial")
        self.assertFalse(spacemouse_binds(effective["6"]))
        # Labels change nothing about which buttons are bound (and hidden).
        self.assertEqual({k for k, b in effective.items() if spacemouse_binds(b)}, {"5"})
        # The global labels over the defaults keep the default actions, so key 1 still enters a function.
        config.spacemouse.buttons = {"12": SpaceMouseButton(label="Extrude")}
        state.app_specific_shortcuts["_meta"]["spacemouse_buttons"] = {"13": SpaceMouseButton(label="Sculpt")}
        self.assertEqual(spacemouse.spacemouse_binding(12).press.slot, 0)
        self.assertEqual(spacemouse.spacemouse_binding(13).press.slot, 1)
        self.assertEqual(spacemouse.spacemouse_binding(12).label, "Extrude")

    def test_binding_lookup_profile_over_global(self):
        self.prepare("org.kde.krita.desktop")
        config = DialPadConfig()
        config.spacemouse.buttons = {"5": SpaceMouseButton(press=SpaceMouseAction("dial"))}
        state.gui_config = config
        self.assertEqual(spacemouse.spacemouse_binding(5).press.type, "dial")
        self.assertIsNone(spacemouse.spacemouse_binding(6))
        state.app_specific_shortcuts["_meta"]["spacemouse_buttons"] = {
            "5": SpaceMouseButton(press=SpaceMouseAction("back")),
        }
        self.assertEqual(spacemouse.spacemouse_binding(5).press.type, "back")
        self.assertEqual(spacemouse.spacemouse_binding(6), None)
        config.spacemouse.buttons = {}
        self.assertEqual(spacemouse.spacemouse_binding(12).press.slot, 0)  # the default map: short press, slot 0
        self.assertEqual(spacemouse.spacemouse_binding(17).press.slot, 5)  # long press, slot 5


class LoopTest(SpaceMouseTestCase):
    def default_start(self, **kwargs):
        server = self.start_server()
        self.server = server
        self.load(self.config(server, **kwargs))
        return server

    def test_connects_asks_for_raw_events_and_names_the_device(self):
        server = self.default_start()
        self.run_steps(*self.pump(2))
        source = self.source()
        self.assertTrue(source.connected)
        self.assertEqual(server.evmask, proto.EVMASK_RAWAXIS | proto.EVMASK_RAWBUTTON | proto.EVMASK_DEV)
        self.assertEqual(source.device_name, "3Dconnexion SpacePilot PRO")  # spaces collapsed for display
        self.assertEqual(server.client_name, "Turnpad")
        self.assertEqual(server.sensitivity, 1.0)  # not muted while the dial is off

    def test_menu_button_tilt_release_selects_and_the_others_are_muted_meanwhile(self):
        server = self.default_start()
        self.run_steps(
            lambda: None,
            lambda: self.deliver(server, button(0, True)),
            lambda: self.deliver(server, axis(3, -300)),  # tilt away: the top sector
            lambda: None,
            lambda: (
                self.assertTrue(state.dialpad),
                self.assertEqual(state.title, "Zoom"),
                self.assertEqual(server.sensitivity, 0.0),
                self.assertEqual(RestoreFile(self.restore_path).load()["sensitivity"], 1.0),
                self.assertIn({"touching": True}, self.sent),
            ),
            lambda: self.deliver(server, button(0, False)),  # release: select
            lambda: None,
        )
        self.assertTrue(state.center_activated)
        self.assertEqual(state.title, "Zoom")
        self.assertEqual(server.sensitivity, 0.0)  # still on

    def test_menu_button_sticky_then_pressed_again_closes_and_unmutes(self):
        server = self.default_start()
        self.run_steps(
            lambda: self.deliver(server, button(0, True)),
            lambda: self.deliver(server, button(0, False)),
            lambda: self.assertTrue(state.dialpad),
            lambda: self.deliver(server, button(0, True)),
            lambda: None,
            lambda: (
                self.assertFalse(state.dialpad),
                self.assertEqual(server.sensitivity, 1.0),
                self.assertIsNone(RestoreFile(self.restore_path).load()),
            ),
        )

    def test_tilt_highlights_sectors_and_a_twist_turns_the_selected_function(self):
        server = self.default_start()
        self.run_steps(
            lambda: self.deliver(server, button(0, True)),
            lambda: self.deliver(server, axis(5, 300)),  # right: 90 degrees, sector 1
            lambda: None,
            lambda: self.assertEqual(state.title, "Volume"),
            lambda: self.deliver(server, axis(5, 0)),
            lambda: self.deliver(server, button(0, False)),
            lambda: None,
            lambda: self.assertEqual((state.center_activated, state.title), (True, "Volume")),
            lambda: self.deliver(server, axis(4, -400)),  # full twist: about 300 degrees a second
            *self.pump(12),
        )
        self.run_queue()
        directions = {args[1] for args in self.loop.rotations}
        self.assertEqual(directions, {"clockwise"})
        self.assertGreaterEqual(len(self.loop.rotations), 3)

    def test_twist_the_other_way_turns_back_and_stops_when_released(self):
        server = self.default_start()
        self.run_steps(
            lambda: self.deliver(server, button(0, True)),
            lambda: self.deliver(server, axis(5, 300)),
            lambda: self.deliver(server, axis(5, 0)),
            lambda: self.deliver(server, button(0, False)),
            lambda: self.deliver(server, axis(4, 400)),
            *self.pump(12),
            lambda: self.deliver(server, axis(4, 0)),
            *self.pump(3),
        )
        self.run_queue()
        count = len(self.loop.rotations)
        self.assertGreaterEqual(count, 3)
        self.assertEqual({args[1] for args in self.loop.rotations}, {"counterclockwise"})
        self.run_steps(*self.pump(5))
        self.run_queue()
        self.assertEqual(len(self.loop.rotations), count)

    def test_twist_moves_the_highlight_in_the_menu_one_step_at_a_time(self):
        server = self.default_start()
        self.run_steps(
            lambda: self.deliver(server, button(0, True)),
            lambda: self.deliver(server, button(0, False)),
            lambda: self.deliver(server, axis(4, -400)),
            *self.pump(8),
        )
        self.assertIn(state.title, ("Zoom", "Volume", "Media"))
        self.assertFalse(state.center_activated)

    def test_list_tilt_steps_with_auto_repeat_and_the_group_button_releases_to_select(self):
        server = self.start_server()
        self.server = server
        # A button with a hold action (the default map has none: the device tells long presses itself).
        group_button = SpaceMouseButton(press=SpaceMouseAction("function", slot=1), hold=SpaceMouseAction("group"))
        self.load(self.config(server, buttons={"18": group_button}), app="org.gnome.Nautilus.desktop")
        self.run_steps(
            lambda: self.deliver(server, button(18, True)),
            *self.pump(10),  # the hold action (the first group) fires after 400 ms
            lambda: self.assertEqual(state.submenu, "Display"),
            lambda: self.deliver(server, axis(3, 300)),  # towards you: down the list
            lambda: None,
            lambda: self.assertEqual(state.title, "Mute"),
            *self.pump(6),
            lambda: self.assertEqual(state.title, "Volume"),  # repeated, stopped at the end
            lambda: self.deliver(server, axis(3, 0)),
            lambda: self.deliver(server, button(18, False)),
            lambda: None,
        )
        self.assertEqual((state.submenu, state.title), ("Display", "Volume"))
        self.assertTrue(state.center_activated)

    def test_function_button_enters_the_function_at_once(self):
        server = self.default_start()
        self.run_steps(
            lambda: self.deliver(server, button(12, True)),
            lambda: self.deliver(server, button(12, False)),  # tapped: the press action
            lambda: None,
        )
        self.assertEqual((state.dialpad, state.center_activated, state.title), (True, True, "Zoom"))

    def test_push_is_the_centre_button(self):
        server = self.default_start()
        self.run_steps(
            lambda: self.deliver(server, button(0, True)),
            lambda: self.deliver(server, axis(3, -300)),
            lambda: self.deliver(server, axis(3, 0)),
            lambda: self.deliver(server, button(0, False)),
            lambda: self.deliver(server, button(22, True)),  # Esc: back to the menu
            lambda: self.deliver(server, button(22, False)),
            lambda: self.assertFalse(state.center_activated),
            lambda: self.deliver(server, axis(3, -300)),  # highlight again
            lambda: self.deliver(server, axis(3, 0)),
            lambda: self.deliver(server, axis(1, -300)),   # push
            lambda: self.deliver(server, axis(1, 0)),     # let go: a tap selects
            lambda: None,
        )
        self.assertTrue(state.center_activated)
        self.assertEqual(state.title, "Zoom")

    def test_hold_of_the_push_goes_back(self):
        server = self.default_start()
        self.run_steps(
            lambda: self.deliver(server, button(12, True)),
            lambda: self.deliver(server, button(12, False)),
            lambda: self.deliver(server, axis(1, -300)),
            *self.pump(14),  # past the centre hold time (0.5 s)
            lambda: self.deliver(server, axis(1, 0)),
        )
        self.assertFalse(state.center_activated)

    def test_modifier_buttons_hold_their_key_while_down(self):
        self.autorun = True
        server = self.default_start()
        self.run_steps(
            lambda: self.deliver(server, button(25, True)),
            lambda: None,
            lambda: self.deliver(server, button(25, False)),
            lambda: None,
        )
        self.run_queue()
        self.assertEqual(self.loop.held, [(("KEY_LEFTCTRL",), True), (("KEY_LEFTCTRL",), False)])

    def test_unbound_buttons_do_nothing(self):
        server = self.default_start()
        self.run_steps(lambda: self.deliver(server, button(9, True)), lambda: self.deliver(server, button(9, False)))
        self.assertFalse(state.dialpad)

    def test_custom_buttons_and_a_profile_override(self):
        server = self.start_server()
        self.server = server
        config = self.config(server, buttons={
            "3": SpaceMouseButton(press=SpaceMouseAction("macro", keys=["KEY_F5"])),
            "4": SpaceMouseButton(press=SpaceMouseAction("macro", keys=["KEY_F6"])),
        })
        config.profiles[1].spacemouse_buttons = {"4": SpaceMouseButton(press=SpaceMouseAction("macro", keys=["KEY_F7"]))}
        self.load(config)
        self.run_steps(
            lambda: self.deliver(server, button(3, True)),
            lambda: self.deliver(server, button(4, True)),
            lambda: None,
        )
        self.run_queue()
        self.assertEqual([steps[0].keys for steps in self.loop.macros], [["KEY_F5"], ["KEY_F7"]])

    def test_lost_connection_releases_everything_and_reconnects(self):
        self.autorun = True
        server = self.default_start()
        self.run_steps(
            lambda: self.deliver(server, button(25, True)),
            lambda: self.deliver(server, button(0, True)),
            lambda: self.deliver(server, button(0, False)),
            lambda: None,
            lambda: (self.assertEqual(server.sensitivity, 0.0), server.drop_client()),
            *self.pump(50),  # the loss, two seconds of waiting, the new connection
        )
        self.run_queue()
        self.assertIn((("KEY_LEFTCTRL",), False), self.loop.held)
        source = self.source()
        self.assertEqual(server.connections, 2)  # found again after two seconds of search
        self.assertTrue(source.connected)
        self.assertEqual(server.evmask, 0x34)
        # The dial is still on: muted again. The new connection first gave back
        # what the lost one left (the saved sensitivity 1.0 is what it remembers).
        self.assertTrue(source.muted)
        self.assertEqual(source.saved_sensitivity, 1.0)
        self.assertEqual(server.sensitivity, 0.0)
        source.close()
        self.assertEqual(server.sensitivity, 1.0)
        self.assertIsNone(RestoreFile(self.restore_path).load())

    def test_unplugging_a_turned_spacemouse_stops_the_dial_and_lets_go_of_its_keys(self):
        self.autorun = True
        server = self.default_start()
        turned = []
        self.run_steps(
            lambda: self.deliver(server, button(25, True)),   # Ctrl
            lambda: self.deliver(server, button(0, True)),    # the menu
            lambda: self.deliver(server, axis(3, -300)),
            lambda: self.deliver(server, button(0, False)),   # chooses the top function
            lambda: self.deliver(server, axis(3, 0), axis(4, -400)),
            *self.pump(10),
            # spacenavd sends no zero axes and no button releases for a lost device.
            lambda: self.deliver(server, proto.pack_event(proto.UEV_DEV, proto.DEV_REMOVED, 0)),
            lambda: turned.append(len(self.loop.rotations)),
            *self.pump(20),
            lambda: turned.append(len(self.loop.rotations)),
        )
        self.run_queue()
        self.assertGreater(turned[0], 0)
        self.assertEqual(turned[1], turned[0])
        self.assertEqual(self.loop.held[-1], (("KEY_LEFTCTRL",), False))
        self.assertTrue(self.source().connected)
        self.assertEqual(self.source().physical_down, set())
        self.assertEqual(server.connections, 1)

    def test_waits_for_spacenavd_and_connects_when_it_starts(self):
        self.default_start()
        state.gui_config.spacemouse.socket = os.path.join(self.directory.name, "later.sock")
        self.load(state.gui_config)
        self.run_steps(*self.pump(3))
        self.assertFalse(self.source().connected)
        self.assertTrue(state.dialpad is False)

    def test_old_daemon_without_raw_events_uses_press_and_release(self):
        original = proto.HANDSHAKE_TIMEOUT, proto.HANDSHAKE_RETRY_TIMEOUT
        proto.HANDSHAKE_TIMEOUT = proto.HANDSHAKE_RETRY_TIMEOUT = 0.05
        self.addCleanup(lambda: (setattr(proto, "HANDSHAKE_TIMEOUT", original[0]), setattr(proto, "HANDSHAKE_RETRY_TIMEOUT", original[1])))
        server = self.start_server(version=None)
        self.server = server
        self.load(self.config(server))
        self.run_steps(
            lambda: None,
            lambda: self.deliver(server, proto.pack_event(proto.UEV_PRESS, 12)),
            lambda: self.deliver(server, proto.pack_event(proto.UEV_RELEASE, 12)),
            lambda: None,
        )
        self.assertEqual(self.source().client.proto, 0)
        self.assertEqual((state.dialpad, state.title), (True, "Zoom"))
        self.assertFalse(self.source().muted)  # nothing to mute with

    def test_hidden_buttons_are_mapped_away_and_restored(self):
        server = self.default_start(hide_buttons=True)
        self.run_steps(*self.pump(2))
        self.assertEqual(server.button_map.get(0), 63)
        self.assertEqual(server.button_map.get(25), 63)
        saved = RestoreFile(self.restore_path).load()
        self.assertEqual(saved["bnmap"]["0"], 0)
        self.source().close()
        self.assertEqual(server.button_map.get(0), 0)
        self.assertEqual(server.button_map.get(25), 25)
        self.assertIsNone(RestoreFile(self.restore_path).load())

    def test_not_muting_when_asked_not_to(self):
        server = self.default_start(mute_others=False)
        self.run_steps(lambda: self.deliver(server, button(0, True)), *self.pump(2))
        self.assertTrue(state.dialpad)
        self.assertEqual(server.sensitivity, 1.0)

    def test_a_mute_lease_silences_the_others_without_the_dial_even_when_not_muting(self):
        server = self.default_start(mute_others=False)
        lease = state.spacemouse_mute
        self.run_steps(
            lambda: None,
            lambda: lease.grant(3000, self.loop.clock),  # Control "mute:3000"
            lambda: None,
            lambda: (
                self.assertFalse(state.dialpad),
                self.assertEqual(server.sensitivity, 0.0),
                self.assertTrue(self.source().muted),
                self.assertEqual(RestoreFile(self.restore_path).load()["sensitivity"], 1.0),
            ),
            lambda: setattr(self.loop, "clock", self.loop.clock + 2.0),  # renewed in time: still muted
            lambda: lease.grant(3000, self.loop.clock),
            lambda: setattr(self.loop, "clock", self.loop.clock + 2.0),
            lambda: None,
            lambda: self.assertEqual(server.sensitivity, 0.0),
            lambda: setattr(self.loop, "clock", self.loop.clock + 3.5),  # not renewed: it runs out
            lambda: None,
            lambda: None,
            lambda: (
                self.assertEqual(server.sensitivity, 1.0),
                self.assertFalse(self.source().muted),
                self.assertIsNone(RestoreFile(self.restore_path).load()),
            ),
        )

    def test_mute_zero_ends_the_lease_at_once(self):
        server = self.default_start(mute_others=False)
        lease = state.spacemouse_mute
        self.run_steps(
            lambda: lease.grant(3000, self.loop.clock),
            lambda: None,
            lambda: None,
            lambda: self.assertEqual(server.sensitivity, 0.0),
            lambda: lease.grant(0, self.loop.clock),
            lambda: None,
            lambda: None,
            lambda: self.assertEqual(server.sensitivity, 1.0),
        )

    def test_the_dial_and_a_lease_both_hold_the_mute(self):
        server = self.default_start()
        lease = state.spacemouse_mute
        self.run_steps(
            lambda: lease.grant(3000, self.loop.clock),
            lambda: self.deliver(server, button(0, True)),  # the dial on
            lambda: None,
            lambda: lease.grant(0, self.loop.clock),  # the lease ends, the dial is still on
            lambda: None,
            lambda: None,
            lambda: (self.assertTrue(state.dialpad), self.assertEqual(server.sensitivity, 0.0)),
        )

    def test_a_lease_given_back_with_the_cleanup(self):
        server = self.default_start(mute_others=False)
        lease = state.spacemouse_mute
        self.run_steps(lambda: lease.grant(3000, self.loop.clock), *self.pump(3))
        self.assertEqual(server.sensitivity, 0.0)
        self.source().close()
        self.assertEqual(server.sensitivity, 1.0)
        self.assertIsNone(RestoreFile(self.restore_path).load())

    def test_cleanup_gives_the_daemon_back(self):
        server = self.default_start()
        self.run_steps(lambda: self.deliver(server, button(0, True)), *self.pump(2))
        self.assertEqual(server.sensitivity, 0.0)
        self.source().close()
        self.assertEqual(server.sensitivity, 1.0)
        self.assertIsNone(RestoreFile(self.restore_path).load())


class CombinedLoopTest(SpaceMouseTestCase):
    """The mouse and the SpaceMouse in one select loop."""

    def test_both_sources_drive_the_dial_the_mouse_opened(self):
        server = self.start_server()
        config = self.config(server)
        config.mouse.enabled = True
        config.mouse.toggle_key = "BTN_SIDE"
        self.load(config)
        mouse = FakeMouse(self.loop.calls)
        set_state(mouse_mode=True, mouse_device=mouse, mouse_file=FakeFile())

        def wheel(value):
            mouse.pending.append(InputEvent(EV_REL.REL_WHEEL, value))

        self.run_steps(
            lambda: mouse.pending.extend(InputEvent(EV_KEY.BTN_SIDE, value) for value in (1, 0)),
            lambda: None,
            lambda: self.deliver(server, axis(5, 300)),         # sector 1
            lambda: None,
            lambda: self.assertEqual(state.title, "Volume"),
            lambda: wheel(-1),                                  # the mouse wheel: next sector
            lambda: None,
            lambda: self.assertEqual(state.title, "Media"),
            lambda: self.deliver(server, axis(1, -300)),        # push the cap: select
            lambda: self.deliver(server, axis(1, 0)),
            lambda: None,
            lambda: self.assertTrue(state.center_activated),
            lambda: mouse.pending.append(InputEvent(EV_KEY.BTN_RIGHT, 1)),  # the mouse's right button: back
            lambda: None,
        )
        self.assertFalse(state.center_activated)
        self.assertEqual([source.name for source in state.input_sources], ["mouse", "spacemouse"])
        self.assertIn("grab", self.loop.calls)  # the dial is on: the mouse is grabbed
        self.assertEqual(server.sensitivity, 0.0)

    def test_the_mouse_stays_a_mouse_while_the_spacemouse_has_the_dial(self):
        server = self.start_server()
        config = self.config(server)
        config.mouse.enabled = True
        config.mouse.toggle_key = "BTN_SIDE"
        self.load(config)
        mouse = FakeMouse(self.loop.calls)
        set_state(mouse_mode=True, mouse_device=mouse, mouse_file=FakeFile())

        def click(key):
            mouse.pending.extend(InputEvent(key, value) for value in (1, 0))

        self.run_steps(
            lambda: self.deliver(server, button(0, True) + button(0, False)),  # Menu, tapped: the dial stays on
            lambda: self.deliver(server, axis(5, 300)),                        # sector 1
            lambda: None,
            lambda: self.assertEqual((state.dialpad, state.title), (True, "Volume")),
            lambda: mouse.pending.append(InputEvent(EV_REL.REL_WHEEL, -1)),
            lambda: click(EV_KEY.BTN_LEFT),
            lambda: None,
            lambda: self.assertEqual((state.title, state.center_activated), ("Volume", False)),
            lambda: self.assertNotIn("grab", self.loop.calls),
            lambda: click(EV_KEY.BTN_SIDE),                                    # its key still switches the dial off
            lambda: None,
            lambda: self.assertFalse(state.dialpad),
            lambda: click(EV_KEY.BTN_SIDE),                                    # and on: now it is the mouse's
            lambda: None,
            lambda: None,
        )
        self.assertTrue(state.dialpad)
        self.assertIn("grab", self.loop.calls)

    def test_the_mouse_alone_still_works_while_spacenavd_is_missing_and_reconnects_later(self):
        server = self.start_server()
        config = self.config(server)
        config.spacemouse.socket = os.path.join(self.directory.name, "absent.sock")
        config.mouse.enabled = True
        self.load(config)
        mouse = FakeMouse(self.loop.calls)
        set_state(mouse_mode=True, mouse_device=mouse, mouse_file=FakeFile())
        state.dialpad = True
        dial.show_initial_function_state()

        def wheel():
            mouse.pending.append(InputEvent(EV_REL.REL_WHEEL, -1))

        self.run_steps(wheel, lambda: None, *self.pump(3))
        self.assertEqual(state.title, "Zoom")
        self.assertFalse(self.source().connected)
        # spacenavd appears (its socket is where the config says)
        state.gui_config.spacemouse.socket = server.path
        self.source().settings.socket = server.path
        self.run_steps(*self.pump(60))  # about 3 s of polling
        self.assertTrue(self.source().connected)
        self.assertEqual(server.sensitivity, 0.0)  # the dial is on, so it is muted at once

    def test_the_mouse_going_away_does_not_stop_the_spacemouse(self):
        server = self.start_server()
        config = self.config(server)
        config.mouse.enabled = True
        self.load(config)
        mouse = FakeMouse(self.loop.calls)
        set_state(mouse_mode=True, mouse_device=mouse, mouse_file=FakeFile())

        def unplug():
            mouse.gone = True
            mouse.pending.append(InputEvent(EV_REL.REL_WHEEL, 1))

        self.run_steps(
            unplug,
            lambda: self.deliver(server, button(0, True)),
            lambda: None,
        )
        self.assertIsNone(state.mouse_device)
        self.assertTrue(state.dialpad)
        self.assertTrue(self.source().connected)


class DroppingDaemon(FakeSpacenavd):
    """Answers the handshake and hangs up at once."""

    def handle(self, client):
        try:
            self.read_exact(client, 4)
            client.sendall(struct.pack("=i", proto.REQ_TAG | proto.REQ_CHANGE_PROTO | 1))
            client.shutdown(socket.SHUT_RDWR)
            client.close()
        except OSError:
            pass


class ReviewFixesTest(SpaceMouseTestCase):
    """Regression tests for the problems found in the review of stage 1."""

    def default_start(self, **kwargs):
        server = self.start_server()
        self.load(self.config(server, **kwargs))
        return server

    # 2. a daemon that goes away right after connecting must not stop the driver
    def test_daemon_hanging_up_after_the_handshake_does_not_stop_the_loop(self):
        server = DroppingDaemon(self.directory.name)
        self.addCleanup(server.stop)
        self.load(self.config(server))
        passes = []
        self.run_steps(*[lambda: passes.append(1) for _ in range(5)])
        self.assertEqual(len(passes), 5)
        self.assertFalse(self.source().connected)

    def test_an_os_error_while_searching_is_a_lost_source_not_a_dead_driver(self):
        self.default_start()
        calls = []

        class Boom(proto.SpacenavClient):
            def connect(self, _paths):
                calls.append(1)
                raise BrokenPipeError(32, "Broken pipe")

        self.replace(spacemouse, SpacenavClient=Boom)
        passes = []
        self.run_steps(*[lambda: passes.append(1) for _ in range(5)])
        self.assertEqual(len(passes), 5)
        self.assertEqual(len(calls), 1)  # asked once, then waits two seconds

    # 3. a push that chose something clears the opener
    def test_push_selection_after_a_sticky_menu_leaves_no_opener(self):
        server = self.default_start()
        self.run_steps(
            lambda: self.deliver(server, button(0, True)),
            lambda: self.deliver(server, button(0, False)),  # sticky menu
            lambda: self.deliver(server, axis(3, -300)),     # highlight
            lambda: self.deliver(server, axis(3, 0)),
            lambda: self.deliver(server, axis(1, -300)),
            lambda: self.deliver(server, axis(1, 0)),        # push: enters the function
            lambda: None,
            lambda: (self.assertTrue(state.center_activated), self.assertIsNone(self.source().buttons.opener)),
            lambda: self.deliver(server, button(0, True)),   # Menu again: closes the dial
            lambda: self.deliver(server, button(0, False)),
            lambda: None,
        )
        self.assertFalse(state.dialpad)

    def test_opener_held_push_and_release_selects_once(self):
        server = self.default_start()
        selected = []
        original = dial.tap_center
        self.replace(dial, tap_center=lambda: selected.append(1) or original())
        self.run_steps(
            lambda: self.deliver(server, button(0, True)),
            lambda: self.deliver(server, axis(3, -300)),
            lambda: self.deliver(server, axis(3, 0)),
            lambda: self.deliver(server, axis(1, -300)),
            lambda: self.deliver(server, axis(1, 0)),        # the push selects
            lambda: self.deliver(server, button(0, False)),  # releasing the opener must not select again
            lambda: None,
        )
        self.assertEqual(selected, [])
        self.assertTrue(state.center_activated)

    def test_push_that_opens_a_group_keeps_the_opener(self):
        server = self.start_server()
        self.load(self.config(server), app="org.gnome.Nautilus.desktop")
        self.run_steps(
            lambda: self.deliver(server, button(0, True)),
            lambda: self.deliver(server, axis(3, 300)),  # down and right: sector 1, the group
            lambda: self.deliver(server, axis(5, 300)),
            lambda: self.deliver(server, axis(3, 0)),
            lambda: self.deliver(server, axis(5, 0)),
            lambda: None,
            lambda: self.assertEqual(state.title, "Display"),
            lambda: self.deliver(server, axis(1, -300)),
            lambda: self.deliver(server, axis(1, 0)),
            lambda: None,
            lambda: (
                self.assertEqual(state.submenu, "Display"),
                self.assertEqual(self.source().buttons.opener, 0),
            ),
        )

    # 4. modifier release order
    def test_lost_connection_releases_modifiers_through_the_action_queue(self):
        self.autorun = True
        server = self.default_start()
        self.run_steps(
            lambda: self.deliver(server, button(25, True)),
            lambda: None,
            lambda: server.drop_client(),
            lambda: None,
            lambda: None,
        )
        self.run_queue()
        self.assertEqual(self.loop.held, [(("KEY_LEFTCTRL",), True), (("KEY_LEFTCTRL",), False)])
        self.assertEqual(state.spacemouse_held_keys, set())

    def test_scroll_steps_do_not_let_go_of_a_key_a_button_holds(self):
        released = []
        key, other = EV_KEY.KEY_LEFTCTRL, EV_KEY.KEY_LEFTSHIFT
        self.replace(virtual_device, SCROLL_MODIFIER_RELEASE_SECONDS=60, set_keys_held=lambda keys, pressed: (
            released.append((tuple(k.name for k in keys), pressed))))
        state.spacemouse_held_keys = {key}
        virtual_device.hold_scroll_modifiers([key, other])
        virtual_device.release_scroll_modifiers()
        self.assertEqual(released[-1], (("KEY_LEFTSHIFT",), False))  # the button's Ctrl stays down
        virtual_device.hold_scroll_modifiers([key])
        virtual_device.hold_scroll_modifiers([other])  # changes the held set: Ctrl is not released
        self.assertNotIn((("KEY_LEFTCTRL",), False), released)
        state.spacemouse_held_keys.clear()
        virtual_device.release_scroll_modifiers()
        virtual_device.hold_scroll_modifiers([key])
        virtual_device.release_scroll_modifiers()
        self.assertIn((("KEY_LEFTCTRL",), False), released)

    # 5. a stale slice
    def test_tilting_to_the_same_sector_after_a_twist_or_the_dead_zone_highlights_again(self):
        server = self.default_start()
        seen = []
        note = lambda tag: (lambda: seen.append((tag, state.title)))
        self.run_steps(
            lambda: self.deliver(server, button(0, True)),
            lambda: self.deliver(server, button(0, False)),
            lambda: self.deliver(server, axis(3, -300)), lambda: None, note("tilt up"),
            lambda: self.deliver(server, axis(3, 0)), lambda: None,
            lambda: self.deliver(server, axis(3, -300)), lambda: None, note("up again"),  # after the dead zone
            lambda: self.deliver(server, axis(3, 0)),
            lambda: self.deliver(server, axis(4, -400)),
            *self.pump(14),
            lambda: self.deliver(server, axis(4, 0)), lambda: None, note("after twist"),
            lambda: self.deliver(server, axis(3, -300)), lambda: None, lambda: None, note("tilt up after twist"),
            lambda: self.deliver(server, axis(3, 0)),
        )
        self.assertEqual(dict(seen)["tilt up"], "Zoom")
        self.assertEqual(dict(seen)["up again"], "Zoom")
        self.assertNotEqual(dict(seen)["after twist"], "Zoom")
        self.assertEqual(dict(seen)["tilt up after twist"], "Zoom")

    # 6. a waiting opener counts as a gesture
    def test_opener_held_for_release_to_select_blocks_config_changes(self):
        server = self.default_start()
        gestures = []
        self.replace(updates, process_pending_driver_updates=lambda gesture_idle=True: gestures.append(gesture_idle))
        self.run_steps(
            lambda: self.deliver(server, button(0, True)),
            lambda: self.deliver(server, axis(3, -300)),
            lambda: self.deliver(server, button(0, False)),
            lambda: None,
            lambda: self.deliver(server, button(25, True)),  # a held Ctrl is no gesture
            lambda: None,
            lambda: self.deliver(server, button(25, False)),
        )
        self.assertFalse(gestures[1])          # the opener is down
        self.assertTrue(gestures[3])           # let go
        self.assertTrue(gestures[5])           # only a modifier is held
        self.assertTrue(gestures[-1])

    # 7. leftovers and the hidden-button fallback
    def restore_at_start(self, server, socket_path=None):
        config = self.config(server)
        config.spacemouse.socket = socket_path or server.path
        state.gui_config = config
        self.replace(spacemouse, SPACENAV_RESTORE_FILE=self.restore_path,
                     socket_candidates=lambda configured, _environ, _rc: [configured])
        spacemouse.restore_spacenav_at_start()

    def test_driver_start_gives_back_what_a_killed_run_left_even_with_the_mode_off(self):
        server = self.start_server()
        server.sensitivity = 0.0
        server.button_map = {0: 63}
        RestoreFile(self.restore_path).save({"sensitivity": 0.7, "bnmap": {"0": 0}})
        self.restore_at_start(server)
        self.assertAlmostEqual(server.sensitivity, 0.7, places=5)
        self.assertEqual(server.button_map[0], 0)
        self.assertIsNone(RestoreFile(self.restore_path).load())

    def test_driver_start_keeps_the_file_when_spacenavd_is_not_there(self):
        server = self.start_server()
        RestoreFile(self.restore_path).save({"sensitivity": 0.7})
        self.restore_at_start(server, os.path.join(self.directory.name, "nothing.sock"))
        self.assertEqual(RestoreFile(self.restore_path).load(), {"sensitivity": 0.7})

    def test_driver_start_keeps_the_file_when_spacenavd_does_not_answer(self):
        server = self.start_server()
        server.sensitivity = 0.0
        server.silent = {proto.REQ_GCFG_SENS}
        RestoreFile(self.restore_path).save({"sensitivity": 0.7})
        self.restore_at_start(server)
        self.assertEqual(RestoreFile(self.restore_path).load(), {"sensitivity": 0.7})

    def test_a_slow_spacenavd_gets_its_settings_back_at_a_later_connection(self):
        server = self.start_server()
        server.sensitivity = 0.0
        server.silent = {proto.REQ_GCFG_SENS}
        RestoreFile(self.restore_path).save({"sensitivity": 0.7})
        self.load(self.config(server))
        self.run_steps(
            lambda: self.assertFalse(self.source().connected),
            lambda: server.silent.clear(),
            *self.pump(50),
        )
        self.assertTrue(self.source().connected)
        self.assertAlmostEqual(server.sensitivity, 0.7, places=5)
        self.assertIsNone(RestoreFile(self.restore_path).load())

    def test_driver_start_without_a_file_does_not_connect(self):
        server = self.start_server()
        self.restore_at_start(server)
        self.assertEqual(server.connections, 0)

    def test_a_button_already_hidden_by_an_earlier_run_is_given_back_as_itself(self):
        server = self.start_server()
        server.button_map = {0: 63, 17: 63, 22: 5}
        self.load(self.config(server, hide_buttons=True))
        self.run_steps(*self.pump(2))
        self.assertEqual(self.source().hidden[0], 0)
        self.assertEqual(self.source().hidden[17], 17)
        self.assertEqual(self.source().hidden[22], 5)
        self.source().close()
        self.assertEqual((server.button_map[0], server.button_map[17], server.button_map[22]), (0, 17, 5))


class HoldKeysLoopTest(SpaceMouseTestCase):
    """key_hold, none and hide_buttons for the active profile."""

    def start(self, global_buttons=None, krita=None, files=None, **kwargs):
        server = self.start_server()
        config = self.config(server, buttons=global_buttons or {}, **kwargs)
        config.profiles[1].spacemouse_buttons = krita or {}
        config.profiles[2].spacemouse_buttons = files or {}
        self.load(config)
        return server

    def test_key_hold_press_keeps_the_keys_down_while_the_button_is_down(self):
        self.autorun = True
        server = self.start({"3": SpaceMouseButton(press=SpaceMouseAction("key_hold", keys=["KEY_Z"])),
                             "4": SpaceMouseButton(press=SpaceMouseAction("key_hold", keys=["KEY_LEFTCTRL", "KEY_TAB"]))})
        self.run_steps(
            lambda: self.deliver(server, button(3, True)),
            lambda: self.deliver(server, button(4, True)),
            lambda: None,
            lambda: self.deliver(server, button(4, False)),
            lambda: self.deliver(server, button(3, False)),
            lambda: None,
        )
        self.run_queue()
        self.assertEqual(self.loop.held, [
            (("KEY_Z",), True), (("KEY_LEFTCTRL", "KEY_TAB"), True),
            (("KEY_LEFTCTRL", "KEY_TAB"), False), (("KEY_Z",), False),
        ])
        self.assertEqual(state.spacemouse_held_keys, set())

    def test_key_hold_as_a_hold_action_goes_down_after_the_hold_time(self):
        self.autorun = True
        server = self.start({"3": SpaceMouseButton(press=SpaceMouseAction("macro", keys=["KEY_F5"]),
                                                   hold=SpaceMouseAction("key_hold", keys=["KEY_Z"]))})
        self.run_steps(
            lambda: self.deliver(server, button(3, True)),
            *self.pump(12),  # past 400 ms
            lambda: self.deliver(server, button(3, False)),
            lambda: None,
        )
        self.run_queue()
        self.assertEqual(self.loop.held, [(("KEY_Z",), True), (("KEY_Z",), False)])
        self.assertEqual(self.loop.macros, [])  # the hold replaced the press

    def test_a_key_two_buttons_hold_goes_up_with_the_last(self):
        self.autorun = True
        server = self.start({"3": SpaceMouseButton(press=SpaceMouseAction("key_hold", keys=["KEY_Z"])),
                             "4": SpaceMouseButton(press=SpaceMouseAction("key_hold", keys=["KEY_Z"]))})
        self.run_steps(
            lambda: self.deliver(server, button(3, True)),
            lambda: self.deliver(server, button(4, True)),
            lambda: self.deliver(server, button(3, False)),
            lambda: None,
            lambda: self.deliver(server, button(4, False)),
            lambda: None,
        )
        self.run_queue()
        self.assertEqual(self.loop.held, [(("KEY_Z",), True), (("KEY_Z",), False)])

    def test_lost_connection_lets_go_of_key_hold_keys_through_the_queue(self):
        self.autorun = True
        server = self.start({"3": SpaceMouseButton(press=SpaceMouseAction("key_hold", keys=["KEY_Z"]))})
        self.run_steps(
            lambda: self.deliver(server, button(3, True)),
            lambda: None,
            lambda: server.drop_client(),
            lambda: None,
            lambda: None,
        )
        self.run_queue()
        self.assertEqual(self.loop.held, [(("KEY_Z",), True), (("KEY_Z",), False)])

    def test_the_keys_are_known_to_the_virtual_keyboard(self):
        from config.schema import spacemouse_hold_keys
        self.start({"3": SpaceMouseButton(press=SpaceMouseAction("key_hold", keys=["KEY_Z", "KEY_TAB"]))})
        self.assertEqual(spacemouse_hold_keys(state.gui_config), {"KEY_Z", "KEY_TAB"})

    def test_a_profile_none_beats_the_global_binding(self):
        server = self.start(krita={"22": SpaceMouseButton(press=SpaceMouseAction("none"))})
        self.run_steps(
            lambda: self.deliver(server, button(12, True)),   # enters the first function
            lambda: self.deliver(server, button(12, False)),
            lambda: self.deliver(server, button(22, True)),   # Esc is none here: no "back"
            lambda: self.deliver(server, button(22, False)),
            lambda: None,
        )
        self.assertTrue(state.center_activated)
        self.assertEqual(spacemouse.spacemouse_binding(22).press.type, "none")

    def test_hide_buttons_follows_the_profile_and_restores_everything_on_exit(self):
        files_bind = {"4": SpaceMouseButton(press=SpaceMouseAction("macro", keys=["KEY_F5"]))}
        krita_bind = {"3": SpaceMouseButton(press=SpaceMouseAction("macro", keys=["KEY_F6"])),
                      "22": SpaceMouseButton(press=SpaceMouseAction("none")),
                      "12": SpaceMouseButton(press=SpaceMouseAction("none"), hold=SpaceMouseAction("none"))}
        server = self.start(krita=krita_bind, files=files_bind, hide_buttons=True)
        default_bound = {0, *range(12, 28), 29, 30}
        hidden = lambda: {b for b, m in server.button_map.items() if m == 63}
        self.run_steps(
            lambda: None,
            lambda: self.assertEqual(hidden(), (default_bound - {12, 22}) | {3}),  # Krita: none is not hidden
            lambda: window.window_was_changed("org.gnome.Nautilus.desktop"),
            lambda: None,
            lambda: self.assertEqual(hidden(), default_bound | {4}),
            lambda: window.window_was_changed("org.kde.krita.desktop"),
            lambda: None,
            lambda: self.assertEqual(hidden(), (default_bound - {12, 22}) | {3}),
            lambda: self.assertEqual(server.button_map.get(4, 4), 4),  # Nautilus' button given back
            lambda: self.assertEqual(RestoreFile(self.restore_path).load()["bnmap"]["3"], 3),
        )
        self.source().close()
        self.assertEqual(hidden(), set())
        self.assertIsNone(RestoreFile(self.restore_path).load())

    def test_hidden_buttons_still_arrive_as_raw_buttons(self):
        server = self.start(hide_buttons=True)
        self.run_steps(
            lambda: None,
            lambda: self.assertEqual(server.button_map.get(0), 63),
            lambda: self.deliver(server, button(0, True)),  # the raw event is what arrives
            lambda: None,
        )
        self.assertTrue(state.dialpad)

    def test_hide_buttons_off_hides_nothing_and_reload_follows_the_setting(self):
        server = self.start()
        self.run_steps(
            lambda: None,
            lambda: self.assertEqual(server.button_map, {}),
            lambda: state.gui_config.spacemouse.__setattr__("hide_buttons", True),
            lambda: set_state(gui_config=__import__("copy").copy(state.gui_config)),
            lambda: None,
            lambda: self.assertIn(0, server.button_map),
        )

    def test_the_defaults_and_the_hidden_buttons_follow_the_device(self):
        server = self.start(hide_buttons=True)

        def swap():
            server.device_name = "3Dconnexion SpaceMouse Pro"
            self.deliver(server, proto.pack_event(proto.UEV_DEV, proto.DEV_ADDED, 0))

        def hidden():
            return {number for number, mapped in server.button_map.items() if mapped == 63}

        self.run_steps(
            *self.pump(2),
            lambda: self.assertEqual(hidden(), {int(number) for number in default_spacemouse_buttons()}),
            swap,
            *self.pump(3),
            # Keys 1-4, Menu, Lock, Esc, Alt, Shift and Ctrl of a SpaceMouse Pro; not its view keys.
            lambda: self.assertEqual(hidden(), {0, 1, 2, 3, 4, 10, 11, 12, 13, 14}),
            lambda: self.deliver(server, button(4, True), button(4, False)),
            lambda: None,
        )
        self.assertTrue(state.dialpad)  # its Menu button opens the dial
        self.assertFalse(state.center_activated)


class SecondReviewTest(SpaceMouseTestCase):
    """Regression tests for the second review of stage 1."""

    def start(self, **kwargs):
        server = self.start_server()
        self.load(self.config(server, **kwargs))
        return server

    # 1. holding Menu, pressing Ctrl, tilting, releasing both: selects
    def test_menu_held_with_ctrl_pressed_still_selects_on_release(self):
        server = self.start()
        self.run_steps(
            lambda: self.deliver(server, button(0, True)),
            lambda: self.deliver(server, button(25, True)),   # Ctrl
            lambda: self.deliver(server, axis(3, -300)),      # tilt: highlights Zoom
            lambda: self.deliver(server, axis(3, 0)),
            lambda: self.deliver(server, button(25, False)),
            lambda: self.deliver(server, button(0, False)),
            lambda: None,
        )
        self.assertTrue(state.center_activated)
        self.assertEqual(state.title, "Zoom")

    # 2. press and release jobs that run late, twice or in the wrong order
    def test_key_jobs_running_out_of_order_never_leave_a_key_stuck(self):
        server = self.start(buttons={"3": SpaceMouseButton(press=SpaceMouseAction("key_hold", keys=["KEY_Z"]))})
        self.run_steps(
            lambda: self.deliver(server, button(3, True)),
            lambda: self.deliver(server, button(3, False)),
            lambda: None,
        )
        jobs = list(self.queued)
        self.assertGreaterEqual(len(jobs), 2)
        self.queued.clear()
        for job in reversed(jobs):  # the overflow thread of a full queue ran the release first
            job()
        for job in jobs:
            job()
        pressed = 0
        for keys, down in self.loop.held:
            pressed += len(keys) if down else -len(keys)
        self.assertEqual(pressed, 0)
        self.assertEqual(state.spacemouse_applied_keys, [])

    def test_a_key_held_by_a_scroll_step_is_not_released_by_a_button(self):
        server = self.start()
        state.scroll_modifiers_held.append(EV_KEY.KEY_LEFTCTRL)
        self.autorun = True
        self.loop.autorun = True
        self.run_steps(
            lambda: self.deliver(server, button(25, True)),
            lambda: None,
            lambda: self.deliver(server, button(25, False)),
            lambda: None,
        )
        self.assertNotIn((("KEY_LEFTCTRL",), False), self.loop.held)
        self.assertEqual(state.spacemouse_applied_keys, [])

    # 3. the restore file knows the originals before the mapping changes
    def test_the_original_mapping_is_saved_before_a_button_is_hidden(self):
        server = self.start_server()
        server.button_map = {0: 5}
        seen = []
        server.on_set_bnmap = lambda button_, mapped: seen.append(
            (button_, mapped, (RestoreFile(self.restore_path).load() or {}).get("bnmap", {}).get(str(button_))))
        self.load(self.config(server, hide_buttons=True))
        self.run_steps(*self.pump(2))
        hide = [entry for entry in seen if entry[0] == 0 and entry[1] == 63]
        self.assertEqual(hide, [(0, 63, 5)])

    def test_buttons_that_cannot_be_given_back_stay_in_the_restore_file(self):
        server = self.start_server()
        self.load(self.config(server, hide_buttons=True))
        self.run_steps(*self.pump(2))
        server.refuse_bnmap_values = set(range(0, 63))  # only 63 is accepted now
        self.source().close()
        saved = RestoreFile(self.restore_path).load()
        self.assertTrue(saved and saved["bnmap"]["0"] == 0 and "17" in saved["bnmap"])

    # 8. a button that is down keeps its mapping until it is up
    def test_mapping_of_a_button_that_is_down_waits_for_its_release(self):
        server = self.start_server()
        config = self.config(server, hide_buttons=True)
        config.profiles[2].spacemouse_buttons = {"4": SpaceMouseButton(press=SpaceMouseAction("macro", keys=["KEY_F5"]))}
        self.load(config, app="org.gnome.Nautilus.desktop")
        self.run_steps(
            lambda: None,
            lambda: self.assertEqual(server.button_map.get(4), 63),
            lambda: self.deliver(server, button(4, True)),
            lambda: window.window_was_changed("org.kde.krita.desktop"),  # button 4 is unbound there
            lambda: None,
            lambda: self.assertEqual(server.button_map.get(4), 63),   # still down: kept
            lambda: self.deliver(server, button(4, False)),
            lambda: None,
            lambda: None,
            lambda: self.assertEqual(server.button_map.get(4, 4), 4),  # given back after the release
        )

    def test_a_button_pressed_in_the_new_profile_waits_before_it_is_hidden(self):
        server = self.start_server()
        config = self.config(server, hide_buttons=True)
        config.profiles[1].spacemouse_buttons = {"4": SpaceMouseButton(press=SpaceMouseAction("macro", keys=["KEY_F6"]))}
        self.load(config, app="org.gnome.Nautilus.desktop")
        self.run_steps(
            lambda: None,
            lambda: self.assertNotEqual(server.button_map.get(4), 63),
            lambda: self.deliver(server, button(4, True)),
            lambda: window.window_was_changed("org.kde.krita.desktop"),
            lambda: None,
            lambda: self.assertNotEqual(server.button_map.get(4), 63),
            lambda: self.deliver(server, button(4, False)),
            lambda: None,
            lambda: None,
            lambda: self.assertEqual(server.button_map.get(4), 63),
        )


if __name__ == "__main__":
    unittest.main()
