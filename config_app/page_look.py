"""The Skins page: the dial's place and visibility and the skin gallery (the editor
is in skin_editor.py). The dial look rows are also used by the profile and function
editors."""

import copy
import math
from collections import namedtuple

from gi.repository import Adw, Gdk, Gtk

from config.schema import POINTER_GAP_MAX
from config.skins import (
    DIR_KEY,
    SKINS_DIR,
    delete_user_skin,
    is_builtin,
    load_skins,
    resolve_skin,
    skin_name,
)
from config_app.app_part import AppPart
from config_app.skin_editor import SkinEditor, delete_unused_picture
from config_app.widgets import (
    DEFAULT_ACCENT,
    _button_row,
    _clear_children,
    _combo_row,
    _hex_to_rgb,
    _icon_button,
    _rgba_to_hex,
    _spin_row,
    _switch_row,
    centred_square,
)
from desktop.color_scheme import ColorScheme
from overlay.gtk_icons import draw_icon
from overlay.painter import DialView, paint_dial

# The default menu, used to preview skins.
SAMPLE_TITLES = ("Volume", "Brightness", "Scroll", "Zoom", "Undo / Redo", "Media")
SAMPLE_COLORS = ("#6cb6ff", "#f4c95d", "#9ad17b", "#e7b98d", "#c99bff", "#ff8f8f")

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

# A card of the gallery: the flow box child, the box in it, the dial and the style badges.
SkinCard = namedtuple("SkinCard", "child box preview badges")


class LookPage(AppPart):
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
            description="Changes show at once.",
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
            "Show finger position", "A dot on the ring follows the finger or the mouse",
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
        accent.update_property([Gtk.AccessibleProperty.LABEL], ["Accent colour"])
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

        def point_picked(x, y):
            set_value("custom_x", x)
            set_value("custom_y", y)
            show_point()

        picker = self._screen_point_picker(lambda: (current("custom_x"), current("custom_y")), point_picked)
        add(picker)
        # The same point for the keyboard.
        point_rows = {
            key: _spin_row(title, subtitle, round(current(key) * 100), 0, 100, 1, 0,
                           lambda value, key=key: point_typed(key, round(value)))
            for key, title, subtitle in (
                ("custom_x", "Across", "Percent of the screen's width"),
                ("custom_y", "Down", "Percent of the screen's height"),
            )
        }
        for row in point_rows.values():
            add(row)

        def show_point():
            for key, row in point_rows.items():
                row.set_value(round(current(key) * 100))

        def point_typed(key, percent):
            # Showing a dragged point, which is finer than whole percents, changes nothing.
            if percent != round(current(key) * 100):
                set_value(key, percent / 100)
                picker.get_child().queue_draw()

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
            show_point()
            for row in (picker, *point_rows.values()):
                row.set_visible(get("position") == "custom")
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
        dragging: dict[str, tuple | None] = {"start": None, "point": None}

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

    def _skin_group(self):
        group = Adw.PreferencesGroup(
            title="Skin",
            description="How the on-screen dial looks. Customise a skin to make your own; "
            "skins are small JSON files that you or an AI assistant can also write by hand.",
        )
        self._skin_gallery = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.SINGLE, homogeneous=True,
            column_spacing=12, row_spacing=12, min_children_per_line=2, max_children_per_line=3,
        )
        self._skin_gallery.add_css_class("proart-skin-gallery")
        self._skin_gallery.connect(
            "child-activated", lambda _gallery, child: self._select_skin(list(self._skin_cards)[child.get_index()]))
        group.add(self._skin_gallery)

        # Clear entry points; the pencil on each card does the same.
        customise = _button_row("Customise the selected skin…", "document-edit-symbolic")
        customise.connect("activated", lambda _row: self._customise_skin(self._current_skin_id()))
        group.add(customise)
        new = _button_row("New skin…", "list-add-symbolic")
        new.connect("activated", lambda _row: self._show_skin_editor(None, self._new_skin_draft(self._current_skin_id())))
        group.add(new)
        self._fill_skin_gallery()
        return group

    def _current_skin_id(self):
        current = getattr(self.config.overlay, self._skin_attribute())
        return current if current in self._skins else "glass"

    def _customise_skin(self, skin_id):
        if is_builtin(skin_id):
            self._show_skin_editor(None, self._new_skin_draft(skin_id))
        else:
            self._show_skin_editor(skin_id, copy.deepcopy(self._skins[skin_id]))

    def _style_group(self):
        group = Adw.PreferencesGroup()
        follow = _switch_row(
            "Match system style", "Use one skin while the desktop is light and another while it is dark",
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
        names = [skin_name(self._skins, key) for key in ids]
        for attribute, (row, handler) in self._style_rows.items():
            row.handler_block(handler)
            # Never while the row reports a choice: GTK still uses the old list then and crashes.
            if [item.get_string() for item in row.get_model() or ()] != names:
                row.set_model(Gtk.StringList.new(names))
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
        """Another skin is in use, or the colours the dials are painted with changed."""
        if self._skin_gallery is not None:
            self._mark_skins()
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
        area.set_draw_func(lambda _area, cr, width, height: paint_dial(cr, view_for(), *centred_square(width, height), draw_icon=draw_icon))
        return area

    def _fill_skin_gallery(self):
        """A card for every skin."""
        _clear_children(self._skin_gallery)
        self._skin_cards = {skin_id: self._skin_card(skin_id) for skin_id in self._skins}
        for card in self._skin_cards.values():
            self._skin_gallery.append(card.child)
        self._mark_skins()

    def _mark_skins(self):
        """Show which skins are in use; the cards stay, and with them the focus."""
        overlay = self.config.overlay
        current = self._current_skin_id()
        for skin_id, card in self._skin_cards.items():
            if skin_id == current:
                card.box.add_css_class("selected")
                self._skin_gallery.select_child(card.child)
            else:
                card.box.remove_css_class("selected")
            for attribute, badge in card.badges.items():
                badge.set_visible(overlay.follow_system_style and getattr(overlay, attribute) == skin_id)
            card.preview.queue_draw()

    def _skin_card(self, skin_id):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.add_css_class("proart-skin-card")
        preview = self._skin_preview_area(lambda: self._sample_view(self._skin(skin_id)), 116)
        preview.set_cursor_from_name("pointer")
        preview.set_tooltip_text(self._skins[skin_id].get("description") or "Use this skin")
        # The badges sit on the preview: in the footer they widened the
        # card they moved to, and with it every card (the gallery is
        # homogeneous), so a click changed the number of columns.
        preview_overlay = Gtk.Overlay(child=preview)
        badge_box = Gtk.Box(spacing=4, halign=Gtk.Align.START, valign=Gtk.Align.START, can_target=False)
        badges = {}
        for attribute, text in (("skin_light", "Light"), ("skin", "Dark")):
            badges[attribute] = Gtk.Label(label=text)
            badges[attribute].add_css_class("proart-badge")
            badge_box.append(badges[attribute])
        preview_overlay.add_overlay(badge_box)
        box.append(preview_overlay)
        box.append(self._skin_card_footer(skin_id))
        child = Gtk.FlowBoxChild(child=box)
        child.update_property([Gtk.AccessibleProperty.LABEL], [skin_name(self._skins, skin_id)])
        return SkinCard(child, box, preview, badges)

    def _skin_card_footer(self, skin_id):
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
        footer.append(_icon_button(
            "document-edit-symbolic", "Customise a copy" if is_builtin(skin_id) else "Edit",
            lambda: self._customise_skin(skin_id), "circular",
        ))
        if not is_builtin(skin_id):
            footer.append(_icon_button(
                "user-trash-symbolic", "Delete", lambda: self._confirm_delete_skin(skin_id), "circular"))
        return footer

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
            delete_unused_picture(picture)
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
        SkinEditor(self, skin_id, draft).present()

    def _reload_skins(self):
        self._skins = load_skins()
        self._fill_skin_gallery()
        self._on_skins_changed()
