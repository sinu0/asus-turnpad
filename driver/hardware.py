"""The touchpad and its DialPad: finding them, the light, the pointer, an emulated dial."""

import fcntl
import glob
import logging
import os
import re
import shutil
import subprocess
import sys
from time import sleep

from libevdev import Device, EV_ABS

import layout_detect
import physical_dial
from backlight import commands_for_level
from config.identity import SLUG
from desktop import kwin_script
from dial_gesture import emulated_dial
from driver import worker
from driver.state import state

# Only a fallback when i2ctransfer (i2c-tools) fails.
try:
    from periphery import I2C
except ImportError:
    I2C = None

log = logging.getLogger(SLUG)

# There while the driver has the touchpad switched off, so the next start can switch
# it on after a kill. Not in the config dir: every write there reloads the settings.
TOUCHPAD_OFF_FILE = (
    os.path.join(os.environ["XDG_RUNTIME_DIR"], SLUG + "-touchpad-off.json") if os.environ.get("XDG_RUNTIME_DIR") else ""
)
QDBUS = shutil.which("qdbus") or shutil.which("qdbus6") or shutil.which("qdbus-qt6")
gsettings_max_failure_count = 1
qdbus_max_failure_count = 1
xinput_max_failure_count = 1
synclient_status_max_failure_count = 1


def choose_modes():
    """Which input is the dial. Read once: the settings app restarts the driver
    when it changes. Returns whether the SpaceMouse may be the only one, which
    find_touchpad() decides."""

    # Mouse dial (config.json "mouse") for computers without a touchpad: a mouse
    # key switches the dial, the wheel turns it, the middle button is the centre.
    # No touchpad, no DialPad hardware.
    state.mouse_mode = bool(state.gui_config is not None and state.gui_config.mouse.enabled)
    # The physical ASUS Dial (StudioBook knob) is the dial instead of the
    # touchpad, which has no DialPad there: nothing is sent to it then. A mode
    # chosen in the settings (emulation, mouse) wins over the knob.
    state.physical_dial_path = None
    if not state.mouse_mode and not (state.gui_config is not None and state.gui_config.emulation.enabled):
        state.physical_dial_path = physical_dial.find_hidraw()
        # dial-debug: every hidraw node and input device, to see how the knob shows up
        for node, hid_name, hid_id in physical_dial.hidraw_nodes():
            log.info("dial-debug: hidraw %s name=%r id=%s", node, hid_name, hid_id)
        with open('/proc/bus/input/devices', 'r') as f:
            for line in f:
                if line.startswith("N: Name=") and ("ASUS2020" in line or "0B05:0220" in line.upper()):
                    log.info("dial-debug: input device of the knob: %s", line.strip())
        if state.physical_dial_path:
            log.info("Physical ASUS Dial found at %s: the knob is the dial, the touchpad stays a touchpad", state.physical_dial_path)
        else:
            log.info("dial-debug: no physical ASUS Dial (%s on a StudioBook) found", physical_dial.HID_NAME)
    # SpaceMouse mode (config.json "spacemouse"): a 3Dconnexion SpaceMouse through
    # spacenavd. It works alone (no touchpad) or together with the mouse dial; with
    # a touchpad mode (a DialPad found, or the emulation) it is not supported yet.
    state.spacemouse_wanted = bool(state.gui_config is not None and state.gui_config.spacemouse.enabled)
    spacemouse_alone = state.spacemouse_wanted and not state.mouse_mode and not (state.gui_config.emulation.enabled) and not state.physical_dial_path
    state.touchpad_free = state.mouse_mode
    state.spacemouse_mode = state.spacemouse_wanted and state.mouse_mode
    # DialPad emulation (config.json "emulation") for touchpads without a DialPad:
    # any touchpad, no commands to its hardware (no light, nothing to unlock), the
    # whole touchpad is the dial while it is on. The mouse dial replaces it when
    # both are set.
    state.emulation = bool(state.gui_config is not None and state.gui_config.emulation.enabled) and not state.mouse_mode
    if state.mouse_mode:
        log.info("Mouse dial: the wheel turns the dial, the middle button is its centre")
        if state.gui_config.emulation.enabled:
            log.warning("Mouse dial and DialPad emulation are both on; the mouse dial wins")
    elif state.emulation:
        log.info("DialPad emulation: the whole touchpad is the dial while it is on")
    if state.spacemouse_wanted and not state.mouse_mode and state.gui_config.emulation.enabled:
        log.warning("SpaceMouse mode is not supported together with Touchpad mode yet; ignoring it")
    return spacemouse_alone


def find_touchpad(spacemouse_alone):
    """The touchpad of the dial from the devices file; ends the driver when it needs one and there is none."""
    # Without a touchpad to find, SpaceMouse mode is decided after the search below.
    touchpad_optional = state.mouse_mode or spacemouse_alone or bool(state.physical_dial_path)

    try_times = 5
    try_sleep = 0.1

    # Look into the devices file #
    while try_times > 0:

        touchpad_detected = 0

        with open('/proc/bus/input/devices', 'r') as f:
            lines = f.readlines()
            for line in lines:
                # Look for the touchpad #

                # https://github.com/mohamed-badaoui/asus-touchpad-numpad-driver/issues/87
                # https://github.com/asus-linux-drivers/asus-numberpad-driver/issues/95
                # https://github.com/asus-linux-drivers/asus-numberpad-driver/issues/110
                # https://github.com/asus-linux-drivers/asus-numberpad-driver/issues/161
                # https://github.com/asus-linux-drivers/asus-numberpad-driver/issues/198
                # https://github.com/asus-linux-drivers/asus-stylus-driver/issues/17
                if state.mouse_mode:
                    pass
                elif touchpad_detected == 0 and state.emulation and line.startswith("N: Name=") and layout_detect.is_touchpad(line) and "DialPad" not in line:
                    touchpad_detected = 1
                    log.info('Detecting touchpad for the emulated dial from string: \"%s\"', line.strip())
                    state.touchpad_name = line.split("\"")[1]
                elif (touchpad_detected == 0 and not state.emulation and ("Name=\"ASUE" in line or "Name=\"ELAN" in line or "Name=\"ASUP" in line or "Name=\"ASUF" in line or "Name=\"ASCE" in line or "Name=\"ASCF" in line or "Name=\"ASCP" in line) and "Touchpad" in line and not "9009" in line and not "9008" in line):
                    touchpad_detected = 1
                    log.info('Detecting touchpad from string: \"%s\"', line.strip())
                    state.touchpad_name = line.split("\"")[1]

                    # https://github.com/asus-linux-drivers/asus-numberpad-driver/issues/161
                    if ("ASUF1416" in line or "ASUF1205" in line or "ASUF1204" in line):
                      state.device_addr = 0x38
                    else:
                      state.device_addr = 0x15

                if touchpad_detected == 1:
                    if "S: " in line:
                        # search device id
                        state.device_id = re.sub(r".*i2c-(\d+)/.*$", r'\1', line).replace("\n", "")
                        log.info('Set touchpad device id %s from %s', state.device_id, line.strip())
                        hid_device = "/sys" + line.split("=", 1)[1].strip().split("/input/")[0]
                        hidraw_nodes = sorted(glob.glob(f"{hid_device}/hidraw/hidraw*"))
                        state.hidraw_path = f"/dev/{os.path.basename(hidraw_nodes[0])}" if hidraw_nodes else None

                    if "H: " in line:
                        state.touchpad = line.split("event")[1]
                        state.touchpad = state.touchpad.split(" ")[0]
                        touchpad_detected = 2
                        log.info('Set touchpad id %s from %s', state.touchpad, line.strip())


        # The mouse dial needs no touchpad (the mouse is looked for later, and
        # again whenever it is gone).
        if touchpad_detected != 2 and not touchpad_optional:
            try_times -= 1
            if try_times == 0:
                with open('/proc/bus/input/devices', 'r') as f:
                    lines = f.readlines()
                    for line in lines:
                        log.error(line)
                log.error("Can't find touchpad (code: %s)", touchpad_detected)
                if not state.emulation:
                    log.error("No touchpad with a DialPad found; other touchpads need Driver > Touchpad mode in the settings app")
                sys.exit(1)
        else:
            break

        sleep(try_sleep)

    # SpaceMouse mode alone runs when there is no DialPad touchpad; with one the
    # touchpad mode wins.
    if spacemouse_alone:
        if touchpad_detected == 2:
            log.warning("SpaceMouse mode is not supported together with DialPad mode yet (a DialPad touchpad was found); ignoring it")
        else:
            state.touchpad_free = True
            state.spacemouse_mode = True
            log.info("SpaceMouse mode: no touchpad needed")
    elif state.physical_dial_path and touchpad_detected != 2:
        state.touchpad_free = True
        log.info("No touchpad recognised; the ASUS Dial works without one")


def open_touchpad_bus():
    """How commands reach the DialPad: its hidraw node, else the I2C bus."""
    # The emulation, the mouse dial, the SpaceMouse and the knob send nothing to the touchpad: no hidraw, no I2C bus.
    if state.emulation or state.touchpad_free or state.physical_dial_path:
        state.hidraw_path = None
    else:
        # Is the hidraw node of the touchpad usable? (preferred, I2C is a fallback)
        if state.hidraw_path:
            try:
                with open(state.hidraw_path, "rb+", buffering=0):
                    pass
                log.info("DialPad backlight will be switched via %s", state.hidraw_path)
            except Exception as e:
                log.info("Can not open %s: %s, I2C will be used", state.hidraw_path, e)
                state.hidraw_path = None

        # Open a handle to "/dev/i2c-x", representing the I2C bus
        path = f"/dev/i2c-{state.device_id}"
        try:
            # Prefer python-periphery if it works
            i2c = I2C(path)
            i2c.close()
            log.debug("Successfully opened I2C bus via python-periphery at %s", path)
        except Exception as e:
            log.debug("periphery.I2C failed to open %s: %s, trying raw open()", path, e)
            try:
                # Fallback: try to open the device file directly
                with open(path, "rb+", buffering=0):
                    pass
                log.debug("Successfully opened I2C bus via raw open() at %s", path)
            except Exception as e2:
                if state.hidraw_path:
                    log.debug("Can not open the I2C bus connection (id: %s): %s, only hidraw will be used", state.device_id, e2)
                else:
                    log.error(
                        "Can not open the I2C bus connection (id: %s) at %s: %s",
                        state.device_id,
                        path,
                        e2,
                    )
                    sys.exit(1)


def open_touchpad():
    """Start monitoring the touchpad (the mouse dial has none: its device is opened by listen_input_sources())."""
    if state.touchpad_free:
        return

    path = '/dev/input/event' + str(state.touchpad)
    try:
        state.fd_t = open(path, 'rb')
    except PermissionError:
        log.error('No permission to read the touchpad %s: it needs the group input, which the driver gets with the next restart of the computer', path)
        raise
    os.set_blocking(state.fd_t.fileno(), False)
    state.d_t = Device(state.fd_t)

    # Get touchpad dimensions
    state.abs_x = state.d_t.absinfo[EV_ABS.ABS_X]
    state.abs_y = state.d_t.absinfo[EV_ABS.ABS_Y]
    state.min_x, state.max_x = state.abs_x.minimum, state.abs_x.maximum
    state.min_y, state.max_y = state.abs_y.minimum, state.abs_y.maximum
    log.info('Touchpad min-max: x %d-%d, y %d-%d', state.min_x, state.max_x, state.min_y, state.max_y)


def apply_emulated_geometry():
    """Ring, centre button and corner of the emulated dial, from the touchpad's size."""
    settings = state.gui_config.emulation if state.gui_config is not None else None
    state.emulation_corner = settings.corner if settings is not None else True
    dial = emulated_dial(
        state.min_x, state.max_x, state.min_y, state.max_y,
        settings.center_size if settings is not None else 30,
        state.abs_x.resolution or 0, state.abs_y.resolution or 0,
    )
    state.circle_diameter = dial["circle_diameter"]
    state.center_button_diameter = dial["center_button_diameter"]
    state.circle_center_x = dial["circle_center_x"]
    state.circle_center_y = dial["circle_center_y"]
    state.top_right_icon_width = dial["top_right_icon_width"]
    state.top_right_icon_height = dial["top_right_icon_height"]
    state.x_scale = dial["x_scale"]
    log.info("Emulated dial: %s, corner activation %s", dial, "on" if state.emulation_corner else "off")


def send_value_to_touchpad_via_hidraw(value):
    if not state.hidraw_path:
        return False

    # The command sent via I2C below without the I2C-HID SET_REPORT header
    # (0x05 0x00 0x3d 0x03 0x06 0x00 0x07 0x00), which the kernel adds:
    # feature report with id 0x0d.
    data = bytearray([0x0d, 0x14, 0x03, int(value, 16), 0xad])

    # HIDIOCSFEATURE(len) = _IOC(_IOC_READ | _IOC_WRITE, 'H', 0x06, len)
    HIDIOCSFEATURE = 0xC0000000 | (len(data) << 16) | (ord('H') << 8) | 0x06

    try:
        with open(state.hidraw_path, "rb+", buffering=0) as f:
            fcntl.ioctl(f, HIDIOCSFEATURE, data)
        log.debug("Feature report sent via %s", state.hidraw_path)
        return True
    except Exception as e:
        log.info("hidraw (%s) failed: %s; using I2C from now on", state.hidraw_path, e)
        # Do not try again, missing permissions will not fix themselves.
        state.hidraw_path = None

    return False


def send_value_to_touchpad(value):
    # A touchpad without a DialPad (or none at all) gets no DialPad commands.
    if state.emulation or state.touchpad_free or state.physical_dial_path:
        return True
    if send_value_to_touchpad_via_hidraw(value):
        return True

    return send_value_to_touchpad_via_i2c(value)


def send_value_to_touchpad_via_i2c(value):
    data = [
        0x05, 0x00, 0x3d, 0x03, 0x06, 0x00, 0x07, 0x00,
        0x0d, 0x14, 0x03, int(value, 16), 0xad,
    ]

    path = f"/dev/i2c-{state.device_id}"

    # 1) i2ctransfer (from i2c-tools)
    try:
        hex_data = [f"0x{b:02x}" for b in data]
        cmd = [
            "i2ctransfer",
            "-f", "-y",
            str(state.device_id),
            f"w{len(data)}@0x{state.device_addr:x}",
        ] + hex_data

        log.debug("Trying I2C via i2ctransfer: %s", " ".join(cmd))
        subprocess.run(cmd, check=True, capture_output=True)
        log.debug("I2C transfer successful via i2ctransfer")
        return True
    except subprocess.CalledProcessError as e:
        stderr = e.stderr.decode().strip() if e.stderr else str(e)
        log.error("i2ctransfer failed: %s; falling back to python-periphery", stderr)
    except Exception as e:
        log.error("Error during i2ctransfer: %s; falling back to python-periphery", e)

    # 2) Fallback: python-periphery
    try:
        with I2C(path) as i2c:
            msg = I2C.Message(data)
            i2c.transfer(state.device_addr, [msg])
            log.debug("Sent I2C data via python-periphery on %s", path)
            return True
    except Exception as e:
        log.error("periphery.I2C transfer failed on %s: %s", path, e)

    return False


def backlight_level():
    settings = state.gui_config.backlight if state.gui_config is not None else None
    if settings is None or settings.follow_keyboard:
        if state.keyboard_backlight is not None:
            state.keyboard_backlight.refresh()
            level = state.keyboard_backlight.level()
            if level is not None:
                return level
        if settings is None:
            return None
    return settings.level


def apply_backlight():
    level = backlight_level()
    if state.dialpad and level is not None:
        for command in commands_for_level(level):
            send_value_to_touchpad(command)


def gsettingsGet(path, name):
    if state.gsettings_failure_count < gsettings_max_failure_count:
        try:
            cmd = ['gsettings', 'get', path, name]
            result = subprocess.check_output(cmd).rstrip()
            return result
        except Exception as e:
            log.debug(e, exc_info=True)
            state.gsettings_failure_count+=1
    else:
        log.debug('Gsettings failed more then: \"%s\" so is not try anymore', gsettings_max_failure_count)


def gsettingsSet(path, name, value):
    if state.gsettings_failure_count < gsettings_max_failure_count:
        try:
            sudo_user = os.environ.get('SUDO_USER')
            if sudo_user is not None:
                cmd = ['runuser', '-u', sudo_user, 'gsettings', 'set', path, name, str(value)]
            else:
                cmd = ['gsettings', 'set', path, name, str(value)]

            log.debug(cmd)
            ret = subprocess.call(cmd)
            if ret != 0:
                raise subprocess.CalledProcessError(ret, cmd)
            return True
        except Exception as e:
            log.debug(e, exc_info=True)
            state.gsettings_failure_count+=1
    else:
        log.debug('Gsettings failed more than: "%s" so is not trying anymore', gsettings_max_failure_count)
    return False


def gsettingsSetTouchpadSendEvents(value):
    return gsettingsSet('org.gnome.desktop.peripherals.touchpad', 'send-events', 'enabled' if value else 'disabled')


def qdbusSet(cmd):
    if state.qdbus_failure_count < qdbus_max_failure_count:
        try:
            sudo_user = os.environ.get('SUDO_USER')

            if sudo_user is not None:
                final_cmd = ['runuser', '-u', sudo_user] + cmd
            else:
                final_cmd = cmd

            log.debug(final_cmd)
            ret = subprocess.call(final_cmd)

            if ret != 0:
                raise subprocess.CalledProcessError(ret, final_cmd)
            return True

        except Exception as e:
            log.debug(e, exc_info=True)
            state.qdbus_failure_count+=1
    else:
        log.debug('Qdbus failed more then: \"%s\" so is not try anymore', qdbus_max_failure_count)
    return False


def qdbusSetTouchpadEnabled(value):
    cmd = [
        QDBUS,
        'org.kde.KWin',
        f'/org/kde/KWin/InputDevice/event{state.touchpad}',
        'org.freedesktop.DBus.Properties.Set',
        'org.kde.KWin.InputDevice',
        'enabled',
        str(bool(value)).lower()
    ]
    return qdbusSet(cmd)


def set_touchpad_prop_send_events(value):
    """Switch the touchpad off (0) or on (1) and remember that the driver did it."""
    with state.touchpad_events_lock:
        if not value:
            state.touchpad_switched_off = True
            state.touchpad_off_file.save({"off": True})
        _set_touchpad_prop_send_events(value)
        if value:
            state.touchpad_switched_off = False
            state.touchpad_off_file.clear()


def restore_touchpad_at_start():
    """Switch the touchpad on if a killed run left it off, but not if the user did."""
    if state.touchpad_off_file.load() is not None:
        log.info("The last run left the touchpad off, switching it on")
        set_touchpad_prop_send_events(1)


def _set_touchpad_prop_send_events(value):
    # 1. priority - gsettings (gnome) or qdbus (kde). On KDE gsettings succeeds
    # too, but KWin does not read it.
    if (
        not kwin_script.is_kde()
        and state.gsettings_failure_count < gsettings_max_failure_count
        and gsettingsSetTouchpadSendEvents(value)
    ):
        return
    if state.qdbus_failure_count < qdbus_max_failure_count and qdbusSetTouchpadEnabled(value):
        return

    # 2. priority - xinput
    if state.xinput_failure_count >= xinput_max_failure_count:
        log.debug('Setting libinput Send Events via xinput failed more than: "%s" times so is not trying anymore', xinput_max_failure_count)
    else:
        try:
            cmd = ["xinput", "enable" if value else "disable", state.touchpad_name]
            log.debug(cmd)
            ret = subprocess.call(cmd)
            if ret != 0:
                raise subprocess.CalledProcessError(ret, cmd)
            return
        except Exception:
            state.xinput_failure_count+=1
            log.debug('Setting libinput Send Events via xinput failed')

    # 3. priority - synclient
    if state.synclient_status_failure_count >= synclient_status_max_failure_count:
        log.debug('Setting libinput Send Events via synclient failed more than: "%s" times so is not trying anymore', synclient_status_max_failure_count)
        return
    try:
        cmd = ["synclient", "TouchpadOff=" + str(0 if value else 1)]
        log.debug(cmd)
        ret = subprocess.call(cmd)
        if ret != 0:
            raise subprocess.CalledProcessError(ret, cmd)
    except Exception:
        state.synclient_status_failure_count+=1


def set_emulated_dial_owns_touchpad(owns):
    """While the emulated dial is on, the whole touchpad is the dial.

    The grab keeps every touch from the compositor at once; libinput is
    also switched off, so when it gets the touchpad back it starts from the
    fingers really on it, not from the ones it saw before the grab.
    """
    try:
        if owns:
            state.d_t.grab()
        else:
            state.d_t.ungrab()
    except Exception:
        log.warning("Could not %s the touchpad", "grab" if owns else "release", exc_info=True)
    # gsettings, qdbus or xinput run as programs: not on the touch thread. Never
    # dropped: the touchpad would stay off.
    worker.enqueue_action(sync_emulated_send_events, required=True)


def sync_emulated_send_events():
    """Follow the dial as it is now: jobs of a full queue can run out of order."""
    with state.touchpad_events_lock:
        set_touchpad_prop_send_events(0 if state.dialpad else 1)
