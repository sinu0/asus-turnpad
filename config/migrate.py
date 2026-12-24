"""The settings of a first start: from the layout and the original driver's file."""

from __future__ import annotations

import ast
import configparser
import logging
import os
from pathlib import Path

from config.identity import SLUG
from config.schema import ActivationConfig, DialPadConfig, GestureConfig, TouchGeometry, _decoder, _default_config

log = logging.getLogger(SLUG)

_LAYOUT_GEOMETRY = {
    "width": "top_right_icon_width",
    "height": "top_right_icon_height",
    "circle_diameter": "circle_diameter",
    "center_button_diameter": "center_button_diameter",
    "center_x": "circle_center_x",
    "center_y": "circle_center_y",
}


def layout_geometry(layout_name: str, layouts_dir: str | os.PathLike = "") -> TouchGeometry | None:
    """Geometry a layout file ships with, or ``None`` when it cannot be read.

    The file is parsed, not imported: a layout from before config.json may
    import ``libevdev``, which the settings app does not need.
    """
    if not layout_name or "/" in layout_name or layout_name.startswith("."):
        return None
    directory = Path(layouts_dir) if layouts_dir else Path(__file__).resolve().parents[1] / "layouts"
    try:
        tree = ast.parse((directory / f"{layout_name}.py").read_text())
    except (OSError, SyntaxError, ValueError):
        return None
    constants = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                value = ast.literal_eval(node.value)
            except (ValueError, TypeError, SyntaxError):
                continue
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                constants[node.targets[0].id] = int(value)
    if not all(name in constants for name in _LAYOUT_GEOMETRY.values()):
        return None
    return TouchGeometry(**{field: constants[name] for field, name in _LAYOUT_GEOMETRY.items()})


def _old_driver_settings(path: Path) -> dict[str, str]:
    """The settings in the original driver's ``dialpad_dev`` file; {} without a readable one."""
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(path)
    except (OSError, UnicodeDecodeError, configparser.Error) as error:
        log.warning("Not taking over the settings of %s: %s", path, error)
        return {}
    return dict(parser["main"]) if parser.has_section("main") else {}


def migrate_old_format(layout_name: str, config_dir: str | os.PathLike) -> DialPadConfig:
    """The settings of a first start, not saved yet: the usual functions, the dial
    of ``layout_name`` and what ``dialpad_dev`` in ``config_dir`` sets."""
    old = _old_driver_settings(Path(config_dir) / "dialpad_dev")
    config = _default_config()
    config.device_name = layout_name
    config.geometry = layout_geometry(layout_name) or config.geometry
    config.activation = _decoder({
        "activation_time": old.get("activation_time"),
        "coactivator_keys": old.get("top_right_icon_coactivator_key", "").split(),
    }, ActivationConfig)
    config.gesture = _decoder({
        "default_threshold": old.get("default_treshold"),
        "slices_minimum_count": old.get("slices_minimum_count"),
        "disable_inactivity_time": old.get("disable_due_inactivity_time"),
    }, GestureConfig)
    return config
