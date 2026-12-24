"""The GNOME Shell extension loads, outside the Shell.

gjs cannot import resource:///org/gnome/shell or the Shell's own libraries
(St, Clutter…), so extension.js and layers.js are copied with those imports
pointed at empty stubs. What is left to fail is ours: a syntax error, or a
name dial.js or layers.js does not export.
"""

import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from config.skins import DIR_KEY, load_skins, resolve_skin  # noqa: E402
from dial_cases import normal, run_gjs  # noqa: E402
from overlay import look  # noqa: E402

EXTENSION = ROOT / "gnome" / "extension"
# Available in plain gjs; every other library belongs to the Shell.
REAL_MODULES = ("gi://GLib", "gi://Gio", "gi://Pango", "gi://PangoCairo")
IMPORT = re.compile(r"^import ([^;]+?) from '((?:gi|resource):[^']+)';", re.M)

SCRIPT = """
import GLib from 'gi://GLib';
import DialPadExtension from './extension.js';
const { path, configs, state, signals } = JSON.parse(new TextDecoder().decode(GLib.file_get_contents(ARGV[0])[1]));
const extension = new DialPadExtension();
extension.path = path;

const configFile = GLib.build_filenamev([GLib.get_user_config_dir(), 'asus-turnpad', 'config.json']);
const appearances = configs.map(([overlay, dark]) => {
    GLib.file_set_contents(configFile, JSON.stringify({ overlay }));
    extension._skinId = '';
    extension._interfaceSettings = { get_string: () => dark ? 'prefer-dark' : 'default' };
    extension._loadAppearance();
    return [extension._appearance, extension._skinId, extension._skin, extension._accent];
});

extension._state = state;
extension._dialMonitor = () => null;
const states = signals.map(([type, values]) => {
    extension._onOverlayState(null, null, null, null, null, new GLib.Variant(type, values));
    return { ...extension._state };
});
print(JSON.stringify({ appearances, states }));
"""

# The driver's bus name comes and goes; the desktop's style, text size and
# scale change. Actors and the Shell's libraries are objects that only
# remember what was set.
GLUE_SCRIPT = """
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import DialPadExtension from './extension.js';

const calls = [];
const names = {};
Gio.DBus = { session: {
    signal_subscribe: () => 1,
    call: (_name, _path, _iface, method, args) => calls.push([method, args?.deepUnpack() ?? null]),
} };
Gio.bus_watch_name_on_connection = (_bus, _name, _flags, appeared, vanished) => {
    Object.assign(names, { appeared, vanished });
    return 1;
};
const actor = () => ({ set_style(style) { this.style = style; }, set_position() {}, get_preferred_width: () => [0, 90],
    get_preferred_height: () => [0, 40] });
const monitor = { x: 0, y: 0, width: 1920, height: 1080 };
const out = {};
const extension = new DialPadExtension();
extension.path = JSON.parse(new TextDecoder().decode(GLib.file_get_contents(ARGV[0])[1])).path;

// A window has the focus and no driver runs yet.
globalThis.global = {};
global.display = { connect: () => 1, disconnect() {}, focus_window: null };
extension.enable();
extension._sendActiveWindow = (app, title) => calls.push(['window', [app, title]]);
global.display.focus_window = { get_title: () => 'scene.blend', connect: () => 1, disconnect() {} };
names.appeared();
out.appeared = calls;

// The Shell's scale factor.
extension._themeContext = { scale_factor: 2 };
extension._appearance.scale = 1.3;
out.scale = [extension._scale(), extension._view().appearance.scale, extension._iconSize(52)];

// The text size.
extension._interfaceSettings = { get_string: () => 'prefer-dark', get_double: () => 1.25 };
out.textScale = extension._view().textScale;

// Light and dark while the pill shows.
extension._dialMonitor = () => monitor;
extension._pill = actor();
extension._pillIcon = actor();
extension._pillTitle = actor();
extension._pillValue = actor();
extension._appearance = { ...extension._appearance, scale: 1, visibility: 'pill', skin: 'midnight', skin_light: 'frost', follow_system_style: true };
extension._applySkin();
extension._updatePill();
const dark = extension._pill.style;
extension._interfaceSettings.get_string = () => 'default';
extension._onStyleChanged();
out.pillRestyled = extension._pill.style !== dark;
out.pillColors = [extension._pillTitle.style, extension._pillValue.style];

// The driver goes while a finger is down.
extension._state = { ...extension._state, enabled: true, touching: true };
extension._overlay = {};
let hidden = 0;
extension._hide = () => hidden++;
names.vanished();
out.gone = [hidden, extension._state.enabled, extension._state.touching];

// Switched off, the dial fades with its last picture.
let redrawn = 0;
extension._layers = { update: () => redrawn++ };
for (const name of ['_updateIcons', '_updatePill'])
    extension[name] = () => redrawn++;
extension._updateSubmenu = () => {};
extension._lookKey = JSON.stringify(extension._look());
const send = enabled => extension._onOverlayState(null, null, null, null, null, new GLib.Variant('(bsasasidsbbb)',
    [enabled, '', ['Volume'], [''], 0, 0, '', false, false, enabled]));
extension._show = () => {};
send(true);
const drawnOn = redrawn;
hidden = 0;
send(false);
extension._mergeDetails('{"pointer": -1}');
out.switchedOff = [drawnOn, redrawn, hidden];

// Nothing is left running after disable().
extension._overlay = null;
const idle = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => GLib.SOURCE_CONTINUE);
extension._geometryIdleId = idle;
extension._destroyOverlay();
out.idleLeft = GLib.MainContext.default().find_source_by_id(idle) !== null;
print(JSON.stringify(out));
"""

# The overlay section of config.json and whether the desktop is dark.
CONFIGS = [
    [{}, True],
    [{"skin": "midnight", "accent": "#102030", "scale": 1.3}, True],
    [{"skin": "midnight", "follow_system_style": True}, True],
    [{"skin": "midnight", "follow_system_style": True}, False],
    [{"skin": "midnight", "skin_light": "mine", "follow_system_style": True}, False],
    [{"skin": "nowhere"}, True],
    [{"skin": "", "accent": "gold", "scale": 0, "hide_delay_ms": "900"}, True],
    [{"scale": 9, "hide_delay_ms": -5, "show_hints": False, "position": None}, True],
]
TEN = "(bsasasidsbbb)"
MENU = (True, "Zoom", ["Volume", "Zoom", ""], ["", "my-zoom", ""], 0, 0.0, "", False, False, True)
SIGNALS = [
    [TEN, MENU],
    [TEN, (True, "Zoom", ["", "", ""], ["", "", ""], -40, 12.5, "%", True, True, False)],
    [TEN[:-2] + ")", MENU[:-1]],  # drivers before "touching"
    [TEN, (False, "", [], [], 0, 0.0, "", False, False, False)],
]


@unittest.skipUnless(shutil.which("gjs"), "gjs is not installed")
class ExtensionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="turnpad-extension-")
        cls.addClassCleanup(cls.temporary.cleanup)
        config = Path(cls.temporary.name) / "config"
        cls.skins = config / "asus-turnpad" / "skins"
        cls.skins.mkdir(parents=True)
        (cls.skins / "mine.json").write_text('{"base": "frost", "background": {"image": "a.png"}}')
        # Installed directories have an @ in their name.
        cls.copy = Path(cls.temporary.name) / "extension@test"
        shutil.copytree(EXTENSION, cls.copy)
        for path in cls.copy.glob("*.js"):
            path.write_text(IMPORT.sub(cls.stub, path.read_text()))
        environment = {"XDG_CONFIG_HOME": str(config), "GSETTINGS_BACKEND": "memory"}
        cls.js = run_gjs(SCRIPT, {"path": str(EXTENSION), "configs": CONFIGS, "state": look.new_state(),
                                  "signals": SIGNALS}, cls.copy, environment)
        cls.glue = run_gjs(GLUE_SCRIPT, {"path": str(EXTENSION)}, cls.copy, environment)

    @classmethod
    def stub(cls, match):
        names, module = match.groups()
        if module in REAL_MODULES:
            return match.group(0)
        stub = re.sub(r"\W+", "_", module) + ".js"
        classes = re.findall(r"\w+", names) if names.startswith("{") else []
        (cls.copy / stub).write_text("".join(f"export class {name} {{}}\n" for name in classes) + "export default {};\n")
        return f"import {names} from './{stub}';"

    def test_appearance_and_skin_like_the_python_dial(self):
        skins = load_skins(self.skins)
        for (overlay, dark), (appearance, skin_id, skin, accent) in zip(CONFIGS, self.js["appearances"]):
            with self.subTest(overlay=overlay, dark=dark):
                expected = look.load_appearance(overlay)
                self.assertEqual(normal(appearance), normal(expected))
                self.assertEqual(skin_id, look.skin_id(expected, dark))
                self.assertEqual(normal(skin), normal(resolve_skin(skins, skin_id)))
                self.assertEqual(normal(accent), normal(look.make_view({}, {}, expected, skin)["accent"]))
        self.assertEqual(skins["mine"][DIR_KEY], str(self.skins))
        self.assertEqual(self.js["appearances"][4][2]["background"]["path"], str(self.skins / "a.png"))

    def test_overlay_state_like_the_python_dial(self):
        state = look.new_state()
        for (_type, values), expected in zip(SIGNALS, self.js["states"]):
            look.apply_overlay_state(state, values)
            self.assertEqual(normal(state), normal(expected))

    def test_a_new_driver_is_told_the_focused_window(self):
        self.assertEqual(self.glue["appeared"], [["GetOverlayDetails", None], ["window", ["", "scene.blend"]]])

    def test_scale_and_text_size_of_the_desktop(self):
        self.assertEqual(self.glue["scale"], [2.6, 2.6, 26])
        self.assertEqual(self.glue["textScale"], 1.25)

    def test_the_pill_follows_light_and_dark(self):
        self.assertTrue(self.glue["pillRestyled"])
        title, value = self.glue["pillColors"]
        self.assertEqual(value, title)  # readable on every skin
        self.assertIn("font-size: 19px", title)  # 15 at text size 1.25

    def test_the_dial_hides_when_the_driver_goes(self):
        self.assertEqual(self.glue["gone"], [1, False, False])

    def test_switched_off_the_dial_fades_with_its_last_picture(self):
        self.assertEqual(self.glue["switchedOff"], [3, 3, 1])

    def test_no_idle_source_stays_after_disable(self):
        self.assertFalse(self.glue["idleLeft"])


if __name__ == "__main__":
    unittest.main()
