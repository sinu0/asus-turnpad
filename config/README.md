# The configuration model

`config/` holds the settings, the function library, the ready packs, skins and names, without GTK. Read this before changing the format of `config.json`, a ready pack, an import or an identifier.

| Module | Holds |
|---|---|
| `schema.py` | The dataclasses, their decoders, saving, portable settings, `shell_commands()` |
| `legacy_adapter.py` | Turns the configuration into the shortcut dictionaries the driver runs |
| `runtime.py` | `MacroExecutor`, which runs macro steps |
| `migrate.py` | The first start: layout geometry and the original driver's settings |
| `presets.py` | The function library and the application packs |
| `labels.py`, `key_characters.py` | Key and macro labels, `parse_keys()`/`keys_to_text()`, the characters behind key names |
| `profile_share.py` | Profiles as text: `PROFILE_FORMAT`, `ai_prompt()`, `profiles_json()`, `profiles_from_text()` |
| `skins.py`, `dial_spec.py` | Skins, and the values both dials share (see [overlay/README.md](../overlay/README.md)) |
| `identity.py` | The display name and every technical identifier |

## Reading and saving

- The decoders repair wrong optional values (`_whole()`, `_text()`, `_texts()`, `_clamp()`). A new field must go through one of them. `ConfigError` is only for what leaves nothing sensible; its message names the profile and function.
- Raise `CONFIG_VERSION` with every new setting, once per release: `save_config()` refuses to replace a file whose version is above it, so an older program does not delete newer settings. `tests/test_config_file.py` lists the names of the present version and fails when one is added. Nothing outside `config/` reads the number, and an older file needs no conversion: a missing value has its default.
- Half a character (a lone surrogate, what a cut emoji leaves) becomes "?" where JSON is read: `without_broken_text()`, for `config.json`, shared profiles and skins. No widget and no file can hold one.
- `treshold` is written with the old spelling and also read as `threshold`.
- `_write_document()` writes `.config.json.<pid>.tmp`, fsyncs and renames. It keeps the file's mode (0600 for a new one), follows a linked `config.json` and puts the link in place again, so folder monitors see the change. A link to a read-only file cannot be saved; the app says so.
- The settings app and the screen service both save. The screen service writes through `save_screen()`, which changes only the raw `screen` section.
- An unusable file is kept: `set_config_aside()` renames it to `config.broken-<time>.json`.

## First start

- The settings app builds the first configuration with `migrate_old_format()`: `_default_config()`, the geometry of the layout (`layout_geometry()`) and the hold time, co-activator key, smallest number of sectors, rotation step and inactivity time of an original driver's `dialpad_dev` in `~/.config/asus-turnpad`. Layouts hold geometry only. With a `config.json` this is skipped; delete the file to start again.
- `layout_geometry()` parses the layout file with `ast`, because an old layout may import `libevdev`.
- Without a `config.json` the driver runs `_default_config()`; the layout gives only the geometry. When only profiles of the file are unusable at its start, everything else in it still applies, with the default functions (`driver/config_sync.settings_without_profiles()`). While it runs it keeps what it has.
- `setup_done` is False in a new configuration and True when a file without the key is loaded, so existing users are not asked. `shortcuts_by_character` is the same the other way round: on in a new configuration, off for a file without the key.
- The layout comes from `GetStatus()`, the arguments of `dialpad.py` or `layout_detect.detect_layout()`; never hard-code `proartp16`.

## Profiles and functions

- Profile: `mode`, `single_function`, `sensitivity`, `scroll_speed`, `remember_last`, `segments`, `overlay`, `contexts`, `screen`, `spacemouse_buttons`, `spacemouse_layers`, `spacemouse_motion`.
- Segment: `enabled`, `color`, `with_modifier`, `items`, actions, value, overlay. `with_modifier` is `{"Ctrl"|"Shift"|"Alt": ModifierActions}`: own `macro_cw`/`macro_ccw`/`macro_center` and rotation step `treshold` while that key is held; a variant may have only the step.
- `items` (a list) makes the segment a group, `None` a function. Groups go one level deep (the decoder drops `items` of items), have no actions, and one without enabled items is left off the dial; `single_segment()` never binds a group.
- Use `all_functions()` for every function, groups included, and `Segment.macro_lists()` for anything that must see every step. `shell_commands()` lists every command of functions, held-key variants and SpaceMouse buttons and layers; every import asks with it.
- Scroll steps have `axis` (`horizontal`) and `modifiers` (keys held while scrolling, Ctrl = zoom). Never reuse a scroll step's old `keys`: old files contain junk like `["8","11"]`.

### Contexts

`Profile.contexts` is a list of `ProfileContext`, first match wins:

- `title` is plain text, no regular expression, because `re` holds the GIL and a pattern like `(a|a)*b` would freeze the driver. The first 500 characters of the window title, case-folded, must contain any of the `|`-separated alternatives. At most 200 characters and one alternative that is not empty (`context_title_error()`, `context_title_matches()`).
- `app_modes`: modes the app link reports. A context needs at least one condition, and all given ones must hold.
- `segments` (own dial menu, `None` = the profile's), `spacemouse_buttons`/`spacemouse_layers` and `screen` lie over the profile's.

### The legacy adapter

- Profile settings are under the reserved key `_meta`, contexts under `_contexts` (one complete shortcut set each, `shortcuts_for_context()` picks). Single mode uses `clockwise`/`counterclockwise`/`center` with `_meta.single`.
- `menu_title()` renames titles that collide with the driver's keys, and "Menu", the overlay's word for nothing selected. It also covers items of groups and the single function; `enter_named_function()` and `open_group_list()` apply it to the name asked for. `_by_title()` numbers functions whose titles clash.
- Held-key entries follow the plain one, with `"modifier": [left, right key names]`; the steps are written as `held_tresholds`.

## The screen section

`ScreenConfig` holds the settings of the SpacePilot Pro's screen: `enabled`, `brightness`, `dim_after_s`, `dim_brightness`, `off_after_s`, `wake_on_motion`, `pages` (of `SCREEN_PAGES`), `start_page`, `follow_dial`, `press_feedback`, `theme` (of `SCREEN_THEMES`), `text_size`, `show_long`, `clock_24h`. `Profile.screen` may override `pages`, `start_page` and `accent` (`screen_rule()`).

## Portable settings

`MACHINE_SECTIONS` and `SPACEMOUSE_MACHINE_FIELDS` stay on the computer, `PORTABLE_SECTIONS` and `SPACEMOUSE_PORTABLE_FIELDS` travel; the comment above them says why. `tests/test_portable_config.py` checks that every field is on exactly one side.

- `settings_document()` writes the export (`"turnpad_settings": 1`). `settings_from_text()` also takes a whole `config.json` and refuses profile exports and newer formats (`newer_format()`). An export with profiles but without `shortcuts_by_character` counts as False (key positions), like an older `config.json`.
- `merge_portable(local, imported)` never changes `local` and keeps the machine's parts.
- `describe_changes()` is empty only when the portable settings are equal; the import uses that for "Nothing to import". It names every removed profile.
- User skin files are not part of it.

## Packs and the library

- `LIBRARY_CATEGORIES` lists the functions on offer, with ready groups in "Groups". `workspaces()` and `overview()` choose GNOME's or Plasma's keys from `XDG_CURRENT_DESKTOP` when the function is added.
- Every `AppPack` has a basic variant (`factory`, at most 6 functions, no groups) and an advanced one (`advanced`, at most 8 sectors, groups by the stages of the work, `advanced_look`). `profile_for_app()`, `profile_for_pack()` and `variant_summary()` build and describe them.
- Shortcuts are the applications' defaults, checked against their sources (a comment per pack). DaVinci Resolve's come from third-party sources only. LibreOffice and Documents use `zoom_without_reset()`, because Ctrl+0 is a paragraph style in Writer.
- The looks `CANVAS` (pill), `VIEW` (fade) and `TIMELINE` (top, fade) keep the dial off the work.
- `pack_for_app()` matches a pack's hint only at the start of a word of the app id.
- Functions of one ready menu must have different icons. An icon follows the title through `ICON_RULES`, which come from `dial_spec.json`. `suggested_color()` colours functions without one.
- SpaceMouse maps (`spacemouse`, `spacemouse_advanced`): written with the SpacePilot Pro's numbers; `spacemouse_buttons_on()` moves them to the keys of the user's device when a profile is created (a long press the device does not report becomes a hold action, a key it lacks is left out, an unknown model gets none). The five function keys short (12–16) and long (17–21) as press actions only, Fit and the view keys where the application has shortcuts, `none` where it reads the 3D mouse itself, a `label` of at most 20 characters per bound entry. Menu (0) and the motion keys stay with the global map. A key sequence ("V, F") is one keystroke step per press. FreeCAD's own 3Dconnexion map is empty until loaded, so its view keys press its view shortcuts; KiCad has no view keys.
- `tests/test_presets.py` checks sizes, unique titles, icons, evdev key names, looks, labels, round trips and which pack matches which desktop id.

## Sharing profiles

`profiles_json()` writes the export file and *Copy JSON*: `"dialpad_profiles": 1`, the profiles and `shortcuts_by_character`. That is what a letter in `keys` stands for: the character (true) or the place of the key on a US keyboard (false). The app writes true also with the setting off when all keys of the profiles are the same both ways on this keyboard. Without the word it is true, as in `PROFILE_FORMAT` and the ready packs (`named_by_character()`). When that differs from the user's own setting, the question before an import says so; nothing is converted, because the other keyboard is not known.

`profiles_from_text()` reads an assistant's answer, a profile or an export file, refuses newer formats (`newer_format()`), normalises key names with `labels.parse_keys()` and raises `ProfileTextError` with a readable reason. Keep `PROFILE_FORMAT` in sync with the schema; it documents contexts, `app` steps, `spacemouse_buttons` and the profile's `screen`.

## Names

`identity.py` and `install_paths.sh` are twins, with more copies in JavaScript, JSON, `.desktop` and unit files; `tests/test_identity.py` compares them. Changing a technical identifier breaks existing installations, so it needs a step in `install_migrate.sh` too.
