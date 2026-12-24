"""The Dial Controls page: the settings and functions of one profile and the
preview of its dial."""

import math

from gi.repository import Adw, GLib, Gtk, Pango

from config.labels import describe_macro, segment_icon
from config.presets import pack_for_app, profile_for_pack, segment_color, variant_summary
from config_app import profile_list as pl
from config_app.app_part import AppPart
from config_app.context_dialogs import contexts_group
from config_app.contexts import scope_position
from config_app.kept_focus import kept_focus
from config_app.widgets import (
    DEFAULT_ACCENT,
    _clear_children,
    _colour_swatch,
    _combo_row,
    _icon_button,
    _icon_image,
    _spin_row,
    _switch_row,
    centred_square,
)
from overlay.gtk_icons import draw_icon
from overlay.painter import (
    DIAL_R,
    LIST_MARGIN,
    PAINTED_D,
    DialView,
    hit_function,
    open_submenu,
    paint_dial,
    paint_submenu,
    submenu_size,
)


class ActionsPage(AppPart):
    """Mixin of the settings app's Application (main.py), which holds the state."""

    @staticmethod
    def _unique_title(profile, title, ignore=None, group=None):
        """A title no other function of the menu (or of the group) has."""
        siblings = group.items if group is not None else profile.segments
        existing = {segment.title for segment in siblings if segment is not ignore}
        if title not in existing:
            return title
        index = 2
        while f"{title} {index}" in existing:
            index += 1
        return f"{title} {index}"

    # --- Dial Controls --------------------------------------------------------

    def _build_actions_page(self):
        content = self._page_box()

        hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        hero.add_css_class("proart-hero")
        copy_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        copy_box.set_valign(Gtk.Align.CENTER)
        copy_box.set_hexpand(True)
        eyebrow = Gtk.Label(label="DIAL CONTROLS", xalign=0)
        eyebrow.add_css_class("proart-eyebrow")
        copy_box.append(eyebrow)
        self._actions_heading = Gtk.Label(xalign=0)
        self._actions_heading.add_css_class("title-1")
        self._actions_heading.set_ellipsize(3)
        copy_box.append(self._actions_heading)
        self._actions_subtitle = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
        self._actions_subtitle.add_css_class("dim-label")
        copy_box.append(self._actions_subtitle)

        switcher = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        switcher.set_margin_top(8)
        label = Gtk.Label(label="Profile")
        label.add_css_class("caption-heading")
        switcher.append(label)
        self._profile_dropdown = self._shortening_dropdown()
        self._profile_dropdown_handler = self._profile_dropdown.connect(
            "notify::selected", self._on_profile_dropdown
        )
        switcher.append(self._profile_dropdown)
        copy_box.append(switcher)
        hero.append(copy_box)

        self._dial_preview = Gtk.DrawingArea()
        self._dial_preview.set_content_width(210)
        self._dial_preview.set_content_height(210)
        self._dial_preview.set_draw_func(self._draw_dial_preview)
        self._dial_preview.set_valign(Gtk.Align.CENTER)
        self._dial_preview.set_tooltip_text("Click a function to edit it")
        click = Gtk.GestureClick.new()
        click.connect("pressed", self._on_preview_clicked)
        self._dial_preview.add_controller(click)
        hero.append(self._dial_preview)
        content.append(hero)

        self._actions_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        content.append(self._actions_box)
        return self._scrolled_content(content)

    @staticmethod
    def _shortening_dropdown():
        """A drop-down that shortens a long entry on its button (else the window
        cannot be narrower than the text) and shows it whole in the list."""
        dropdown = Gtk.DropDown.new(Gtk.StringList.new([]), None)
        dropdown.set_list_factory(dropdown.get_factory())
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", lambda _factory, item: item.set_child(
            Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=32)))
        factory.connect("bind", lambda _factory, item: item.get_child().set_label(item.get_item().get_string()))
        dropdown.set_factory(factory)
        return dropdown

    def _on_profile_dropdown(self, dropdown, _param):
        index = dropdown.get_selected()
        if self.config is None or not 0 <= index < len(self.config.profiles):
            return
        profile = self.config.profiles[index]
        if profile is not self._current_profile():
            GLib.idle_add(lambda: self._select_profile(profile, show=False) and False)

    def _sync_profile_dropdown(self):
        if self._profile_dropdown is None or self.config is None:
            return
        self._profile_dropdown.handler_block(self._profile_dropdown_handler)
        labels = [
            profile.name if profile.app_id is None else f"{profile.name}  ·  app"
            for profile in self.config.profiles
        ]
        self._profile_dropdown.set_model(Gtk.StringList.new(labels))
        profile = self._current_profile()
        position = scope_position(self.config.profiles, profile)
        if position is not None:
            self._profile_dropdown.set_selected(position)
        self._profile_dropdown.handler_unblock(self._profile_dropdown_handler)

    def _rebuild_actions_page(self):
        if self._actions_box is None or self._actions_heading is None:
            return
        with kept_focus(self._actions_box):
            self._fill_actions_page()

    def _fill_actions_page(self):
        _clear_children(self._actions_box)
        self._sync_profile_dropdown()
        profile = self._current_profile()
        if profile is None:
            self._actions_heading.set_label("No profile")
            self._actions_subtitle.set_label("Create a profile on the Apps & Profiles page.")
            return

        self._actions_heading.set_label(profile.name)
        self._actions_subtitle.set_label(
            self._profile_summary(profile)
            + (f" · {profile.app_id}" if profile.app_id else " · default profile")
        )
        self._actions_box.append(self._functions_group(profile))
        self._actions_box.append(self._profile_settings_group(profile))
        self._actions_box.append(contexts_group(self, profile))
        self._actions_box.append(self._profile_ai_group(profile))
        if self._dial_preview is not None:
            self._dial_preview.queue_draw()

    def _profile_settings_group(self, profile):
        group = Adw.PreferencesGroup(
            title="Profile behaviour",
            description="Mode, sensitivity and scroll speed apply only to this profile.",
        )

        mode = _combo_row(
            "Dial mode",
            "Radial menu with several functions, or the dial bound to one function",
            ["Radial menu", "Single function"],
            1 if profile.mode == "single" else 0,
            lambda index: self._set_profile_mode(profile, index),
        )
        group.add(mode)

        # The dial can be bound to a function, not to a group.
        titles = [segment.title for segment in profile.active_segments() if not segment.is_group]
        if profile.mode == "single" and titles:
            selected = profile.single_segment()
            group.add(_combo_row(
                "Bound function",
                "Turning the dial always controls this function",
                titles,
                titles.index(selected.title) if selected else 0,
                lambda index: self._set_single_function(profile, titles[index]),
            ))

        group.add(_spin_row(
            "Sensitivity",
            "Higher values need less rotation per step",
            profile.sensitivity, 0.25, 4.0, 0.05, 2,
            lambda value: self._set_profile_value(profile, "sensitivity", round(value, 2)),
        ))
        group.add(_spin_row(
            "Scroll speed",
            "Multiplies scroll distance for Scroll and Zoom functions",
            profile.scroll_speed, 0.25, 4.0, 0.05, 2,
            lambda value: self._set_profile_value(profile, "scroll_speed", round(value, 2)),
        ))
        if profile.mode != "single":
            group.add(_switch_row(
                "Remember last function",
                "Reopen the last used function instead of the menu",
                profile.remember_last,
                lambda active: self._set_profile_value(profile, "remember_last", active),
            ))

        def set_look(key, value):
            if value is None:
                profile.overlay.pop(key, None)
            else:
                profile.overlay[key] = value
            self._changed(rebuild=False)

        group.add(self._dial_look_expander(
            "Where and how the dial shows for this profile and its menu",
            profile.overlay.get, set_look, "As default",
            lambda key: getattr(self.config.overlay, key),
        ))
        return group

    def _functions_group(self, profile):
        group = Adw.PreferencesGroup(
            title="Functions",
            description=(
                "Shown clockwise from the top of the dial. Click a function to edit "
                "its rotation and tap actions."
            ),
        )
        add = Gtk.Button()
        add.add_css_class("suggested-action")
        add.set_child(Adw.ButtonContent(icon_name="list-add-symbolic", label="Add function"))
        add.set_valign(Gtk.Align.CENTER)
        add.connect("clicked", lambda _button: self._show_function_library(profile))
        group.set_header_suffix(add)

        if not profile.segments:
            empty = Adw.ActionRow(
                title="No functions yet",
                subtitle="Add functions from the library or apply a pre-programmed pack.",
            )
            empty.add_prefix(Gtk.Image.new_from_icon_name("dialog-information-symbolic"))
            group.add(empty)

        pack = pack_for_app(profile.app_id)
        if pack is not None and len(profile.segments) < 3:
            row = Adw.ActionRow(
                title=f"Pre-programmed functions for {pack.name}",
                subtitle=", ".join(segment.title for segment in pack.factory()),
            )
            row.add_prefix(Gtk.Image.new_from_icon_name("starred-symbolic"))
            variants = [("Basic", False)] + ([("Advanced", True)] if pack.advanced else [])
            for label, advanced in variants:
                apply = Gtk.Button(label=label)
                apply.set_valign(Gtk.Align.CENTER)
                apply.set_tooltip_text(variant_summary(pack, advanced))
                apply.connect("clicked", lambda _button, advanced=advanced: self._apply_pack(profile, pack, advanced))
                row.add_suffix(apply)
            group.add(row)

        last = len(profile.segments) - 1
        for index, segment in enumerate(profile.segments):
            group.add(self._function_row(profile, segment, index, last))
        return group

    def _function_row(self, profile, segment, index, last, group=None, refresh=None):
        """A function of the menu, or of group (refresh then redraws the
        group's editor after a change)."""
        row = Adw.ActionRow(title=GLib.markup_escape_text(segment.title))
        row.item = segment
        parts = []
        if segment.is_group:
            titles = [item.title for item in segment.active_items()]
            count = f"Group of {len(titles)} function{'s' if len(titles) != 1 else ''}"
            parts.append(f"{count}: {', '.join(titles)}" if titles else "Empty group: add functions to it")
        ccw, cw, tap = (describe_macro(segment.macro_ccw), describe_macro(segment.macro_cw),
                        describe_macro(segment.macro_center))
        if ccw or cw:
            parts.append(f"↺ {ccw or '—'}   ↻ {cw or '—'}")
        if tap:
            parts.append(f"Tap: {tap}")
        if segment.value_command:
            parts.append(f"shows value{(' in ' + segment.unit) if segment.unit else ''}")
        held = [name for name, actions in segment.with_modifier.items() if not actions.is_empty()]
        if held:
            parts.append(f"more with {' / '.join(held)}")
        row.set_subtitle(GLib.markup_escape_text("  ·  ".join(parts) or "No actions yet"))
        row.add_prefix(_colour_swatch(segment_color(segment, index), 12))
        row.add_prefix(_icon_image(segment_icon(segment)))
        if not segment.enabled:
            row.add_css_class("dim-label")
        row.set_activatable(True)
        row.connect("activated", lambda _row: self._show_function_editor(profile, segment, group, refresh))

        up = _icon_button("go-up-symbolic", "Move earlier on the dial" if group is None else "Move up the list",
                          lambda: self._move_segment(profile, segment, -1, group, refresh))
        up.set_sensitive(index > 0)
        row.add_suffix(up)
        down = _icon_button("go-down-symbolic", "Move later on the dial" if group is None else "Move down the list",
                            lambda: self._move_segment(profile, segment, 1, group, refresh))
        down.set_sensitive(index < last)
        row.add_suffix(down)

        toggle = Gtk.Switch()
        toggle.set_valign(Gtk.Align.CENTER)
        toggle.set_active(segment.enabled)
        toggle.set_tooltip_text("Show this function on the dial" if group is None else "Show this function in the list")
        toggle.connect("notify::active",
                       lambda switch, _param: self._set_segment_enabled(segment, switch.get_active(), refresh))
        row.add_suffix(toggle)
        row.add_suffix(_icon_button("user-trash-symbolic", "Remove function",
                                    lambda: self._remove_segment(profile, segment, group, refresh), "error"))
        return row

    def _set_profile_mode(self, profile, index):
        mode = "single" if index == 1 else "multi"
        if profile.mode != mode:
            profile.mode = mode
            GLib.idle_add(lambda: self._changed() and False)

    def _set_single_function(self, profile, title):
        if profile.single_function != title:
            profile.single_function = title
            self._changed(rebuild=False)

    def _set_profile_value(self, profile, attribute, value):
        if getattr(profile, attribute) != value:
            setattr(profile, attribute, value)
            self._changed(rebuild=False)

    def _set_segment_enabled(self, segment, enabled, refresh=None):
        if segment.enabled != enabled:
            segment.enabled = enabled

            def changed():
                self._changed()
                if refresh is not None:
                    refresh()
                return False

            GLib.idle_add(changed)

    def _move_segment(self, profile, segment, offset, group=None, refresh=None):
        siblings = group.items if group is not None else profile.segments
        index = siblings.index(segment)
        target = index + offset
        if 0 <= target < len(siblings):
            siblings[index], siblings[target] = siblings[target], segment
            self._changed()
            if refresh is not None:
                refresh()

    def _remove_segment(self, profile, segment, group=None, refresh=None):
        bound = group is None and profile.single_function == segment.title
        if bound:
            profile.single_function = None

        def restored():
            segment.title = self._unique_title(profile, segment.title, ignore=segment, group=group)
            if bound and profile.single_function is None:
                profile.single_function = segment.title

        siblings = group.items if group is not None else profile.segments
        self._remove_with_undo(siblings, segment, segment.title, refresh, restored)

    def _apply_pack(self, profile, pack, advanced=False):
        for segment in pack.segments(advanced):
            segment.title = self._unique_title(profile, segment.title)
            profile.segments.append(segment)
        if advanced and pack.advanced_look and not profile.overlay:
            profile.overlay = dict(pack.advanced_look)
        self._changed()
        letters = pl.letters_text(True, self._keys_are_characters([profile_for_pack(pack, advanced)]))
        self._toast(f"Added the {'advanced' if advanced else 'basic'} {pack.name} functions")
        if letters:  # Too long for a toast.
            note = Adw.AlertDialog(heading=f"{pack.name} functions on your keyboard", body=letters)
            note.add_response("close", "Close")
            note.present(self._window)

    def _preview_segments(self, profile):
        if profile is None:
            return []
        if profile.mode == "single" and profile.single_segment() is not None:
            segment = profile.single_segment()
            return [segment] if segment else []
        # As on the dial: a group without functions to open is left out.
        return [segment for segment in profile.active_segments() if not segment.is_group or segment.active_items()]

    def _preview_view(self, profile):
        segments = self._preview_segments(profile)
        if profile is None:
            return None
        titles = [segment.title for segment in segments]
        colors = [segment_color(segment, index) for index, segment in enumerate(segments)]
        icons = [segment_icon(segment) if segment.is_group else segment.icon_url or "" for segment in segments]
        accent = self.config.overlay.accent or DEFAULT_ACCENT
        if profile.mode == "single" and segments and not segments[0].is_group:
            segment = segments[0]
            return DialView(
                self._skin(), titles, colors, accent, icons, title=segment.title, selected=True,
                value=50 if segment.unit == "%" else None, unit=segment.unit or "", profile=profile.name,
            )
        return DialView(
            self._skin(), titles, colors, accent, icons,
            title=self._preview_title or "", profile=profile.name,
        )

    def _draw_dial_preview(self, _area, cr, width, height):
        view = self._preview_view(self._current_profile())
        if view is not None:
            paint_dial(cr, view, *centred_square(width, height), draw_icon=draw_icon)

    def _on_preview_clicked(self, _gesture, _count, x, y):
        profile = self._current_profile()
        segments = self._preview_segments(profile)
        view = self._preview_view(profile)
        if view is None or not segments:
            return
        left, top, size = centred_square(self._dial_preview.get_width(), self._dial_preview.get_height())
        if profile.mode == "single":
            if math.hypot(x - left - size / 2, y - top - size / 2) <= size / 2:
                self._show_function_editor(profile, segments[0])
            return
        index = hit_function(view, x - left, y - top, size)
        if index is not None:
            self._preview_title = segments[index].title
            self._dial_preview.queue_draw()
            self._show_function_editor(profile, segments[index])

    def _draw_group_preview(self, profile, group, cr, width, height):
        """The dial with the group's list open beside it, as on screen."""
        segments = [
            segment for segment in profile.active_segments()
            if segment is group or not segment.is_group or segment.active_items()
        ]
        items = group.active_items()
        submenu = {
            "title": group.title,
            "items": [item.title for item in items],
            "icons": [segment_icon(item) for item in items],
            "colors": [segment_color(item, index) for index, item in enumerate(items)],
            "selected": 0,
        } if items else None
        view = DialView(
            self._skin(),
            [segment.title for segment in segments],
            [segment_color(segment, index) for index, segment in enumerate(segments)],
            self.config.overlay.accent or DEFAULT_ACCENT,
            [segment_icon(segment) if segment.is_group else segment.icon_url or "" for segment in segments],
            title=items[0].title if items else group.title,
            submenu=submenu,
        )
        size = height
        scale = size / PAINTED_D
        opened = open_submenu(view)
        if opened is None:
            paint_dial(cr, view, (width - size) / 2, 0, size, draw_icon=draw_icon)
            return
        list_width, list_height = submenu_size(len(items))
        # The list starts at the edge of the dial's box, as in dial.js.
        reach = (DIAL_R - LIST_MARGIN + list_width) * scale
        total = size / 2 + reach
        left = (width - total) / 2
        list_y = (height - list_height * scale) / 2
        if opened.prefer_right:
            paint_dial(cr, view, left, 0, size, draw_icon=draw_icon)
            paint_submenu(cr, view, left + size / 2 + (DIAL_R - LIST_MARGIN) * scale, list_y, scale, "right",
                          draw_icon=draw_icon)
        else:
            paint_submenu(cr, view, left, list_y, scale, "left", draw_icon=draw_icon)
            paint_dial(cr, view, left + total - size, 0, size, draw_icon=draw_icon)
