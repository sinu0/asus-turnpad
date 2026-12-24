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
        cls.js = run_gjs(SCRIPT, {"path": str(EXTENSION), "configs": CONFIGS, "state": look.new_state(),
                                  "signals": SIGNALS}, cls.copy, {"XDG_CONFIG_HOME": str(config)})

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


if __name__ == "__main__":
    unittest.main()
