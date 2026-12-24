"""A locked session, or one behind another user's: the dial is off and stays off."""

import unittest

from config.presets import volume
from config.schema import DialPadConfig, Profile, SpaceMouseAction, SpaceMouseButton
from desktop.login_session import LoginSession
from driver import dial, loops, remote, spacemouse, updates
from driver.state import state
from tests.driver_case import DialCase, DriverTestCase, set_state

try:
    from gi.repository import GLib
except ImportError:
    GLib = None

SESSION = "/org/freedesktop/login1/session/_38"


class FakeLogind:
    """The connection to a system bus whose logind has one graphical session of the user."""

    def __init__(self, **properties):
        self.sessions = {SESSION: {"Active": True, "LockedHint": False, **properties}}
        self.display = SESSION

    def call_sync(self, _service, path, _interface, _method, parameters, *_rest):
        name = parameters.unpack()[1]
        value = GLib.Variant("(so)", ("8", self.display)) if name == "Display" else GLib.Variant("b", self.sessions[path][name])
        return GLib.Variant("(v)", (value,))

    def signal_subscribe(self, _service, _interface, _signal, path, _arg, _flags, callback):
        self.path, self.callback = path, callback

    def change(self, path=SESSION, **values):
        self.sessions.setdefault(path, {}).update(values)
        self.tell(path)

    def tell(self, path):
        if self.path in (None, path):
            self.callback(self, "", path, "", "PropertiesChanged", None)


@unittest.skipIf(GLib is None, "PyGObject is not installed")
class LoginSessionTest(DriverTestCase):
    def follow(self, logind):
        seen = []
        LoginSession(seen.append, connection_factory=lambda: logind)
        return seen

    def test_locking_and_switching_users_are_told_once(self):
        logind = FakeLogind()
        seen = self.follow(logind)
        self.assertEqual(seen, [])
        logind.change(LockedHint=True)
        logind.change(Active=False)
        logind.change(LockedHint=False)
        self.assertEqual(seen, [True])
        logind.change(Active=True)
        logind.change(IdleHint=True)
        logind.change(path="/another/users/session", Active=False)
        self.assertEqual(seen, [True, False])

    def test_the_next_login_counts_not_a_session_that_ended_locked(self):
        logind = FakeLogind(Active=False, LockedHint=True)
        seen = self.follow(logind)
        logind.display = "/the/new/session"
        logind.change(path=logind.display, Active=True, LockedHint=False)
        self.assertEqual(seen, [True, False])
        # Logged out: the user has no graphical session.
        logind.display = "/"
        logind.tell("/org/freedesktop/login1/user/_1000")
        self.assertEqual(seen, [True, False])

    def test_a_session_left_before_the_start_is_told_at_once(self):
        self.assertEqual(self.follow(FakeLogind(LockedHint=True)), [True])

    def test_without_logind_the_user_is_there(self):
        def no_bus():
            raise OSError("no system bus")
        seen = []
        self.assertFalse(LoginSession(seen.append, connection_factory=no_bus).away)
        self.assertEqual(seen, [])


class AwayTest(DialCase):
    def setUp(self):
        super().setUp()
        buttons = {"1": SpaceMouseButton(press=SpaceMouseAction("dial"))}
        self.load_dial(DialPadConfig(profiles=[Profile(name="Default", segments=[volume()], spacemouse_buttons=buttons)]))
        self.focus(None)
        self.replace(dial.hardware, send_value_to_touchpad=lambda _value: True)
        self.replace(dial.config_file, config_set=lambda *_args: None)

    def test_the_dial_goes_off_and_nothing_switches_it_on(self):
        remote.on_session_change(True)
        self.assertTrue(state.dialpad)  # the input loop switches it, between gestures
        updates.process_pending_driver_updates()
        self.assertFalse(state.dialpad)
        dial.toggle_top_right_icon(state.dialpad)
        self.assertFalse(state.dialpad)
        loops.physical_dial_event(1, None)
        self.assertEqual((state.dialpad, state.title), (False, None))
        remote.on_session_change(False)
        updates.process_pending_driver_updates()
        self.assertFalse(state.dialpad)  # it does not come back by itself
        dial.toggle_top_right_icon(state.dialpad)
        self.assertTrue(state.dialpad)

    def test_a_spacemouse_button_does_nothing(self):
        ran = []
        self.replace(spacemouse, run_spacemouse_action=ran.append)
        set_state(gui_config=DialPadConfig())
        source = spacemouse.SpaceMouseSource(loops.sources.CenterGesture())
        for away in (True, False):
            state.session_away = away
            source.button(1, True, 10.0)
            source.button(1, False, 10.1)
            self.assertEqual(len(ran), 0 if away else 1)


if __name__ == "__main__":
    unittest.main()
