#!/usr/bin/env bash

# Works from any directory: the files it needs lie next to it.
cd "$(dirname "$(realpath "${BASH_SOURCE[0]}")")" || exit 1

source non_sudo_check.sh

source install_common.sh "$@"

source install_paths.sh

source install_packages.sh

if [ -z "$LAYOUT_NAME" ]; then
    LAYOUT_NAME=$(installed_layout)
    # "auto": the driver picks the layout of this laptop (layout_detect.py).
    LAYOUT_NAME=${LAYOUT_NAME:-auto}
fi
if [ -z "$USER_INTERFACE" ]; then
    USER_INTERFACE=1
fi

# install_unit <template> <installed name>: fills in the paths and what the
# session does not provide itself, and places the user service.
install_unit() {
    local template=$1
    local name=$2
    local display_variables=(DISPLAY WAYLAND_DISPLAY)
    [ "$XDG_SESSION_TYPE" == "x11" ] && display_variables=(DISPLAY XAUTHORITY)
    # default.target covers sessions without graphical-session.target.
    local wanted_by="default.target graphical-session.target"
    session_has_target && wanted_by="graphical-session.target"
    # shellcheck disable=SC2016 # envsubst takes the names, not the values
    PYTHON=$PYTHON INSTALL_DIR_PATH=$INSTALL_DIR_PATH LAYOUT_NAME=$LAYOUT_NAME CONFIG_FILE_DIR_PATH="$CONFIG_FILE_DIR_PATH/" \
    SESSION_ENV_LINES=$(session_environment "${display_variables[@]}" XDG_SESSION_TYPE) LOG_ENV_LINE=$LOG_ENV_LINE WANTED_BY=$wanted_by \
        envsubst '$PYTHON $INSTALL_DIR_PATH $LAYOUT_NAME $CONFIG_FILE_DIR_PATH $SESSION_ENV_LINES $LOG_ENV_LINE $WANTED_BY' \
        < "$template" > "$SERVICE_INSTALL_DIR_PATH/$name"
}

# start_unit <name>: enables the service and (re)starts it now.
start_unit() {
    local name=$1
    if [ "$INSTALL_IN_CONTAINER" = "1" ]; then
        echo "Container install: $name placed, not started"
        return
    fi
    systemctl --user daemon-reload || { echo "Something went wrong when reloading the systemd user manager"; exit 1; }
    # reenable: drops the links of an earlier unit with other targets.
    systemctl --user reenable "$name" || { echo "Something went wrong when enabling $name"; exit 1; }
    if [ "$name" == "$DRIVER_SERVICE" ] && ! driver_groups_active; then
        echo "$name enabled; it starts after you restart the computer, which gives it the new groups"
        return
    fi
    systemctl --user restart "$name" || { echo "Something went wrong when starting $name"; exit 1; }
    echo "$name enabled and started"
}

echo "Systemctl service(s)"
echo

if ask "Do you want install systemctl service(s)?" y; then

    # python-systemd sends the driver's log to the journal (optional; the
    # service then logs nothing).
    detect_package_manager
    install_optional $(packages systemd)

    SERVICE=1

    echo
    echo "LAYOUT_NAME: $LAYOUT_NAME"
    echo "CONFIG_FILE_DIR_PATH: $CONFIG_FILE_DIR_PATH"
    echo
    echo "env var DISPLAY: $DISPLAY"
    echo "env var WAYLAND_DISPLAY: $WAYLAND_DISPLAY"
    echo "env var XAUTHORITY: $XAUTHORITY"
    echo "env var XDG_SESSION_TYPE: $XDG_SESSION_TYPE"

    # with no gdm is env var XDG_SESSION_TYPE tty - https://github.com/asus-linux-drivers/asus-numberpad-driver/issues/185
    if [ "$XDG_SESSION_TYPE" == "tty" ] || [ "$XDG_SESSION_TYPE" == "" ]; then
        echo
        echo "Env var XDG_SESSION_TYPE is: \"$XDG_SESSION_TYPE\""
        echo
        echo "Please, select your display manager:"
        echo
        PS3="Please enter your choice "
        OPTIONS=("x11" "wayland" "Quit")
        select SELECTED_OPT in "${OPTIONS[@]}"; do
            if [ "$SELECTED_OPT" = "Quit" ]; then
                exit 0
            fi
            if [ -n "$SELECTED_OPT" ]; then
                XDG_SESSION_TYPE=$SELECTED_OPT
                echo
                echo "(SET UP FOR DRIVER ONLY) env var XDG_SESSION_TYPE: $XDG_SESSION_TYPE"
                echo
                break
            fi
            echo "invalid option $REPLY"
        done
    fi

    echo

    if [ -n "$LOG" ]; then
        LOG_ENV_LINE="Environment=\"LOG=$LOG\""
    else
        LOG_ENV_LINE=""
    fi

    # Plasma brings its own session environment and session target.
    SESSION_KIND=$XDG_SESSION_TYPE
    if [ "$XDG_SESSION_TYPE" == "wayland" ] && \
       { [[ ":$XDG_CURRENT_DESKTOP:" == *:KDE:* ]] || [[ "$DESKTOP_SESSION" == plasma* ]]; }; then
        SESSION_KIND=plasma-wayland
    fi
    if [ "$XDG_SESSION_TYPE" != "x11" ]; then
        echo "Unfortunatelly you will not be able use feature: Disabling Touchpad (e.g. Fn+special key) disables DialPad aswell, at this moment is supported only X11"
    fi

    mkdir -p "$SERVICE_INSTALL_DIR_PATH"
    install_unit "$SLUG.$SESSION_KIND.service" "$DRIVER_SERVICE" || { echo "Something went wrong when placing $DRIVER_SERVICE"; exit 1; }
    echo "$DRIVER_SERVICE placed"
    start_unit "$DRIVER_SERVICE"

    # The legacy window is for X11; Wayland desktops get their dial from
    # install_overlay.sh.
    if [ "$USER_INTERFACE" -eq 1 ] && [ "$SESSION_KIND" == "x11" ]; then
        echo
        install_unit "$SLUG-ui.x11.service" "$UI_SERVICE" || { echo "Something went wrong when placing $UI_SERVICE"; exit 1; }
        echo "$UI_SERVICE placed"
        start_unit "$UI_SERVICE"
    fi
fi
