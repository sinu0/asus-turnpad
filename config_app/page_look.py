"""The Skins page: the dial's place and visibility, the skin gallery and the skin
editor. The dial look rows are also used by the profile and function editors."""

import copy
import json
import math
from pathlib import Path

from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk

from config.schema import POINTER_GAP_MAX
from config.skins import (
    DIAL_SHAPES,
    DIR_KEY,
    MENU_STYLES,
    PALETTE_KEYS,
    SKINS_DIR,
    TILE_SHAPES,
    TILE_SIZE_MAX,
    TILE_SIZE_MIN,
    ai_prompt,
    color_to_hex,
    delete_user_skin,
    is_builtin,
    load_skins,
    new_skin_id,
    resample_outline,
    resolve_outline,
    resolve_skin,
    save_user_skin,
    skin_name,
    user_skins,
    without_private_keys,
)
from config_app.outline_editor import PRESETS, OutlineEditor
from config_app.widgets import (
    DEFAULT_ACCENT,
    _button_row,
    _clear_children,
    _combo_row,
    _hex_to_rgb,
    _rgba_to_hex,
    _spin_row,
    _switch_row,
)
from desktop.color_scheme import ColorScheme
from overlay.gtk_icons import draw_icon
from overlay.painter import DialView, paint_dial

# The default menu, used to preview skins.
SAMPLE_TITLES = ("Volume", "Brightness", "Scroll", "Zoom", "Undo / Redo", "Media")
SAMPLE_COLORS = ("#6cb6ff", "#f4c95d", "#9ad17b", "#e7b98d", "#c99bff", "#ff8f8f")
MENU_STYLE_LABELS = {"bubbles": "Icon bubbles", "segments": "Ring of sectors"}
SHAPE_LABELS = {
    "circle": "Circle", "square": "Square", "octagon": "Octagon",
    "knurled": "Knurled edge", "scalloped": "Wavy edge", "custom": "Custom (draw it below)",
}
TILE_LABELS = {"circle": "Circle", "square": "Rounded square", "diamond": "Diamond", "hexagon": "Hexagon"}
# Background pictures are stored as PNG no larger than this.
BACKGROUND_SIZE = 720

POSITION_LABELS = {
    "center": "Centre of the screen",
    "lower": "Slightly below centre",
    "bottom": "Bottom of the screen",
    "top": "Top of the screen",
    "custom": "Custom place",
    "pointer": "Near the pointer",
}
POINTER_SIDE_LABELS = {
    "below-right": "Below right",
    "below-left": "Below left",
    "above-right": "Above right",
    "above-left": "Above left",
    "right": "Right",
    "left": "Left",
    "above": "Above",
    "below": "Below",
}
VISIBILITY_LABELS = {
    "full": "Always visible",
    "fade": "Fade while turning",
    "pill": "Small label instead of the dial",
}


class LookPage:
    """Mixin of the settings app's Application (main.py), which holds the state."""

    def _watch_system_style(self):
        self._color_scheme = ColorScheme()
        self._color_scheme.on_changed(self._on_skins_changed)

    def _system_is_light(self):
        return self._color_scheme is not None and not self._color_scheme.prefers_dark()

    def _skin_attribute(self):
        """The overlay setting the dial uses right now: skin or skin_light."""
        overlay = self.config.overlay
        return "skin_light" if overlay.follow_system_style and self._system_is_light() else "skin"

    def _skin(self, skin_id=None):
        return resolve_skin(self._skins, skin_id or getattr(self.config.overlay, self._skin_attribute()))

    # --- Skins and the on-screen dial --------------------------------------------------

    def _build_look_page(self):
        content = self._page_box()
        content.append(self._skin_group())
        content.append(self._style_group())

        overlay = Adw.PreferencesGroup(
            title="On-screen dial",
            description="Applied by the GNOME Shell extension immediately.",
        )
        overlay.add(_spin_row(
            "Size", "Scale of the dial overlay",
            self.config.overlay.scale, 0.6, 1.6, 0.05, 2,
            lambda value: self._set_config("overlay", "scale", round(value, 2)),
        ))
        self._dial_look_rows(
            overlay.add,
            lambda key: getattr(self.config.overlay, key),
            lambda key, value: self._set_config("overlay", key, value),
        )
        overlay.add(_spin_row(
            "Stay visible after release", "Milliseconds, so the final value can be read",
            self.config.overlay.hide_delay_ms, 0, 5000, 100, 0,
            lambda value: self._set_config("overlay", "hide_delay_ms", int(value)),
        ))
        overlay.add(_switch_row(
            "Show action hints", "Labels for both rotation directions and the tap action",
            self.config.overlay.show_hints,
            lambda active: self._set_config("overlay", "show_hints", active),
        ))
        overlay.add(_spin_row(
            "Progress arc from", "Show a progress arc while turning functions whose step is at least this many degrees",
            self.config.overlay.progress_above_degrees, 5, 360, 5, 0,
            lambda value: self._set_config("overlay", "progress_above_degrees", int(value)),
        ))
        overlay.add(_switch_row(
            "Show finger position", "A dot follows the finger around the ring",
            self.config.overlay.show_pointer,
            lambda active: self._set_config("overlay", "show_pointer", active),
        ))
        accent_row = Adw.ActionRow(title="Accent colour", subtitle="Used for functions without their own colour")
        accent = Gtk.ColorDialogButton.new(Gtk.ColorDialog(with_alpha=False))
        accent.set_valign(Gtk.Align.CENTER)
        rgba = Gdk.RGBA()
        rgba.parse(self.config.overlay.accent or DEFAULT_ACCENT)
        accent.set_rgba(rgba)
        accent.connect("notify::rgba", lambda button, _param: self._set_accent(_rgba_to_hex(button.get_rgba())))
        accent_row.add_suffix(accent)
        overlay.add(accent_row)
        content.append(overlay)
        return self._scrolled_content(content)

    def _dial_look_expander(self, tooltip, get, set_value, inherit_label, inherited):
        """The dial look rows of a profile or function, folded."""
        expander = Adw.ExpanderRow(title="On-screen dial")
        expander.set_tooltip_text(tooltip)
        # The rows' handlers must not hold the row around them: it would never be freed.
        around = expander.weak_ref()

        def summary():
            parts = []
            if get("position") is not None:
                parts.append(POSITION_LABELS[get("position")])
            if get("visibility") is not None:
                parts.append(VISIBILITY_LABELS[get("visibility")])
            around().set_subtitle(" · ".join(parts) or inherit_label)

        def changed(key, value):
            set_value(key, value)
            summary()

        self._dial_look_rows(expander.add_row, get, changed, inherit_label, inherited)
        summary()
        return expander

    def _dial_look_rows(self, add, get, set_value, inherit_label=None, inherited=None):
        """Position and visibility of the on-screen dial.

        get(key) is this level's value and set_value(key, value) stores one.
        A profile or function also gets inherit_label ("As default"), a
        choice that removes its own value (set_value(key, None)), and
        inherited(key), the value from the level above.
        """

        def current(key):
            value = get(key)
            return inherited(key) if value is None and inherited else value

        def choices_row(title, key, labels, extra_keys):
            """extra_keys: {option: keys} of the details an option shows."""
            options = ([None] if inherit_label else []) + list(labels)
            names = [
                f"{inherit_label} ({labels[inherited(key)]})" if option is None else labels[option]
                for option in options
            ]

            def chosen(index):
                option = options[index]
                if option is None:
                    for extra in (key, *(extra for keys in extra_keys.values() for extra in keys)):
                        set_value(extra, None)
                else:
                    set_value(key, option)
                    # Keep the inherited details so the choice looks the same.
                    for extra in extra_keys.get(option, ()):
                        if get(extra) is None:
                            set_value(extra, current(extra))
                update()

            selected = get(key)
            return _combo_row(title, None, names, options.index(selected) if selected in options else 0, chosen)

        position = choices_row("Position", "position", POSITION_LABELS, {
            "custom": ("custom_x", "custom_y"),
            "pointer": ("pointer_side", "pointer_gap"),
        })
        add(position)
        picker = self._screen_point_picker(
            lambda: (current("custom_x"), current("custom_y")),
            lambda x, y: (set_value("custom_x", x), set_value("custom_y", y)),
        )
        add(picker)
        sides = list(POINTER_SIDE_LABELS)
        side = _combo_row(
            "Side of the pointer", "Another side when there is no room on this one",
            list(POINTER_SIDE_LABELS.values()),
            sides.index(current("pointer_side")) if current("pointer_side") in sides else 0,
            lambda index: set_value("pointer_side", sides[index]),
        )
        add(side)
        gap = _spin_row(
            "Distance from the pointer", "Pixels between the pointer and the dial",
            current("pointer_gap"), 0, POINTER_GAP_MAX, 4, 0,
            lambda value: set_value("pointer_gap", int(value)),
        )
        add(gap)
        visibility = choices_row("Visibility", "visibility", VISIBILITY_LABELS, {"fade": ("fade_opacity",)})
        add(visibility)
        fade = _spin_row(
            "Fade to", "Percent of full opacity, reached a second after the finger lands",
            current("fade_opacity"), 0, 100, 5, 0,
            lambda value: set_value("fade_opacity", int(value)),
        )
        add(fade)

        def update():
            picker.set_visible(get("position") == "custom")
            side.set_visible(get("position") == "pointer")
            gap.set_visible(get("position") == "pointer")
            fade.set_visible(get("visibility") == "fade")

        update()

    def _monitor_size(self):
        """Logical size of the first monitor, as GNOME places the dial on it."""
        display = Gdk.Display.get_default()
        monitors = display.get_monitors() if display else None
        if monitors is not None and monitors.get_n_items():
            geometry = monitors.get_item(0).get_geometry()
            if geometry.width and geometry.height:
                return geometry.width, geometry.height
        return 1440, 900

    def _screen_point_picker(self, get_point, set_point):
        """A miniature screen; dragging the dial on it picks its centre."""
        screen_width, screen_height = self._monitor_size()
        area = Gtk.DrawingArea(hexpand=True, margin_top=10, margin_bottom=10, margin_start=12, margin_end=12)
        area.set_content_height(160)
        area.set_cursor_from_name("grab")
        area.set_tooltip_text("Drag the dial to where it should appear")
        dragging = {"start": None, "point": None}

        def screen(width, height):
            ratio = screen_width / screen_height
            w, h = (height - 4) * ratio, height - 4
            if w > width - 4:
                w, h = width - 4, (width - 4) / ratio
            return (width - w) / 2, (height - h) / 2, w, h

        def draw(_area, cr, width, height):
            x0, y0, w, h = screen(width, height)
            cr.rectangle(x0, y0, w, h)
            cr.set_source_rgba(1, 1, 1, 0.05)
            cr.fill_preserve()
            cr.set_source_rgba(1, 1, 1, 0.3)
            cr.set_line_width(1)
            cr.stroke()
            # GNOME's top bar.
            cr.rectangle(x0, y0, w, max(2, h * 0.03))
            cr.set_source_rgba(1, 1, 1, 0.14)
            cr.fill()
            px, py = dragging["point"] or get_point()
            radius = 180 * self.config.overlay.scale / screen_height * h
            # The extension keeps the dial on the screen.
            cx = min(max(x0 + px * w, x0 + radius), x0 + w - radius)
            cy = min(max(y0 + py * h, y0 + radius), y0 + h - radius)
            red, green, blue = _hex_to_rgb(self.config.overlay.accent or DEFAULT_ACCENT)
            cr.arc(cx, cy, radius, 0, 2 * math.pi)
            cr.set_source_rgba(red, green, blue, 0.35)
            cr.fill_preserve()
            cr.set_source_rgba(red, green, blue, 0.9)
            cr.set_line_width(1.5)
            cr.stroke()
            cr.arc(x0 + px * w, y0 + py * h, 2.5, 0, 2 * math.pi)
            cr.set_source_rgba(1, 1, 1, 0.9)
            cr.fill()

        def point_at(x, y):
            x0, y0, w, h = screen(area.get_width(), area.get_height())
            return (round(min(max((x - x0) / w, 0.0), 1.0), 3), round(min(max((y - y0) / h, 0.0), 1.0), 3))

        def begin(_gesture, x, y):
            dragging["start"] = (x, y)
            dragging["point"] = point_at(x, y)
            area.queue_draw()

        def update(_gesture, dx, dy):
            x, y = dragging["start"]
            dragging["point"] = point_at(x + dx, y + dy)
            area.queue_draw()

        def end(gesture, dx, dy):
            update(gesture, dx, dy)
            set_point(*dragging["point"])
            dragging["point"] = None
            area.queue_draw()

        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", begin)
        drag.connect("drag-update", update)
        drag.connect("drag-end", end)
        area.add_controller(drag)
        area.set_draw_func(draw)
        row = Adw.PreferencesRow(activatable=False)
        row.set_child(area)
        return row

    def _set_accent(self, value):
        self._set_config("overlay", "accent", value)
        self._on_skins_changed()

    # --- skins ------------------------------------------------------------------

    def _light_group(self):
        group = Adw.PreferencesGroup(
            title="DialPad light",
            description="Brightness of the DialPad while it is on.",
        )
        backlight = self.config.backlight
        level = _spin_row(
            "Brightness", "0 keeps the light off; the dial still works",
            backlight.level, 0, 8, 1, 0,
            lambda value: self._set_config("backlight", "level", int(value)),
        )
        level.set_sensitive(not backlight.follow_keyboard)

        def follow_changed(active):
            level.set_sensitive(not active)
            self._set_config("backlight", "follow_keyboard", active)

        group.add(_switch_row(
            "Follow keyboard backlight",
            "The keyboard brightness key sets the DialPad light too, including off",
            backlight.follow_keyboard, follow_changed,
        ))
        group.add(level)
        return group

    def _skin_group(self):
        group = Adw.PreferencesGroup(
            title="Skin",
            description="How the on-screen dial looks. Customise a skin to make your own; "
            "skins are small JSON files that you or an AI assistant can also write by hand.",
        )
        self._skin_gallery = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
            column_spacing=12, row_spacing=12, min_children_per_line=2, max_children_per_line=3,
        )
        self._skin_gallery.add_css_class("proart-skin-gallery")
        group.add(self._skin_gallery)

        # Clear entry points; the pencil on each card does the same.
        customise = _button_row("Customise the selected skin…", "document-edit-symbolic")
        customise.connect("activated", lambda _row: self._customise_current_skin())
        group.add(customise)
        new = _button_row("New skin…", "list-add-symbolic")
        new.connect("activated", lambda _row: self._show_skin_editor(None, self._new_skin_draft(self._current_skin_id())))
        group.add(new)
        self._refresh_skin_gallery()
        return group

    def _current_skin_id(self):
        current = getattr(self.config.overlay, self._skin_attribute())
        return current if current in self._skins else "glass"

    def _customise_current_skin(self):
        skin_id = self._current_skin_id()
        if is_builtin(skin_id):
            self._show_skin_editor(None, self._new_skin_draft(skin_id))
        else:
            self._show_skin_editor(skin_id, copy.deepcopy(self._skins[skin_id]))

    def _style_group(self):
        group = Adw.PreferencesGroup()
        follow = _switch_row(
            "Match system style", "Use one skin while GNOME is light and another while it is dark",
            self.config.overlay.follow_system_style,
            lambda active: (self._set_config("overlay", "follow_system_style", active), self._on_skins_changed()),
        )
        group.add(follow)
        for attribute, title in (("skin", "Dark style"), ("skin_light", "Light style")):
            row = Adw.ComboRow(title=title)
            handler = row.connect(
                "notify::selected",
                lambda row, _param, attribute=attribute: self._choose_style_skin(attribute, row.get_selected()),
            )
            self._style_rows[attribute] = (row, handler)
            group.add(row)
        self._sync_style_rows()
        return group

    def _sync_style_rows(self):
        ids = list(self._skins)
        for attribute, (row, handler) in self._style_rows.items():
            row.handler_block(handler)
            row.set_model(Gtk.StringList.new([skin_name(self._skins, key) for key in ids]))
            current = getattr(self.config.overlay, attribute)
            row.set_selected(ids.index(current) if current in ids else 0)
            row.set_visible(self.config.overlay.follow_system_style)
            row.handler_unblock(handler)

    def _choose_style_skin(self, attribute, index):
        ids = list(self._skins)
        if 0 <= index < len(ids):
            self._set_config("overlay", attribute, ids[index])
            self._on_skins_changed()

    def _on_skins_changed(self):
        self._refresh_skin_gallery()
        self._sync_style_rows()
        if self._dial_preview is not None:
            self._dial_preview.queue_draw()

    def _sample_view(self, skin, selected=False):
        accent = self.config.overlay.accent or DEFAULT_ACCENT
        if selected:
            return DialView(
                skin, SAMPLE_TITLES, SAMPLE_COLORS, accent, title="Volume",
                selected=True, value=64, unit="%", pointer=118,
            )
        return DialView(skin, SAMPLE_TITLES, SAMPLE_COLORS, accent, title="Zoom", profile="Default", pointer=228)

    def _skin_preview_area(self, view_for, size):
        area = Gtk.DrawingArea()
        area.set_content_width(size)
        area.set_content_height(size)
        area.set_draw_func(lambda _area, cr, width, height: paint_dial(cr, view_for(), *self._preview_square(width, height), draw_icon=draw_icon))
        return area

    def _refresh_skin_gallery(self):
        if self._skin_gallery is None:
            return
        _clear_children(self._skin_gallery)
        overlay = self.config.overlay
        current = getattr(overlay, self._skin_attribute())
        current = current if current in self._skins else "glass"
        for skin_id in self._skins:
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            card.add_css_class("proart-skin-card")
            if skin_id == current:
                card.add_css_class("selected")
            resolved = self._skin(skin_id)
            preview = self._skin_preview_area(lambda resolved=resolved: self._sample_view(resolved), 116)
            # The badges sit on the preview: in the footer they widened the
            # card they moved to, and with it every card (the gallery is
            # homogeneous), so a click changed the number of columns.
            preview_overlay = Gtk.Overlay(child=preview)
            badges = Gtk.Box(spacing=4, halign=Gtk.Align.START, valign=Gtk.Align.START)
            if overlay.follow_system_style:
                for attribute, badge_text in (("skin_light", "Light"), ("skin", "Dark")):
                    if getattr(overlay, attribute) == skin_id:
                        badge = Gtk.Label(label=badge_text)
                        badge.add_css_class("proart-badge")
                        badges.append(badge)
            preview_overlay.add_overlay(badges)
            badges.set_can_target(False)
            card.append(preview_overlay)

            footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            name = skin_name(self._skins, skin_id)
            label = Gtk.Label(label=name, xalign=0, hexpand=True)
            label.set_ellipsize(3)
            # A long name must not widen the card either; it shortens instead.
            label.set_max_width_chars(12)
            label.set_tooltip_text(
                name if is_builtin(skin_id) else f"{name} · your skin · {SKINS_DIR / (skin_id + '.json')}"
            )
            footer.append(label)
            edit = Gtk.Button.new_from_icon_name("document-edit-symbolic")
            edit.add_css_class("flat")
            edit.add_css_class("circular")
            if is_builtin(skin_id):
                edit.set_tooltip_text("Customise a copy")
                edit.connect("clicked", lambda _b, skin_id=skin_id: self._show_skin_editor(None, self._new_skin_draft(skin_id)))
            else:
                edit.set_tooltip_text("Edit")
                edit.connect("clicked", lambda _b, skin_id=skin_id: self._show_skin_editor(skin_id, copy.deepcopy(self._skins[skin_id])))
            footer.append(edit)
            if not is_builtin(skin_id):
                delete = Gtk.Button.new_from_icon_name("user-trash-symbolic")
                delete.add_css_class("flat")
                delete.add_css_class("circular")
                delete.set_tooltip_text("Delete")
                delete.connect("clicked", lambda _b, skin_id=skin_id: self._confirm_delete_skin(skin_id))
                footer.append(delete)
            card.append(footer)

            click = Gtk.GestureClick.new()
            click.connect("released", lambda *_args, skin_id=skin_id: self._select_skin(skin_id))
            preview.add_controller(click)
            preview.set_cursor_from_name("pointer")
            preview.set_tooltip_text(self._skins[skin_id].get("description") or "Use this skin")
            self._skin_gallery.append(card)

    def _confirm_delete_skin(self, skin_id, deleted=None):
        """Ask, then delete a user skin and its picture; deleted() runs afterwards."""
        skin = self._skins.get(skin_id) or {}
        background = skin.get("background")
        picture = background.get("image") if isinstance(background, dict) else None
        dialog = Adw.AlertDialog(
            heading=f"Delete “{skin_name(self._skins, skin_id)}”?",
            body="The skin file and its background picture are removed from the skins folder."
            if picture else "The skin file is removed from the skins folder.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("delete", "Delete")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_close_response("cancel")

        def respond(_dialog, response):
            if response != "delete":
                return
            delete_user_skin(skin_id)
            self._delete_unused_picture(picture)
            fallback = skin.get("base") if is_builtin(skin.get("base") or "") else None
            for attribute, default in (("skin", "glass"), ("skin_light", "frost")):
                if getattr(self.config.overlay, attribute) == skin_id:
                    self._set_config("overlay", attribute, fallback or default)
            self._reload_skins()
            if deleted:
                deleted()
            self._toast("Skin deleted")

        dialog.connect("response", respond)
        dialog.present(self._window)

    def _select_skin(self, skin_id):
        """Use a skin for the style the system is in now."""
        attribute = self._skin_attribute()
        if getattr(self.config.overlay, attribute) == skin_id:
            return
        self._set_config("overlay", attribute, skin_id)
        self._on_skins_changed()

    def _new_skin_draft(self, base_id):
        base_id = base_id if base_id in self._skins else "glass"
        return {"name": f"My {skin_name(self._skins, base_id)}", "base": base_id, "palette": {}, DIR_KEY: str(SKINS_DIR)}

    def _show_skin_editor(self, skin_id, draft):
        """Edit a user skin (skin_id) or create one (skin_id None) from a draft.

        The draft keeps only what differs from its base skin, so saved files
        stay short and readable.
        """
        draft.setdefault("palette", {})
        if not isinstance(draft["palette"], dict):
            draft["palette"] = {}
        draft.setdefault(DIR_KEY, str(SKINS_DIR))
        # Pictures imported in this editor; the unused ones go when it closes.
        created_images = []
        saved = {"done": False}
        dialog = Adw.Dialog(
            title="Edit skin" if skin_id else "New skin", content_width=640, content_height=820,
        )
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        save = Gtk.Button(label="Save")
        save.add_css_class("suggested-action")
        header.pack_end(save)
        view.add_top_bar(header)
        dialog.set_child(view)

        def bases():
            return [key for key in self._skins if key != skin_id]

        def resolved(without_override=None):
            palette = dict(draft["palette"])
            if without_override:
                palette.pop(without_override, None)
            skins = dict(self._skins)
            skins["\0draft"] = {**draft, "palette": palette}
            return resolve_skin(skins, "\0draft")

        previews = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12, halign=Gtk.Align.CENTER)
        previews.set_margin_top(6)
        previews.set_margin_bottom(6)
        menu_preview = self._skin_preview_area(lambda: self._sample_view(resolved()), 230)
        gauge_preview = self._skin_preview_area(lambda: self._sample_view(resolved(), selected=True), 230)
        previews.append(menu_preview)
        previews.append(gauge_preview)
        view.add_top_bar(previews)

        def redraw():
            menu_preview.queue_draw()
            gauge_preview.queue_draw()

        page = Adw.PreferencesPage()
        view.set_content(page)

        general = Adw.PreferencesGroup(title="Skin")
        name = Adw.EntryRow(title="Name")
        name.set_text(str(draft.get("name") or ""))
        name.connect("changed", lambda entry: draft.__setitem__("name", entry.get_text().strip()))
        general.add(name)
        base_ids = bases()
        base_row = _combo_row(
            "Based on", "Everything you do not change comes from this skin",
            [skin_name(self._skins, key) for key in base_ids],
            base_ids.index(draft.get("base")) if draft.get("base") in base_ids else 0,
            lambda index: (draft.__setitem__("base", base_ids[index]), sync_rows(), sync_shape(), redraw()),
        )
        if draft.get("base") not in base_ids and base_ids:
            draft["base"] = base_ids[0]
        general.add(base_row)
        page.add(general)

        # --- shape -------------------------------------------------------
        shape_group = Adw.PreferencesGroup(title="Shape")

        def choice_row(title, subtitle, key, values, labels):
            """A combo whose first entry keeps the base skin's value."""
            options = [None, *values]
            row = _combo_row(
                title, subtitle,
                ["Same as the base skin", *(labels[value] for value in values)],
                options.index(draft.get(key)) if draft.get(key) in values else 0,
                lambda index: (
                    draft.__setitem__(key, options[index]) if index else draft.pop(key, None),
                    sync_shape(), redraw(),
                ),
            )
            shape_group.add(row)
            return row

        choice_row("Dial shape", None, "shape", DIAL_SHAPES, SHAPE_LABELS)
        choice_row("Menu style", None, "menu", MENU_STYLES, MENU_STYLE_LABELS)
        tile_row = choice_row("Function tiles", "Shape of each function in the bubble menu", "tile", TILE_SHAPES, TILE_LABELS)
        tile_size = _spin_row(
            "Tile size", "1 is the standard size",
            resolved()["tileSize"], TILE_SIZE_MIN, TILE_SIZE_MAX, 0.05, 2,
            lambda value: (draft.__setitem__("tileSize", round(value, 2)), redraw()),
        )
        shape_group.add(tile_size)
        page.add(shape_group)

        # --- custom outline -----------------------------------------------
        outline_group = Adw.PreferencesGroup(
            title="Custom outline",
            description="Drag the blue points towards or away from the centre; they snap to the rings "
            "and stay inside the dashed square. Start from a preset and change it.",
        )
        outline_options = Adw.PreferencesGroup()
        outline = resolve_outline(draft.get("outline")) or {"points": list(PRESETS[1][1]), "smooth": PRESETS[1][2]}

        def store_outline(points=None):
            draft["outline"] = {"points": points if points is not None else editor.points, "smooth": smooth.get_active()}
            redraw()

        editor = OutlineEditor(lambda: self._sample_view(resolved()), outline, lambda points: store_outline(points),
                               draw_icon=draw_icon)
        editor_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        editor_box.append(editor)
        presets = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, halign=Gtk.Align.CENTER)

        def use_preset(points, is_smooth):
            editor.set_points(points)
            count.set_value(len(points))
            smooth.set_active(is_smooth)
            store_outline(list(points))

        for label, points, is_smooth in PRESETS:
            button = Gtk.Button(label=label)
            button.add_css_class("pill")
            button.connect("clicked", lambda _button, points=points, is_smooth=is_smooth: use_preset(list(points), is_smooth))
            presets.append(button)
        editor_box.append(presets)
        outline_group.add(editor_box)

        count = _spin_row(
            "Points", "More points allow finer shapes",
            len(outline["points"]), 3, 24, 1, 0,
            lambda value: (editor.set_points(resample_outline(editor.points, int(value))), store_outline())
            if int(value) != len(editor.points) else None,
        )
        outline_options.add(count)
        smooth = _switch_row("Smooth", "Curves through the points instead of straight lines",
                             outline["smooth"], lambda _active: store_outline())
        outline_options.add(smooth)
        outline_options.add(_switch_row("Mirror", "The left half follows the right one",
                                        True, lambda active: setattr(editor, "mirror", active)))
        page.add(outline_group)
        page.add(outline_options)

        def sync_shape():
            effective = resolved()
            custom = draft.get("shape") == "custom" or ("shape" not in draft and effective["shape"] == "custom")
            outline_group.set_visible(custom)
            outline_options.set_visible(custom)
            tile_row.set_sensitive(effective["menu"] == "bubbles")
            tile_size.set_sensitive(effective["menu"] == "bubbles")

        # --- background picture -------------------------------------------
        background_group = Adw.PreferencesGroup(
            title="Background picture",
            description="Any picture; it covers the disc and is cut to its shape.",
        )
        picture_row = Adw.ActionRow(title="Picture")
        choose = Gtk.Button(label="Choose…", valign=Gtk.Align.CENTER)
        remove_picture = Gtk.Button.new_from_icon_name("user-trash-symbolic")
        remove_picture.set_valign(Gtk.Align.CENTER)
        remove_picture.add_css_class("flat")
        remove_picture.set_tooltip_text("Remove the picture")
        picture_row.add_suffix(remove_picture)
        picture_row.add_suffix(choose)
        background_group.add(picture_row)
        opacity = _spin_row(
            "Picture opacity", None,
            (resolved()["background"] or {}).get("opacity", 0.6), 0.05, 1, 0.05, 2,
            lambda value: set_background_opacity(round(value, 2)),
        )
        background_group.add(opacity)
        page.add(background_group)

        def sync_background():
            background = draft.get("background") if isinstance(draft.get("background"), dict) else None
            picture_row.set_subtitle(GLib.markup_escape_text(str(background.get("image"))) if background else "None")
            remove_picture.set_visible(bool(background))
            opacity.set_sensitive(bool(background))

        def set_background_opacity(value):
            if isinstance(draft.get("background"), dict):
                draft["background"]["opacity"] = value
                redraw()

        def picked(dialog_, result):
            try:
                chosen = dialog_.open_finish(result)
            except GLib.Error:
                return
            try:
                image_name = self._import_background(chosen.get_path())
            except GLib.Error as error:
                self._toast(f"Could not read the picture: {error.message}")
                return
            created_images.append(image_name)
            draft["background"] = {"image": image_name, "opacity": round(opacity.get_value(), 2)}
            sync_background()
            redraw()

        def choose_picture(_button):
            images = Gtk.FileFilter()
            images.set_name("Pictures")
            images.add_pixbuf_formats()
            filters = Gio.ListStore.new(Gtk.FileFilter)
            filters.append(images)
            Gtk.FileDialog(title="Background picture", filters=filters).open(self._window, None, picked)

        def drop_picture(_button):
            draft["background"] = None
            sync_background()
            redraw()

        choose.connect("clicked", choose_picture)
        remove_picture.connect("clicked", drop_picture)
        sync_background()

        # --- colours --------------------------------------------------------
        colours = Adw.PreferencesGroup(
            title="Colours",
            description="Many parts are see-through on purpose; raise the opacity to make a colour stand out. "
            "Changed colours get a reset button.",
        )
        rows = {}
        updating = {"active": False}

        def set_value(key, value):
            if updating["active"]:
                return
            draft["palette"][key] = value
            rows[key][1].set_visible(True)
            redraw()

        def reset(key):
            draft["palette"].pop(key, None)
            sync_rows()
            redraw()

        def sync_rows():
            updating["active"] = True
            effective = resolved()["palette"]
            for key, (widget, reset_button, alpha) in rows.items():
                if key == "shadow":
                    widget.set_value(effective["shadow"])
                else:
                    rgba = Gdk.RGBA()
                    rgba.red, rgba.green, rgba.blue, rgba.alpha = effective[key]
                    widget.set_rgba(rgba)
                    alpha.set_value(round(effective[key][3] * 100))
                reset_button.set_visible(key in draft["palette"])
            updating["active"] = False

        def colour_from(button, alpha_percent=None):
            rgba = button.get_rgba()
            alpha = rgba.alpha if alpha_percent is None else alpha_percent / 100
            return color_to_hex((rgba.red, rgba.green, rgba.blue, alpha))

        for key, label, help_text in PALETTE_KEYS:
            reset_button = Gtk.Button.new_from_icon_name("edit-undo-symbolic")
            reset_button.set_tooltip_text("Use the base skin's value")
            reset_button.set_valign(Gtk.Align.CENTER)
            reset_button.add_css_class("flat")
            reset_button.connect("clicked", lambda _button, key=key: reset(key))
            if key == "shadow":
                row = _spin_row(label, help_text, 0.45, 0, 1, 0.05, 2,
                                lambda value: set_value("shadow", round(value, 2)))
                row.add_suffix(reset_button)
                rows[key] = (row, reset_button, None)
            else:
                row = Adw.ActionRow(title=label, subtitle=help_text)
                button = Gtk.ColorDialogButton.new(Gtk.ColorDialog(with_alpha=True))
                button.set_valign(Gtk.Align.CENTER)
                alpha = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
                alpha.set_size_request(110, -1)
                alpha.set_valign(Gtk.Align.CENTER)
                alpha.set_draw_value(False)
                alpha.set_tooltip_text("Opacity")
                button.connect(
                    "notify::rgba",
                    lambda button, _param, key=key, alpha=alpha: (
                        None if updating["active"] else (
                            alpha.set_value(round(button.get_rgba().alpha * 100)),
                            set_value(key, colour_from(button)),
                        )
                    ),
                )
                alpha.connect(
                    "value-changed",
                    lambda alpha, key=key, button=button: set_value(key, colour_from(button, alpha.get_value())),
                )
                row.add_suffix(reset_button)
                row.add_suffix(alpha)
                row.add_suffix(button)
                rows[key] = (button, reset_button, alpha)
            colours.add(row)
        page.add(colours)
        sync_rows()
        sync_shape()

        sharing = Adw.PreferencesGroup(
            title="Share and AI",
            description="Ask an assistant for a skin: copy the prompt, describe your idea, "
            "copy its JSON answer and paste it here.",
        )

        def clipboard():
            return self._window.get_display().get_clipboard()

        def snapshot():
            # "background": null is kept: it removes the base skin's picture.
            return {
                key: value for key, value in without_private_keys(draft).items()
                if value not in (None, "") or key == "background"
            }

        def action_row(title, subtitle, icon, callback):
            row = Adw.ActionRow(title=title, subtitle=subtitle, activatable=True)
            row.add_suffix(Gtk.Image.new_from_icon_name(icon))
            row.connect("activated", lambda _row: callback())
            return row

        def copy_prompt():
            clipboard().set(ai_prompt(snapshot()))
            self._toast("Prompt copied — paste it into your AI assistant")

        def copy_json():
            clipboard().set(json.dumps(snapshot(), indent=4))
            self._toast("Skin copied as JSON")

        def paste_json():
            def done(source, result):
                try:
                    text = source.read_text_finish(result) or ""
                except GLib.Error:
                    text = ""
                start, end = text.find("{"), text.rfind("}")
                try:
                    pasted = json.loads(text[start:end + 1]) if start >= 0 else None
                except ValueError:
                    pasted = None
                if not isinstance(pasted, dict):
                    self._toast("The clipboard holds no skin JSON")
                    return
                try:
                    self._show_skin_editor(skin_id, pasted)
                except (AttributeError, KeyError, TypeError, ValueError):
                    # This editor and its draft stay.
                    self._toast("The skin JSON in the clipboard has values that cannot be used")
                    return
                dialog.close()
                self._toast("Skin pasted — check it and save")

            clipboard().read_text_async(None, done)

        sharing.add(action_row("Copy prompt for AI", "Format description and this skin, ready for any assistant",
                               "edit-copy-symbolic", copy_prompt))
        sharing.add(action_row("Copy JSON", "Share the skin or edit it elsewhere", "edit-copy-symbolic", copy_json))
        sharing.add(action_row("Paste JSON", "Replace this draft with a skin from the clipboard",
                               "edit-paste-symbolic", paste_json))
        sharing.add(action_row(
            "Open skins folder", GLib.markup_escape_text(str(SKINS_DIR)), "folder-open-symbolic",
            lambda: (SKINS_DIR.mkdir(parents=True, exist_ok=True),
                     Gtk.FileLauncher.new(Gio.File.new_for_path(str(SKINS_DIR))).launch(self._window, None, None)),
        ))
        page.add(sharing)

        if skin_id:
            danger = Adw.PreferencesGroup()
            delete = Gtk.Button(label="Delete skin", halign=Gtk.Align.START)
            delete.add_css_class("destructive-action")

            delete.connect("clicked", lambda _b: self._confirm_delete_skin(skin_id, dialog.close))
            danger.add(delete)
            page.add(danger)

        def store(_button):
            draft["name"] = str(draft.get("name") or "My skin")
            target = skin_id or new_skin_id(draft["name"], self._skins)
            save_user_skin(target, snapshot())
            saved["done"] = True
            self._reload_skins()
            self._select_skin(target)
            dialog.close()
            self._toast(f"Saved “{draft['name']}”")

        def closed(_dialog):
            kept = (draft.get("background") or {}).get("image") if saved["done"] and isinstance(draft.get("background"), dict) else None
            for picture in created_images:
                if picture != kept:
                    self._delete_unused_picture(picture)

        save.connect("clicked", store)
        dialog.connect("closed", closed)
        dialog.present(self._window)

    def _import_background(self, path):
        """Store a picture of any format as a PNG in the skins folder; returns its name."""
        pixbuf = GdkPixbuf.Pixbuf.new_from_file(path)
        pixbuf = pixbuf.apply_embedded_orientation() or pixbuf
        width, height = pixbuf.get_width(), pixbuf.get_height()
        # Large photos are scaled so the shorter side covers the disc.
        scale = min(1.0, BACKGROUND_SIZE / min(width, height))
        if scale < 1:
            pixbuf = pixbuf.scale_simple(max(1, round(width * scale)), max(1, round(height * scale)),
                                         GdkPixbuf.InterpType.BILINEAR)
        SKINS_DIR.mkdir(parents=True, exist_ok=True)
        stem = new_skin_id(Path(path).stem, {item.stem for item in SKINS_DIR.glob("*.png")})
        pixbuf.savev(str(SKINS_DIR / f"{stem}.png"), "png", [], [])
        return f"{stem}.png"

    def _delete_unused_picture(self, picture):
        """Delete a picture in the skins folder unless a saved skin uses it."""
        if not picture:
            return
        for skin in user_skins().values():
            background = skin.get("background")
            if isinstance(background, dict) and background.get("image") == picture:
                return
        path = SKINS_DIR / picture
        if path.parent == SKINS_DIR and path.suffix.lower() == ".png" and path.exists():
            path.unlink()

    def _reload_skins(self):
        self._skins = load_skins()
        self._on_skins_changed()
