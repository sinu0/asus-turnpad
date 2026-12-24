# The on-screen dials

Two dials look and behave alike: the GNOME Shell extension (`gnome/extension/`, JavaScript) and the dial for Wayland compositors with layer-shell (`overlay/`, Python). Read this before changing either of them, a skin's format or the previews. How to add a desktop, and what repaints when, is in [ARCHITECTURE.md](../ARCHITECTURE.md); the skin format for users in [SKINS.md](../SKINS.md). The third dial, `dialpad_ui.py` for X11 sessions, is described in [driver/README.md](../driver/README.md#the-x11-window).

## Twins: change both sides together

| JavaScript | Python |
|---|---|
| `gnome/extension/dial.js`: placement, look, pill, icons, finger dot, group lists | `overlay/look.py` |
| `dial.js`: painting, `shapePath()`/`tilePath()`, `paintSubmenu()` | `overlay/painter.py`: `paint_background()`, `paint_content()`, `paint_pointer()`, `shape_path()`/`_tile_path()`, `paint_submenu()`, `paint_live_submenu()` (with the list's icons) |
| `dial.js`: `drawText()` | `overlay/text.py`: `draw()` |
| `extension.js`: visibility and fading | `overlay/visibility.py` |
| `dial.js`: `resolveSkin()` | `config/skins.py`: `resolve_skin()` |

`tests/test_overlay_look.py` runs the JavaScript in gjs and compares the decisions, `tests/test_live_painter.py` compares pixels (group lists must be identical), `tests/test_skins.py` the skins. `tests/dial_cases.py` holds the shared states.

**Values both sides need are in `gnome/extension/dial_spec.json` only**: sizes, `LIST_*`, pill, timings, look names, defaults, skin shapes and limits, icon rules. `dial.js` exports it as `SPEC`, Python reads it through `config/dial_spec.py`. `SpecTest` in `tests/test_overlay_look.py` fails for a value only one side reads.

## Painting

- `dial.js` holds all painting and imports only cairo, Gio, GLib, Pango and PangoCairo, so it also runs in plain gjs (`tools/render_overlay_preview.js`). `painter.py` needs no widget toolkit and no display; icons come through a callback, `overlay/gtk_icons.py` for GTK.
- Three layers: background, content, finger dot. Each repaints only when its look changes. `content_key()` also covers the icons, unlike `contentKey()`, because Python paints them into the content.
- Texts are laid out with Pango in a context of their own (not made from the Cairo context), so missing letters come from other fonts. They grow with the desktop's text size up to `TEXT_SCALE_MAX`, shrink to `TEXT_FIT_MIN` to fit and end in an ellipsis; never cut by character count. A view has `textScale`, the desktop's text scaling factor.
- Picture files go through `overlay/pictures.py`: `load_png()` refuses more than `IMAGE_PIXELS_MAX` pixels, `load_icon()` paints a symbolic SVG (`-symbolic.svg`) in the dial's colour and any other icon in its own, as GNOME Shell does. `screen/` uses it too.
- `_Layer` in `overlay/frontend.py` paints with a scaled Cairo context and sets the surface's device scale only afterwards. After a change of the painter also run `tests/layer_shell_in_container.sh` at scale 2.

## Look and place

- Settings in three levels: `overlay` in `config.json` ← `Profile.overlay` ← `Segment.overlay`. The driver merges the last two into `details.look`; `effectiveLook()` / `effective_look()` puts them over the defaults.
- `overlay` also has `scale`, `hide_delay_ms`, `show_hints`, `show_pointer`, `accent`, `skin`, `skin_light` and `follow_system_style`. The dials read it themselves and watch `config.json` and `skins/`; the driver uses only `show_pointer`. With `follow_system_style` they take `skin_light` unless the desktop prefers dark.
- `position`: `top`, `center`, `lower`, `bottom`, `custom` (`custom_x`/`custom_y`, the dial's centre as fractions of the screen) or `pointer` (`pointer_side`, one of `POINTER_SIDES`, and `pointer_gap`). `overlay_rule()` in `config/schema.py` checks overrides.
- `visibility`: `full`; `fade` = full on touch, fades after `FADE_AFTER_MS` to `fade_opacity` %; `pill` = a small label instead of the dial.
- The dial shows while `touching` and fades out after the hide delay. It appears on the monitor with the pointer and stays there while visible; only a fully hidden dial follows the pointer again.
- Position `pointer` (`besidePointer()` / `beside_pointer()`): the box of dial and hints on the chosen side, `pointer_gap` logical pixels away (not multiplied by the scale). A side without room flips to the opposite one, a straight side then tries the two across it; at the end the box is clamped on screen. The pointer is read only when a fully hidden dial shows, so the dial never moves while visible. Without a known pointer it is `lower`.
- A group's list (`submenuPlacement()` / `submenu_placement()`) stands beside the dial on its monitor, on the side of the group's sector, and gets smaller rather than covering the dial.

## The GNOME extension

`asus-turnpad@sinu0.github.io`, GNOME Shell 46–51. `extension.js` owns actors, D-Bus and config watching, `layers.js` the three layers.

- GNOME Shell does not load extension code again on disable and enable: log out and in after a change. `gnome-extensions enable` reports ERROR until the Shell has loaded the extension once.
- Errors: `gdbus call --session --dest org.gnome.Shell --object-path /org/gnome/Shell --method org.gnome.Shell.Extensions.GetExtensionErrors 'asus-turnpad@sinu0.github.io'`
- `import * as Main` (named), not `import Main from`, for `resource:///org/gnome/shell/ui/main.js`. `gjs -m gnome/extension/extension.js` outside the Shell fails with a resource import error; that is expected and shows that the syntax is valid. `tests/test_gnome_extension.py` loads it in gjs with stubs.
- Every extension file must be listed in `install.sh`, `install_gnome_extension.sh` and `packaging/install-files.sh` (`tests/test_install.py`).
- Sizes and positions use `_scale()`: the user's scale × `St.ThemeContext`'s `scale_factor` (2 on GNOME at 200 % without fractional scaling). CSS lengths and icon sizes do not: St scales those itself.
- It sends `SetActiveWindow` with the focused window's title, hides when the driver leaves the bus and fetches the details again when it is back.

## The layer-shell dial

`layer_shell.py` starts it, `frontend.py` holds the windows. Supported: KDE Plasma 6, Hyprland, sway, niri, COSMIC.

- A surface on the overlay layer without keyboard and with an empty input region. The compositor picks the output; `--output NAME` pins it. The window is unmapped only when fully hidden, so the next show picks again.
- gtk4-layer-shell must be loaded before libwayland-client, so the program restarts itself once with `LD_PRELOAD`. `bundled_library()` finds the copy `install.sh` may have downloaded and sets `GI_TYPELIB_PATH`.
- Exit status 3 = no layer-shell (GNOME, X11); the service does not restart then.
- `Transition` runs every animation and jumps to the end when the desktop's animations are off. A group's list is a window of its own (`GroupList`), pinned to the dial's output; its opacity is the dial's times its own.
- When the dial's output goes away the windows are mapped again (`_remap_later()`; GTK 4.18 with sway 1.10 leaves them on it). `_set_monitor()` unpins through ctypes where the binding refuses `None` (1.0, Debian 13).
- With position `pointer` it asks `desktop/pointer.py` when it shows (Hyprland's local socket, 50 ms) and pins the windows to the pointer's output.
- The session must hand `WAYLAND_DISPLAY` to the user manager and start `graphical-session.target`.

## Skins

Built-in: `gnome/extension/skins.json` (`glass`, `midnight`, `frost`, `proart`, `classic`). The user's: `~/.config/asus-turnpad/skins/<id>.json`. An example is in `examples/skins/`.

- Skins must stay data only.
- `PALETTE_KEYS` in `config/skins.py` drives the editor, `SKINS.md` and the AI prompt.
- `shape` (`DIAL_SHAPES`), `outline` (points of a custom polar outline, clamped by `outline_limit()` to the dial's square), `tile`, `tileSize`, and `background` (a PNG next to the skin file). Loaders add the private `__dir` key; `without_private_keys()` strips it before saving.

## Previews

`python3 tools/update_previews.py` renders everything in `preview/` and replaces only pictures that really changed; `--check` only reports, `--only overlay` compares only those, `--output DIR` keeps everything rendered. Run it before a push that touches the extension, the settings app, painters or skins, and commit the changed pictures. The settings app renders in a headless mutter with a demo configuration (`--visible` opens it on the desktop), so pictures never read your settings, but they show the icons of the applications installed. `tools/git-hooks/pre-push` checks it once enabled with `git config core.hooksPath tools/git-hooks` (skip once: `SKIP_PREVIEWS=1 git push`).
