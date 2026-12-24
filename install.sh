#!/usr/bin/env bash

# Works from any directory: the files it needs lie next to it.
cd "$(dirname "$(realpath "${BASH_SOURCE[0]}")")" || exit 1

source non_sudo_check.sh

source install_common.sh "$@"

source install_paths.sh

source install_packages.sh

source install_migrate.sh

source install_security_check.sh

# A distribution package (packaging/arch, deb, rpm) installs to /usr/share;
# two installs would start two drivers.
if [ -d /usr/share/asus-turnpad ]; then
    echo "Turnpad is installed as a package (/usr/share/asus-turnpad)."
    echo "Update it with your package manager, or remove it first:"
    echo "  Arch: sudo pacman -R asus-turnpad-git (or asus-turnpad)"
    echo "  Debian, Ubuntu: sudo apt remove asus-turnpad"
    echo "  Fedora: sudo dnf remove asus-turnpad"
    exit 1
fi

echo

START_TIME=${EPOCHREALTIME::-7}

migrate_legacy_logs

sudo mkdir -p "$LOGS_DIR_PATH"

# log output from every installing attempt aswell
LOGS_INSTALL_LOG_FILE_NAME=install-"$(date +"%d-%m-%Y-%H-%M-%S")".log
LOGS_INSTALL_LOG_FILE_PATH="$LOGS_DIR_PATH/$LOGS_INSTALL_LOG_FILE_NAME"

# The installer's exit status, not the one of tee below.
set -o pipefail


{
    # Distribution packages only (install_packages.sh): no Python
    # environment, no pip, no compiler.
    detect_package_manager
    # Package lists that are missing or old name packages apt cannot find; a
    # broken third-party repository must not stop the installer.
    [ "$PACKAGE_MANAGER" != "apt" ] || sudo apt-get update || true

    REQUIRED_PACKAGES=$(packages required)
    OPTIONAL_PACKAGES=$(packages optional)
    if [ "$XDG_SESSION_TYPE" == "x11" ]; then
        REQUIRED_PACKAGES="$REQUIRED_PACKAGES $(packages x11)"
        OPTIONAL_PACKAGES="$OPTIONAL_PACKAGES $(packages x11libs)"
    fi
    if [ "$XDG_SESSION_TYPE" == "wayland" ]; then
        OPTIONAL_PACKAGES="$OPTIONAL_PACKAGES $(packages wayland)"
    fi
    # pyusb for the screen of a SpacePilot Pro (install_screen.sh)
    OPTIONAL_PACKAGES="$OPTIONAL_PACKAGES $(packages screen)"
    if [[ "$DESKTOP_SESSION" == plasma* ]]; then
        REQUIRED_PACKAGES="$REQUIRED_PACKAGES $(packages plasma)"
    fi

    PACKAGES_FAILED=0
    MISSING_PACKAGES=""
    # shellcheck disable=SC2086 # lists of package names
    if [ -z "$PACKAGE_MANAGER" ]; then
        echo "WARNING: Not detected package manager. Driver may not work properly because required packages have not been installed. Please create an issue (https://github.com/sinu0/asus-turnpad/issues)."
        # Before anything changes, the user's groups included.
        "$PYTHON" -c "import libevdev, gi, cairo" || PACKAGES_FAILED=1
    elif [ "$PACKAGE_MANAGER" == "rpm-ostree" ]; then
        # Layered packages only work after a reboot, so everything goes in
        # one layer, the journal library of install_service.sh included.
        install_packages $REQUIRED_PACKAGES $OPTIONAL_PACKAGES $(packages systemd)
        if [ -n "$MISSING_PACKAGES" ]; then
            sudo rpm-ostree install --allow-inactive $MISSING_PACKAGES || PACKAGES_FAILED=1
        fi
    else
        install_packages $REQUIRED_PACKAGES || PACKAGES_FAILED=1
        install_optional $OPTIONAL_PACKAGES
    fi

    if [[ $PACKAGES_FAILED != 0 ]]; then
        echo "Error: Something went wrong during installing packages"

        if [[ "$PACKAGE_MANAGER" == "rpm-ostree" ]]; then
            echo
            echo "Common issue:"
            echo "  - Not enough disk space (run: sudo rpm-ostree cleanup -b && sudo ostree admin cleanup)"
            echo
        fi

        if ! ask "Do you want to continue anyway?" n; then
            exit 1
        fi
    elif [[ "$PACKAGE_MANAGER" == "rpm-ostree" && -n "$MISSING_PACKAGES" ]]; then
        echo
        echo "You must reboot before continuing the installation. After reboot run this script again."
        echo
        if ask "Do you want to reboot now?" n; then
            sudo /sbin/reboot
        fi
        exit 0
    fi

    # https://github.com/asus-linux-drivers/asus-numberpad-driver/pull/255
    if [[ "$DESKTOP_SESSION" == plasma* ]] && \
   ! command -v qdbus >/dev/null 2>&1 && \
   ! command -v qdbus6 >/dev/null 2>&1; then
        echo
        echo "WARNING: You are using Plasma desktop environment and qdbus is not available after installation. Manual intervention is required for the driver to function properly." >&2
    fi

    echo

    source install_user_groups.sh

    echo

    # It asks whether the light came on, so somebody has to be there.
    if [ "$INTERACTIVE" = "1" ] && [ "$INSTALL_IN_CONTAINER" != "1" ]; then
        source install_device_check.sh
        echo
    fi

    # do not install __pycache__
    if [[ -d layouts/__pycache__ ]]; then
        sudo rm -rf layouts/__pycache__
    fi

    # Settings and driver state of an install from before the rename.
    migrate_legacy_config
    # The program now runs with the system Python.
    remove_legacy_venv

    sudo mkdir -p "$INSTALL_DIR_PATH/layouts" "$INSTALL_DIR_PATH/config" "$INSTALL_DIR_PATH/config_app" "$INSTALL_DIR_PATH/desktop" "$INSTALL_DIR_PATH/driver" "$INSTALL_DIR_PATH/overlay" "$INSTALL_DIR_PATH/screen" "$INSTALL_DIR_PATH/integrations/blender/turnpad" "$INSTALL_DIR_PATH/gnome/extension"
    # Every module next to the driver; install_user_interface.sh copies the
    # legacy window. packaging/install-files.sh does the same for the packages.
    for module in *.py; do
        [[ $module == dialpad_ui.py ]] || sudo install -m 644 "$module" "$INSTALL_DIR_PATH"
    done
    sudo chmod 755 "$INSTALL_DIR_PATH/dialpad.py" "$INSTALL_DIR_PATH/turnpad_command.py"
    sudo mkdir -p "$(dirname "$COMMAND_PATH")"
    sudo ln -sfn "$INSTALL_DIR_PATH/turnpad_command.py" "$COMMAND_PATH"
    sudo install -m 644 laptop_touchpad_dialpad_layouts.csv "$INSTALL_DIR_PATH"
    # The installed commit, for problem reports; not the one of an earlier install.
    sudo rm -f "$INSTALL_DIR_PATH/VERSION"
    SOURCE_VERSION=$(source_version)
    if [ -n "$SOURCE_VERSION" ]; then
        echo "$SOURCE_VERSION" | sudo tee "$INSTALL_DIR_PATH/VERSION" >/dev/null
        sudo chmod 644 "$INSTALL_DIR_PATH/VERSION"
    fi
    sudo install -t "$INSTALL_DIR_PATH/layouts" layouts/*.py
    sudo install -m 644 -t "$INSTALL_DIR_PATH/config" config/*.py
    sudo install -m 644 -t "$INSTALL_DIR_PATH/desktop" desktop/*.py
    sudo install -m 644 -t "$INSTALL_DIR_PATH/driver" driver/*.py
    sudo install -m 644 -t "$INSTALL_DIR_PATH/overlay" overlay/*.py
    sudo install -m 644 -t "$INSTALL_DIR_PATH/screen" screen/*.py
    # The Blender add-on (the settings app builds its zip from here).
    sudo install -m 644 -t "$INSTALL_DIR_PATH/integrations/blender/turnpad" integrations/blender/turnpad/*.py integrations/blender/turnpad/*.toml integrations/blender/turnpad/LICENSE
    sudo install -m 644 config_app/*.py config_app/icon.svg config_app/style.css "config_app/$APP_ID.desktop" "$INSTALL_DIR_PATH/config_app/"
    sudo chmod 755 "$INSTALL_DIR_PATH/config_app/main.py"
    sudo install -m 644 gnome/extension/extension.js gnome/extension/dial.js gnome/extension/dial_spec.json gnome/extension/layers.js gnome/extension/skins.json gnome/extension/metadata.json gnome/extension/stylesheet.css "$INSTALL_DIR_PATH/gnome/extension/"

    mkdir -p "$(dirname "$LAUNCHER_PATH")" "$(dirname "$ICON_PATH")"
    sed "s|@INSTALL_DIR@|$INSTALL_DIR_PATH|g" "config_app/$APP_ID.desktop" > "$LAUNCHER_PATH"
    install -m 644 config_app/icon.svg "$ICON_PATH"

    if [[ -f "$CONFIG_FILE_PATH" ]]; then
        if ask "In system remains config file from previous installation. Do you want replace that config with default config?" n; then
            # default will be autocreated, that is why is removed
            rm -f "$CONFIG_FILE_PATH"
            if [[ $? != 0 ]]; then
                echo "$CONFIG_FILE_PATH cannot be removed correctly..."
                exit 1
            fi
        fi
    else
        echo "Default config will be autocreated during the first run and available for futher modifications here:"
        echo "$CONFIG_FILE_PATH"
    fi

    echo

    if ! "$PYTHON" -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)"; then
        echo "Turnpad needs Python 3.10 or newer as $PYTHON (found: $("$PYTHON" --version 2>&1))."
        exit 1
    fi

    # The libraries come from the distribution packages installed above.
    if ! "$PYTHON" -c "import libevdev, gi, cairo"; then
        echo
        echo "Error: $PYTHON cannot import the libraries from the distribution packages (see above)."
        echo "Please create an issue with this log: https://github.com/sinu0/asus-turnpad/issues"
        exit 1
    fi

    # The program directory is read-only for the user, so compile it once.
    sudo "$PYTHON" -m compileall -q "$INSTALL_DIR_PATH"

    echo

    # An update keeps the layout, which the user may have chosen and calibrated.
    if [ -z "$LAYOUT_NAME" ] && [ "$INTERACTIVE" != "1" ]; then
        LAYOUT_NAME=$(installed_layout)
        [ -n "$LAYOUT_NAME" ] && echo "Keeping the installed layout: $LAYOUT_NAME"
    fi

    if [ -z "$LAYOUT_NAME" ]; then

      source install_layout_auto_suggestion.sh

      echo

      if [ -z "$LAYOUT_NAME" ] && [ "$INTERACTIVE" != "1" ]; then
        LAYOUT_NAME="auto"
        echo "No known layout for this laptop; the driver starts with its default one."
        echo "Run Calibration -> Guided calibration in the Turnpad app after installing."
      fi

      if [ -z "$LAYOUT_NAME" ]; then

        source install_layout_select.sh

        echo
      fi
    fi

    source install_coactivator_select.sh

    echo

    source install_user_interface.sh

    echo

    # The old services, extension and files go just before the new ones start.
    remove_legacy_install

    echo

    source install_service.sh

    echo

    source install_overlay.sh

    echo

    source install_screen.sh

    echo

    # The settings app needs Libadwaita 1.5 (GNOME 46, Ubuntu 24.04, Debian 13).
    if ! "$PYTHON" -c 'import gi, sys; gi.require_version("Adw", "1"); from gi.repository import Adw; sys.exit(0 if (Adw.get_major_version(), Adw.get_minor_version()) >= (1, 5) else 1)' 2>/dev/null; then
        echo "WARNING: the Turnpad settings app needs Libadwaita 1.5 or newer (GNOME 46 or newer); it will not start on this system."
        echo "The driver works; its settings are then kept in $CONFIG_FILE_DIR_PATH/config.json."
        echo
    fi

    echo "Installation finished successfully"
    echo
    echo "Next steps:"
    if driver_groups_active; then
        echo "  1. On GNOME, log out and back in: a new version of the extension loads at login."
    else
        echo "  1. Restart the computer: the driver gets its new groups only then."
    fi
    echo "  2. Open \"Turnpad\" from the applications menu: it looks at your hardware and suggests the mode."
    echo "  3. On a laptop with a DialPad, hold the illuminated corner of the touchpad to switch it on;"
    echo "     if the laptop is not listed, run Calibration -> Guided calibration."

    echo

    if [ "$INTERACTIVE" = "1" ] && ask "Reboot now?" n; then
        sudo /sbin/reboot
    fi

    echo

    exit 0
} 2>&1 | sudo tee "$LOGS_INSTALL_LOG_FILE_PATH"
