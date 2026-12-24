#!/usr/bin/env bash

# Shared by the install scripts. The installer runs unattended unless it is
# started with --interactive (or INTERACTIVE=1); every question then takes
# its default answer.

# INSTALL_IN_CONTAINER=1 installs everything that does not need the laptop
# itself, for the distribution tests in CI (tests/install_in_container.sh):
# no touchpad check, no kernel modules, services placed but not started.
INSTALL_IN_CONTAINER=${INSTALL_IN_CONTAINER:-0}

if [ -z "$INTERACTIVE" ]; then
    INTERACTIVE=0
    for ARG in "$@"; do
        case "$ARG" in
            -i|--interactive) INTERACTIVE=1 ;;
        esac
    done
fi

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
