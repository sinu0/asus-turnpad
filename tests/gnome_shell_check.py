#!/usr/bin/env python3
"""The GNOME extension in a real GNOME Shell, headless.

Run by tests/gnome_shell_in_container.sh inside its own D-Bus session
(dbus-run-session), with HOME and XDG_RUNTIME_DIR in a scratch directory:

    python3 tests/gnome_shell_check.py OUTPUT_DIR

It installs the extension of this clone for the scratch user, starts GNOME
Shell without a screen and a full-screen window that records clicks, and
sends the dial's states through the driver's own D-Bus service
(dialpad_dbus.py) in a process that is killed at the end. What the Shell
shows is read with org.gnome.Shell.Eval, which --unsafe-mode allows.
Screenshots and the Shell's log stay in OUTPUT_DIR.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gi  # noqa: E402

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402

from config import identity  # noqa: E402
from config.dial_spec import SPEC  # noqa: E402

UUID = identity.GNOME_EXTENSION_UUID
HOME = Path(os.environ["HOME"])
CONFIG = HOME / ".config" / identity.CONFIG_DIR_NAME / "config.json"
MENU = ["Volume", "Brightness", "Scroll", "Zoom", "Undo / Redo", "Media"]
RED_ICON = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><rect width="16" height="16" fill="#f00"/></svg>'
SHELL = "org.gnome.Shell"
# Longer than a fade, and than a released dial lingers.
FADE = 0.8
HIDDEN = SPEC["appearance"]["hide_delay_ms"] / 1000 + FADE

# Reads payloads for emit_overlay_state() as JSON lines, answers "ok" to each.
DRIVER = f"""
import json, sys
sys.path.insert(0, {str(ROOT)!r})
import dialpad_dbus
windows = []
service = dialpad_dbus.DialPadDBusService(lambda *_: None, lambda: True, lambda: True, dict,
                                          on_active_window=lambda *window: windows.append(window))
assert service.start()
print("ready", flush=True)
for line in sys.stdin:
    if line.strip() == "windows":
        print(json.dumps(windows), flush=True)
    else:
        service.emit_overlay_state(json.loads(line))
        print("ok", flush=True)
"""

WINDOW = """
import sys
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk
Gtk.init()
window = Gtk.Window(title="scene")
click = Gtk.GestureClick()
click.connect("pressed", lambda *_: open(sys.argv[1], "a").write("click\\n"))
window.add_controller(click)
window.fullscreen()
window.present()
GLib.MainLoop().run()
"""

failures: list[str] = []


def check(condition, message: str) -> None:
    print(("ok    " if condition else "FAIL  ") + message, flush=True)
    if not condition:
        failures.append(message)


def wait_for(predicate, seconds: float, what: str) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.1)
    print(f"timed out waiting for {what}", flush=True)
    return False


class Shell:
    """GNOME Shell, and what the extension has on its screen."""

    def __init__(self, output: Path):
        self.output = output
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        # There is no logind here: the Shell finds an empty system bus instead of waiting for one.
        environment = {**os.environ, "DBUS_SYSTEM_BUS_ADDRESS": os.environ["DBUS_SESSION_BUS_ADDRESS"],
                       "NO_AT_BRIDGE": "1"}
        self.log = output / "shell.log"
        self.process = subprocess.Popen(
            ["gnome-shell", "--headless", "--wayland", "--no-x11", "--unsafe-mode", "--virtual-monitor", "1920x1080",
             "--wayland-display", "turnpad-gnome"],
            env=environment, stdout=open(self.log, "w"), stderr=subprocess.STDOUT)

    def running(self) -> bool:
        try:
            return self.evaluate("!Main.layoutManager._startingUp")
        except (GLib.Error, RuntimeError):
            return False

    def call(self, path, interface, method, parameters=None, name=SHELL):
        return self.bus.call_sync(name, path, interface, method, parameters, None, Gio.DBusCallFlags.NONE, 15000,
                                  None).unpack()

    def evaluate(self, code: str):
        fine, answer = self.call("/org/gnome/Shell", SHELL, "Eval", GLib.Variant("(s)", (code,)))
        if not fine:
            raise RuntimeError(answer)
        return json.loads(answer) if answer else None

    def extension(self, expression: str):
        """x is the running extension, record the Shell's own notes about it."""
        return self.evaluate("(() => { const record = Main.extensionManager.lookup('%s'); const x = record?.stateObj; "
                             "return %s; })()" % (UUID, expression))

    def shown(self) -> bool:
        visible, opacity = self.extension("[x._overlay?.visible ?? false, x._overlay?.opacity ?? 0]")
        return visible and opacity == 255

    def hidden(self) -> bool:
        return not self.extension("x._overlay?.visible || x._pill?.visible || false")

    def picture(self, name: str) -> Image.Image:
        path = self.output / f"{name}.png"
        self.call("/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot", "Screenshot",
                  GLib.Variant("(bbs)", (False, False, str(path))), "org.gnome.Shell.Screenshot")
        return Image.open(path).convert("RGB")

    def add_pointer(self) -> None:
        """A mouse for click(); the Shell drops what a new one sends at once."""
        self.evaluate("""(() => {
            const { Clutter } = imports.gi;
            const backend = global.stage.context?.get_backend?.() ?? Clutter.get_default_backend();
            globalThis.pointer = backend.get_default_seat().create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
            pointer.notify_absolute_motion(imports.gi.GLib.get_monotonic_time(), 5, 5);
        })()""")

    def click(self, x: float, y: float) -> None:
        self.evaluate("""(() => {
            const { Clutter, GLib } = imports.gi;
            const now = GLib.get_monotonic_time();
            pointer.notify_absolute_motion(now, %f, %f);
            for (const [index, state] of [Clutter.ButtonState.PRESSED, Clutter.ButtonState.RELEASED].entries())
                pointer.notify_button(now + index + 1, Clutter.BUTTON_PRIMARY, state);
        })()""" % (x, y))


class Driver:
    def __init__(self):
        self.process = subprocess.Popen([sys.executable, "-c", DRIVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        text=True)
        self._answer()

    def _answer(self) -> str:
        return self.process.stdout.readline().strip()

    def send(self, **payload) -> None:
        self.process.stdin.write(json.dumps(payload) + "\n")
        self.process.stdin.flush()
        self._answer()
        time.sleep(FADE)

    def windows(self) -> list:
        self.process.stdin.write("windows\n")
        self.process.stdin.flush()
        return json.loads(self._answer())


def changed(before: Image.Image, after: Image.Image) -> int:
    difference = ImageChops.difference(before, after).convert("L").point(lambda value: 255 if value > 12 else 0)
    return difference.histogram()[255]


def main() -> int:
    output = Path(sys.argv[1]).resolve()
    extension = HOME / ".local/share/gnome-shell/extensions" / UUID
    shutil.copytree(ROOT / "gnome" / "extension", extension)
    for schema, key, value in (
        ("org.gnome.shell", "enabled-extensions", f"['{UUID}']"),
        ("org.gnome.shell", "welcome-dialog-last-shown-version", "'999'"),
        # Without one GNOME 47 asks systemd-localed, and crashes when there is none.
        ("org.gnome.desktop.input-sources", "sources", "[('xkb', 'us')]"),
    ):
        subprocess.run(["gsettings", "set", schema, key, value], check=True)

    CONFIG.parent.mkdir(parents=True)
    CONFIG.write_text("{}")
    icon = HOME / "red.svg"
    icon.write_text(RED_ICON)

    shell = Shell(output)
    processes = [shell.process]
    try:
        if not wait_for(shell.running, 60, "GNOME Shell"):
            check(False, "GNOME Shell starts")
            return 1
        version = shell.call("/org/gnome/Shell", "org.freedesktop.DBus.Properties", "Get",
                             GLib.Variant("(ss)", (SHELL, "ShellVersion")))[0]
        print(f"== GNOME Shell {version}", flush=True)
        shell.evaluate("Main.overview.hide(); Main.messageTray.bannerBlocked = true; 1")
        shell.add_pointer()
        # The Shell has no animations where it paints without a GPU.
        check(shell.evaluate("(() => { const settings = imports.gi.St.Settings.get(); if (!settings.enable_animations) "
                             "settings.uninhibit_animations(); return settings.enable_animations; })()"), "animations run")
        check(shell.extension("record?.state") == 1, f"the extension is active {shell.extension('record?.error')}")

        clicks = output / "clicks"
        clicks.write_text("")
        window = subprocess.Popen([sys.executable, "-c", WINDOW, str(clicks)],
                                  env={**os.environ, "WAYLAND_DISPLAY": "turnpad-gnome", "GTK_A11Y": "none"})
        processes.append(window)
        wait_for(lambda: shell.evaluate("global.get_window_actors().length") > 0, 20, "the window")
        shell.evaluate("global.get_window_actors()[0].meta_window.activate(global.get_current_time()); 1")
        time.sleep(1.5)

        print("== the dial", flush=True)
        driver = Driver()
        processes.append(driver.process)
        time.sleep(0.5)
        check(["scene"] == [title for _app, title in driver.windows()][-1:], f"the driver knows the window {driver.windows()}")
        check(shell.hidden(), "nothing shows before a touch")
        empty = shell.picture("empty")
        driver.send(enabled=True, title="Menu", titles=MENU, icons=[""] * 5 + [str(icon)], touching=True,
                    details={"profile": "Default", "pointer": 40})
        check(shell.shown(), "the menu shows on a touch")
        x, y, width, height = shell.extension("[x._overlay.x, x._overlay.y, x._overlay.width, x._overlay.height]")
        box = [round(value) for value in (x, y, x + width, y + height)]
        menu = shell.picture("menu")
        check(changed(empty.crop(box), menu.crop(box)) > width * width / 2, "the dial is painted")
        icons = shell.extension("x._iconLayer.get_children().map(icon => [icon.mapped, icon.width])")
        check(len(icons) == 6 and all(mapped and size > 0 for mapped, size in icons), f"the menu has its icons {icons}")
        check((255, 0, 0) in {colour for _count, colour in menu.crop(box).getcolors(1 << 24)}, "a coloured icon keeps its colour")

        middle = (x + width / 2, y + width / 2)
        shell.click(*middle)
        time.sleep(0.5)
        check(clicks.read_text() == "click\n", "a click on the dial reaches the window below")

        group = {"title": "Scroll", "index": 2, "items": ["Line", "Page", "Fast"], "icons": [""] * 3, "colors": [""] * 3,
                 "selected": 1}
        driver.send(title="Page", details={"submenu": group})
        check(shell.extension("x._list.visible && x._list.opacity === 255"), "a group's list opens beside the dial")
        with_list = shell.picture("list")
        check(changed(menu, with_list) > 5000, "the list is painted")

        driver.send(title="Volume", titles=[""] * 6, icons=[""] * 6, value=55, unit="%",
                    details={"submenu": None, "color": "#5ea1ff", "hints": {"cw": "Louder", "ccw": "Quieter", "center": "Mute"}})
        check(not shell.extension("x._list.visible"), "the list closes")
        check(changed(menu, shell.picture("level")) > 5000, "the value is painted")

        driver.send(touching=False)
        check(shell.shown(), "the dial lingers after release")
        time.sleep(HIDDEN)
        check(shell.hidden(), "and is gone after a moment")

        driver.send(touching=True, details={"look": {"visibility": "pill"}})
        check(shell.extension("x._pill.visible && !x._overlay.visible"), "the small label shows in place of the dial")
        shell.picture("pill")
        driver.send(details={"look": {}})
        check(shell.shown() and not shell.extension("x._pill.visible"), "and gives way to the dial again")

        CONFIG.write_text(json.dumps({"overlay": {"skin": "frost", "scale": 1.4}}))
        time.sleep(1.5)
        check(shell.extension("x._overlay.width") > width * 1.3, "a new scale in config.json counts at once")
        check(changed(menu, shell.picture("frost")) > width * width / 2, "and so does a new skin")

        print("== the screen is locked and unlocked", flush=True)
        shell.evaluate("Main.sessionMode.pushMode('unlock-dialog'); 1")
        time.sleep(FADE)
        check(shell.extension("record.state !== 1 && !x._overlay && !x._pill && !x._layers"), "the extension stops on the lock screen")
        shell.evaluate("Main.sessionMode.popMode('unlock-dialog'); 1")
        time.sleep(FADE)
        check(shell.extension("record.state") == 1, "and runs again afterwards")
        driver.send(title="Zoom", titles=MENU, touching=True)
        check(shell.shown(), "the next touch shows the dial")

        print("== the dial is switched off", flush=True)
        driver.send(touching=True)
        full = shell.picture("full")
        # Held before it fades: catching it half-way fails on GNOME 46, whose
        # clock runs far too fast without a screen.
        shell.extension("(x._hide = () => {}, 1)")
        driver.send(enabled=False)
        check(changed(full, shell.picture("fading")) < 500, "the whole dial fades, not only its icons")
        shell.extension("(delete x._hide, x._hide(), 1)")
        time.sleep(FADE)
        check(shell.hidden(), "and is gone")
        driver.send(enabled=True, touching=True)

        print("== the extension is switched off and on", flush=True)
        count = "Main.layoutManager.uiGroup.get_n_children()"
        before = shell.evaluate(count)
        for _ in range(5):
            shell.evaluate(f"Main.extensionManager.disableExtension('{UUID}')")
            time.sleep(0.2)
            shell.evaluate(f"Main.extensionManager.enableExtension('{UUID}')")
            time.sleep(0.2)
        # The Shell adds and removes some of its own, a leak would add one or more each time.
        check(shell.evaluate(count) < before + 5, f"no actor is left behind (from {before} to {shell.evaluate(count)})")
        driver.send(touching=True)
        check(shell.shown(), "the dial shows again")

        print("== the driver dies", flush=True)
        driver.process.kill()
        time.sleep(FADE)
        check(shell.hidden(), "the dial is gone with the driver")

        errors = shell.call("/org/gnome/Shell", "org.gnome.Shell.Extensions", "GetExtensionErrors",
                            GLib.Variant("(s)", (UUID,)))[0]
        check(not errors, f"the Shell noted no errors {errors}")
        check(shell.process.poll() is None, "GNOME Shell is still running")
        lines = [line for line in shell.log.read_text(errors="replace").splitlines() if UUID in line or "turnpad:" in line]
        lines = [line for line in lines if "already installed" not in line]
        check(not lines, "nothing about the extension in the log " + "\n".join(lines[:20]))
    finally:
        for process in reversed(processes):
            process.kill()
            process.wait()

    if failures:
        print(f"\n{len(failures)} check(s) failed; pictures and the log in {output}")
        return 1
    print(f"\n== extension on GNOME Shell {version}: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
