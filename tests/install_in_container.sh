#!/usr/bin/env bash

# Installs Turnpad with install.sh in a clean distribution container, checks
# the result and uninstalls it again. CI runs it for Fedora, Ubuntu, Debian and openSUSE:
#
#   docker run --rm -v "$PWD:/src:ro" fedora:latest bash /src/tests/install_in_container.sh /src
#
# A container has no DialPad, kernel modules or user services, so install.sh
# runs with INSTALL_IN_CONTAINER=1 (see install_common.sh); everything that
# differs between distributions is tested: package names, that only
# distribution packages are used (no compiler installed, no Python
# environment; an old one is removed), the installed files, the user service
# file running the system Python, and the libraries the driver and the
# settings app import with /usr/bin/python3, and that the settings app opens
# its window on a clean account. It installs for a GNOME session
# first, then for sway: there the layer-shell dial's service replaces the
# legacy window (where the distribution packages gtk4-layer-shell, or on
# Ubuntu 24.04 with the one install.sh bundles).

set -euo pipefail

SRC=$(realpath "${1:?usage: install_in_container.sh <clone of asus-turnpad>}")
TESTER=tester
APP=/opt/asus-turnpad
PY=/usr/bin/python3
COMPILERS="gcc cc c++ clang"

echo "== prepare $(. /etc/os-release && echo "$PRETTY_NAME")"
# The package managers' output is shown, so that a job stopped by a slow mirror says where.
if command -v apt-get >/dev/null; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update
    apt-get install -y sudo python3
    # install.sh fetches the package lists itself.
    find /var/lib/apt/lists -type f -delete
elif command -v dnf >/dev/null; then
    dnf -y install sudo python3
elif command -v pacman >/dev/null; then
    pacman -Syu --noconfirm --needed sudo python
elif command -v zypper >/dev/null; then
    zypper -n install sudo python3 shadow gawk grep
fi
id "$TESTER" >/dev/null 2>&1 || useradd -m "$TESTER"
echo "$TESTER ALL=(ALL) NOPASSWD: ALL" > /etc/sudoers.d/"$TESTER"
HOME_DIR=$(getent passwd "$TESTER" | cut -d: -f6)
rm -rf "$HOME_DIR/turnpad"
cp -a "$SRC" "$HOME_DIR/turnpad"
rm -rf "$HOME_DIR/turnpad/.git"
chown -R "$TESTER:" "$HOME_DIR/turnpad"

DESKTOP=GNOME
SESSION_TYPE=wayland
as_tester() {
    # A Wayland session of $DESKTOP as install.sh sees it.
    sudo -u "$TESTER" -H env INSTALL_IN_CONTAINER=1 \
        XDG_SESSION_TYPE="$SESSION_TYPE" XDG_CURRENT_DESKTOP="$DESKTOP" XDG_RUNTIME_DIR=/tmp \
        bash -c "cd ~ && $1"
}
UNITS="$HOME_DIR/.config/systemd/user"

echo "== an install from before distribution packages"
# Its Python environment and a service that ran it; install.sh removes both
# (the legacy window's service is not placed again on GNOME), and its VERSION:
# this copy has no .git that names a new one.
mkdir -p "$APP/.env/bin" "$HOME_DIR/.config/systemd/user"
touch "$APP/.env/bin/python3" "$APP/VERSION"
printf '[Service]\nExecStart=%s/.env/bin/python3 %s/dialpad_ui.py\n' "$APP" "$APP" \
    > "$HOME_DIR/.config/systemd/user/asus-turnpad-ui.service"
chown -R "$TESTER:" "$HOME_DIR/.config"
# The original driver 2.7.0 with changed layouts, its settings and its group.
OLD="/usr/share/asus-dialpad-driver"
mkdir -p "$OLD/layouts" "$HOME_DIR/.config/asus-dialpad-driver"
cp "$SRC"/layouts/*.py "$OLD/layouts/"
printf '\n# edited\n' >> "$OLD/layouts/proartp16.py"
echo "# my own" > "$OLD/layouts/mylayout.py"
printf '[main]\ntop_right_icon_coactivator_key = Shift\n' > "$HOME_DIR/.config/asus-dialpad-driver/dialpad_dev"
chown -R "$TESTER:" "$HOME_DIR/.config"
groupadd dialpad

COMPILERS_BEFORE=$(for c in $COMPILERS; do command -v "$c" || true; done)

echo "== install.sh, from another directory"
as_tester "bash turnpad/install.sh" 2>&1 | tee /tmp/install.log
grep -q "Installation finished successfully" /tmp/install.log
# Without its helper files it once went on with empty paths and filled /.
for path in /layouts /config /config_app /driver /install-*.log; do
    test ! -e "$path" || { echo "install.sh made $path"; exit 1; }
done

echo "== distribution packages only"
COMPILERS_AFTER=$(for c in $COMPILERS; do command -v "$c" || true; done)
test "$COMPILERS_BEFORE" = "$COMPILERS_AFTER" || { echo "install.sh installed a compiler: $COMPILERS_AFTER"; exit 1; }
for path in "$APP/.env" "$APP/VERSION" "$HOME_DIR/.config/systemd/user/asus-turnpad-ui.service"; do
    test ! -e "$path" || { echo "left from the old install: $path"; exit 1; }
done
! grep -E "pip install|virtualenv" /tmp/install.log || { echo "install.sh ran pip"; exit 1; }

echo "== the original driver's settings and layouts"
grep -qx "top_right_icon_coactivator_key = Shift" "$HOME_DIR/.config/asus-turnpad/dialpad_dev" || { echo "its settings are gone"; exit 1; }
KEPT="$HOME_DIR/.config/asus-turnpad/old-layouts"
grep -qx "# edited" "$KEPT/proartp16.py" && grep -qx "# my own" "$KEPT/mylayout.py" || { echo "its layouts are gone"; exit 1; }
grep -qF "$KEPT" /tmp/install.log || { echo "install.sh does not say where the layouts are"; exit 1; }
test ! -e "$OLD" || { echo "left behind: $OLD"; exit 1; }
if getent group dialpad; then echo "the group dialpad is left"; exit 1; fi

echo "== files"
for path in "$APP/dialpad.py" "$APP/layout_detect.py" "$APP/config_app/main.py" "$APP/gnome/extension/skins.json" \
    "$HOME_DIR/.config/systemd/user/asus-turnpad.service" "$HOME_DIR/.config/systemd/user/asus-turnpad-screen.service" \
    "$APP/screen/__init__.py" "$APP/spacemouse_devices.py" "$APP/app_link.py" \
    "$APP/integrations/blender/turnpad/blender_manifest.toml" "$APP/integrations/blender/turnpad/LICENSE" /usr/local/bin/asus-turnpad \
    "$HOME_DIR/.local/share/applications/io.github.sinu0.AsusTurnpad.desktop" \
    /etc/udev/rules.d/70-asus-turnpad-i2c-dev.rules /etc/udev/rules.d/70-asus-turnpad-screen.rules /etc/modules-load.d/asus-turnpad.conf; do
    test -e "$path" || { echo "missing: $path"; exit 1; }
done
for layout in "$SRC"/layouts/*.py; do
    test -e "$APP/layouts/$(basename "$layout")" || { echo "missing: $layout"; exit 1; }
done
# The layout found for the computer that runs the test, otherwise the driver's choice.
grep -qE "ExecStart=$PY $APP/dialpad.py [a-z0-9-]+ $HOME_DIR/.config/asus-turnpad/" \
    "$HOME_DIR/.config/systemd/user/asus-turnpad.service" \
    || { grep ExecStart "$HOME_DIR/.config/systemd/user/asus-turnpad.service"; echo "the service does not run $PY"; exit 1; }
# No logind here, so the groups open the devices the udev rules give to the user at the screen.
for group in input i2c uinput; do
    id -nG "$TESTER" | tr ' ' '\n' | grep -x "$group" >/dev/null || { echo "$TESTER not in $group"; exit 1; }
done
# The SpacePilot Pro's screen: a unit with no [Install] section, started by the udev rule.
grep -qx "ExecStart=$PY $APP/screen/service.py" "$HOME_DIR/.config/systemd/user/asus-turnpad-screen.service" \
    || { cat "$HOME_DIR/.config/systemd/user/asus-turnpad-screen.service"; echo "the screen's service is wrong"; exit 1; }
! grep -q "^\[Install\]" "$HOME_DIR/.config/systemd/user/asus-turnpad-screen.service" || { echo "the screen's service has an [Install] section"; exit 1; }
grep -q 'ATTR{idProduct}=="c629".*SYSTEMD_USER_WANTS}+="asus-turnpad-screen.service"' /etc/udev/rules.d/70-asus-turnpad-screen.rules \
    || { cat /etc/udev/rules.d/70-asus-turnpad-screen.rules; echo "the screen's udev rule is wrong"; exit 1; }
# The device rules hold values, not blanks, though a container has neither uinput nor i2c nodes.
grep -qxF 'SUBSYSTEM=="misc", KERNEL=="uinput", OPTIONS+="static_node=uinput", TAG+="uaccess", GROUP="uinput", MODE="0660"' /etc/udev/rules.d/70-asus-turnpad-uinput.rules \
    && test "$(grep -c 'KERNEL=="i2c-\[0-9\]\*", SUBSYSTEM=="i2c-dev"' /etc/udev/rules.d/70-asus-turnpad-i2c-dev.rules)" = 2 \
    && grep -qF 'SUBSYSTEM=="hidraw", KERNELS=="0018:0B05:0220.*", TAG+="uaccess"' /etc/udev/rules.d/70-asus-turnpad-hidraw.rules \
    && ! grep '==""' /etc/udev/rules.d/70-asus-turnpad-*.rules \
    || { cat /etc/udev/rules.d/70-asus-turnpad-*.rules; echo "the udev rules are wrong"; exit 1; }
# GNOME has the Shell extension; no layer-shell dial.
test ! -e "$UNITS/asus-turnpad-overlay.service" || { echo "layer-shell dial installed on GNOME"; exit 1; }

grep -q "asus-turnpad toggle" <<< "$(asus-turnpad --help)"

echo "== the driver's libraries with $PY"
"$PY" - <<'EOF'
import importlib, pathlib, sys
app = pathlib.Path("/opt/asus-turnpad")
sys.path.insert(0, str(app))
# The project's own modules (the legacy window runs on import); dialpad.py imports
# all of the driver, and what that needs outside try blocks is required.
for path in sorted(app.glob("*.py")):
    if path.stem != "dialpad_ui":
        importlib.import_module(path.stem)
print("driver imports ok")
optional = []
for name in ("pywayland.client", "systemd.journal", "periphery", "pyatspi"):
    try:
        importlib.import_module(name)
        optional.append(name)
    except Exception:
        optional.append(name + " (not importable)")
print("optional:", ", ".join(optional))
EOF

echo "== the settings app's libraries with $PY"
"$PY" - <<'EOF'
import sys
sys.path.insert(0, "/opt/asus-turnpad")
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Rsvg", "2.0")
from gi.repository import Adw, Gtk, Rsvg
import cairo
version = (Adw.get_major_version(), Adw.get_minor_version())
print("GTK %d.%d, Libadwaita %d.%d" % (Gtk.get_major_version(), Gtk.get_minor_version(), *version))
assert version >= (1, 5), "the settings app needs Libadwaita 1.5"
import config_app.main, overlay.painter, config.skins
assert config.skins.load_skins()
print("settings app imports ok")
EOF

echo "== first start of the settings app"
# From its launcher entry, without a config.json (it takes the layout's
# geometry then), in a headless mutter. Importing the app is not enough: it
# once crashed here on python-libevdev 0.5 (sinu0/asus-turnpad#5).
if command -v apt-get >/dev/null; then
    apt-get install -y --no-install-recommends mutter dbus dbus-daemon
elif command -v dnf >/dev/null; then
    dnf -y install mutter dbus-daemon
elif command -v pacman >/dev/null; then
    pacman -S --noconfirm --needed mutter dbus
elif command -v zypper >/dev/null; then
    # The image has no font at all, and GTK crashes without one.
    zypper -n install mutter dbus-1-daemon dejavu-fonts
fi
test ! -e "$HOME_DIR/.config/asus-turnpad/config.json" || { echo "config.json exists before the first start"; exit 1; }
cat > /tmp/first-start.sh <<'EOF'
XDG_RUNTIME_DIR=$(mktemp -d)
export XDG_RUNTIME_DIR
EXEC=$(sed -n 's/^Exec=//p' ~/.local/share/applications/io.github.sinu0.AsusTurnpad.desktop)
timeout 40 dbus-run-session -- mutter --headless --wayland --no-x11 --virtual-monitor 1920x1200 -- \
    env WAYLAND_DEBUG=1 timeout 10 $EXEC
EOF
sudo -u "$TESTER" -H bash /tmp/first-start.sh > /tmp/first-start.log 2>&1 || true
# The compositor configures the window only when the app has opened it.
if ! grep -q "xdg_surface.*ack_configure" /tmp/first-start.log || ! test -s "$HOME_DIR/.config/asus-turnpad/config.json"; then
    grep -v "^ *\[" /tmp/first-start.log | tail -40
    echo "the settings app did not open"
    exit 1
fi
echo "settings app opened its window and wrote config.json"

echo "== uninstall.sh"
grep -q "^Usage: bash uninstall.sh" <<< "$(as_tester "bash turnpad/uninstall.sh --help")"
test -d "$APP" || { echo "uninstall.sh --help uninstalled"; exit 1; }
as_tester "bash turnpad/uninstall.sh" > /tmp/uninstall.log 2>&1 || { tail -30 /tmp/uninstall.log; echo "uninstall.sh failed"; exit 1; }
grep -qx "  sudo gpasswd -d $TESTER input" /tmp/uninstall.log || { cat /tmp/uninstall.log; echo "uninstall.sh does not say how to leave the groups"; exit 1; }
if getent group dialpad; then echo "uninstall.sh made the group dialpad"; exit 1; fi
for path in "$APP" "$HOME_DIR/.config/systemd/user/asus-turnpad.service" "$HOME_DIR/.config/systemd/user/asus-turnpad-screen.service" \
    "$HOME_DIR/.local/share/applications/io.github.sinu0.AsusTurnpad.desktop" /var/log/asus-turnpad \
    /etc/udev/rules.d/70-asus-turnpad-i2c-dev.rules /etc/udev/rules.d/70-asus-turnpad-screen.rules /etc/modules-load.d/asus-turnpad.conf; do
    test ! -e "$path" || { echo "left behind: $path"; exit 1; }
done
test ! -L /usr/local/bin/asus-turnpad || { echo "left behind: /usr/local/bin/asus-turnpad"; exit 1; }
test -d "$HOME_DIR/.config/asus-turnpad" || { echo "settings were removed"; exit 1; }

echo "== install.sh on sway: the layer-shell dial instead of the legacy window"
DESKTOP=sway
# sway from a text console: no graphical-session.target, session type "tty".
SESSION_TYPE="tty"
# The legacy window's Wayland service of an earlier install goes.
mkdir -p "$UNITS"
printf '[Service]\nExecStart=%s %s/dialpad_ui.py\nEnvironment="WAYLAND_DISPLAY=wayland-0"\n' "$PY" "$APP" \
    > "$UNITS/asus-turnpad-ui.service"
# The driver's service of an earlier install, with a layout the user chose.
printf '[Service]\nExecStart=%s %s/dialpad.py zenbookpro14 %s/.config/asus-turnpad/\n' "$PY" "$APP" "$HOME_DIR" \
    > "$UNITS/asus-turnpad.service"
chown -R "$TESTER:" "$HOME_DIR/.config"
as_tester "bash turnpad/install.sh" 2>&1 | tee /tmp/install-sway.log
grep -q "Installation finished successfully" /tmp/install-sway.log
test ! -e "$UNITS/asus-turnpad-ui.service" || { echo "the legacy window's service is installed on Wayland"; exit 1; }
for line in "ExecStart=$PY $APP/dialpad.py zenbookpro14 $HOME_DIR/.config/asus-turnpad/" \
    'Environment="XDG_SESSION_TYPE=wayland"' "WantedBy=default.target graphical-session.target"; do
    grep -qxF "$line" "$UNITS/asus-turnpad.service" || { cat "$UNITS/asus-turnpad.service"; echo "missing in the driver's service: $line"; exit 1; }
done
as_tester "bash turnpad/install_service.sh" >/dev/null 2>&1
grep -q "dialpad.py zenbookpro14 " "$UNITS/asus-turnpad.service" || { echo "install_service.sh changed the layout"; exit 1; }
# Ubuntu 24.04 does not package gtk4-layer-shell: install.sh unpacks Ubuntu's
# newer one into the program directory (install_bundled_layer_shell.sh).
BUNDLE="$APP/lib/gtk4-layer-shell"
BUNDLE_ENV=()
if [ -f "$BUNDLE/libgtk4-layer-shell.so.0" ]; then
    grep -q "gtk4-layer-shell installed for the on-screen dial" /tmp/install-sway.log \
        || { tail -40 /tmp/install-sway.log; echo "bundled gtk4-layer-shell without its install message"; exit 1; }
    BUNDLE_ENV=(GI_TYPELIB_PATH="$BUNDLE" LD_PRELOAD="$BUNDLE/libgtk4-layer-shell.so.0")
    echo "gtk4-layer-shell is not packaged here: the bundled one is used"
fi
if env "${BUNDLE_ENV[@]}" "$PY" -c 'import gi; gi.require_version("Gtk4LayerShell", "1.0")' 2>/dev/null; then
    grep -qx "ExecStart=$PY $APP/overlay/layer_shell.py" "$UNITS/asus-turnpad-overlay.service" \
        || { cat "$UNITS/asus-turnpad-overlay.service" 2>/dev/null; echo "the dial's service is missing or wrong"; exit 1; }
    grep -qx "RestartPreventExitStatus=3" "$UNITS/asus-turnpad-overlay.service"
    # The dial's own imports with the installed program and the system Python
    # (no Wayland display here: exit status 3 and a clear message).
    status=0
    sudo -u "$TESTER" -H env -u WAYLAND_DISPLAY "$PY" "$APP/overlay/layer_shell.py" 2>/tmp/dial.err || status=$?
    test "$status" = 3 && grep -q "layer-shell" /tmp/dial.err || { cat /tmp/dial.err; echo "dial exit $status"; exit 1; }
    env "${BUNDLE_ENV[@]}" "$PY" -c 'import sys; sys.path.insert(0, "/opt/asus-turnpad"); import overlay.frontend' \
        || { echo "the dial's modules do not import"; exit 1; }
    echo "layer-shell dial: service placed, modules import"
else
    test ! -e "$UNITS/asus-turnpad-overlay.service" || { echo "dial service placed without gtk4-layer-shell"; exit 1; }
    grep -q "gtk4-layer-shell is not available" /tmp/install-sway.log
    echo "gtk4-layer-shell is not packaged here: the dial is left out"
fi
as_tester "bash turnpad/uninstall.sh" > /tmp/uninstall-sway.log 2>&1 || { tail -30 /tmp/uninstall-sway.log; echo "uninstall.sh failed"; exit 1; }
for path in "$APP" "$UNITS/asus-turnpad.service" "$UNITS/asus-turnpad-overlay.service" "$UNITS/asus-turnpad-screen.service"; do
    test ! -e "$path" || { echo "left behind: $path"; exit 1; }
done
echo "== install test passed"
