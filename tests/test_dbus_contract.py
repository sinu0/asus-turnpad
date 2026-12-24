"""Every program that talks to the driver uses the interface dialpad_dbus.py has.

The driver, the Shell extension, the layer-shell dial, the SpaceMouse screen
and the settings app are installed and restarted apart, and D-Bus tells a
wrong name or type only at run time. So their calls and signal subscriptions
are read from the source and compared with the driver's interface XML.
"""

import ast
import re
import unittest
from pathlib import Path

try:
    import dialpad_dbus
except (ImportError, ValueError):
    dialpad_dbus = None

from overlay import look

ROOT = Path(__file__).resolve().parents[1]
EXTENSION_JS = (ROOT / "gnome" / "extension" / "extension.js").read_text()


def interface():
    """{method: (in, out)} and {signal: arguments} of the driver, as "(ss)"."""
    info = dialpad_dbus.INTERFACE_INFO

    def signature(args):
        return "(" + "".join(arg.signature for arg in args) + ")"

    return ({method.name: (signature(method.in_args), signature(method.out_args)) for method in info.methods},
            {signal.name: signature(signal.args) for signal in info.signals})


def last_name(node):
    """DBUS_NAME for both DBUS_NAME and identity.DBUS_NAME."""
    return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else None


def value_of(node, names):
    """A string or None as written, a signature for GLib.Variant(…) and
    GLib.VariantType(…); names: what a wrapper's parameters are."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return names.get(node.id, f"<{node.id}>")
    if isinstance(node, ast.IfExp):  # GLib.Variant(…) if argument is not None else None
        return value_of(node.body if value_of(node.test.left, names) is not None else node.orelse, names)
    if isinstance(node, ast.Call):
        return value_of(node.args[0], names)
    return f"<{ast.unparse(node)}>"


def python_calls(tree):
    """(method, arguments, reply) of every call of the driver in a program,
    also through a function that takes the method's name as a parameter."""
    functions = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)]
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
    for call in calls:
        names = [last_name(argument) for argument in call.args]
        if names[:3] != ["DBUS_NAME", "DBUS_PATH", "DBUS_INTERFACE"]:
            continue
        method, parameters, reply = call.args[3:6]
        if isinstance(method, ast.Constant):
            yield tuple(value_of(node, {}) for node in (method, parameters, reply))
            continue
        wrapper = next(node for node in functions if call in ast.walk(node) and method.id in [a.arg for a in node.args.args])
        arguments = [argument.arg for argument in wrapper.args.args]
        defaults = dict(zip(reversed(arguments), [value_of(node, {}) for node in reversed(wrapper.args.defaults)]))
        for use in calls:
            if last_name(use.func) == wrapper.name:
                given = {**defaults, **{name: value_of(node, {}) for name, node in zip(arguments[1:], use.args)}}
                yield tuple(value_of(node, given) for node in (method, parameters, reply))


def python_subscriptions(tree):
    """Signal names of every signal_subscribe() to the driver in a program."""
    for scope in ast.walk(tree):
        if not isinstance(scope, ast.FunctionDef):
            continue
        for call in ast.walk(scope):
            if not isinstance(call, ast.Call) or last_name(call.func) != "signal_subscribe":
                continue
            sender, interface_name, signal, path = call.args[:4]
            if last_name(sender) != "DBUS_NAME":
                continue
            assert (last_name(interface_name), last_name(path)) == ("DBUS_INTERFACE", "DBUS_PATH"), ast.unparse(call)
            if isinstance(signal, ast.Constant):
                yield signal.value
                continue
            # for name, handler in (("OverlayState", …), …):
            loop = next(node for node in ast.walk(scope) if isinstance(node, ast.For) and call in ast.walk(node))
            yield from (pair.elts[0].value for pair in loop.iter.elts)


@unittest.skipIf(dialpad_dbus is None, "needs PyGObject")
class DBusContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.methods, cls.signals = interface()

    def check(self, calls, subscriptions):
        for method, parameters, reply in calls:
            with self.subTest(method=method):
                self.assertIn(method, self.methods)
                takes, returns = self.methods[method]
                self.assertEqual(parameters or "()", takes)
                self.assertIn(reply, (returns, None))  # None: any reply
        for signal in subscriptions:
            with self.subTest(signal=signal):
                self.assertIn(signal, self.signals)

    def test_python_programs(self):
        found = {}
        for package in ("overlay", "screen", "config_app"):
            # One tree, as a mixin may call through a function of another module.
            tree = ast.parse("\n".join(path.read_text() for path in sorted((ROOT / package).glob("*.py"))))
            calls, subscriptions = list(python_calls(tree)), list(python_subscriptions(tree))
            self.check(calls, subscriptions)
            found[package] = ({call[0] for call in calls}, set(subscriptions))
        # What each one is known to use, so the search above cannot come back empty.
        self.assertEqual(found["overlay"], ({"GetOverlayDetails"}, {"OverlayState", "OverlayDetails"}))
        self.assertEqual(found["screen"], ({"GetDriverState", "GetOverlayDetails", "GetAppCommands", "Control"},
                                           {"OverlayState", "OverlayDetails", "DriverState"}))
        self.assertLessEqual({"GetStatus", "ReloadConfig", "StartCalibration", "CancelCalibration", "GetAppCommands",
                              "GetDriverState"}, found["config_app"][0])
        self.assertEqual(found["config_app"][1], {"CalibrationProgress"})

    def test_settings_app_toggle_command(self):
        commands = [method for path in (ROOT / "config_app").glob("*.py")
                    for method in re.findall(r"--method \{DBUS_INTERFACE\}\.(\w+)", path.read_text())]
        self.assertEqual(commands, ["Toggle"])
        self.assertEqual(self.methods["Toggle"][0], "()")

    def test_gnome_extension(self):
        for name, value in (("BUS_NAME", dialpad_dbus.BUS_NAME), ("BUS_PATH", dialpad_dbus.OBJECT_PATH)):
            self.assertIn(f"const {name} = '{value}';", EXTENSION_JS)
        self.assertIn("const BUS_IFACE = BUS_NAME;", EXTENSION_JS)
        self.assertEqual(dialpad_dbus.INTERFACE_NAME, dialpad_dbus.BUS_NAME)

        variant = r"(?:null|new GLib\.Variant(?:Type)?\('([^']+)'(?:, \[[^\]]*\])?\))"
        calls = re.findall(rf"session\.call\(\s*BUS_NAME, BUS_PATH, BUS_IFACE, '(\w+)',\s*{variant},\s*{variant},", EXTENSION_JS)
        subscriptions = re.findall(r"session\.signal_subscribe\(\s*BUS_NAME, BUS_IFACE, '(\w+)', BUS_PATH,", EXTENSION_JS)
        self.assertEqual(len(calls), EXTENSION_JS.count("session.call("))
        self.assertEqual(len(subscriptions), EXTENSION_JS.count("session.signal_subscribe("))
        self.check([(method, takes, reply or None) for method, takes, reply in calls], subscriptions)
        self.assertEqual({call[0] for call in calls}, {"GetOverlayDetails", "SetActiveWindow", "SetActiveApplication"})
        self.assertEqual(subscriptions, ["OverlayState", "OverlayDetails"])

    def test_overlay_state_fields_keep_their_order(self):
        # Installed extensions read the fields by position.
        self.assertEqual(self.signals["OverlayState"], "(bsasasidsbbb)")
        self.assertEqual(self.signals["OverlayDetails"], "(s)")
        names = [arg.name for arg in dialpad_dbus.INTERFACE_INFO.lookup_signal("OverlayState").args]
        fields = [re.sub(r"_(\w)", lambda match: match.group(1).upper(), name) for name in names]
        self.assertIn(f"const [{', '.join(fields)}] = params.deepUnpack();", EXTENSION_JS)
        values = (True, "Zoom", ["Zoom"], ["icon"], 7, 1.5, "%", True, True, True)
        state = look.new_state()
        look.apply_overlay_state(state, values)
        self.assertEqual([state[field] for field in fields], list(values))


if __name__ == "__main__":
    unittest.main()
