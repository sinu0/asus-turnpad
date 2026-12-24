#!/usr/bin/env bash

# The GNOME extension (gnome/extension/) in a real, headless GNOME Shell of
# the image's version, in a clean container:
#
#   podman run --rm -v "$PWD:/src:ro" ubuntu:24.04 \
#       bash /src/tests/gnome_shell_in_container.sh /src [output-dir]
#
# Images by GNOME version: ubuntu:24.04 (46), fedora:41 (47),
# debian:trixie (48), fedora:43 (49), ubuntu:26.04 (50), archlinux (51).
#
# Installs GNOME Shell, then runs tests/gnome_shell_check.py as an
# unprivileged user in a private D-Bus session with a scratch HOME. It needs
# no GPU. Pictures and logs go to output-dir (default /tmp/gnome-shell-test).
#
# TURNPAD_SKIP_PACKAGES=1 skips the installation for an image that has them.

set -euo pipefail

SRC=$(realpath "${1:?usage: gnome_shell_in_container.sh <clone of asus-turnpad> [output-dir]}")
OUTPUT=${2:-/tmp/gnome-shell-test}
TESTER=tester

if [ -z "${TURNPAD_SKIP_PACKAGES:-}" ]; then
    echo "== packages"
    if command -v apt-get >/dev/null; then
        export DEBIAN_FRONTEND=noninteractive
        apt-get update -qq
        apt-get install -y -qq --no-install-recommends gnome-shell python3-gi gir1.2-gtk-4.0 python3-pil \
            dbus-daemon adwaita-icon-theme librsvg2-common fonts-dejavu-core >/dev/null
    elif command -v dnf >/dev/null; then
        dnf install -y -q --setopt=install_weak_deps=False gnome-shell python3-gobject python3-pillow gtk4 \
            dbus-daemon adwaita-icon-theme dejavu-sans-fonts >/dev/null
    else
        pacman -Syu --noconfirm --needed gnome-shell python-gobject python-pillow gtk4 dbus adwaita-icon-theme \
            ttf-dejavu >/dev/null
    fi
fi
gnome-shell --version

id "$TESTER" >/dev/null 2>&1 || useradd -m "$TESTER"
SCRATCH=$(mktemp -d /tmp/turnpad-gnome-shell.XXXXXX)
mkdir -p "$SCRATCH/home" "$SCRATCH/runtime" "$OUTPUT"
chmod 700 "$SCRATCH/runtime"
chown -R "$TESTER:" "$SCRATCH" "$OUTPUT"

status=0
runuser -u "$TESTER" -- env -i PATH=/usr/bin:/bin LANG=C.UTF-8 HOME="$SCRATCH/home" \
    XDG_RUNTIME_DIR="$SCRATCH/runtime" GSETTINGS_BACKEND=keyfile GVFS_DISABLE_FUSE=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    dbus-run-session -- python3 "$SRC/tests/gnome_shell_check.py" "$OUTPUT" || status=$?
# Services the session started may still be writing.
rm -rf "$SCRATCH" || true
exit $status
