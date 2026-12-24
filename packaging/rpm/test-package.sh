#!/usr/bin/env bash

# Builds the .rpm from a local clone, installs it with dnf, checks it and
# removes it again. Runs as root in a clean Fedora container (CI does this
# on every push):
#
#   podman run --rm -v "$PWD:/src:ro" fedora:45 bash /src/packaging/rpm/test-package.sh /src
#
# The package is built from the commit checked out in the clone (HEAD), not
# from uncommitted changes. A second argument names a finished .rpm to test
# instead (.github/workflows/release.yml); it has to be of the same Fedora,
# whose Python its bytecode is for.

set -euo pipefail

SRC=$(realpath "${1:?usage: test-package.sh <clone of asus-turnpad> [<.rpm>]}")
PACKAGE=${2:+$(realpath "$2")}
APP=/usr/share/asus-turnpad
UUID=asus-turnpad@sinu0.github.io
TESTER=tester

echo "== prepare $(. /etc/os-release && echo "$PRETTY_NAME")"
TOOLS=(sudo diffutils findutils)
[[ -n $PACKAGE ]] || TOOLS+=(git rpm-build python3-devel systemd-rpm-macros desktop-file-utils)
# dnf's output is shown, so that a job stopped by a slow mirror says where.
dnf -y install "${TOOLS[@]}"

if [[ -z $PACKAGE ]]; then
    echo "== build"
    git config --global --add safe.directory '*'
    OUT=$(mktemp -d)
    bash "$SRC/packaging/rpm/build.sh" -o "$OUT" > /tmp/build.log 2>&1 || { tail -40 /tmp/build.log; echo "build failed"; exit 1; }
    PACKAGE=$(ls "$OUT"/asus-turnpad-*.noarch.rpm)
fi
rpm -qip "$PACKAGE" | grep -E '^(Name|Version|Release)'
rpm -qp --requires "$PACKAGE" | grep -v '^rpmlib(' | tr '\n' ' '; echo

# dnf installs recommended packages: gnome-shell would bring GNOME and gdm to KDE systems.
if rpm -qp --recommends "$PACKAGE" | grep -w gnome-shell; then echo "the package recommends gnome-shell"; exit 1; fi

echo "== install (dnf resolves the dependencies; weak dependencies left out)"
dnf -y install --setopt=install_weak_deps=False "$PACKAGE" 2>&1 | tee /tmp/install.log
grep -q 'Finish the setup' /tmp/install.log

echo "== files"
for path in \
    "$APP/dialpad.py" "$APP/layout_detect.py" "$APP/laptop_touchpad_dialpad_layouts.csv" \
    "$APP/config_app/main.py" "$APP/layouts/proartp16.py" "$APP/gnome/extension/skins.json" \
    "/usr/share/gnome-shell/extensions/$UUID/metadata.json" \
    "/usr/share/gnome-shell/extensions/$UUID/extension.js" \
    /usr/share/applications/io.github.sinu0.AsusTurnpad.desktop \
    /usr/share/metainfo/io.github.sinu0.AsusTurnpad.metainfo.xml "$APP/integrations/blender/turnpad/LICENSE" \
    /usr/share/icons/hicolor/scalable/apps/io.github.sinu0.AsusTurnpad.svg \
    /usr/lib/systemd/user/asus-turnpad.service \
    /usr/lib/systemd/user/asus-turnpad-overlay.service \
    /usr/lib/systemd/user/asus-turnpad-screen.service "$APP/screen/__init__.py" \
    "$APP/app_link.py" "$APP/integrations/blender/turnpad/blender_manifest.toml" "$APP/integrations/blender/turnpad/__init__.py" \
    /usr/lib/udev/rules.d/70-asus-turnpad.rules \
    /usr/lib/modules-load.d/asus-turnpad.conf \
    /usr/lib/sysusers.d/asus-turnpad.conf \
    /usr/bin/asus-turnpad /usr/bin/asus-turnpad-setup \
    /usr/share/licenses/asus-turnpad/LICENSE.md /usr/share/licenses/asus-turnpad/LICENSE; do
    test -e "$path" || { echo "missing: $path"; exit 1; }
done
grep -q "Exec=/usr/bin/python3 $APP/config_app/main.py" /usr/share/applications/io.github.sinu0.AsusTurnpad.desktop
grep -qx "ExecStart=/usr/bin/python3 $APP/overlay/layer_shell.py" /usr/lib/systemd/user/asus-turnpad-overlay.service
grep -qx "ExecStart=/usr/bin/python3 $APP/screen/service.py" /usr/lib/systemd/user/asus-turnpad-screen.service
# No [Install] section: the udev rule starts the screen service when the SpacePilot Pro is plugged in.
if grep -q "^\[Install\]" /usr/lib/systemd/user/asus-turnpad-screen.service; then echo "screen unit has an [Install] section"; exit 1; fi
grep -q "SYSTEMD_USER_WANTS.*asus-turnpad-screen.service" /usr/lib/udev/rules.d/70-asus-turnpad.rules
getent group i2c >/dev/null && getent group uinput >/dev/null
test -x "$APP/dialpad.py" && test -x /usr/bin/asus-turnpad-setup
# The user services must not be enabled for every user (asus-turnpad-setup does it per user).
test ! -e /etc/systemd/user/graphical-session.target.wants/asus-turnpad.service
test ! -e /etc/systemd/user/graphical-session.target.wants/asus-turnpad-overlay.service

echo "== the libraries the driver and the settings app import"
find "$APP" -name '*.pyc' | sort > /tmp/pyc-installed
test -s /tmp/pyc-installed || { echo "no bytecode in the package"; exit 1; }
(cd /tmp && python3 -I "$SRC/packaging/check-imports.py" "$APP")
find "$APP" -name '*.pyc' | sort | diff /tmp/pyc-installed - || { echo "bytecode missing from the package"; exit 1; }
bash -n /usr/bin/asus-turnpad-setup

echo "== asus-turnpad"
grep -q "asus-turnpad toggle" <<< "$(asus-turnpad --help)"

echo "== asus-turnpad-setup"
# The setup helper refuses root.
if /usr/bin/asus-turnpad-setup >/dev/null 2>&1; then echo "setup ran as root"; exit 1; fi
# As a user: groups (no user service manager in a container, so enabling the service only warns).
id "$TESTER" >/dev/null 2>&1 || useradd -m "$TESTER"
echo "$TESTER ALL=(ALL) NOPASSWD: ALL" > /etc/sudoers.d/"$TESTER"
# Run from a terminal of a GNOME session (gnome-extensions is not installed here).
sudo -u "$TESTER" -H env XDG_CURRENT_DESKTOP=GNOME asus-turnpad-setup
for group in input i2c uinput; do
    id -nG "$TESTER" | tr ' ' '\n' | grep -x "$group" >/dev/null || { echo "$TESTER not in $group"; exit 1; }
done
# From a sway session: the layer-shell dial needs gtk4-layer-shell (a weak dependency, left out above).
sudo -u "$TESTER" -H env XDG_CURRENT_DESKTOP=sway XDG_SESSION_TYPE=wayland asus-turnpad-setup > /tmp/setup-sway.log 2>&1
# Nothing starts graphical-session.target here, as with sway from a console.
grep -q "set-environment XDG_SESSION_TYPE=wayland" /tmp/setup-sway.log || { cat /tmp/setup-sway.log; echo "setup did not print the command for the compositor"; exit 1; }
grep -q "needs gtk4-layer-shell" /tmp/setup-sway.log || { cat /tmp/setup-sway.log; echo "setup did not ask for gtk4-layer-shell"; exit 1; }
dnf -y -q install gtk4-layer-shell >/dev/null
# Now it enables the dial's service (only warns: no user service manager here).
sudo -u "$TESTER" -H env XDG_CURRENT_DESKTOP=sway XDG_SESSION_TYPE=wayland asus-turnpad-setup > /tmp/setup-sway.log 2>&1
grep -qE "asus-turnpad-overlay.service|On-screen dial enabled" /tmp/setup-sway.log || { cat /tmp/setup-sway.log; echo "setup did not enable the dial"; exit 1; }

echo "== remove"
dnf -y remove asus-turnpad > /tmp/remove.log 2>&1 || { tail -40 /tmp/remove.log; exit 1; }
grep -q "sudo gpasswd -d" /tmp/remove.log || { tail -40 /tmp/remove.log; echo "removing does not say how to leave the groups"; exit 1; }
test ! -e "$APP" && test ! -e "/usr/share/gnome-shell/extensions/$UUID" && test ! -e /usr/bin/asus-turnpad-setup
test ! -e /usr/lib/udev/rules.d/70-asus-turnpad.rules
if rpm -q asus-turnpad >/dev/null; then echo "still installed"; exit 1; fi
echo "== package test passed"
