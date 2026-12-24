#!/usr/bin/env bash

# Shared by the install scripts. The installer runs unattended unless it is
# started with --interactive (or INTERACTIVE=1); every question then takes
# its default answer.

# INSTALL_IN_CONTAINER=1 installs everything that does not need the laptop
# itself, for the distribution tests in CI (tests/install_in_container.sh):
# no touchpad check, no kernel modules, services placed but not started.
INSTALL_IN_CONTAINER=${INSTALL_IN_CONTAINER:-0}

# The groups that open the driver's devices; needed_groups tells which of them.
DRIVER_GROUPS=(input i2c uinput)

usage() {
    echo "Usage: bash $(basename "$0") [--interactive]"
    echo "  -i, --interactive   ask instead of taking the default answers"
    echo "  -h, --help          show this and change nothing"
}

INTERACTIVE=${INTERACTIVE:-0}
for ARG in "$@"; do
    case "$ARG" in
        -i|--interactive) INTERACTIVE=1 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $ARG" >&2; usage >&2; exit 2 ;;
    esac
done

# A session started from a text console (sway, startx) has the type "tty", a
# shell over ssh often none; unattended installs then take the likely one.
if [ "$INTERACTIVE" != "1" ] && [[ -z "$XDG_SESSION_TYPE" || "$XDG_SESSION_TYPE" == "tty" ]]; then
    if [[ -z "$WAYLAND_DISPLAY" && "$DISPLAY" == :* ]]; then
        XDG_SESSION_TYPE=x11
    else
        XDG_SESSION_TYPE=wayland
    fi
fi

# ask "Question" y|n  ->  status 0 for yes
ask() {
    local question=$1
    local default=${2:-n}
    local hint="[y/N]"
    [ "$default" = "y" ] && hint="[Y/n]"

    if [ "$INTERACTIVE" != "1" ]; then
        echo "$question -> $default"
        [ "$default" = "y" ]
        return
    fi

    local reply
    read -r -p "$question $hint " reply
    reply=${reply:-$default}
    [[ "$reply" =~ ^[Yy]([Ee][Ss])?$ ]]
}

# installed_layout: the layout the installed driver service runs, so that an
# update keeps the one the user chose and calibrated. Prints nothing without a
# service or when that layout no longer exists.
installed_layout() {
    local layout
    layout=$(sed -n 's|^ExecStart=.*/dialpad\.py \([^ ]*\) .*|\1|p' "$SERVICE_INSTALL_DIR_PATH/$DRIVER_SERVICE" 2>/dev/null)
    if [ "$layout" = "auto" ] || [ -f "layouts/$layout.py" ]; then
        echo "$layout"
    fi
}

# Desktops with graphical-session.target hand DISPLAY, WAYLAND_DISPLAY and the
# rest to the user's service manager before they reach it; sway or Hyprland
# started from a console do neither.
session_has_target() {
    systemctl --user is-active --quiet graphical-session.target 2>/dev/null
}

# needed_groups: those the user has to be in, separated by spaces. Always
# input: the touchpad and the keyboards. The udev rules give logind's user at
# the screen the rest (uaccess); only without logind do the groups. i2c opens
# every I2C bus, also those of the memory modules and the graphics card.
needed_groups() {
    if [ ! -e /run/systemd/seats/seat0 ]; then
        echo "${DRIVER_GROUPS[*]}"
    elif [ -e "/var/lib/systemd/linger/$USER" ]; then
        # The driver can start at boot, before anybody is at the screen, and
        # does not run without /dev/uinput.
        echo "input uinput"
    else
        echo "input"
    fi
}

# Whether the user's service manager, which starts the driver, has the
# driver's groups. It keeps those it began with: up to a new login, with
# lingering up to a restart of the computer.
driver_groups_active() {
    local active group
    # Not its status: id fails for a group without a name, like the removed dialpad.
    active=$(systemd-run --user --pipe --quiet id -nG 2>/dev/null)
    active=${active:-$(id -nG)}
    for group in $(needed_groups); do
        [[ " $active " == *" $group "* ]] || return 1
    done
}

# For uninstall.sh: other programs may use the groups, so leaving them is up
# to the user.
explain_remaining_groups() {
    local joined group commands=()
    joined=$(id -nG "$USER")
    for group in "${DRIVER_GROUPS[@]}"; do
        [[ " $joined " != *" $group "* ]] || commands+=("  sudo gpasswd -d $USER $group")
    done
    [ "${#commands[@]}" -gt 0 ] || return 0
    echo "Your group memberships remain (with the group input every program you run can read all keyboards)."
    echo "If nothing else needs them, leave the groups with:"
    printf '%s\n' "${commands[@]}"
}

# session_environment <variable...>: Environment= lines for a user service.
# Only what the service manager does not know: a copy from the installation
# would win over the values of later logins (another Wayland display, a new
# Xauthority file).
session_environment() {
    local provided="" name
    session_has_target && provided=$(systemctl --user show-environment 2>/dev/null)
    for name in "$@"; do
        [ -n "${!name}" ] || continue
        if ! grep "^$name=." <<< "$provided" | grep -qv "=tty$"; then
            echo "Environment=\"$name=${!name}\""
        fi
    done
}

# source_version: the commit of this clone. Prints nothing without git or
# .git (an archive, which may lie inside somebody else's repository).
source_version() {
    [ -e .git ] && git describe --tags --always 2>/dev/null
}

is_gnome() {
    [[ "${XDG_CURRENT_DESKTOP,,}" == *gnome* ]] && command -v gnome-extensions >/dev/null 2>&1
}
