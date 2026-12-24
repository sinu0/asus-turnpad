"""Imports what the installed driver and settings app need, with the
system's Python, as the package tests (packaging/*/test-package.sh) run it:

    python3 -I packaging/check-imports.py /usr/share/asus-turnpad

Importing dialpad.py imports every module of the driver and starts nothing,
so a new library there is checked without changing this file; imports inside
try blocks are optional.
"""

import sys
from pathlib import Path

app = sys.argv[1]
sys.path.insert(0, app)

import dialpad  # noqa: E402
print("driver imports ok")

import config.migrate, config.skins  # noqa: E402,E401
import desktop.color_scheme, overlay.painter  # noqa: E402,E401
import layout_detect  # noqa: E402

assert config.skins.load_skins(), "built-in skins not found next to the settings app"
layouts = {path.name for path in (Path(__file__).resolve().parents[1] / "layouts").glob("*.py")}
assert layouts <= {path.name for path in Path(app, "layouts").glob("*.py")}, "a layout is not installed"
assert layout_detect.detect_layout(f"{app}/layouts") + ".py" in layouts
print("driver modules ok")

if "--driver-only" not in sys.argv:
    import config_app.main  # noqa: E402,F401
    print("settings app imports ok")
