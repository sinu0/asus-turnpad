"""The SpaceMouse page: the mode and the keys of the device. The editor of one key is
in spacemouse_button_dialog.py, layers, cap motion, app commands and the Blender
add-on in spacemouse_ui.py; what a key does comes from spacemouse.py (GTK-free,
unit tested)."""

from gi.repository import Adw, GLib, Gtk

from config_app import contexts as cx
from config_app import spacemouse as sm
from config_app import spacemouse_extra as sx
from config_app.app_part import AppPart
from config_app.kept_focus import kept_focus
from config_app.spacemouse_button_dialog import SpaceMouseButtonDialog
from config_app.widgets import _button_row, _clear_children, _combo_row, _spin_row, _switch_row


class SpaceMousePage(AppPart):
    """Mixin of the settings app's Application (main.py), which holds the state."""

    def _build_spacemouse_page(self):
        content = self._page_box()
        content.append(self._spacemouse_group())
        self._sm_group = Adw.PreferencesGroup(
            title="Buttons",
            description=(
                "What each key of the SpaceMouse does. A key you leave alone passes through to "
                "other applications. Click a key to change it."
            ),
        )
        self._sm_scope_row = Adw.ComboRow(
            title="Applies to", subtitle="A profile's own binding replaces the one of All applications",
            model=Gtk.StringList.new(["All applications"]),
        )
        self._sm_scope_handler = self._sm_scope_row.connect("notify::selected", self._on_spacemouse_scope)
        self._sm_group.add(self._sm_scope_row)
        self._sm_group.add(self._spacemouse_layer_row())
        self._sm_identify_row = _button_row("Press a SpaceMouse button…", "input-gaming-symbolic")
        self._sm_identify_row.connect("activated", lambda _row: self._toggle_spacemouse_identify())
        self._sm_group.add(self._sm_identify_row)
        content.append(self._sm_group)
        self._sm_keys_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        content.append(self._sm_keys_box)
        content.append(self._spacemouse_motion_group())
        content.append(self._spacemouse_blender_group())
        content.append(self._spacemouse_cap_group())
        self._refresh_layer_row()
        self._start_spacemouse_poll()
        return self._scrolled_content(content)

    def _spacemouse_group(self):
        """Switch, status and the few settings that are not about a button."""
        settings = self.config.spacemouse
        group = Adw.PreferencesGroup(
            title="SpaceMouse mode",
            description=(
                "A 3Dconnexion SpaceMouse (through spacenavd) drives the dial: its buttons open the dial, "
                "tilting the cap picks, twisting turns, pushing the cap is the centre button."
            ),
        )
        options = []

        def enabled_changed(active):
            for row in options:
                row.set_sensitive(active)
            if settings.enabled != active:
                settings.enabled = active
                self._update_openers_hint()
                # The driver opens spacenavd at start.
                self._restart_driver()

        group.add(_switch_row(
            "SpaceMouse mode", "A SpaceMouse is the dial; restarts the driver", settings.enabled, enabled_changed,
        ))
        self._sm_status_row = Adw.ActionRow(use_markup=False, title="Status", subtitle="Unknown")
        self._sm_status_row.set_subtitle_lines(0)
        group.add(self._sm_status_row)
        options.append(_switch_row(
            "Mute other applications",
            "While the dial is on, CAD programs get no motion from the cap",
            settings.mute_others, lambda active: self._apply_spacemouse_setting("mute_others", active),
        ))
        options.append(_switch_row(
            "Hide Turnpad's buttons from other applications",
            "Experimental: the buttons Turnpad uses do not reach other programs",
            settings.hide_buttons, lambda active: self._apply_spacemouse_setting("hide_buttons", active),
        ))
        options.append(_spin_row(
            "Long-press time", "Milliseconds a button is held to run its hold action",
            settings.hold_ms, 100, 3000, 50, 0,
            lambda value: self._apply_spacemouse_setting("hold_ms", int(value)),
        ))
        for row in options:
            row.set_sensitive(settings.enabled)
            group.add(row)
        return group

    def _apply_spacemouse_setting(self, attribute, value):
        """A setting the driver reads at start: restart it once the changes stop."""
        settings = self.config.spacemouse
        if getattr(settings, attribute) == value:
            return
        setattr(settings, attribute, value)
        self._restart_driver_soon() if settings.enabled else self._schedule_save()

    def _update_spacemouse_status(self, status):
        row = self._sm_status_row
        if row is None:
            return
        if status is None:
            row.set_subtitle("The driver is not running")
        elif status.get("spacemouse"):
            device = status.get("spacemouse_device")
            row.set_subtitle(f"Connected · {device}" if device else "Connected to spacenavd, but it names no SpaceMouse. Is one plugged in?")
            self._sm_device = device or self._sm_device
        elif self.config.spacemouse.enabled and sm.ignored_beside_touchpad(status):
            row.set_subtitle("Ignored: the touchpad is the dial on this computer. Mouse-only mode allows both.")
        elif not sm.socket_exists(self.config.spacemouse.socket):
            row.set_subtitle(
                "spacenavd is not running. Install the spacenavd package of your distribution "
                "(Arch: from the AUR) and start it: systemctl enable --now spacenavd"
            )
        elif self.config.spacemouse.enabled:
            row.set_subtitle("Not connected: spacenavd is running but no SpaceMouse answers")
        else:
            row.set_subtitle("Off")
        if self._spacemouse_device() != self._sm_rows_device:
            # The key list and the defaults follow the model of the device.
            self._rebuild_spacemouse_rows()

    def _spacemouse_cap_group(self):
        """Which raw axis is tilt, twist and push (advanced)."""
        settings = self.config.spacemouse
        group = Adw.PreferencesGroup()
        expander = Adw.ExpanderRow(
            title="Cap and axes", subtitle="Advanced: which axis of the cap does what",
        )
        axes = list(sm.AXIS_LABELS)

        def axis_row(title, subtitle, get, set_value):
            row = _combo_row(title, subtitle, axes, min(max(int(get()), 0), len(axes) - 1), set_value)
            expander.add_row(row)

        def invert_row(title, get, set_value):
            expander.add_row(_switch_row(title, "", bool(get()), set_value))

        def set_pair(attribute, position, value):
            pair = list(getattr(settings, attribute))
            pair[position] = value
            self._apply_spacemouse_setting(attribute, pair)

        axis_row("Tilt left / right", "The axis that grows when the cap tilts right",
                 lambda: settings.tilt_axes[0], lambda index: set_pair("tilt_axes", 0, index))
        invert_row("Invert tilt left / right", lambda: settings.tilt_invert[0],
                   lambda active: set_pair("tilt_invert", 0, active))
        axis_row("Tilt forward / back", "The axis that grows when the cap tilts towards you",
                 lambda: settings.tilt_axes[1], lambda index: set_pair("tilt_axes", 1, index))
        invert_row("Invert tilt forward / back", lambda: settings.tilt_invert[1],
                   lambda active: set_pair("tilt_invert", 1, active))
        axis_row("Twist", "The axis that grows when the cap turns clockwise",
                 lambda: settings.twist_axis, lambda index: self._apply_spacemouse_setting("twist_axis", index))
        invert_row("Invert twist", lambda: settings.twist_invert,
                   lambda active: self._apply_spacemouse_setting("twist_invert", active))
        expander.add_row(_spin_row(
            "Twist speed", "Degrees per second at full twist",
            settings.twist_speed, 30, 1440, 30, 0,
            lambda value: self._apply_spacemouse_setting("twist_speed", int(value)),
        ))
        axis_row("Push", "The axis that is the centre button when the cap is pushed down",
                 lambda: settings.push_axis, lambda index: self._apply_spacemouse_setting("push_axis", index))
        invert_row("Invert push", lambda: settings.push_invert,
                   lambda active: self._apply_spacemouse_setting("push_invert", active))
        expander.add_row(_spin_row(
            "Full deflection", "Raw value of an axis pushed as far as it goes",
            settings.axis_max, 50, 5000, 50, 0,
            lambda value: self._apply_spacemouse_setting("axis_max", int(value)),
        ))
        group.add(expander)
        return group

    # The button list ---------------------------------------------------------------

    def _refresh_spacemouse_page(self):
        """Follow profiles that were added, renamed or removed."""
        if self._sm_group is None or self.config is None:
            return
        if not cx.scope_alive(self.config, self._sm_scope):
            self._sm_scope = None
        # All applications, then every profile followed by its contexts.
        entries = cx.scope_entries(self.config)
        labels = ["All applications"] + [label for label, _scope in entries]
        scopes = [scope for _label, scope in entries]
        self._sm_scope_row.handler_block(self._sm_scope_handler)
        self._sm_scope_row.set_model(Gtk.StringList.new(labels))
        self._sm_scope_row.set_selected(0 if self._sm_scope is None else cx.scope_position(scopes, self._sm_scope) + 1)
        self._sm_scope_row.handler_unblock(self._sm_scope_handler)
        self._refresh_layer_row()
        self._fill_motion()
        self._refresh_blender_group()
        self._rebuild_spacemouse_rows()

    def _on_spacemouse_scope(self, row, _param):
        index = row.get_selected()
        scopes = [scope for _label, scope in cx.scope_entries(self.config)] if self.config is not None else []
        scope = scopes[index - 1] if 1 <= index <= len(scopes) else None
        if cx.scope_position([scope], self._sm_scope) is None:
            self._sm_scope = scope
            self._refresh_layer_row()
            self._fill_motion()
            self._rebuild_spacemouse_rows()

    def spacemouse_page_available(self):
        """Whether the SpaceMouse page is shown (it hides on a computer without a SpaceMouse)."""
        page = self._view_pages.get("spacemouse")
        return page is not None and page.get_visible()

    def edit_context_buttons(self, scope):
        """Open the SpaceMouse page with ``scope`` (a contexts.ContextScope) chosen."""
        self._sm_scope = scope
        self._refresh_spacemouse_page()
        if self._view_stack is not None:
            self._view_stack.set_visible_child_name("spacemouse")

    def _spacemouse_changed(self):
        """A button was edited: show it in the list and save."""
        self._rebuild_spacemouse_rows()
        self._schedule_save()

    def _spacemouse_device(self):
        """The name of the SpaceMouse whose keys the list, the defaults and the ready packs
        follow: the one the driver found, else what is plugged in; "" when none is known."""
        return self._sm_device or next((name for _vendor, _product, name in self._found.spacemice), "")

    def _spacemouse_maps(self):
        return sx.all_maps(self.config, self._spacemouse_device())

    def _spacemouse_model(self, maps):
        return sm.model_for_device(self._spacemouse_device(), sm.button_count(maps))

    def _spacemouse_key_rows(self):
        maps = self._spacemouse_maps()
        model = self._spacemouse_model(maps)
        return model, sm.key_rows(model, maps, self._sm_extra_buttons)

    def _spacemouse_row_text(self, key_row):
        """(subtitle, tooltip, dim) of a key's row under the chosen scope and layer."""
        return sx.row_info(
            self.config, self._sm_scope, self._sm_layer, key_row, self._sm_titles(), self._spacemouse_device())

    def _rebuild_spacemouse_rows(self):
        box = self._sm_keys_box
        if box is None or self.config is None:
            return
        with kept_focus(box):
            _clear_children(box)
            self._fill_spacemouse_rows(box)

    def _fill_spacemouse_rows(self, box):
        self._sm_rows = {}
        self._sm_rows_device = self._spacemouse_device()
        model, key_rows = self._spacemouse_key_rows()
        groups = {}
        for key_row in key_rows:
            if key_row.group not in groups:
                groups[key_row.group] = Adw.PreferencesGroup(title=sm.group_title(model, key_row.group))
                box.append(groups[key_row.group])
            text, tooltip, dim = self._spacemouse_row_text(key_row)
            row = Adw.ActionRow(title=GLib.markup_escape_text(key_row.title))
            row.set_title_lines(1)
            row.set_subtitle_lines(1)
            printed = Gtk.Label(label=key_row.label, width_chars=6, max_width_chars=8)
            printed.set_ellipsize(3)  # Pango.EllipsizeMode.END
            printed.add_css_class("dim-label")
            printed.add_css_class("caption")
            row.add_prefix(printed)
            row.set_subtitle(GLib.markup_escape_text(text))
            row.set_tooltip_text(tooltip)
            if dim:
                row.add_css_class("dim-label")
            row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
            row.set_activatable(True)
            row.connect("activated", lambda _row, number=key_row.indexes[0]: self._show_spacemouse_button_dialog(number))
            groups[key_row.group].add(row)
            for index in key_row.indexes:
                self._sm_rows[index] = row

    # Identify by pressing ----------------------------------------------------------

    def _toggle_spacemouse_identify(self):
        if self._sm_probe is not None:
            self._stop_spacemouse_probe()
            return
        probe = sm.ButtonProbe(self.config.spacemouse.socket, self._on_spacemouse_pressed)
        self._sm_probe = probe
        self._sm_identify_row.set_title("Connecting to spacenavd… (click to cancel)")

        def started(ok):
            if self._sm_probe is not probe:
                return
            if not ok:
                self._stop_spacemouse_probe()
                self._toast("spacenavd is not reachable: install and start it first")
                return
            self._sm_identify_row.set_title("Press a button now… (click to cancel)")

        probe.start(started)

    def _stop_spacemouse_probe(self):
        if self._sm_probe is not None:
            self._sm_probe.stop()
            self._sm_probe = None
        if self._sm_identify_row is not None:
            self._sm_identify_row.set_title("Press a SpaceMouse button…")

    def _on_spacemouse_pressed(self, index):
        if index is None:
            self._stop_spacemouse_probe()
            self._toast("The connection to spacenavd was lost")
            return
        self._stop_spacemouse_probe()
        if not 0 <= index < sm.SPACEMOUSE_BUTTONS:
            return
        if index not in self._sm_rows:
            self._sm_extra_buttons.add(index)
            self._rebuild_spacemouse_rows()
        row = self._sm_rows[index]
        row.grab_focus()
        row.add_css_class("proart-pressed")
        GLib.timeout_add(1800, lambda: row.remove_css_class("proart-pressed") or GLib.SOURCE_REMOVE)
        self._toast(f"{sm.button_name(index, self._spacemouse_model(self._spacemouse_maps()))} · button {index}")

    def _show_spacemouse_button_dialog(self, index):
        SpaceMouseButtonDialog(self, index).present()
