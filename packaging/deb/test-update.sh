#!/usr/bin/env bash

# Installs an older .deb of Turnpad for a user who is logged in, updates it to
# this clone's and removes it. Unlike test-package.sh it runs on the host and
# starts a Debian container with systemd and a user service manager (CI does
# this with the last release on every push; needs podman):
#
#   bash packaging/deb/test-update.sh "$PWD" asus-turnpad_<older version>_all.deb
#
# A container has no touchpad, so a process that sleeps stands in for the
# driver. The new package is built from the commit checked out in the clone.

set -euo pipefail

SRC=$(realpath "${1:?usage: test-update.sh <clone of asus-turnpad> <older .deb>}")
OLDER=$(realpath "${2:?usage: test-update.sh <clone of asus-turnpad> <older .deb>}")
IMAGE=docker.io/library/debian:trixie
TESTER=tester

CONTAINER=$(podman run -d --systemd=always -v "$SRC:/src:ro" -v "$OLDER:/older.deb:ro" "$IMAGE" \
    bash -c 'apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        sudo ca-certificates git build-essential dpkg-dev debhelper dh-python \
        systemd systemd-sysv dbus dbus-user-session libpam-systemd && exec /sbin/init')
trap 'podman rm -f "$CONTAINER" >/dev/null' EXIT

in_container() { podman exec -e DEBIAN_FRONTEND=noninteractive "$CONTAINER" bash -euo pipefail -c "$1"; }
# As the user, with the service manager of their login.
as_tester() { in_container "sudo -u $TESTER -H env XDG_RUNTIME_DIR=/run/user/\$(id -u $TESTER) $1"; }
driver_pid() { as_tester "systemctl --user show --property=MainPID --value asus-turnpad"; }

echo "== prepare"
until [[ $(podman exec "$CONTAINER" systemctl is-system-running 2>/dev/null) =~ ^(running|degraded)$ ]]; do
    [[ $(podman container inspect --format '{{.State.Running}}' "$CONTAINER") == true ]] || { podman logs "$CONTAINER"; exit 1; }
    sleep 2
done
# Docker images refuse to start or stop services in package scripts.
in_container "unlink /usr/sbin/policy-rc.d || true"
in_container "git config --global --add safe.directory '*'; bash /src/packaging/deb/build.sh -o /new >/dev/null"
in_container "useradd -m $TESTER; echo '$TESTER ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/$TESTER; loginctl enable-linger $TESTER"

echo "== the older package"
in_container "apt-get install -y --no-install-recommends /older.deb"
in_container "mkdir -p /etc/systemd/user/asus-turnpad.service.d
    printf '[Service]\nExecStart=\nExecStart=/usr/bin/sleep infinity\n' > /etc/systemd/user/asus-turnpad.service.d/test.conf"
as_tester "systemctl --user daemon-reload"
as_tester "systemctl --user enable --now asus-turnpad"
OLD_PID=$(driver_pid)

echo "== update"
in_container "apt-get install -y --no-install-recommends --reinstall --allow-downgrades /new/*.deb"
NEW_PID=$(driver_pid)
[[ $NEW_PID != 0 && $NEW_PID != "$OLD_PID" ]] || { echo "the update did not restart the driver ($OLD_PID, $NEW_PID)"; exit 1; }

echo "== the line for sway, started by hand"
# Variables the session does not have (each compositor has only its own) must not end it.
as_tester "env WAYLAND_DISPLAY=wayland-1 systemctl --user import-environment WAYLAND_DISPLAY SWAYSOCK HYPRLAND_INSTANCE_SIGNATURE"

echo "== asus-turnpad-setup beside a login without the groups"
as_tester "asus-turnpad-setup" > /dev/null
# With logind the udev rules give the rest to the user at the screen.
[[ $(as_tester "id -nG $TESTER") == "$TESTER input" ]] || { as_tester "id -nG $TESTER"; echo "setup did not join the group input alone"; exit 1; }
SETUP=$(as_tester "asus-turnpad-setup")
grep -q "Restart the computer" <<< "$SETUP" && ! grep -q "Driver started" <<< "$SETUP" \
    || { echo "$SETUP"; echo "setup says the driver runs, whose service manager lacks the groups"; exit 1; }

echo "== asus-turnpad-setup beside the original driver"
as_tester "bash -c 'mkdir -p ~/.config/systemd/user; printf \"[Service]\nExecStart=/usr/bin/sleep infinity\n[Install]\nWantedBy=default.target\n\" > ~/.config/systemd/user/asus_dialpad_driver@.service'"
as_tester "systemctl --user enable asus_dialpad_driver@$TESTER"
if SETUP=$(as_tester "asus-turnpad-setup"); then echo "$SETUP"; echo "setup went on beside the original driver"; exit 1; fi
grep -q "asus-dialpad-driver still runs" <<< "$SETUP" || { echo "$SETUP"; exit 1; }

echo "== remove"
in_container "apt-get remove -y asus-turnpad"
if as_tester "systemctl --user is-active asus-turnpad"; then echo "the driver still runs"; exit 1; fi
echo "== update test passed"
