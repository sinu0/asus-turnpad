"""The SpaceMouse source when spacenavd hangs, answers late or starts again, and
when the device itself comes and goes (against a fake spacenavd)."""

import time as real_time
import unittest

import spacenav_client as proto
from restore_file import RestoreFile
from tests.driver_case import set_state
from tests.test_spacemouse_loop import SpaceMouseTestCase, button


def device_event(kind):
    return proto.pack_event(proto.UEV_DEV, kind)


class RecoveryCase(SpaceMouseTestCase):
    def setUp(self):
        super().setUp()
        self.replace(proto, HANDSHAKE_TIMEOUT=0.05, HANDSHAKE_RETRY_TIMEOUT=0.05, REQUEST_TIMEOUT=0.05)

    def start(self, **kwargs):
        server = self.start_server()
        self.load(self.config(server, **kwargs))
        return server

    def saved(self):
        return RestoreFile(self.restore_path).load()

    def leave(self, **entry):
        RestoreFile(self.restore_path).save(entry)


class HangingDaemonTest(RecoveryCase):
    def test_a_hanging_daemon_costs_one_wait_and_works_again_when_it_is_back(self):
        server = self.start()
        passes = []

        def passed():
            passes.append(real_time.monotonic())

        self.run_steps(
            server.awake.clear,
            lambda: set_state(dialpad=True),  # muting is not answered
            *[passed] * 30,  # 1.5 s of the loop's clock: not looked for again yet
            lambda: self.assertFalse(self.source().connected),
            *self.pump(50),  # looked for again and not taken for an old daemon
            lambda: self.assertFalse(self.source().connected),
            server.awake.set,
            *self.pump(50),
            lambda: self.assertTrue(self.source().connected),
            lambda: self.deliver(server, button(0, True)),
            *self.pump(2),
        )
        self.assertLess(passes[-1] - passes[1], 0.05)
        self.assertEqual(self.source().client.proto, 1)
        self.assertEqual(self.loop.calls, ["toggle"])  # the Menu button closed the dial

    def test_a_daemon_too_busy_at_the_start_is_not_an_old_one(self):
        server = self.start()
        server.awake.clear()
        self.run_steps(
            lambda: self.assertEqual((self.source().connected, self.source().client.proto), (True, 0)),
            lambda: (server.awake.set(), real_time.sleep(0.05)),
            *self.pump(50),
            lambda: self.deliver(server, button(0, True)),
            *self.pump(2),
        )
        self.assertEqual(self.source().client.proto, 1)
        self.assertEqual(self.loop.calls, ["toggle"])


class LeftoversTest(RecoveryCase):
    """What the restore file gives back, and when it does not."""

    def sensitivity_after_a_run_on_a_muted_daemon(self, **settings):
        server = self.start(**settings)
        server.sensitivity = 0.0
        self.run_steps(lambda: set_state(dialpad=True), *self.pump(3))
        self.source().close()
        return server.sensitivity

    def test_a_muted_daemon_without_an_entry_is_not_left_muted(self):
        self.assertEqual(self.sensitivity_after_a_run_on_a_muted_daemon(), 1.0)

    def test_nor_with_a_cap_motion_of_ones_own(self):
        self.assertEqual(self.sensitivity_after_a_run_on_a_muted_daemon(motion={"sensitivity": 2.0}), 1.0)

    def test_an_entry_of_an_older_version_that_saved_the_mute_itself(self):
        server = self.start()
        server.sensitivity = 0.0
        self.leave(sensitivity=0.0)
        self.run_steps(*self.pump(2))
        self.assertEqual(server.sensitivity, 1.0)

    def test_a_daemon_started_again_keeps_its_new_settings(self):
        server = self.start(hide_buttons=True, motion={"sensitivity": 2.0})
        pids = [100]
        self.replace(proto.SpacenavClient, daemon_pid=lambda _client: pids[0])

        def restart():
            pids[0] = 200
            server.sensitivity, server.invert, server.button_map = 0.5, [1, 0, 0, 0, 0, 0], {0: 5}
            server.drop_client()

        self.run_steps(
            lambda: None,
            lambda: self.assertEqual((self.saved()["pid"], server.sensitivity), (100, 2.0)),
            restart,
            *self.pump(50),
            lambda: self.assertEqual((server.sensitivity, server.invert[0], server.button_map[0]), (1.0, 1, 63)),
        )
        self.source().close()
        self.assertEqual((server.sensitivity, server.invert[0], server.button_map[0]), (0.5, 1, 5))

    def test_an_entry_without_a_process_is_given_back(self):
        server = self.start()
        server.button_map = {0: 63}
        self.leave(bnmap={"0": 0})
        self.run_steps(*self.pump(2))
        self.assertEqual(server.button_map[0], 0)
        self.assertIsNone(self.saved())

    def test_a_damaged_button_map_does_no_harm(self):
        self.start()
        self.leave(bnmap=[1])
        self.run_steps(*self.pump(2))
        self.assertTrue(self.source().connected)
        self.assertIsNone(self.saved())


class DevicePresenceTest(RecoveryCase):
    def test_the_name_follows_the_device(self):
        server = self.start()
        server.device_name = ""
        names = []

        def name():
            names.append(self.source().device_name)

        def plug(device_name, kind):
            def step():
                server.device_name = device_name
                self.deliver(server, device_event(kind))
            return step

        self.run_steps(
            name,
            plug("3Dconnexion  SpaceMouse Compact", proto.DEV_ADDED), lambda: None, name,
            plug("", proto.DEV_REMOVED), lambda: None, name,
        )
        self.assertEqual(names, ["", "3Dconnexion SpaceMouse Compact", ""])
        self.assertTrue(self.source().connected)


if __name__ == "__main__":
    unittest.main()
