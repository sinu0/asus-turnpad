"""The Screen page: the colour screen of a SpacePilot Pro. The helpers without GTK
are in screen_page.py; reading the section another program saved is in main.py."""

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from config.identity import SCREEN_SERVICE
from config.schema import SCREEN_PAGES
from config_app import screen_page as sp
from config_app.widgets import (
    DEFAULT_ACCENT,
    _clear_children,
    _combo_row,
    _icon_button,
    _rgba_to_hex,
    _scale_row,
    _switch_row,
)
from spacemouse_devices import SPACEPILOT_PRO, screens_present


class _ScreenPicture(Gtk.Widget):
    """The preview of the screen: 4:3, as wide as it gets up to 640 px and then as
    high as that needs. A scrolled page gives a widget its minimum height, so the
    height must follow the width in the minimum too (a Gtk.Picture alone has none)."""

    WIDTH, HEIGHT = 640, 480

    def __init__(self, picture):
        super().__init__()
        self._picture = picture
        picture.set_parent(self)

    def do_measure(self, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            return 0, self.WIDTH, -1, -1
        height = self.HEIGHT if for_size < 0 else round(min(for_size, self.WIDTH) * self.HEIGHT / self.WIDTH)
        return height, height, -1, -1

    def do_size_allocate(self, width, height, baseline):
        self._picture.allocate(width, height, baseline, None)

    def do_dispose(self):
        if self._picture is not None:
            self._picture.unparent()
            self._picture = None
        Gtk.Widget.do_dispose(self)


class ScreenPage:
    """Mixin of the settings app's Application (main.py), which holds the state."""

    def _build_screen_page(self):
        content = self._page_box()
        content.append(self._screen_status_group())
        content.append(self._screen_preview_group())
        self._screen_look_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        content.append(self._screen_look_box)
        self._screen_pages_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        content.append(self._screen_pages_box)
        content.append(self._screen_app_group())
        content.append(self._screen_keys_group())
        self._fill_screen_look()
        self._fill_screen_pages()
        self._fill_screen_app()
        return self._scrolled_content(content)

    def _screen_titles(self):
        """Names of the pages: the preview module's when the screen package has one."""
        try:
            from screen.preview import PAGE_TITLES
            return PAGE_TITLES
        except Exception:  # the package or its libraries may be missing
            return sp.PAGE_TITLES

    def _screen_model(self):
        return self._screen_present[0].model if self._screen_present else SPACEPILOT_PRO

    # Visibility and status ----------------------------------------------------------

    def _refresh_screen_presence(self):
        """The page is shown while a supported screen is plugged in, or settings
        for it exist (they stay reachable while it is unplugged)."""
        if self.config is None or self._screen_page is None:
            return
        self._screen_present = screens_present()
        show = (
            bool(self._screen_present) or sp.settings_customised(self.config)
            or self._app_settings["show_all_pages"]
        )
        if self._screen_page.get_visible() != show:
            self._screen_page.set_visible(show)

    def _screen_status_group(self):
        settings = self.config.screen
        group = Adw.PreferencesGroup(
            title="Screen",
            description=(
                "The colour screen of a 3Dconnexion SpacePilot Pro shows Turnpad: what the function keys do, "
                "the live dial, the buttons and the motion of the cap. The settings apply at once."
            ),
        )
        rows = self._screen_status_rows
        rows["device"] = Adw.ActionRow(use_markup=False, title="SpaceMouse", subtitle="Unknown")
        rows["service"] = Adw.ActionRow(use_markup=False, title="Screen service", subtitle="Unknown")
        for row in (rows["device"], rows["service"]):
            row.set_subtitle_lines(0)
            group.add(row)
        rows["usb"] = Adw.ActionRow(
            title="pyusb is not installed",
            subtitle=(
                "The screen service needs the Python USB library: python-pyusb (Arch), python3-usb "
                "(Debian, Ubuntu) or python3-pyusb (Fedora)."
            ),
        )
        rows["usb"].set_subtitle_lines(0)
        rows["usb"].add_prefix(Gtk.Image.new_from_icon_name("dialog-warning-symbolic"))
        rows["usb"].set_visible(sp.pyusb_missing())
        group.add(rows["usb"])
        rows["enabled"] = _switch_row(
            "Show Turnpad on the screen", "Starts or stops the screen service", settings.enabled, self._on_screen_enabled,
        )
        group.add(rows["enabled"])
        return group

    def _refresh_screen_status(self):
        rows = self._screen_status_rows
        if not rows:
            return
        rows["device"].set_subtitle(sp.connection_text(self._screen_present))
        rows["usb"].set_visible(sp.pyusb_missing())
        rows["service"].set_subtitle("Checking…")
        self._screen_service_state(lambda output: rows["service"].set_subtitle(sp.service_state_text(output)))

    @staticmethod
    def _screen_service_state(done):
        """``done(text)`` with what ``systemctl --user is-active`` says ("" = could not ask); never blocks."""
        try:
            process = Gio.Subprocess.new(
                ["systemctl", "--user", "is-active", SCREEN_SERVICE],
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE,
            )
        except GLib.Error:
            done("")
            return

        def finished(process, result):
            try:
                _ok, output, _errors = process.communicate_utf8_finish(result)
            except GLib.Error:
                output = ""
            done(output or "")

        process.communicate_utf8_async(None, None, finished)

    def _on_screen_enabled(self, active):
        settings = self.config.screen
        if settings.enabled == active:
            return
        settings.enabled = active
        self._screen_sync.mark("enabled")
        # The service reads the flag when it starts: the file must be written first.
        if self._save_source:
            GLib.source_remove(self._save_source)
        self._save_config()
        if active and not self._screen_present:
            return
        verb = "start" if active else "stop"

        def finished(ok):
            if not ok:
                self._toast(f"Could not {verb} {SCREEN_SERVICE}")
            GLib.timeout_add(1200, lambda: self._refresh_screen_status() or GLib.SOURCE_REMOVE)

        self._spawn(["systemctl", "--user", verb, SCREEN_SERVICE], f"Could not {verb} {SCREEN_SERVICE}", finished)

    # Preview ------------------------------------------------------------------------

    def _screen_preview_group(self):
        group = Adw.PreferencesGroup(title="Preview", description="What the screen shows, for the application chosen below.")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        navigation = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, halign=Gtk.Align.CENTER)
        navigation.append(_icon_button("go-previous-symbolic", "Previous page", lambda: self._step_screen_preview(-1)))
        self._screen_preview_title = Gtk.Label(label="", width_chars=18)
        self._screen_preview_title.add_css_class("heading")
        navigation.append(self._screen_preview_title)
        navigation.append(_icon_button("go-next-symbolic", "Next page", lambda: self._step_screen_preview(1)))
        box.append(navigation)
        self._screen_preview = Gtk.Picture()
        self._screen_preview.set_can_shrink(True)
        self._screen_preview.set_content_fit(Gtk.ContentFit.CONTAIN)
        self._screen_preview.set_hexpand(True)
        # The clamp stops the picture at its own size (640 px); narrower, it shrinks.
        self._screen_preview_frame = _ScreenPicture(self._screen_preview)
        self._screen_preview_frame.set_visible(False)
        clamp = Adw.Clamp(maximum_size=640, tightening_threshold=640)
        clamp.set_child(self._screen_preview_frame)
        box.append(clamp)
        self._screen_preview_note = Gtk.Label(label="", wrap=True, xalign=0)
        self._screen_preview_note.add_css_class("dim-label")
        box.append(self._screen_preview_note)
        group.add(box)
        return group

    def _step_screen_preview(self, delta):
        order = sp.page_order(sp.effective_pages(self.config, self._screen_scope))
        if self._screen_preview_page in order:
            position = order.index(self._screen_preview_page)
        else:
            position = 0
        self._screen_preview_page = order[(position + delta) % len(order)]
        self._queue_screen_preview(immediately=True)

    def _queue_screen_preview(self, immediately=False):
        """Render the preview again, a moment after the last change."""
        if self._screen_preview is None:
            return
        if self._screen_preview_source:
            GLib.source_remove(self._screen_preview_source)
            self._screen_preview_source = 0
        if immediately:
            self._render_screen_preview()
        else:
            self._screen_preview_source = GLib.timeout_add(150, self._render_screen_preview)

    def _render_screen_preview(self):
        self._screen_preview_source = 0
        picture, note = self._screen_preview, self._screen_preview_note
        if picture is None or self.config is None:
            return GLib.SOURCE_REMOVE
        # Nobody sees it: it is rendered when the page comes up.
        if self._view_stack is not None and self._view_stack.get_visible_child_name() != "screen":
            return GLib.SOURCE_REMOVE
        order = sp.page_order(sp.effective_pages(self.config, self._screen_scope))
        if self._screen_preview_page not in order:
            self._screen_preview_page = order[0]
        page = self._screen_preview_page
        title = sp.page_title(page, self._screen_titles())
        self._screen_preview_title.set_label(title if page in sp.effective_pages(self.config, self._screen_scope)
                                             else f"{title} (hidden)")
        try:
            from screen.preview import render
            profile = self._screen_scope
            surface = render(self.config, profile.name if profile is not None else None, page, scale=2)
            surface.flush()
            texture = Gdk.MemoryTexture.new(
                surface.get_width(), surface.get_height(), Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED,
                GLib.Bytes.new(bytes(surface.get_data())), surface.get_stride(),
            )
        except ImportError:
            self._screen_preview_frame.set_visible(False)
            note.set_label("The preview is not available: the screen package is not installed.")
            note.set_visible(True)
            return GLib.SOURCE_REMOVE
        except Exception as error:  # a page that fails to draw must not break the settings
            self._screen_preview_frame.set_visible(False)
            note.set_label(f"The preview failed: {error}")
            note.set_visible(True)
            return GLib.SOURCE_REMOVE
        picture.set_paintable(texture)
        self._screen_preview_frame.set_visible(True)
        note.set_visible(False)
        return GLib.SOURCE_REMOVE

    # Look and power -----------------------------------------------------------------

    def _set_screen(self, attribute, value):
        """Change a setting of config.screen: saved, and the screen service takes it from the file."""
        settings = self.config.screen
        if getattr(settings, attribute) == value:
            return
        setattr(settings, attribute, value)
        self._screen_sync.mark(attribute)
        self._schedule_save()
        self._queue_screen_preview()

    def _screen_choice_row(self, title, subtitle, choices, attribute):
        value = getattr(self.config.screen, attribute)
        choices = sp.choices_with(choices, value)
        return _combo_row(
            title, subtitle, [label for _value, label in choices], sp.choice_index(choices, value),
            lambda index: self._set_screen(attribute, sp.choice_value(choices, index)),
        )

    def _fill_screen_look(self):
        box = self._screen_look_box
        _clear_children(box)
        settings = self.config.screen
        look = Adw.PreferencesGroup(title="Look")
        look.add(_scale_row("Brightness", "", settings.brightness, lambda value: self._set_screen("brightness", value)))
        look.add(self._screen_choice_row("Theme", "Dial skin uses the colours of the dial", sp.THEME_CHOICES, "theme"))
        look.add(self._screen_choice_row("Text size", "", sp.TEXT_SIZE_CHOICES, "text_size"))
        look.add(_switch_row(
            "Long-press labels", "Show what a long press does on the keys page", settings.show_long,
            lambda active: self._set_screen("show_long", active),
        ))
        look.add(_switch_row(
            "24-hour clock", "", settings.clock_24h, lambda active: self._set_screen("clock_24h", active),
        ))
        look.add(_switch_row(
            "Press feedback", "Show the action of a pressed button for a moment", settings.press_feedback,
            lambda active: self._set_screen("press_feedback", active),
        ))
        box.append(look)

        power = Adw.PreferencesGroup(title="Power", description="Pressing any button wakes the screen.")
        dim_brightness = _scale_row(
            "Dimmed brightness", "", settings.dim_brightness, lambda value: self._set_screen("dim_brightness", value),
        )
        dim_brightness.set_sensitive(settings.dim_after_s > 0)

        def dim_after_changed(seconds):
            self._set_screen("dim_after_s", seconds)
            dim_brightness.set_sensitive(seconds > 0)

        dim_choices = sp.choices_with(sp.DIM_AFTER_CHOICES, settings.dim_after_s)
        power.add(_combo_row(
            "Dim after", "When nothing is pressed", [label for _value, label in dim_choices],
            sp.choice_index(dim_choices, settings.dim_after_s),
            lambda index: dim_after_changed(sp.choice_value(dim_choices, index)),
        ))
        power.add(dim_brightness)
        power.add(self._screen_choice_row("Screen off after", "", sp.OFF_AFTER_CHOICES, "off_after_s"))
        power.add(_switch_row(
            "Wake on cap motion", "Moving the cap wakes the screen too", settings.wake_on_motion,
            lambda active: self._set_screen("wake_on_motion", active),
        ))
        box.append(power)

    # Pages --------------------------------------------------------------------------

    def _fill_screen_pages(self):
        box = self._screen_pages_box
        _clear_children(box)
        settings = self.config.screen
        titles = self._screen_titles()
        pages = sp.shown_pages(settings.pages) or list(SCREEN_PAGES)
        group = Adw.PreferencesGroup(
            title="Pages", description="Which pages the screen shows and in what order. The Menu key of the screen lists them.",
        )
        self._screen_page_buttons = {}
        order = sp.page_order(pages)
        for position, page in enumerate(order):
            shown = page in pages
            row = Adw.ActionRow(title=sp.page_title(page, titles), subtitle=sp.PAGE_HINTS.get(page, ""))
            row.set_subtitle_lines(1)
            switch = Gtk.Switch(active=shown, valign=Gtk.Align.CENTER)
            switch.connect("notify::active", lambda switch, _param, page=page: self._on_screen_page_toggled(page, switch))
            up = _icon_button("go-up-symbolic", "Move up", lambda page=page: self._move_screen_page(page, -1))
            down = _icon_button("go-down-symbolic", "Move down", lambda page=page: self._move_screen_page(page, 1))
            up.set_sensitive(shown and pages.index(page) > 0)
            down.set_sensitive(shown and pages.index(page) < len(pages) - 1)
            self._screen_page_buttons[(page, -1)] = up
            self._screen_page_buttons[(page, 1)] = down
            row.add_suffix(up)
            row.add_suffix(down)
            row.add_suffix(switch)
            row.set_activatable_widget(switch)
            group.add(row)
        start_labels = [sp.page_title(page, titles) for page in pages]
        group.add(_combo_row(
            "Start page", "Shown first and after the screen wakes", start_labels,
            pages.index(sp.fix_start_page(pages, settings.start_page)),
            lambda index: self._set_screen("start_page", pages[index]) if index < len(pages) else None,
        ))
        group.add(_switch_row(
            "Show the dial while it is on", "The dial page appears when the dial turns on, then the previous page",
            settings.follow_dial, lambda active: self._set_screen("follow_dial", active),
        ))
        box.append(group)

    def _set_screen_pages(self, pages, focus=None):
        settings = self.config.screen
        pages = sp.shown_pages(pages)
        if not pages:
            return
        settings.pages = pages
        settings.start_page = sp.fix_start_page(pages, settings.start_page)
        self._screen_sync.mark("pages", "start_page")
        self._schedule_save()

        def refill():
            self._fill_screen_pages()
            self._fill_screen_app()
            if focus in self._screen_page_buttons:
                self._screen_page_buttons[focus].grab_focus()
            return GLib.SOURCE_REMOVE

        # Not inside the signal of a widget that is replaced.
        GLib.idle_add(refill)
        self._queue_screen_preview()

    def _on_screen_page_toggled(self, page, switch):
        settings = self.config.screen
        pages = sp.shown_pages(settings.pages) or list(SCREEN_PAGES)
        changed = sp.toggle_page(pages, page, switch.get_active())
        if changed == pages:
            if (page in pages) != switch.get_active():
                # The last page cannot be hidden.
                GLib.idle_add(lambda: self._fill_screen_pages() or GLib.SOURCE_REMOVE)
            return
        self._set_screen_pages(changed)

    def _move_screen_page(self, page, delta):
        pages = sp.shown_pages(self.config.screen.pages) or list(SCREEN_PAGES)
        moved = sp.move_page(pages, page, delta)
        if moved != pages:
            self._set_screen_pages(moved, focus=(page, delta))

    # Per application ----------------------------------------------------------------

    def _screen_app_group(self):
        """The "Applies to" row (kept) and the box under it that is filled again per scope."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        group = Adw.PreferencesGroup(
            title="Per application",
            description="Labels of the function keys and, for an application, its own start page, pages and colour.",
        )
        self._screen_scope_row = Adw.ComboRow(
            title="Applies to", subtitle="Pages and colour follow the focused application",
            model=Gtk.StringList.new(["All applications"]),
        )
        self._screen_scope_handler = self._screen_scope_row.connect("notify::selected", self._on_screen_scope)
        group.add(self._screen_scope_row)
        box.append(group)
        self._screen_app_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        box.append(self._screen_app_box)
        return box

    def _refresh_screen_page(self):
        """Follow profiles that were added, renamed or removed."""
        if self._screen_app_box is None or self.config is None:
            return
        if self._screen_scope is not None and self._screen_scope not in self.config.profiles:
            self._screen_scope = None
        labels = ["All applications"] + [
            profile.name if profile.app_id is None else f"{profile.name}  ·  app" for profile in self.config.profiles
        ]
        row = self._screen_scope_row
        row.handler_block(self._screen_scope_handler)
        row.set_model(Gtk.StringList.new(labels))
        row.set_selected(0 if self._screen_scope is None else self.config.profiles.index(self._screen_scope) + 1)
        row.handler_unblock(self._screen_scope_handler)
        self._fill_screen_app()
        self._queue_screen_preview()

    def _on_screen_scope(self, row, _param):
        index = row.get_selected()
        profiles = self.config.profiles if self.config is not None else []
        scope = profiles[index - 1] if 1 <= index <= len(profiles) else None
        if scope is not self._screen_scope:
            self._screen_scope = scope
            self._fill_screen_app()
            self._queue_screen_preview()

    def _screen_override_changed(self):
        # Not inside the signal of a widget that is replaced.
        GLib.idle_add(lambda: self._fill_screen_app() or GLib.SOURCE_REMOVE)
        self._schedule_save()
        self._queue_screen_preview()

    def _fill_screen_app(self):
        box = self._screen_app_box
        if box is None or self.config is None:
            return
        _clear_children(box)
        profile = self._screen_scope
        titles = self._screen_titles()
        if profile is not None:
            group = Adw.PreferencesGroup(title=GLib.markup_escape_text(f"Screen in {profile.name}"))
            effective = sp.effective_pages(self.config, profile)
            # Start page: the profile's own, or the one of all applications.
            current = profile.screen.get("start_page")
            options = list(effective) + ([current] if current and current not in effective else [])
            group.add(_combo_row(
                "Start page", "Shown first when this application is active",
                ["Same as all applications"] + [sp.page_title(page, titles) for page in options],
                0 if current is None else 1 + options.index(current),
                lambda index: self._set_screen_override(profile, "start_page", options[index - 1] if index else None),
            ))
            own = "pages" in profile.screen
            group.add(_switch_row(
                "Own pages", "Off: the pages of All applications", own,
                lambda active: self._set_screen_override(
                    profile, "pages", sp.shown_pages(self.config.screen.pages) or list(SCREEN_PAGES) if active else None),
            ))
            if own:
                for page in SCREEN_PAGES:
                    group.add(_switch_row(
                        sp.page_title(page, titles), "", page in profile.screen["pages"],
                        lambda active, page=page: self._toggle_screen_override_page(profile, page, active),
                    ))
            group.add(self._screen_accent_row(profile))
            box.append(group)
        box.append(self._screen_labels_group(profile))

    def _set_screen_override(self, profile, key, value):
        before = dict(profile.screen)
        sp.set_override(profile, key, value)
        if profile.screen != before:
            self._screen_override_changed()

    def _toggle_screen_override_page(self, profile, page, active):
        pages = sp.shown_pages(profile.screen.get("pages"))
        changed = sp.toggle_page(pages, page, active, reference=self.config.screen.pages)
        if changed == pages:
            # The last page cannot be hidden: show the switch as it was.
            GLib.idle_add(lambda: self._fill_screen_app() or GLib.SOURCE_REMOVE)
            return
        sp.set_override(profile, "pages", changed)
        self._screen_override_changed()

    @staticmethod
    def _colour_button(rgba, changed):
        """A colour chooser button (Gtk.ColorDialogButton, else Gtk.ColorButton); returns
        (button, set_colour) where set_colour changes it without calling ``changed(hex)``."""
        quiet = {"on": False}
        if hasattr(Gtk, "ColorDialogButton"):
            button = Gtk.ColorDialogButton.new(Gtk.ColorDialog(with_alpha=False))
            button.set_rgba(rgba)
            button.connect("notify::rgba", lambda button, _param: None if quiet["on"] else changed(_rgba_to_hex(button.get_rgba())))
        else:
            button = Gtk.ColorButton.new_with_rgba(rgba)
            button.connect("color-set", lambda button: None if quiet["on"] else changed(_rgba_to_hex(button.get_rgba())))
        button.set_valign(Gtk.Align.CENTER)

        def set_colour(colour):
            quiet["on"] = True
            new = Gdk.RGBA()
            new.parse(colour)
            button.set_rgba(new)
            quiet["on"] = False

        return button, set_colour

    def _screen_accent_row(self, profile):
        row = Adw.ActionRow(title="Accent colour", subtitle="Colours the screen while this application is active")
        accent = profile.screen.get("accent")
        rgba = Gdk.RGBA()
        rgba.parse(accent or self.config.overlay.accent or DEFAULT_ACCENT)
        reset = _icon_button("edit-undo-symbolic", "Back to the dial's accent colour", lambda: None)
        reset.set_sensitive(accent is not None)

        def chosen(colour):
            sp.set_override(profile, "accent", colour)
            reset.set_sensitive(True)
            self._schedule_save()
            self._queue_screen_preview()

        button, set_colour = self._colour_button(rgba, chosen)

        def reset_clicked():
            sp.set_override(profile, "accent", None)
            set_colour(self.config.overlay.accent or DEFAULT_ACCENT)
            reset.set_sensitive(False)
            self._schedule_save()
            self._queue_screen_preview()

        reset.connect("clicked", lambda _button: reset_clicked())
        row.add_suffix(reset)
        row.add_suffix(button)
        return row

    def _screen_labels_group(self, profile):
        """Text for the function keys on the screen instead of the automatic one."""
        group = Adw.PreferencesGroup()
        expander = Adw.ExpanderRow(
            title="Function key labels",
            subtitle="Text under each key on the screen. Empty: automatic, from what the key does.",
        )
        model = self._screen_model()
        for key in sp.function_keys(model):
            for index, kind in ((key.index, "short press"), (key.long_index, "long press")):
                if index is None:
                    continue
                entry = Adw.EntryRow(title=f"{key.name} · {kind}")
                entry.set_show_apply_button(True)
                entry.set_text(sp.label_of(self.config, profile, index))
                automatic = sp.auto_text(self.config, profile, index)
                entry.set_tooltip_text(f"Automatic: {automatic}")
                try:
                    entry.get_delegate().set_placeholder_text(automatic)
                except (AttributeError, TypeError):
                    pass
                entry.connect("apply", lambda entry, index=index: self._apply_screen_label(entry, profile, index))
                expander.add_row(entry)
        group.add(expander)
        return group

    def _apply_screen_label(self, entry, profile, index):
        text = sp.clean_label(entry.get_text())
        entry.set_text(text)
        if sp.set_label(self.config, profile, index, text):
            self._rebuild_spacemouse_rows()
            self._schedule_save()
            self._queue_screen_preview()

    def _screen_keys_group(self):
        group = Adw.PreferencesGroup(title="Keys around the screen")
        for key, text in sp.SCREEN_KEY_HELP:
            row = Adw.ActionRow(title=key, subtitle=text)
            row.set_subtitle_lines(1)
            group.add(row)
        return group
