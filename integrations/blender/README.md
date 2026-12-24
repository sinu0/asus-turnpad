# The Blender add-on

`turnpad/` is a Blender extension (Blender 4.2 or later) that connects Blender to the driver: it tells the driver Blender's mode and its commands, and runs a command the driver asks for. Read this before changing it. How to install it is in [INSTALL.md](../../INSTALL.md), the driver's side in [driver/README.md](../../driver/README.md#app-link).

| Module | Holds |
|---|---|
| `service.py` | Starts and stops the add-on's parts, the timer |
| `client.py` | The connection to the driver's socket |
| `protocol.py` | The messages: newline-delimited JSON, twin of `app_link.py`; `SOCKET_NAME` is the twin of `config/identity.py` |
| `catalog.py` | The commands on offer: operators with their default keys and modes |
| `runner.py` | Runs a command in the right window, area and region |
| `context.py`, `pointer.py` | The mode and selection reported to the driver; where the pointer is |

- The driver sends only ids of the catalog this add-on sent; the add-on checks them again before it runs one. Nothing else is ever executed.
- A command acts on the view under the pointer, else on the largest one, and is one undo step.
- With two Blender windows of different processes the driver does not guess: it presses the fallback keys instead.
- A Flatpak Blender cannot see the socket until the user allows it; the add-on's status says where to look and INSTALL.md must keep the command (`tests/test_blender_addon.py`).
- Raise `version` in `blender_manifest.toml` and `ADDON_VERSION` in `protocol.py` with every change: the add-on tells its version in its hello, and the settings app says when Blender runs another one than it would install.
- Keep documents out of `turnpad/`: `config_app/blender_addon.py` packs that folder.

Tests without Blender: `tests/test_blender_addon.py`, `tests/test_app_link.py`. With Blender: `blender -b --factory-startup --python tests/blender_catalog_check.py` names every command of the catalog that this Blender does not have.
