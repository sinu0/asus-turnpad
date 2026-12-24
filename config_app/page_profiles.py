"""The Apps & Profiles page: the list of profiles, adding one for an application,
export and import, and building a profile with an assistant."""

import copy
import itertools

from gi.repository import Adw, Gio, GLib, Gtk, Pango

from config.presets import pack_for_app, profile_for_app, profile_for_pack, variant_summary
from config.profile_share import (
    ProfileTextError, character_keys, named_by_character, profile_json, profiles_from_text, profiles_json,
)
from config.profile_share import ai_prompt as profile_ai_prompt
from config.schema import DARKTABLE_APP_ID, Profile, shell_commands
from config_app import files
from config_app import profile_list as pl
from config_app.app_part import AppPart
from config_app.commandline import resolve_app
from config_app.contexts import scope_position
from config_app.key_names import layout_key
from config_app.widgets import _clear_children, _icon_button


class ProfilesPage(AppPart):
    """Mixin of the settings app's Application (main.py), which holds the state."""

    def _profile_summary(self, profile):
        return pl.summary(profile, self.config.profiles)

    @staticmethod
    def _app_icon(app_id):
        if app_id:
            try:
                info = Gio.DesktopAppInfo.new(app_id)
            except TypeError:
                info = None
            if info is not None and info.get_icon() is not None:
                image = Gtk.Image.new_from_gicon(info.get_icon())
                image.set_pixel_size(32)
                return image
        image = Gtk.Image.new_from_icon_name(
            "input-dialpad-symbolic" if app_id is None else "application-x-executable-symbolic"
        )
        image.set_pixel_size(24)
        return image

    # --- Apps & Profiles ------------------------------------------------------

    def _build_profiles_page(self):
        content = self._page_box()

        intro = Gtk.Label(
            label=(
                "The dial switches profile with the focused application. "
                "Applications without their own profile use the default one."
            ),
            xalign=0,
            wrap=True,
        )
        intro.add_css_class("dim-label")
        content.append(intro)

        self._profiles_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        content.append(self._profiles_box)

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        add_app = Gtk.Button(label="Add application…")
        add_app.add_css_class("suggested-action")
        add_app.connect("clicked", lambda _button: self._show_app_picker())
        buttons.append(add_app)
        add_default = Gtk.Button(label="Add default profile")
        add_default.connect("clicked", lambda _button: self._show_name_dialog("New default profile", "", self._create_default_profile))
        buttons.append(add_default)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        buttons.append(spacer)
        import_button = Gtk.Button(label="Import…")
        import_button.connect("clicked", lambda _button: self._import_profiles())
        buttons.append(import_button)
        export_button = Gtk.Button(label="Export…")
        export_button.connect("clicked", lambda _button: self._export_profiles())
        buttons.append(export_button)
        content.append(buttons)
        return self._scrolled_content(content)

    def _refresh_profiles_page(self):
        if self._profiles_box is None or self.config is None:
            return
        _clear_children(self._profiles_box)
        default_group = Adw.PreferencesGroup(
            title="Default profiles",
            description="Used when the focused application has no profile. One of them is active.",
        )
        app_group = Adw.PreferencesGroup(
            title="Application profiles",
            description="Switched automatically when the application gains focus.",
        )
        for profile in self.config.profiles:
            group = default_group if profile.app_id is None else app_group
            group.add(self._profile_row(profile))
        self._profiles_box.append(default_group)
        self._profiles_box.append(app_group)

    def _profile_row(self, profile):
        row = Adw.ActionRow(title=GLib.markup_escape_text(profile.name))
        subtitle = self._profile_summary(profile)
        if profile.contexts:
            subtitle = f"{subtitle} · {len(profile.contexts)} context{'s' if len(profile.contexts) != 1 else ''}"
        if profile.app_id:
            subtitle = f"{subtitle}\n{profile.app_id}"
        row.set_subtitle(GLib.markup_escape_text(subtitle))
        row.set_subtitle_lines(2)
        row.add_prefix(self._app_icon(profile.app_id))
        if profile is self._current_profile():
            row.add_css_class("proart-selected-row")
        if profile.app_id is None:
            row.add_suffix(self._default_profile_mark(profile))
        row.set_activatable(True)
        row.connect("activated", lambda _row: self._select_profile(profile))

        row.add_suffix(_icon_button("go-next-symbolic", "Edit dial controls", lambda: self._select_profile(profile)))
        row.add_suffix(_icon_button("edit-copy-symbolic", "Duplicate profile", lambda: self._duplicate_profile(profile)))
        row.add_suffix(_icon_button(
            "document-edit-symbolic", "Rename profile",
            lambda: self._show_name_dialog("Rename profile", profile.name, lambda name: self._rename_profile(profile, name)),
        ))
        row.add_suffix(_icon_button("user-trash-symbolic", "Remove profile", lambda: self._confirm_remove_profile(profile), "error"))
        return row

    def _default_profile_mark(self, profile):
        """Which default profile is active, and a button on the others."""
        if profile is pl.default_menu_owner(self.config.profiles):
            badge = Gtk.Label(label="Active", valign=Gtk.Align.CENTER)
            badge.add_css_class("proart-badge")
            return badge
        button = _icon_button("object-select-symbolic", "Use as default", lambda: self._use_as_default(profile))
        # Without functions the menu of another profile would be used all the same.
        button.set_sensitive(bool(profile.active_segments()))
        return button

    def _use_as_default(self, profile):
        self._replace_profiles(
            pl.with_default(self.config.profiles, profile), f"“{profile.name}” is the default profile now")

    def _replace_profiles(self, profiles, message):
        """Use another list of profiles; the toast offers the one before."""
        config, previous = self.config, list(self.config.profiles)
        config.profiles[:] = profiles
        self._changed()

        def undo():
            # Not self.config: other settings may have been imported since.
            config.profiles[:] = pl.without_change(config.profiles, previous, profiles)
            self._changed()

        self._toast(message, undo=undo)

    def _create_default_profile(self, name):
        profile = Profile(name=name, app_id=None)
        self.config.profiles.append(profile)
        self._select_profile(profile)
        self._schedule_save()

    def _rename_profile(self, profile, name):
        profile.name = name
        self._changed()

    def _duplicate_profile(self, profile):
        clone = copy.deepcopy(profile)
        names = {known.name for known in self.config.profiles}
        copies = (f"{profile.name} (copy{f' {number}' if number > 1 else ''})" for number in itertools.count(1))
        clone.name = next(name for name in copies if name not in names)
        # A copy of an application profile would shadow the original.
        clone.app_id = None
        # The first default profile is the active one: the copy of another profile goes last.
        position = scope_position(self.config.profiles, profile) + 1 if profile.app_id is None else len(self.config.profiles)
        self.config.profiles.insert(position, clone)
        self._select_profile(clone, show=False)
        self._schedule_save()
        self._toast(f"Created “{clone.name}” as a default profile")

    def _confirm_remove_profile(self, profile):
        dialog = Adw.AlertDialog(
            heading=f"Remove “{profile.name}”?",
            body=pl.removal_text(profile, self.config.profiles),
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("remove", "Remove")
        dialog.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_close_response("cancel")

        def respond(_dialog, response):
            if response == "remove":
                # The object itself: a copy of it is equal.
                self.config.profiles[:] = [known for known in self.config.profiles if known is not profile]
                if self._selected_profile is profile:
                    self._selected_profile = self._default_profile()
                self._changed()

        dialog.connect("response", respond)
        dialog.present(self._window)

    def _show_name_dialog(self, heading, value, accept):
        dialog = Adw.AlertDialog(heading=heading)
        entry = Gtk.Entry()
        entry.set_text(value)
        entry.set_activates_default(True)
        dialog.set_extra_child(entry)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("ok", "Save")
        dialog.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("ok")
        dialog.set_close_response("cancel")

        def respond(_dialog, response):
            name = entry.get_text().strip()
            if response == "ok" and name:
                accept(name)

        dialog.connect("response", respond)
        dialog.present(self._window)
        entry.grab_focus()

    def _show_app_picker(self, query=""):
        dialog = Adw.Dialog(title="Add application", content_width=520, content_height=620)
        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_start(12)
        box.set_margin_end(12)
        box.set_margin_bottom(12)
        search = Gtk.SearchEntry()
        search.set_placeholder_text("Search applications")
        search.set_text(query)
        box.append(search)
        note = Gtk.Label(
            label="Applications marked “Pre-programmed” start with ready functions.",
            xalign=0, wrap=True,
        )
        note.add_css_class("dim-label")
        note.add_css_class("caption")
        box.append(note)

        listbox = Gtk.ListBox()
        listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        listbox.add_css_class("boxed-list")
        nothing = Gtk.Label(label="No application found", margin_top=24, margin_bottom=24)
        nothing.add_css_class("dim-label")
        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.set_child(listbox)
        box.append(scroll)
        view.set_content(box)
        dialog.set_child(view)

        existing = {profile.app_id for profile in self.config.profiles if profile.app_id}
        apps = [app for app in Gio.AppInfo.get_all() if app.get_id() and app.should_show()]
        apps.sort(key=lambda app: (pack_for_app(app.get_id()) is None, app.get_display_name().lower()))

        def choose(app):
            dialog.close()
            self._add_application(app.get_display_name(), app.get_id())

        def rebuild():
            _clear_children(listbox)
            listbox.set_placeholder(nothing)  # cleared with the rows
            query = search.get_text().strip().lower()
            for app in apps:
                if query and query not in app.get_display_name().lower() and query not in app.get_id().lower():
                    continue
                row = Adw.ActionRow(title=GLib.markup_escape_text(app.get_display_name()))
                row.set_subtitle(GLib.markup_escape_text(app.get_id()))
                icon = app.get_icon()
                image = Gtk.Image.new_from_gicon(icon) if icon else Gtk.Image.new_from_icon_name("application-x-executable-symbolic")
                image.set_pixel_size(32)
                row.add_prefix(image)
                pack = pack_for_app(app.get_id()) or (app.get_id() == DARKTABLE_APP_ID)
                if app.get_id() in existing:
                    badge = Gtk.Label(label="Has profile")
                    badge.add_css_class("dim-label")
                    row.add_suffix(badge)
                elif pack:
                    badge = Gtk.Label(label="Pre-programmed")
                    badge.add_css_class("proart-badge")
                    badge.set_valign(Gtk.Align.CENTER)
                    row.add_suffix(badge)
                row.set_activatable(True)
                row.connect("activated", lambda _row, app=app: choose(app))
                listbox.append(row)

        search.connect("search-changed", lambda _entry: rebuild())
        rebuild()
        dialog.present(self._window)
        search.grab_focus()

    def _add_profile_for_app_id(self, app_id):
        """Add a profile for the application ``app_id`` (what the driver saw: a
        desktop id or a program name), asking basic or advanced when a pack exists."""
        if self._view_stack is not None:
            self._view_stack.set_visible_child_name("profiles")
        apps = [(app.get_id(), app.get_display_name()) for app in Gio.AppInfo.get_all() if app.get_id()]
        pack = pack_for_app(app_id)
        desktop_id, name, known = resolve_app(app_id, apps, pack.name if pack else None)
        if not known and pack is None:
            # Nothing to start from: the normal list, searched for the application.
            self._show_app_picker(app_id)
            return
        self._add_application(name, desktop_id)

    def _add_application(self, name, app_id):
        for profile in self.config.profiles:
            if profile.app_id == app_id:
                self._select_profile(profile)
                return

        def add(advanced):
            profile = profile_for_app(name, app_id, advanced, self._spacemouse_device())
            self.config.profiles.append(profile)
            self._select_profile(profile)
            self._schedule_save()
            if profile.segments:
                variant = "advanced" if advanced else "basic"
                self._toast(f"Added the {variant} pre-programmed functions for {name}")

        pack = pack_for_app(app_id)
        if pack is None or pack.advanced is None:
            add(False)
            return
        self._choose_pack_variant(pack, name, add)

    def _choose_pack_variant(self, pack, name, chosen):
        """Ask for the basic or the advanced pre-programmed functions."""
        letters = pl.letters_text(True, self._keys_are_characters([profile_for_pack(pack, True)]))
        dialog = Adw.AlertDialog(
            heading=f"Pre-programmed functions for {name}",
            body=(
                f"Basic: {variant_summary(pack)}, a short menu with the most used ones.\n\n"
                f"Advanced: {variant_summary(pack, True)}, grouped by the stages of the work; "
                "the dial keeps out of the way of the picture or timeline while you turn."
                + (f"\n\n{pack.note}." if pack.note else "")
                + (f"\n\n{letters}" if letters else "")
            ),
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("basic", "Basic")
        dialog.add_response("advanced", "Advanced")
        dialog.set_response_appearance("advanced", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("advanced")
        dialog.set_close_response("cancel")

        def respond(_dialog, response):
            if response in ("basic", "advanced"):
                chosen(response == "advanced")

        dialog.connect("response", respond)
        dialog.present(self._window)

    def _keys_are_characters(self, profiles):
        """Whether KEY_Z in ``profiles`` presses the key that types z here: the user wants it so,
        or this keyboard has all their keys where a US one has them."""
        return self.config.shortcuts_by_character or all(layout_key(name) == name for name in character_keys(profiles))

    def _export_profiles(self):
        profiles = self.config.profiles
        files.export_text(
            self, "Export profiles", "turnpad-profiles.json",
            profiles_json(profiles, self._keys_are_characters(profiles)) + "\n",
            f"Exported {pl.counted(len(profiles), 'profile')}",
        )

    def _import_profiles(self):
        def use(text):
            try:
                profiles = profiles_from_text(text)
            except ValueError as error:
                self._toast(f"Import failed: {error}")
            else:
                self._offer_profiles(profiles, named_by_character(text))

        files.import_text(self, "Import profiles", use)

    def _import_text(self, profiles, by_character, known=()):
        """What ``profiles`` add and replace (of the ``known`` ones), and a word about their keys."""
        letters = pl.letters_text(by_character, self._keys_are_characters(profiles))
        return "\n\n".join(filter(None, (pl.import_text(known, profiles), letters)))

    def _offer_profiles(self, profiles, by_character=True):
        """Ask whether to add ``profiles`` and whether a default one becomes the active one.
        ``by_character``: what their keys are (profile_share.named_by_character())."""
        responses = {"import": "Import"}
        default = next((profile for profile in profiles if profile.app_id is None and profile.active_segments()), None)
        if default is not None:
            responses["default"] = "Import and use as default"

        def add(response):
            self._replace_profiles(
                pl.with_imported(self.config.profiles, profiles, default if response == "default" else None),
                f"Imported {pl.counted(len(profiles), 'profile')}",
            )

        self._confirm_profiles(
            profiles, add,
            heading=f"Import {pl.counted(len(profiles), 'profile')}?",
            body=self._import_text(profiles, by_character, self.config.profiles), responses=responses,
        )

    def _confirm_profiles(
        self, profiles, apply, heading, body, responses, spacemouse_buttons=None, spacemouse_layers=None, known_commands=(),
    ):
        """Ask before using profiles from outside, with every command they run.

        responses maps response ids to labels, apply takes the chosen id.
        spacemouse_buttons and spacemouse_layers are imported global ones whose
        commands count too; known_commands (already set up here) do not.
        """
        commands = [
            command for command in shell_commands(profiles, spacemouse_buttons, spacemouse_layers)
            if command not in known_commands
        ]
        listing = f"{body}\n\n{pl.commands_text(commands)}" if commands else body
        # The dialog centres its own text, which makes lists hard to read.
        details = Gtk.Label(label=listing, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
        alert = Adw.AlertDialog(heading=heading, body=pl.KEYS_NOTE, extra_child=details)
        alert.add_response("cancel", "Cancel")
        for response, label in responses.items():
            alert.add_response(response, label)
            if commands:
                alert.set_response_appearance(response, Adw.ResponseAppearance.DESTRUCTIVE)
        if not commands:
            alert.set_response_appearance(next(iter(responses)), Adw.ResponseAppearance.SUGGESTED)
        alert.set_default_response("cancel")
        alert.set_close_response("cancel")

        def chosen(_alert, response):
            if response != "cancel":
                apply(response)

        alert.connect("response", chosen)
        alert.present(self._window)

    def _profile_ai_group(self, profile):
        group = Adw.PreferencesGroup(
            title="Build with AI",
            description="Copy the prompt into ChatGPT, Claude or any other assistant and describe what you "
            "want, e.g. “functions for Inkscape with zoom, rotate and layers”. Then copy its whole answer "
            "and paste it here; it is checked before anything changes.",
        )
        clipboard = self._window.get_display().get_clipboard()

        def action_row(title, subtitle, icon, callback):
            row = Adw.ActionRow(title=title, subtitle=subtitle, activatable=True)
            row.add_suffix(Gtk.Image.new_from_icon_name(icon))
            row.connect("activated", lambda _row: callback())
            group.add(row)

        def copy(text, message):
            clipboard.set(text)
            self._toast(message)

        action_row("Copy prompt for AI", "Format description and this profile, ready to paste into a chat",
                   "edit-copy-symbolic",
                   lambda: copy(profile_ai_prompt(profile), "Prompt copied — paste it into your AI assistant"))
        action_row("Copy JSON", "Share this profile or keep a copy", "edit-copy-symbolic",
                   lambda: copy(profile_json(profile, self._keys_are_characters([profile])), "Profile copied as JSON"))
        action_row("Paste from AI", "Use a profile from the clipboard: the assistant's answer or copied JSON",
                   "edit-paste-symbolic", lambda: clipboard.read_text_async(
                       None, lambda source, result: self._paste_profiles(profile, source, result)))
        return group

    def _paste_profiles(self, current, source, result):
        try:
            text = source.read_text_finish(result) or ""
        except GLib.Error:
            text = ""
        try:
            profiles = profiles_from_text(text)
        except ProfileTextError as error:
            alert = Adw.AlertDialog(heading="Not a usable profile", body=str(error))
            alert.add_response("close", "Close")
            alert.present(self._window)
            return
        by_character = named_by_character(text)
        if len(profiles) > 1:
            self._offer_profiles(profiles, by_character)
            return

        (pasted,) = profiles
        # The selected profile first, for a configuration that has two for the application.
        owner = next((item for item in [current, *self.config.profiles]
                      if pasted.app_id and item.app_id == pasted.app_id), None)
        if owner is not None:
            # One profile per application.
            responses = {"replace": f"Replace “{owner.name}”"}
        else:
            responses = {"replace": f"Replace “{current.name}”", "add": "Add as new profile"}

        def apply(response):
            target = None if response == "add" else owner or current
            profiles = [pasted if profile is target else profile for profile in self.config.profiles]
            if target is None:
                profiles.append(pasted)
            self._selected_profile = pasted
            self._replace_profiles(
                profiles, f"Using “{pasted.name}” with {pl.counted(len(pasted.segments), 'function')}")

        self._confirm_profiles(
            [pasted], apply, heading="Use the pasted profile?", body=self._import_text([pasted], by_character),
            responses=responses,
        )
