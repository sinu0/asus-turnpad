"""The skin editor: a dialog that changes a copy of a skin with a live preview
and stores it in the skins folder on Save."""

import json
from pathlib import Path

from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk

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
from config_app.widgets import _combo_row, _icon_button, _spin_row, _switch_row
from overlay.gtk_icons import draw_icon

MENU_STYLE_LABELS = {"bubbles": "Icon bubbles", "segments": "Ring of sectors"}
SHAPE_LABELS = {
    "circle": "Circle", "square": "Square", "octagon": "Octagon",
    "knurled": "Knurled edge", "scalloped": "Wavy edge", "custom": "Custom (draw it below)",
}
TILE_LABELS = {"circle": "Circle", "square": "Rounded square", "diamond": "Diamond", "hexagon": "Hexagon"}
# Background pictures are stored as PNG no larger than this.
BACKGROUND_SIZE = 720
PREVIEW_SIZE = 230
# The draft among the skins while it is resolved; no skin file can have this name.
DRAFT_ID = "\0draft"


def import_background(file):
    """Store a picture (a Gio.File of any format) as a PNG in the skins folder; returns its name."""
    pixbuf = GdkPixbuf.Pixbuf.new_from_stream(file.read(None), None)
    pixbuf = pixbuf.apply_embedded_orientation() or pixbuf
    width, height = pixbuf.get_width(), pixbuf.get_height()
    # Large photos are scaled so the shorter side covers the disc.
    scale = min(1.0, BACKGROUND_SIZE / min(width, height))
    if scale < 1:
        pixbuf = pixbuf.scale_simple(max(1, round(width * scale)), max(1, round(height * scale)),
                                     GdkPixbuf.InterpType.BILINEAR)
    SKINS_DIR.mkdir(parents=True, exist_ok=True)
    stem = new_skin_id(Path(file.get_basename()).stem, {item.stem for item in SKINS_DIR.glob("*.png")})
    pixbuf.savev(str(SKINS_DIR / f"{stem}.png"), "png", [], [])
    return f"{stem}.png"


def delete_unused_picture(picture):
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


class SkinEditor:
    """Edits a user skin (``skin_id``) or creates one (None) from ``draft``.

    The draft keeps only what differs from its base skin, so saved files stay
    short and readable. ``pictures`` are the ones imported for the draft so
    far; ``changed`` says the draft holds changes from the start (pasted)."""

    def __init__(self, app, skin_id, draft, pictures=(), changed=False):
        self.app = app
        self.skin_id = skin_id
        self.draft = draft
        if not isinstance(draft.get("palette"), dict):
            draft["palette"] = {}
        draft.setdefault(DIR_KEY, str(SKINS_DIR))
        # Pictures imported in this editor; the unused ones go when it closes.
        self.pictures = list(pictures)
        self.saved = False

        self.dialog = Adw.Dialog(
            title="Edit skin" if skin_id else "New skin", content_width=640, content_height=820, can_close=False,
        )
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        save = Gtk.Button(label="Save")
        save.add_css_class("suggested-action")
        save.connect("clicked", lambda _button: self._save())
        header.pack_end(save)
        view.add_top_bar(header)
        view.add_top_bar(self._previews())
        page = Adw.PreferencesPage()
        for group in (
            self._general_group(), self._shape_group(), *self._outline_groups(), self._background_group(),
            self._colours_group(), self._sharing_group(),
        ):
            page.add(group)
        if skin_id:
            page.add(self._delete_group())
        view.set_content(page)
        self.dialog.set_child(Adw.ToastOverlay(child=view))
        self._sync_colours()
        self._sync_shape()
        # Taken last: building the rows fills in what the draft lacks.
        self._unchanged = None if changed else self._snapshot()
        self.dialog.connect("close-attempt", self._on_close_attempt)
        self.dialog.connect("closed", self._on_closed)

    def present(self):
        self.dialog.present(self.app._window)

    # --- the draft ----------------------------------------------------------------

    def _resolved(self):
        return resolve_skin({**self.app._skins, DRAFT_ID: self.draft}, DRAFT_ID)

    def _snapshot(self):
        """The skin as it is saved, a copy of its own."""
        # "background": null is kept: it removes the base skin's picture.
        return json.loads(json.dumps({
            key: value for key, value in without_private_keys(self.draft).items()
            if value not in (None, "") or key == "background"
        }))

    def _background(self):
        background = self.draft.get("background")
        return background if isinstance(background, dict) else None

    def _redraw(self):
        self._menu_preview.queue_draw()
        self._gauge_preview.queue_draw()

    def _previews(self):
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12, halign=Gtk.Align.CENTER)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        self._menu_preview = self.app._skin_preview_area(
            lambda: self.app._sample_view(self._resolved()), PREVIEW_SIZE)
        self._gauge_preview = self.app._skin_preview_area(
            lambda: self.app._sample_view(self._resolved(), selected=True), PREVIEW_SIZE)
        box.append(self._menu_preview)
        box.append(self._gauge_preview)
        return box

    # --- name, base and shape -------------------------------------------------------

    def _general_group(self):
        group = Adw.PreferencesGroup(title="Skin")
        name = Adw.EntryRow(title="Name")
        name.set_text(str(self.draft.get("name") or ""))
        name.connect("changed", lambda entry: self.draft.__setitem__("name", entry.get_text().strip()))
        group.add(name)
        bases = [key for key in self.app._skins if key != self.skin_id]
        if self.draft.get("base") not in bases and bases:
            self.draft["base"] = bases[0]

        def base_chosen(index):
            self.draft["base"] = bases[index]
            self._sync_colours()
            self._sync_shape()
            self._redraw()

        group.add(_combo_row(
            "Based on", "Everything you do not change comes from this skin",
            [skin_name(self.app._skins, key) for key in bases],
            bases.index(self.draft["base"]) if self.draft.get("base") in bases else 0, base_chosen,
        ))
        return group

    def _choice_row(self, title, subtitle, key, values, labels):
        """A combo whose first entry keeps the base skin's value."""

        def chosen(index):
            if index:
                self.draft[key] = values[index - 1]
            else:
                self.draft.pop(key, None)
            self._sync_shape()
            self._redraw()

        values = list(values)
        return _combo_row(
            title, subtitle, ["Same as the base skin", *(labels[value] for value in values)],
            values.index(self.draft[key]) + 1 if self.draft.get(key) in values else 0, chosen,
        )

    def _shape_group(self):
        group = Adw.PreferencesGroup(title="Shape")
        group.add(self._choice_row("Dial shape", None, "shape", DIAL_SHAPES, SHAPE_LABELS))
        group.add(self._choice_row("Menu style", None, "menu", MENU_STYLES, MENU_STYLE_LABELS))
        self._tile = self._choice_row(
            "Function tiles", "Shape of each function in the bubble menu", "tile", TILE_SHAPES, TILE_LABELS)
        group.add(self._tile)

        def size_changed(value):
            self.draft["tileSize"] = round(value, 2)
            self._redraw()

        self._tile_size = _spin_row(
            "Tile size", "1 is the standard size",
            self._resolved()["tileSize"], TILE_SIZE_MIN, TILE_SIZE_MAX, 0.05, 2, size_changed,
        )
        group.add(self._tile_size)
        return group

    def _sync_shape(self):
        """Show the rows that do something with the chosen shape and menu style."""
        effective = self._resolved()
        # A drawn shape without points yet resolves to another one.
        custom = self.draft.get("shape", effective["shape"]) == "custom"
        for group in self._outline_parts:
            group.set_visible(custom)
        for row in (self._tile, self._tile_size):
            row.set_sensitive(effective["menu"] == "bubbles")

    # --- the drawn outline --------------------------------------------------------------

    def _outline_groups(self):
        outline = resolve_outline(self.draft.get("outline")) or {"points": list(PRESETS[1][1]), "smooth": PRESETS[1][2]}
        canvas = Adw.PreferencesGroup(
            title="Custom outline",
            description="Drag the blue points towards or away from the centre; they snap to the rings "
            "and stay inside the dashed square. Start from a preset and change it.",
        )
        self._outline = OutlineEditor(
            lambda: self.app._sample_view(self._resolved()), outline, lambda _points: self._store_outline(),
            draw_icon=draw_icon,
        )
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.append(self._outline)
        presets = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6, halign=Gtk.Align.CENTER)
        for label, points, smooth in PRESETS:
            button = Gtk.Button(label=label)
            button.add_css_class("pill")
            button.connect("clicked", lambda _button, points=points, smooth=smooth: self._use_preset(points, smooth))
            presets.append(button)
        box.append(presets)
        canvas.add(box)

        options = Adw.PreferencesGroup()
        self._points = _spin_row(
            "Points", "More points allow finer shapes", len(outline["points"]), 3, 24, 1, 0, self._set_point_count,
        )
        options.add(self._points)
        self._smooth = _switch_row(
            "Smooth", "Curves through the points instead of straight lines",
            outline["smooth"], lambda _active: self._store_outline(),
        )
        options.add(self._smooth)
        options.add(_switch_row(
            "Mirror", "The left half follows the right one", True,
            lambda active: setattr(self._outline, "mirror", active),
        ))
        self._outline_parts = (canvas, options)
        return self._outline_parts

    def _store_outline(self):
        self.draft["outline"] = {"points": list(self._outline.points), "smooth": self._smooth.get_active()}
        self._redraw()

    def _use_preset(self, points, smooth):
        self._outline.set_points(list(points))
        self._points.set_value(len(points))
        self._smooth.set_active(smooth)
        self._store_outline()

    def _set_point_count(self, value):
        if int(value) != len(self._outline.points):
            self._outline.set_points(resample_outline(self._outline.points, int(value)))
            self._store_outline()

    # --- background picture -----------------------------------------------------------------

    def _background_group(self):
        group = Adw.PreferencesGroup(
            title="Background picture", description="Any picture; it covers the disc and is cut to its shape.",
        )
        self._picture = Adw.ActionRow(title="Picture", use_markup=False)
        self._remove_picture = _icon_button("user-trash-symbolic", "Remove the picture", lambda: self._use_picture(None))
        self._picture.add_suffix(self._remove_picture)
        choose = Gtk.Button(label="Choose…", valign=Gtk.Align.CENTER)
        choose.connect("clicked", lambda _button: self._choose_picture())
        self._picture.add_suffix(choose)
        group.add(self._picture)
        self._opacity = _spin_row(
            "Picture opacity", None, (self._resolved()["background"] or {}).get("opacity", 0.6), 0.05, 1, 0.05, 2,
            self._set_picture_opacity,
        )
        group.add(self._opacity)
        self._sync_background()
        return group

    def _sync_background(self):
        background = self._background()
        self._picture.set_subtitle(str(background.get("image")) if background else "None")
        self._remove_picture.set_visible(bool(background))
        self._opacity.set_sensitive(bool(background))

    def _use_picture(self, image):
        self.draft["background"] = image and {"image": image, "opacity": round(self._opacity.get_value(), 2)}
        self._sync_background()
        self._redraw()

    def _set_picture_opacity(self, value):
        if self._background():
            self.draft["background"]["opacity"] = round(value, 2)
            self._redraw()

    def _choose_picture(self):
        images = Gtk.FileFilter()
        images.set_name("Pictures")
        images.add_pixbuf_formats()
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(images)
        Gtk.FileDialog(title="Background picture", filters=filters).open(self.app._window, None, self._on_picture_chosen)

    def _on_picture_chosen(self, file_dialog, result):
        try:
            file = file_dialog.open_finish(result)
        except GLib.Error:
            return
        try:
            image = import_background(file)
        except (GLib.Error, OSError) as error:
            self.app._toast(f"Could not use the picture: {getattr(error, 'message', None) or error.strerror}")
            return
        self.pictures.append(image)
        self._use_picture(image)

    # --- colours ----------------------------------------------------------------------------

    def _colours_group(self):
        group = Adw.PreferencesGroup(
            title="Colours",
            description="Many parts are see-through on purpose; raise the opacity to make a colour stand out. "
            "Changed colours get a reset button.",
        )
        # Palette key -> (its widget, the reset button, the opacity slider or None).
        self._colours = {}
        self._syncing = False
        for key, label, help_text in PALETTE_KEYS:
            reset = _icon_button("edit-undo-symbolic", "Use the base skin's value", lambda key=key: self._reset_colour(key))
            if key == "shadow":
                row = _spin_row(label, help_text, 0.45, 0, 1, 0.05, 2,
                                lambda value: self._set_colour("shadow", round(value, 2)))
                row.add_suffix(reset)
                self._colours[key] = (row, reset, None)
            else:
                row = Adw.ActionRow(title=label, subtitle=help_text)
                button, alpha = self._colour_controls(key)
                for suffix in (reset, alpha, button):
                    row.add_suffix(suffix)
                self._colours[key] = (button, reset, alpha)
            group.add(row)
        return group

    def _colour_controls(self, key):
        button = Gtk.ColorDialogButton.new(Gtk.ColorDialog(with_alpha=True))
        button.set_valign(Gtk.Align.CENTER)
        alpha = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        alpha.set_size_request(110, -1)
        alpha.set_valign(Gtk.Align.CENTER)
        alpha.set_draw_value(False)
        alpha.set_tooltip_text("Opacity")

        def store(opacity):
            rgba = button.get_rgba()
            self._set_colour(key, color_to_hex((rgba.red, rgba.green, rgba.blue, opacity)))

        def colour_chosen(button, _param):
            if not self._syncing:
                alpha.set_value(round(button.get_rgba().alpha * 100))
                store(button.get_rgba().alpha)

        button.connect("notify::rgba", colour_chosen)
        alpha.connect("value-changed", lambda alpha: store(alpha.get_value() / 100))
        return button, alpha

    def _set_colour(self, key, value):
        if not self._syncing:
            self.draft["palette"][key] = value
            self._colours[key][1].set_visible(True)
            self._redraw()

    def _reset_colour(self, key):
        self.draft["palette"].pop(key, None)
        self._sync_colours()
        self._redraw()

    def _sync_colours(self):
        """Show the colours in force; the ones of the draft can be reset."""
        self._syncing = True
        effective = self._resolved()["palette"]
        for key, (widget, reset, alpha) in self._colours.items():
            if key == "shadow":
                widget.set_value(effective[key])
            else:
                rgba = Gdk.RGBA()
                rgba.red, rgba.green, rgba.blue, rgba.alpha = effective[key]
                widget.set_rgba(rgba)
                alpha.set_value(round(rgba.alpha * 100))
            reset.set_visible(key in self.draft["palette"])
        self._syncing = False

    # --- sharing ----------------------------------------------------------------------------

    def _sharing_group(self):
        group = Adw.PreferencesGroup(
            title="Share and AI",
            description="Ask an assistant for a skin: copy the prompt, describe your idea, "
            "copy its JSON answer and paste it here.",
        )
        for title, subtitle, icon, action in (
            ("Copy prompt for AI", "Format description and this skin, ready for any assistant",
             "edit-copy-symbolic", self._copy_prompt),
            ("Copy JSON", "Share the skin or edit it elsewhere", "edit-copy-symbolic", self._copy_json),
            ("Paste JSON", "Replace this draft with a skin from the clipboard", "edit-paste-symbolic", self._paste_json),
            ("Open skins folder", str(SKINS_DIR), "folder-open-symbolic", self._open_folder),
        ):
            row = Adw.ActionRow(title=title, activatable=True, use_markup=False)
            row.set_subtitle(subtitle)
            row.add_suffix(Gtk.Image.new_from_icon_name(icon))
            row.connect("activated", lambda _row, action=action: action())
            group.add(row)
        return group

    def _clipboard(self):
        return self.app._window.get_display().get_clipboard()

    def _copy_prompt(self):
        self._clipboard().set(ai_prompt(self._snapshot()))
        self.app._toast("Prompt copied — paste it into your AI assistant")

    def _copy_json(self):
        self._clipboard().set(json.dumps(self._snapshot(), indent=4))
        self.app._toast("Skin copied as JSON")

    def _paste_json(self):
        self._clipboard().read_text_async(None, self._on_pasted)

    def _on_pasted(self, clipboard, result):
        try:
            text = clipboard.read_text_finish(result) or ""
        except GLib.Error:
            text = ""
        start, end = text.find("{"), text.rfind("}")
        try:
            pasted = json.loads(text[start:end + 1]) if start >= 0 else None
        except ValueError:
            pasted = None
        if not isinstance(pasted, dict):
            self.app._toast("The clipboard holds no skin JSON")
            return
        try:
            editor = SkinEditor(self.app, self.skin_id, pasted, self.pictures, changed=True)
        except (AttributeError, KeyError, TypeError, ValueError):
            # This editor and its draft stay.
            self.app._toast("The skin JSON in the clipboard has values that cannot be used")
            return
        # The new editor looks after the pictures now: the pasted skin may use them.
        self.pictures = []
        self.dialog.force_close()
        editor.present()
        self.app._toast("Skin pasted — check it and save")

    def _open_folder(self):
        SKINS_DIR.mkdir(parents=True, exist_ok=True)
        Gtk.FileLauncher.new(Gio.File.new_for_path(str(SKINS_DIR))).launch(self.app._window, None, None)

    # --- saving and closing --------------------------------------------------------------------

    def _delete_group(self):
        group = Adw.PreferencesGroup()
        delete = Gtk.Button(label="Delete skin", halign=Gtk.Align.START)
        delete.add_css_class("destructive-action")
        delete.connect("clicked", lambda _button: self.app._confirm_delete_skin(self.skin_id, self.dialog.force_close))
        group.add(delete)
        return group

    def _save(self):
        self.draft["name"] = str(self.draft.get("name") or "My skin")
        target = self.skin_id or new_skin_id(self.draft["name"], self.app._skins)
        try:
            save_user_skin(target, self._snapshot())
        except OSError as error:
            self.app._toast(f"The skin could not be saved: {error.strerror or error}")
            return
        self.saved = True
        self.app._reload_skins()
        self.app._select_skin(target)
        self.dialog.force_close()
        self.app._toast(f"Saved “{self.draft['name']}”")

    def _on_close_attempt(self, _dialog):
        if self._snapshot() == self._unchanged:
            self.dialog.force_close()
            return
        question = Adw.AlertDialog(
            heading="Discard the changes?", body="The skin is stored only when you save it.",
        )
        question.add_response("keep", "Keep editing")
        question.add_response("discard", "Discard")
        question.set_response_appearance("discard", Adw.ResponseAppearance.DESTRUCTIVE)
        question.set_default_response("keep")
        question.set_close_response("keep")

        def answered(_question, response):
            if response == "discard":
                self.dialog.force_close()

        question.connect("response", answered)
        question.present(self.dialog)

    def _on_closed(self, _dialog):
        kept = (self._background() or {}).get("image") if self.saved else None
        for picture in self.pictures:
            if picture != kept:
                delete_unused_picture(picture)
