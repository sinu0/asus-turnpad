"""The dialpad_dev file in the config dir: whether the dial is on, and the settings from before config.json."""

import configparser
import logging
import os

from config.identity import SLUG
from driver.state import state

log = logging.getLogger(SLUG)

CONFIG_FILE_NAME = "dialpad_dev"
CONFIG_SECTION = "main"
CONFIG_ENABLED = "enabled"
CONFIG_SOCKET_ENABLED = "socket_enabled"
CONFIG_SOCKET_ENABLED_DEFAULT = True
CONFIG_ENABLED_DEFAULT = False
CONFIG_SLICES_MINIMUM_COUNT = "slices_minimum_count"
CONFIG_SLICES_MINIMUM_COUNT_DEFAULT = 4
CONFIG_DEFAULT_TRESHOLD = "default_treshold"
CONFIG_DEFAULT_TRESHOLD_DEFAULT = 90
CONFIG_DISABLE_DUE_INACTIVITY_TIME = "disable_due_inactivity_time"
CONFIG_DISABLE_DUE_INACTIVITY_TIME_DEFAULT = 120
CONFIG_ACTIVATION_TIME = "activation_time"
CONFIG_ACTIVATION_TIME_DEFAULT = True
CONFIG_SUPPRESS_APP_SPECIFICS_SHORTCUTS = "config_supress_app_specifics_shortcuts"
CONFIG_SUPPRESS_APP_SPECIFICS_SHORTCUTS_DEFAULT = False
CONFIG_TOP_RIGHT_ICON_COACTIVATOR_KEY = "top_right_icon_coactivator_key"
CONFIG_TOP_RIGHT_ICON_COACTIVATOR_KEY_DEFAULT = ""  # Empty means no co-activator required
CONFIG_SOCKET_SEND_PROGRESS_ABOVE_TRESHOLD = "socket_send_progress_above_treshold"
CONFIG_SOCKET_SEND_PROGRESS_ABOVE_TRESHOLD_DEFAULT = 120


def parse_value_from_config(value):
    if value == '0':
        return False
    elif value == '1':
        return True
    else:
        return value


def parse_value_to_config(value):
    if value == True:
        return '1'
    elif value == False:
        return '0'
    else:
        return str(value)


def file_version():
    """Tells one version of the file from the next; None without a file."""
    try:
        entry = os.stat(state.config_file_path)
    except OSError:
        return None
    return entry.st_ino, entry.st_mtime_ns, entry.st_size


def config_save():
    try:
        with open(state.config_file_path, 'w') as configFile:
            state.config.write(configFile)
            log.debug('Writting to config file: \"%s\"', configFile)
        state.config_file_seen = file_version()
    except Exception:
        log.error('Error during writting to config file: \"%s\"', state.config_file_path)
        pass


def config_set(key, value, no_save=False, already_has_lock=False):
    if not already_has_lock:
        #log.debug("config_set: config_lock.acquire will be called")
        state.config_lock.acquire()
        #log.debug("config_set: config_lock.acquire called succesfully")

    try:
        state.config.set(CONFIG_SECTION, key, parse_value_to_config(value))
        log.info('Setting up for config file key: \"%s\" with value: \"%s\"', key, value)

        if not no_save:
            config_save()
    finally:
        if not already_has_lock:
            state.config_lock.release()

    return value


# methods for read & write from config file
def config_get(key, key_default):
    try:
        value = state.config.get(CONFIG_SECTION, key)
        parsed_value = parse_value_from_config(value)
        return parsed_value
    except Exception:
        state.config.set(CONFIG_SECTION, key, parse_value_to_config(key_default))
        return key_default


def config_number(key, key_default, number=float):
    """A setting that somebody may have edited by hand."""
    value = config_get(key, key_default)
    try:
        return number(value)
    except (TypeError, ValueError):
        log.warning('%s in %s is not a number: "%s", using %s', key, state.config_file_path, value, number(key_default))
        return number(key_default)


def read_config_file():
    try:
        if not state.config.has_section(CONFIG_SECTION):
            state.config.add_section(CONFIG_SECTION)

        state.config_file_seen = file_version()
        state.config.read(state.config_file_path)
    except (configparser.Error, OSError, UnicodeDecodeError) as error:
        log.warning("Cannot read %s: %s", state.config_file_path, error)


def config_dir_event(_name):
    """A file in the config dir was written or moved in (config watcher thread): is
    there a dialpad_dev the driver has not seen? Its own saves and the other files
    of the directory change nothing. The lock lets a save finish first."""
    with state.config_lock:
        return file_version() != state.config_file_seen
