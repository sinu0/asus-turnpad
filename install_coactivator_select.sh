#!/usr/bin/env bash

source non_sudo_check.sh

source install_paths.sh

echo
echo "Co-activator key for DialPad activation"
echo
echo "A co-activator key requires you to hold a modifier key while touching"
echo "the top right icon to activate the DialPad. This helps"
echo "prevent accidental activation during touchpad use."
echo
echo "Select co-activator key:"
echo

if [ -z "$COACTIVATOR_KEY" ] && [ "$INTERACTIVE" != "1" ]; then
    # Can be changed later in the settings app (Behaviour -> Activation).
    echo "Not asked: a key chosen earlier stays, otherwise there is none."
elif [ -z "$COACTIVATOR_KEY" ]; then
    PS3="Please enter your choice: "
    OPTIONS=("None" "Shift" "Control" "Alt" "Quit")
    select SELECTED_OPT in "${OPTIONS[@]}"; do
        case "$SELECTED_OPT" in
            "Quit")
                exit 0
                ;;
            "None"|"Shift"|"Control"|"Alt")
                COACTIVATOR_KEY="$SELECTED_OPT"
                break
                ;;
            *)
                echo "Invalid option $REPLY"
                ;;
        esac
    done
fi

if [ -n "$COACTIVATOR_KEY" ]; then
    echo
    echo "Selected co-activator key: $COACTIVATOR_KEY"
fi

if [ "$COACTIVATOR_KEY" == "None" ]; then

    # Clears the key of an earlier installation.
    if [ -f "$CONFIG_FILE_PATH" ]; then
        sed -i "s/top_right_icon_coactivator_key.*/top_right_icon_coactivator_key =/" "$CONFIG_FILE_PATH"
    fi

elif [ -n "$COACTIVATOR_KEY" ]; then

    echo "Applying co-activator key ($COACTIVATOR_KEY) to config file..."

    if [ ! -f "$CONFIG_FILE_PATH" ]; then
        echo "[main]" | tee "$CONFIG_FILE_PATH" > /dev/null
    fi

    # check if the setting already exists
    if grep -q "top_right_icon_coactivator_key" "$CONFIG_FILE_PATH"; then
        sed -i "s/top_right_icon_coactivator_key.*/top_right_icon_coactivator_key = $COACTIVATOR_KEY/" "$CONFIG_FILE_PATH"
    else
        # add new setting under [main] section
        sed -i "/\[main\]/a top_right_icon_coactivator_key = $COACTIVATOR_KEY" "$CONFIG_FILE_PATH"
    fi
fi
