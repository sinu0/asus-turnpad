"""Sizes, names and rules the Python dial shares with the GNOME extension.

``gnome/extension/dial_spec.json`` lies next to the extension's code, which
reads the same file (``SPEC`` in ``dial.js``), and is installed with it like
``skins.json``. A missing or broken file is a broken installation, so the
import fails.
"""

import json
from pathlib import Path

SPEC = json.loads(
    (Path(__file__).resolve().parents[1] / "gnome" / "extension" / "dial_spec.json").read_text(encoding="utf-8")
)
