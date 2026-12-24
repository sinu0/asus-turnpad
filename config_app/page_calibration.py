"""The Calibration page: the guided measurement and the geometry by hand."""

import copy
import json
import math

from gi.repository import Adw, Gio, GLib, Gtk

from config.identity import DBUS_INTERFACE, DBUS_NAME, DBUS_PATH
from config.migrate import layout_geometry
from config_app.app_part import AppPart
from config_app.hardware import PROJECT_ROOT
from config_app.widgets import _spin_row


class CalibrationPage(AppPart):
    """Mixin of the settings app's Application (main.py), which holds the state."""

    def _build_calibration_page(self):
        content = self._page_box()

        guided = Adw.PreferencesGroup(
            title="Guided calibration",
            description=(
                "Measures the dial on any DialPad touchpad: trace the printed outer ring "
                "with one finger, lift it, then trace the edge of the centre button."
            ),
        )
        self._calibration_row = Adw.ActionRow(
            use_markup=False, title="Ready", subtitle="The DialPad pauses while calibrating",
        )
        self._calibration_row.add_prefix(Gtk.Image.new_from_icon_name("find-location-symbolic"))
        self._calibration_start = Gtk.Button(label="Start")
        self._calibration_start.add_css_class("suggested-action")
        self._calibration_start.set_valign(Gtk.Align.CENTER)
        self._calibration_start.connect("clicked", lambda _button: self._start_calibration())
        self._calibration_cancel = Gtk.Button(label="Cancel")
        self._calibration_cancel.set_valign(Gtk.Align.CENTER)
        self._calibration_cancel.set_visible(False)
        self._calibration_cancel.connect("clicked", lambda _button: self._cancel_calibration())
        self._calibration_revert = Gtk.Button(label="Revert")
        self._calibration_revert.set_valign(Gtk.Align.CENTER)
        self._calibration_revert.set_visible(False)
        self._calibration_revert.connect("clicked", lambda _button: self._finish_calibration_review(keep=False))
        self._calibration_keep = Gtk.Button(label="Keep")
        self._calibration_keep.add_css_class("suggested-action")
        self._calibration_keep.set_valign(Gtk.Align.CENTER)
        self._calibration_keep.set_visible(False)
        self._calibration_keep.connect("clicked", lambda _button: self._finish_calibration_review(keep=True))
        for button in (self._calibration_cancel, self._calibration_start,
                       self._calibration_revert, self._calibration_keep):
            self._calibration_row.add_suffix(button)
        guided.add(self._calibration_row)
        if self._calibration_backup is not None:
            # Built again (an import) while a measurement waits for an answer.
            self._show_calibration_review()
        content.append(guided)

        connection = self._get_session_bus()
        # Once: the page is built again after an import.
        if connection is not None and not self._calibration_signal:
            self._calibration_signal = connection.signal_subscribe(
                DBUS_NAME, DBUS_INTERFACE, "CalibrationProgress", DBUS_PATH, None,
                Gio.DBusSignalFlags.NONE, self._on_calibration_progress,
            )

        intro = Gtk.Label(
            label="Or match the virtual dial by hand. Changes apply live, so test with a finger while adjusting.",
            xalign=0, wrap=True,
        )
        intro.add_css_class("dim-label")
        content.append(intro)

        self._calibration_preview = Gtk.DrawingArea()
        self._calibration_preview.set_content_height(260)
        self._calibration_preview.set_hexpand(True)
        self._calibration_preview.add_css_class("proart-card")
        self._calibration_preview.set_draw_func(self._draw_calibration)
        content.append(self._calibration_preview)

        geometry = Adw.PreferencesGroup(title="Dial geometry", description="Touchpad units")
        for title, attribute in (
            ("Ring diameter", "circle_diameter"),
            ("Centre button diameter", "center_button_diameter"),
            ("Centre X", "center_x"),
            ("Centre Y", "center_y"),
        ):
            row = _spin_row(
                title, None, getattr(self.config.geometry, attribute), 0, 5000, 5, 0,
                lambda value, attribute=attribute: self._set_config("geometry", attribute, int(value)),
            )
            self._geometry_rows[attribute] = row
            geometry.add(row)
        content.append(geometry)

        icon = Adw.PreferencesGroup(title="Corner activation icon", description="Area in the top-right corner, touchpad units")
        for title, attribute in (("Width", "width"), ("Height", "height")):
            row = _spin_row(
                title, None, getattr(self.config.geometry, attribute), 1, 2000, 5, 0,
                lambda value, attribute=attribute: self._set_config("geometry", attribute, int(value)),
            )
            self._geometry_rows[attribute] = row
            icon.add(row)
        content.append(icon)

        reset = Adw.PreferencesGroup()
        reset_row = Adw.ActionRow(
            title="Reset geometry",
            subtitle="Ring, centre button and corner icon as measured on this laptop model" if self._found.layout
            else "This laptop is not in the list of known ones: back to the values of another model",
        )
        reset_row.add_prefix(Gtk.Image.new_from_icon_name("edit-undo-symbolic"))
        reset_button = Gtk.Button(label="Reset")
        reset_button.add_css_class("destructive-action")
        reset_button.set_valign(Gtk.Align.CENTER)
        reset_button.connect("clicked", lambda _button: self._reset_geometry())
        reset_row.add_suffix(reset_button)
        reset.add(reset_row)
        content.append(reset)
        return self._scrolled_content(content)

    def _restore_geometry(self, geometry, device_name):
        """Put a whole geometry into the config and the rows, then save."""
        self.config.geometry = copy.copy(geometry)
        self.config.device_name = device_name
        for attribute, row in self._geometry_rows.items():
            row.set_value(getattr(geometry, attribute))
        self._calibration_points = []
        if self._calibration_preview is not None:
            self._calibration_preview.queue_draw()
        self._schedule_save()

    def _adopt_layout(self):
        """Show the ring the driver uses. It does not take the saved one while that is only
        the default of another layout (driver/config_sync.py), as after an update that
        lists this laptop with a new layout. The next save keeps it."""
        config, layouts = self.config, PROJECT_ROOT / "layouts"
        if not self._found.layout or config.device_name in ("", self._found.layout) \
                or config.geometry != layout_geometry(config.device_name, layouts):
            return
        layout = self._detect_layout()
        config.geometry = layout_geometry(layout, layouts) or config.geometry
        config.device_name = layout

    def _reset_geometry(self):
        layout = self._detect_layout()
        geometry = layout_geometry(layout, PROJECT_ROOT / "layouts")
        if geometry is None:
            self._toast(f"Layout {layout} has no geometry to reset to")
            return
        if self._calibration_backup is not None:
            self._finish_calibration_review(keep=True, quiet=True)
        previous = (copy.copy(self.config.geometry), self.config.device_name)
        self._restore_geometry(geometry, layout)
        self._calibration_row.set_title("Ready")
        self._calibration_row.set_subtitle("The DialPad pauses while calibrating")

        self._toast(f"Geometry reset to layout {layout}", undo=lambda: self._restore_geometry(*previous))

    def _start_calibration(self):
        if self.config.emulation.enabled:
            self._calibration_row.set_title("Not needed in Touchpad mode")
            self._calibration_row.set_subtitle("It uses the whole touchpad; its centre size is on the Driver page")
            return

        def started(connection, result):
            try:
                if connection is None:
                    raise RuntimeError
                accepted = connection.call_finish(result).unpack()[0]
            except (GLib.Error, RuntimeError):
                accepted = False
            if not accepted:
                self._calibration_row.set_title("The driver does not answer")
                self._calibration_row.set_subtitle(
                    "Calibration needs it. When it is not running, a message at the top of the window says what to do")

        self._calibration_points = []
        self._call_driver("StartCalibration", callback=started)

    def _cancel_calibration(self):
        # The page does not wait for the driver, which may have ended meanwhile.
        self._call_driver("CancelCalibration")
        self._show_calibration_buttons("start")
        self._calibration_row.set_title("Calibration cancelled")
        self._calibration_row.set_subtitle("Press Start to try again")

    def _on_calibration_progress(self, _connection, _sender, _path, _interface, _signal, parameters):
        try:
            state = json.loads(parameters.unpack()[0])
        except (ValueError, TypeError, IndexError):
            return
        max_x, max_y = int(state.get("touchpad_max_x") or 0), int(state.get("touchpad_max_y") or 0)
        if max_x > 0 and max_y > 0:
            self._touchpad_size = (max_x, max_y)
        if state.get("point"):
            self._calibration_points.append(tuple(state["point"]))
            self._calibration_points = self._calibration_points[-400:]
        elif state.get("points") == 0:
            # A stroke was evaluated; the next one starts a fresh trace.
            self._calibration_points = []

        active = bool(state.get("active"))
        self._show_calibration_buttons("cancel" if active else "start")
        step = f"Step {min(state.get('step_index', 0) + 1, state.get('steps', 2))} of {state.get('steps', 2)}"
        if active:
            self._calibration_row.set_title(f"{step}: {state.get('message', '')}")
            self._calibration_row.set_subtitle(state.get("error") or "Lift the finger when the circle is closed")
        elif state.get("done") and state.get("result"):
            self._apply_calibration(state["result"], state.get("layout") or "")
        else:
            self._calibration_row.set_title(state.get("error") or state.get("message") or "Calibration stopped")
            self._calibration_row.set_subtitle("Press Start to try again")
        if self._calibration_preview is not None:
            self._calibration_preview.queue_draw()

    def _show_calibration_buttons(self, which):
        """Show the buttons of one calibration stage: start, cancel or review."""
        self._calibration_start.set_visible(which == "start")
        self._calibration_cancel.set_visible(which == "cancel")
        self._calibration_keep.set_visible(which == "review")
        self._calibration_revert.set_visible(which == "review")

    def _apply_calibration(self, result, layout):
        """Use the measured geometry live and ask whether to keep it."""
        if self._calibration_backup is None:
            self._calibration_backup = (copy.copy(self.config.geometry), self.config.device_name)
        geometry = copy.copy(self.config.geometry)
        for attribute in ("circle_diameter", "center_button_diameter", "center_x", "center_y"):
            setattr(geometry, attribute, int(result[attribute]))
        self._restore_geometry(geometry, layout or self.config.device_name)
        self._show_calibration_review()

    def _show_calibration_review(self):
        """Ask whether to keep the measured geometry."""
        geometry = self.config.geometry
        self._show_calibration_buttons("review")
        self._calibration_row.set_title(
            f"Measured: ring {geometry.circle_diameter}, centre {geometry.center_button_diameter} "
            f"at {geometry.center_x} × {geometry.center_y}"
        )
        self._calibration_row.set_subtitle(
            "Already in use — try the dial with a finger, then keep it or go back to the previous geometry (dashed)"
        )

    def _finish_calibration_review(self, keep, quiet=False):
        backup, self._calibration_backup = self._calibration_backup, None
        self._show_calibration_buttons("start")
        if backup is None:
            return
        if keep:
            self._calibration_row.set_title("Calibrated")
            self._calibration_row.set_subtitle("Press Start to measure again")
            if not quiet:
                self._toast("New dial geometry kept")
        else:
            self._restore_geometry(*backup)
            self._calibration_row.set_title("Previous geometry restored")
            self._calibration_row.set_subtitle("Press Start to measure again")
            if not quiet:
                self._toast("Calibration discarded")

    def _draw_calibration(self, _area, cr, width, height):
        max_x, max_y = self._touchpad_size
        margin = 14
        scale = min((width - 2 * margin) / max_x, (height - 2 * margin) / max_y)
        pad_w, pad_h = max_x * scale, max_y * scale
        left = (width - pad_w) / 2
        top = (height - pad_h) / 2
        geometry = self.config.geometry

        cr.save()
        radius = 14
        cr.new_sub_path()
        cr.arc(left + pad_w - radius, top + radius, radius, -math.pi / 2, 0)
        cr.arc(left + pad_w - radius, top + pad_h - radius, radius, 0, math.pi / 2)
        cr.arc(left + radius, top + pad_h - radius, radius, math.pi / 2, math.pi)
        cr.arc(left + radius, top + radius, radius, math.pi, 1.5 * math.pi)
        cr.close_path()
        cr.set_source_rgba(0.17, 0.175, 0.2, 1)
        cr.fill_preserve()
        cr.set_source_rgba(0.45, 0.42, 0.41, 1)
        cr.set_line_width(1)
        cr.stroke()

        cr.rectangle(left + pad_w - geometry.width * scale, top, geometry.width * scale, geometry.height * scale)
        cr.set_source_rgba(0.91, 0.73, 0.55, 0.35)
        cr.fill()

        cx = left + geometry.center_x * scale
        cy = top + geometry.center_y * scale
        cr.arc(cx, cy, geometry.circle_diameter / 2 * scale, 0, 2 * math.pi)
        cr.set_source_rgba(0.91, 0.73, 0.55, 0.18)
        cr.fill_preserve()
        cr.set_source_rgba(0.91, 0.73, 0.55, 0.9)
        cr.set_line_width(2)
        cr.stroke()
        cr.arc(cx, cy, geometry.center_button_diameter / 2 * scale, 0, 2 * math.pi)
        cr.set_source_rgba(0.97, 0.86, 0.75, 0.85)
        cr.set_line_width(1.5)
        cr.stroke()
        cr.move_to(cx - 6, cy)
        cr.line_to(cx + 6, cy)
        cr.move_to(cx, cy - 6)
        cr.line_to(cx, cy + 6)
        cr.stroke()

        if self._calibration_backup is not None:
            previous = self._calibration_backup[0]
            px = left + previous.center_x * scale
            py = top + previous.center_y * scale
            cr.set_dash([5, 4])
            cr.set_line_width(1.5)
            cr.set_source_rgba(0.73, 0.70, 0.67, 0.8)
            for diameter in (previous.circle_diameter, previous.center_button_diameter):
                cr.new_sub_path()
                cr.arc(px, py, diameter / 2 * scale, 0, 2 * math.pi)
            cr.stroke()
            cr.set_dash([])

        if self._calibration_points:
            cr.set_source_rgba(0.42, 0.71, 1.0, 0.95)
            for point_x, point_y in self._calibration_points:
                cr.arc(left + point_x * scale, top + point_y * scale, 2, 0, 2 * math.pi)
                cr.fill()

        cr.set_font_size(10)
        cr.set_source_rgba(0.73, 0.70, 0.67, 1)
        cr.move_to(left + 8, top + pad_h - 8)
        cr.show_text(f"Touchpad {max_x} × {max_y}")
        cr.restore()
