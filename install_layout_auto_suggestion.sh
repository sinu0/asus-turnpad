#!/usr/bin/env bash

source non_sudo_check.sh

LAPTOP_NAME_FULL=$(cat /sys/devices/virtual/dmi/id/product_name)
DEVICE_ID=$(cat /proc/bus/input/devices | grep ".*Touchpad\"$" | sort | cut -f 3 -d" " | cut -f 2 -d ":" | head -1)

# laptop_touchpad_dialpad_layouts.csv by product name, then by touchpad id
# (layout_detect.py, the same lookup the driver does for the layout "auto")
SUGGESTED_LAYOUT=$(python3 layout_detect.py)

if [ -z "$SUGGESTED_LAYOUT" ]; then
    echo
    echo "Could not automatically detect DialPad layout for your laptop."
fi

for OPTION in layouts/*.py; do
    if [ "$OPTION" = "layouts/$SUGGESTED_LAYOUT.py" ]; then
        echo
        echo "DialPad layout"
        echo
        if ask "The recommended DialPad layout for this laptop ($LAPTOP_NAME_FULL) is $SUGGESTED_LAYOUT. Use it?" y; then

            echo

            LAYOUT_NAME=$SUGGESTED_LAYOUT

            SPECIFIC_BRIGHTNESS_VALUES="$LAYOUT_NAME-$DEVICE_ID"
            if [ -f "layouts/$SPECIFIC_BRIGHTNESS_VALUES.py" ];
            then
                LAYOUT_NAME=$SPECIFIC_BRIGHTNESS_VALUES
                echo "Selected key layout specified by touchpad ID: $DEVICE_ID"
            fi

            echo "Selected key layout: $LAYOUT_NAME"
        fi
    fi
done
