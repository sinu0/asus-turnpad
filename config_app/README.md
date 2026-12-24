# The settings app

GTK 4 and Libadwaita, application id `io.github.sinu0.AsusTurnpad`. Read this before changing a page, a dialog, the setup assistant or the report for GitHub issues. The configuration it edits is described in [config/README.md](../config/README.md), the driver's D-Bus interface in [driver/README.md](../driver/README.md#d-bus-contract).

It must run with Libadwaita 1.5 and GTK 4.14 (Ubuntu 24.04, Debian 13). Newer widgets get a fallback: `_page_sidebar()` for `Adw.ViewSwitcherSidebar`, `_button_row()` for `Adw.ButtonRow`.

## Modules

| Module | Holds |
|---|---|
| `main.py` | `Application`: life cycle, page visibility, saving, changes made by others |
| `window.py`, `app_menu.py`, `driver_watch.py`, `how_to.py` | The window (header, sidebar, toasts), menu and shortcuts, the banner while no driver runs, the page *How to use the dial* |
| `driver_link.py` | D-Bus calls to the driver and restarting its service |
| `page_*.py`, `spacemouse_ui.py` | One mixin of `Application` per page |
| `editor_dialog.py` | `EditorDialog`, the base of the editors: `function_editor.py`, `function_library.py`, `step_dialog.py` (with `shortcut_editor.py`), `context_dialogs.py`, `recorder_dialog.py`, `spacemouse_button_dialog.py`, `skin_editor.py`. `function_dialogs.py` only opens them and holds `_remove_with_undo()` |
| `device_dialogs.py`, `key_capture.py` | The setup assistant, the mouse picker, "Press the key…" |
| `widgets.py`, `kept_focus.py`, `files.py`, `outline_editor.py` | Shared rows, focus while rows are replaced, import and export, the outline editor of skins |

Without GTK and unit tested: `hardware.py`, `contexts.py`, `spacemouse.py`, `spacemouse_extra.py`, `screen_page.py`, `recorder.py`, `commandline.py`, `profile_list.py`, `stored_config.py`, `session_status.py`, `key_names.py`, `blender_addon.py`, `diagnostics_report.py`.

## Rules

- State is set in `Application.__init__`. The mixins inherit `app_part.AppPart`: declare there the type of an attribute that mypy cannot find. `tests/test_app_names.py` checks that every `self` name the mixins use exists.
- The `_…_row` helpers take plain text. A row that shows foreign text uses `use_markup=False` with the text set after construction; `PreferencesGroup` texts need `GLib.markup_escape_text()`.
- **Editors are freed when they close.** `EditorDialog` clears its own attributes and those of its `parts` after the closing animation, because handlers of child widgets that lead to a widget around them are never freed. So a row's handler must not hold the row's own container, and an answer that may come later (driver, file chooser, Undo) checks `closed` first.
- **Replace rows inside `kept_focus(container)`** and set `row.item` to the object a row shows, so focus and scroll position stay. The focus goes to the same button of the same row, else to the row that took its place, else to the same button above the rows.
- Never give a ComboRow a new model inside its own `notify::selected` (GTK crashes); use `GLib.idle_add()`.
- `_clear_children()` on a `Gtk.ListBox` also removes its placeholder; set it again.
- A dialog that can cause a message has an `Adw.ToastOverlay` as its child; `Application._toast()` shows the message there.
- Demos and probes patch the app with `screenshot_settings.replace_in_app()`.

## Saving

- Every change saves by itself and asks the driver to reload over D-Bus. `migrate_old_format()` only returns the first configuration; the app saves it after the window is built.
- A setting that the driver reads only at start uses `_restart_driver_soon()`, which restarts once after the changes stop. `_restart_driver()` runs `reset-failed` and `restart` in one `sh` process, so it survives closing the window.
- An unreadable `config.json` opens `_show_config_problem()`, and so does an error while the window is built.
- A `config.json` of a newer version is shown but cannot be saved; a message at the start says so.
- The window does not close over a change that cannot be saved: `_on_close_request()` saves what waits and asks (`_ask_about_failed_save()`) when that fails.
- The app and the screen service both write `config.json`. `screen_page.ScreenSync` tracks which `config.screen` fields the window changed; every other field comes from the file.
- When another program changes any other section, the window takes it if it has nothing to save, otherwise it asks which version to keep, also before it closes (`_adopt_outside_change()`, `_outside_change_waits()`, `_on_close_request()`, `StoredConfig`).
- After an import or the assistant `_rebuild_page()`/`_rebuild_all_pages()` build the pages again; each page sits in an `Adw.Bin` (`_page_bins`), so the sidebar is not disturbed.
- **Imports always ask.** `_confirm_profiles()` names the replaced profiles, lists every command that is not set up here yet and warns that profiles press keys. `profile_list.letters_text()` adds when letters mean another key here than in the file or pack.
- Undo of a changed profile list takes back that change only (`profile_list.without_change()`), and Undo of imported settings only what the import changed (`page_driver.without_import()`).

## Hardware, assistant and page visibility

- `hardware.detect()` gives `Detected`; all its inputs can be replaced (texts, sysfs folders), see `tests/test_hardware.py`. A DialPad is a touchpad the driver's name rule takes for one *and* that the layout table lists. On an ASUS laptop it does not list, the touchpad is `unsure` until the user has said whether a ring is printed (`ring_answer()`, `with_ring()`); the driver's `GetStatus()` counts only after a yes, because the driver starts in DialPad mode by the name alone. SpaceMice are found on USB: vendor 256f or the known 046d products.
- `list_mice()`: a pointer has REL_X, REL_Y and REL_WHEEL; the same name is one `Mouse` with all its nodes. `Mouse.name` is the kernel's name including padding spaces and is what `mouse.device` stores; `label` is for people. `mouse_choices()` puts "Automatic" first and an unmatched stored value as "<value> (not connected)".
- `suggest_modes()`: DialPad if found, else Touchpad for a touchpad, else Mouse-only for a mouse. A SpaceMouse is switched on when connected, but is only a note next to a touchpad, because the driver ignores it there. `spacemouse.ignored_beside_touchpad(status)` says the same for the running driver.
- **`setup_done`**: `do_activate()` opens `SetupAssistant` while it is False. Applying or closing sets it, so the assistant never comes back by itself; the Driver page runs it again, starting from the current modes. With an `unsure` touchpad it asks for the printed ring before the choice of modes (`_ask_about_ring()`). After Apply the last page shows how to use the dial in the chosen modes, the banner of a driver that does not run (`DriverWatch.another_banner()`) and, for a DialPad that is not in the table, *Calibrate now*; the driver restarts only when `hardware.needs_restart()` says so.
- **Pages that fit the hardware**: `_update_page_visibility()` hides Calibration unless DialPad mode is possible (the driver's `GetStatus()` wins over the configuration), SpaceMouse unless the mode is on, spacenavd's socket exists or a SpaceMouse is on USB, and Screen unless a screen is found or its settings differ from the defaults. The page being looked at is never hidden. `app.json` (`load_app_settings()`), which the driver never reads, holds *Show all pages* and `ring_unanswered`: the assistant was closed before the question about the ring.
- **Key capture**: `EvdevWatcher` reads the mouse's `/dev/input/event*` nodes, never grabs them and reports the first key exactly as the driver sees it; GTK events are then ignored except Esc. Without readable nodes the dialog's own key and button presses count: `gtk_key_name()` is the hardware keycode − 8, `gtk_button_name()` knows 2 middle, 8 side, 9 extra. Plain left and right clicks are refused with a hint.

## Pages

**Calibration.** The result is applied live and the page asks *Keep* or *Revert* (`_calibration_backup` holds the geometry before; closing the app without choosing reverts in `do_shutdown()`). *Reset geometry* takes the running layout's values from `config.migrate.layout_geometry()`; the toast offers Undo. The layout is asked from the driver (`_detect_layout()`), never hard-coded.

**Dial Controls.** Functions, groups, contexts, *Build with AI*.

- The pack variants (basic, advanced) are asked in `_choose_pack_variant()`.
- Contexts (`context_dialogs.py`, `contexts.py`): the order is the priority. The title is checked live against a typed test string, because the driver does not tell window titles. The modes on offer are the union of the commands' `modes` from `GetAppCommands()`, the add-on's current mode and the chosen ones. `menu_view()` is a `Profile` that shares the context's `segments` list, so edits are in place. `ContextScope(profile, context)` stands in for a Profile on the SpaceMouse page.
- With `shortcuts_by_character` a pressed key is stored as the key name of the character it types (`key_names.py`: `character_key()`, `layout_key()`), None when no key name stands for it.
- `rename_function()` lets the SpaceMouse buttons of a profile and its contexts follow a renamed function when the editor closes; buttons of *All applications* stay.
- *Record…* (`recorder.py`): a 3-2-1 countdown, then keys from every real keyboard, read only. `convert()` is pure: held modifiers + key = one step; auto-repeat and modifier-only presses are ignored; Esc is a key; with *Keep pauses* a gap over 250 ms is a Wait step of at most 10 s. It stops after 10 s without a key. A key whose character has no key name is left out and the dialog says so. Without a readable keyboard (no `input` group) it records its own window's key events. The dialog swallows keys while it counts and records.

**SpaceMouse** (`spacemouse_ui.py`, `spacemouse_extra.py`).

- The keys of the device's model, grouped by `GROUPS`; a dual key edits its short and its long press. *Applies to* lists all applications, profiles and "Profile › Context".
- Layers: a profile sees the global ones too and edits its own map of that name. Renaming a global layer renames the profiles' maps and every `layer` action; removing one turns the actions that switched to it into `none`. `current_binding()` shows the layer's own entry, else the global layer's, else the base binding, dimmed.
- `is_valid()` drops a layer action without a name and an app command without an id, as the schema does.
- Cap motion: the global section keeps only values that differ from `MOTION_DEFAULTS`; a profile's override is a full snapshot.
- *Install the Blender add-on* (`blender_addon.py`) runs in a thread: `blender --command extension build`, then `extension install-file -r user_default -e <zip>`. Without Blender, or when a command fails, it builds the zip itself and shows the manual steps.

**Screen** (`page_screen.py`, `screen_page.py`). Status, preview (`screen.preview.render()`, imported lazily), look, power, pages, overrides per application. `set_label()` stores a label-only entry where a scope has no own one, which keeps the actions below it. A scrolled page gives widgets only their minimum height, so `_ScreenPicture` asks for its height from its width.

**Driver.** Modes, mouse, export and import of all settings, the state of the on-screen dial (`session_status.dial_state()`), the command that switches the dial, the report.

## Command line

`--add-profile <app id>` opens *Apps & Profiles* and adds a profile for the application. The app has `HANDLES_COMMAND_LINE`, so a second start is forwarded to the open window. `resolve_app()` finds the application by exact id, with `.desktop`, or as a whole word of an id; an unknown one opens the picker. Bad arguments exit with 2. Probes that set `NON_UNIQUE` skip the command line.

## The report for GitHub issues

`diagnostics_report.build_report()`, also `python3 <program dir>/config_app/diagnostics_report.py`. The program never sends it. Rules:

- INFO lines of the driver appear only when they start with an entry of `SAFE_INFO`; values in warnings and errors, in the driver's status and in the reason why `config.json` is unusable are hidden by `HIDDEN_VALUES`.
- The driver's stderr lines are read with `STDERR_LINE`, other stderr text only when `OWN_OUTPUT` says that Python or GLib wrote it, because programs the dial runs write to the same stderr.
- When you reword a driver message, update them (`tests/test_diagnostics_report.py`). A new log line with an application, title or command needs a rule there.

## Tests

How the headless probes work is in [tests/README.md](../tests/README.md). Add a new page to `PAGES` and a new dialog to `dialogs()` in `tests/layout_probe.py`, and new actions to `tests/settings_actions_probe.py`.
