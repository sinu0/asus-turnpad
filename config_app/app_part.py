"""What the pages may expect of the Application they are mixed into."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from gi.repository import Gio

    from config.schema import DialPadConfig, Profile, TouchGeometry
    from config_app.contexts import ContextScope
    from config_app.spacemouse import ButtonProbe
    from config_app.window import MainWindow
    from desktop.color_scheme import ColorScheme


class AppPart:
    """Base of the mixins of main.Application, which holds the state."""

    config: DialPadConfig | None
    _window: MainWindow | None
    _session_bus: Gio.DBusConnection | None
    _restart_source: int
    _selected_profile: Profile | None
    _calibration_backup: tuple[TouchGeometry, str] | None
    _calibration_signal: int
    _color_scheme: ColorScheme | None
    _sm_scope: Profile | ContextScope | None
    _sm_device: str
    _sm_probe: ButtonProbe | None
    _screen_scope: Profile | None
    _screen_preview_page: str
    _screen_preview_source: int

    if TYPE_CHECKING:
        # The rest lives in Application or another mixin; tests/test_app_names.py checks the names.
        def __getattr__(self, name: str) -> Any: ...
