"""The dialog that adds functions to the dial or to a group."""

from gi.repository import Adw, GLib, Gtk

from config.labels import GROUP_ICON, segment_icon
from config.presets import FUNCTION_LIBRARY, LIBRARY_CATEGORIES, pack_for_app, variant_summary
from config.schema import DARKTABLE_APP_ID, Segment, darktable_colour_labels_segment
from config_app.editor_dialog import EditorDialog
from config_app.widgets import _icon_image


def library_entries(profile, group):
    """(category, title, icon, description, factory) of the functions on offer."""
    entries = [
        (preset.category, preset.title, preset.icon_name, preset.description, preset.factory)
        for preset in FUNCTION_LIBRARY
        # One level: no group inside a group.
        if group is None or not preset.factory().is_group
    ]
    if profile.app_id == DARKTABLE_APP_ID:
        entries.append(("Darktable", "Colour labels", "bookmark-new-symbolic", "F1 / F2 / F3 colour labels",
                        darktable_colour_labels_segment))
    return entries


class FunctionLibrary(EditorDialog):
    """Functions to add to the menu, or to ``group``'s list (one level: no
    groups in a group); ``on_added()`` runs after a change."""

    def __init__(self, app, profile, group=None, on_added=None):
        super().__init__(app, "Add a function" if group is None else f"Add to “{group.title}”", 560, 680)
        self.profile = profile
        self.group = group
        self.on_added = on_added
        self.entries = library_entries(profile, group)
        self.sections = []
        self.search = Gtk.SearchEntry(placeholder_text="Search functions")
        self.search.set_margin_start(12)
        self.search.set_margin_end(12)
        self.search.set_margin_bottom(6)
        self.search.connect("search-changed", lambda _entry: self._show_sections())
        self.view.add_top_bar(self.search)
        self._show_sections()

    # --- what it does ----------------------------------------------------------------

    def _finish(self, message):
        self.dialog.close()
        self.app._changed()
        if self.on_added is not None:
            self.on_added()
        self.app._toast(message)

    def _add(self, segment, edit=False):
        """Add ``segment``; a group and one that is empty so far (``edit``) open at once."""
        app, profile, group, on_added = self.app, self.profile, self.group, self.on_added
        segment.title = app._unique_title(profile, segment.title, group=group)
        if group is None:
            profile.segments.append(segment)
            app._preview_title = segment.title
        else:
            group.items.append(segment)
        self._finish(f"Added “{segment.title}”")
        if edit or segment.is_group:
            GLib.idle_add(lambda: app._show_function_editor(profile, segment, group, on_added) and False)

    def _move_here(self, segment):
        self.profile.segments.remove(segment)
        if self.profile.single_function == segment.title:
            self.profile.single_function = None
        segment.title = self.app._unique_title(self.profile, segment.title, group=self.group)
        self.group.items.append(segment)
        self._finish(f"Moved “{segment.title}” into “{self.group.title}”")

    def _add_pack(self, pack, advanced):
        self.dialog.close()
        self.app._apply_pack(self.profile, pack, advanced)
        if self.on_added is not None:
            self.on_added()

    # --- the list -----------------------------------------------------------------------

    def _show_sections(self):
        for section in self.sections:
            self.page.remove(section)
        query = self.search.get_text().strip().lower()
        self.sections = [] if query else [*self._movable_section(), *self._pack_section()]
        self.sections += [*self._category_sections(query), self._custom_section()]
        for section in self.sections:
            self.page.add(section)

    @staticmethod
    def _row(section, title, subtitle, icon, activated, *arguments):
        row = Adw.ActionRow(title=GLib.markup_escape_text(title), subtitle=GLib.markup_escape_text(subtitle))
        row.add_prefix(icon)
        row.set_activatable(True)
        row.connect("activated", lambda _row: activated(*arguments))
        section.add(row)
        return row

    def _movable_section(self):
        movable = [segment for segment in self.profile.segments if not segment.is_group] if self.group is not None else []
        if not movable:
            return
        section = Adw.PreferencesGroup(
            title="From the dial", description="Moves a function of the radial menu into this group.",
        )
        for segment in movable:
            row = self._row(section, segment.title, "", _icon_image(segment_icon(segment)), self._move_here, segment)
            row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
        yield section

    def _pack_section(self):
        pack = pack_for_app(self.profile.app_id)
        if pack is None or self.group is not None:
            return
        section = Adw.PreferencesGroup(title="Pre-programmed")
        for name, advanced in [("Basic", False)] + ([("Advanced", True)] if pack.advanced else []):
            titles = ", ".join(segment.title for segment in pack.segments(advanced))
            self._row(
                section, f"{name} {pack.name} functions", f"{variant_summary(pack, advanced)}: {titles}",
                Gtk.Image.new_from_icon_name("starred-symbolic"), self._add_pack, pack, advanced,
            )
        yield section

    def _category_sections(self, query):
        for category in (*LIBRARY_CATEGORIES, "Darktable"):
            entries = [
                entry for entry in self.entries
                if entry[0] == category and (query in entry[1].lower() or query in entry[3].lower())
            ]
            if not entries:
                continue
            section = Adw.PreferencesGroup(title=category)
            for _category, title, icon_name, description, factory in entries:
                row = self._row(section, title, description, Gtk.Image.new_from_icon_name(icon_name),
                                lambda factory=factory: self._add(factory()))
                row.add_suffix(Gtk.Image.new_from_icon_name("list-add-symbolic"))
            yield section

    def _custom_section(self):
        section = Adw.PreferencesGroup(title="Custom")
        self._row(
            section, "Blank function", "Assign your own shortcuts, scroll or commands",
            Gtk.Image.new_from_icon_name("document-new-symbolic"),
            lambda: self._add(Segment(title="Custom"), edit=True),
        )
        if self.group is None:
            self._row(
                section, "Group",
                "A folder on the dial: choosing it opens a list of more functions beside the dial",
                Gtk.Image.new_from_icon_name(GROUP_ICON),
                lambda: self._add(Segment(title="Group", items=[])),
            )
        return section
