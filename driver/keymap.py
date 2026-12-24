"""Characters and modifiers as keys of the keyboard layout in use, and the keys held on real keyboards."""

import logging
import mmap
import os
import select
import signal
import subprocess
import sys
from time import monotonic, sleep

from libevdev import Device, EV_KEY, device

import xkb
from config.identity import SLUG
from desktop import keyboard_layout, kwin_script
from keyboards import input_devices_text, keyboard_nodes
from driver import characters, virtual_device
from driver.state import state

# X11 libraries are only needed in X11 sessions (python-xlib, xcffib from the distribution).
X11_LIBS_AVAILABLE = False
try:
    import Xlib.display
    import Xlib.X
    import Xlib.XK
    import xcffib
    import xcffib.xkb
    X11_LIBS_AVAILABLE = True
except Exception:
    pass

PYWAYLAND_AVAILABLE = False
try:
    from pywayland.client import Display
    from pywayland.protocol.wayland import WlSeat
    PYWAYLAND_AVAILABLE = True
except Exception:
    pass

log = logging.getLogger(SLUG)

# A compositor without a keyboard never sends a keymap.
KEYMAP_WAIT_SECONDS = 10
# A keyboard can be plugged in, or connect over Bluetooth, at any time.
KEYBOARD_SEARCH_SECONDS = 2


def connect_display():
    """The X server, or the Wayland compositor's keyboard layout."""
    if state.xdg_session_type == "x11":
        if not X11_LIBS_AVAILABLE:
            log.error("X11 libraries are not available. Please install python-xlib and xcffib.")
            sys.exit(1)

        try:
            state.display_var = os.environ.get('DISPLAY')
            state.display = Xlib.display.Display(state.display_var)
            log.info("X11 detected and connected succesfully to the display {}".format(state.display_var))
            state.xkb_conn = xcffib.connect()
            xkb_ext = state.xkb_conn(xcffib.xkb.key)
            xkb_ext.UseExtension(
                xcffib.xkb.MAJOR_VERSION,
                xcffib.xkb.MINOR_VERSION
            ).reply()

            state.xkb_conn.get_setup()
            log.info("X11 detected and connected succesfully to the xcffib")
        except Exception as e:
            log.error(f"Failed to connect to X11 display: {e}")
            sys.exit(1)
    else:
        state.display_wayland_var = os.environ.get('WAYLAND_DISPLAY')
        # Without pywayland the keymap is compiled from the desktop's layout
        # settings (load_keymap_from_rule_names).
        if not PYWAYLAND_AVAILABLE:
            log.info("pywayland is not installed; the keyboard layout comes from the desktop settings")
        else:
            try:
                state.display_wayland = Display(state.display_wayland_var)
                state.display_wayland.connect()
                log.info("Wayland session detected and connected.")
            except Exception as e:
                state.display_wayland = None
                log.warning(f"Failed to connect to Wayland display: {e}; the keyboard layout comes from the desktop settings")


def mod_name_to_specific_keysym_name(mod_name):
    mod_to_specific_keysym_name = {
        'Control': 'Control_L',
        'Shift': 'Shift_L',
        'Lock': 'Caps_Lock',
        'Mod1': 'Alt_L',
        'Mod2': 'Num_Lock',
        'Mod3': 'Caps_Lock',
        'Mod4': 'Meta_L',
        'Mod5': 'Scroll_Lock',
        'NumLock': 'Num_Lock',
        'Alt': 'Alt_L',
        'LevelThree': 'ISO_Level3_Shift',
        'LAlt': 'Alt_L',
        'RAlt': 'Alt_R',
        'RControl': 'Control_R',
        'LControl': 'Control_L',
        'ScrollLock': 'Scroll_Lock',
        'LevelFive': 'ISO_Level5_Shift',
        'AltGr': 'Alt_R',
        'Meta': 'Meta_L',
        'Super': 'Meta_L',
        'Hyper': 'Hyper_L',
        'Ctrl': 'Control_L',
        'Win': 'Meta_L'
    }

    if state.display and X11_LIBS_AVAILABLE:

        mods_to_indexes_x11 = {
            "Shift": Xlib.X.ShiftMapIndex,
            "Lock": Xlib.X.LockMapIndex,
            "Control": Xlib.X.ControlMapIndex,
            "Alt": Xlib.X.Mod1MapIndex,
            "Mod1": Xlib.X.Mod1MapIndex,
            "Mod2": Xlib.X.Mod2MapIndex,
            "Mod3": Xlib.X.Mod3MapIndex,
            "Mod4": Xlib.X.Mod4MapIndex,
            "Mod5": Xlib.X.Mod5MapIndex,
            "AltGr": Xlib.X.Mod5MapIndex,
        }

        if mod_name in mods_to_indexes_x11:

            mods = state.display.get_modifier_mapping()
            first_keycode = mods[mods_to_indexes_x11[mod_name]][0]
            if first_keycode:
                keysym = state.display.keycode_to_keysym(first_keycode, 0)
                for key in Xlib.XK.__dict__:
                    if key.startswith("XK") and Xlib.XK.__dict__[key] == keysym:
                        return key[3:]
        return mod_to_specific_keysym_name[mod_name]
    elif state.keyboard_state:

        keymap = state.keyboard_state.get_keymap()
        num_mods = keymap.num_mods()

        for keycode in keymap:
            keyboard_state_clean = keymap.state_new()
            key_state = keyboard_state_clean.update_key(keycode, xkb.KeyDirection.XKB_KEY_DOWN)

            key_layouts_count = keymap.num_layouts_for_key(keycode)
            for layout in range(key_layouts_count):

                if state.layout_index is not None:
                    layout_is_active = state.layout_index % key_layouts_count == layout
                else:
                    layout_is_active = state.keyboard_state.layout_index_is_active(layout, xkb.StateComponent.XKB_STATE_LAYOUT_EFFECTIVE)

                if layout_is_active:
                    for mod_index in range(0, num_mods):

                        is_key_mod = key_state & xkb.StateComponent.XKB_STATE_MODS_DEPRESSED
                        if is_key_mod:

                            is_mod_active = keyboard_state_clean.mod_index_is_active(mod_index, xkb.StateComponent.XKB_STATE_MODS_DEPRESSED)
                            if is_mod_active:
                                if keymap.mod_get_name(mod_index) == mod_name:

                                    keysyms = keymap.key_get_syms_by_level(keycode, layout, 0)

                                    if len(keysyms) != 1:
                                        continue

                                    keysym_name = xkb.keysym_get_name(keysyms[0])
                                    #log.info(mod_name)
                                    #log.info(keycode)
                                    #log.info(keysym_name)
                                    return keysym_name

        return mod_to_specific_keysym_name[mod_name]
    else:
        return mod_to_specific_keysym_name[mod_name]


# default are for unicode shortcuts + is loaded layout during start (BackSpace, Return - enter, asterisk, minus etc. can be found using xev)
def set_defaults_keysym_name_associated_to_evdev_key_reflecting_current_layout():
    state.keysym_name_associated_to_evdev_key_reflecting_current_layout = {
         # unicode shortcut - for hex value
        '0': '',
        '1': '',
        '2': '',
        '3': '',
        '4': '',
        '5': '',
        '6': '',
        '7': '',
        '8': '',
        '9': '',
        'a': '',
        'b': '',
        'c': '',
        'd': '',
        'e': '',
        'f': '',
        # unicode shortcut - start sequence
        mod_name_to_specific_keysym_name('Shift'): '',
        mod_name_to_specific_keysym_name('Control'): '',
        # possible co-activator key (together with Shift and Control above)
        mod_name_to_specific_keysym_name('Alt'): '',
        'u': '',
        # unicode shortcut - end sequence
        'space': ''
    }


def get_keysym_name_associated_to_evdev_key_reflecting_current_layout():
    # lazy initialization because of loading modifiers inside Shift & Control
    if not state.keysym_name_associated_to_evdev_key_reflecting_current_layout:
        set_defaults_keysym_name_associated_to_evdev_key_reflecting_current_layout()

    return state.keysym_name_associated_to_evdev_key_reflecting_current_layout


def set_evdev_key_for_char(char, evdev_key):
    # lazy initialization because of loading modifiers inside Shift & Control
    if not state.keysym_name_associated_to_evdev_key_reflecting_current_layout:
        set_defaults_keysym_name_associated_to_evdev_key_reflecting_current_layout()

    state.keysym_name_associated_to_evdev_key_reflecting_current_layout[char] = evdev_key


def load_evdev_keys_for_coactivator_modifiers(coactivator_keys):
    if not coactivator_keys:
        return

    # Replaced when complete: the keyboard listener reads it meanwhile.
    found = set()
    for coactivator_key_name in coactivator_keys:

        try:
            coactivator_keysym_name = mod_name_to_specific_keysym_name(coactivator_key_name)
            coactivator_evdev_key = get_keysym_name_associated_to_evdev_key_reflecting_current_layout()[coactivator_keysym_name]
        except KeyError:
            log.warning("Unknown co-activator key %r; use Control, Shift or Alt", coactivator_key_name)
            continue
        found.add(coactivator_evdev_key)
    state.coactivator_modifiers = found

    log.debug("Loaded co-activator modifiers succesfully")


def are_modifier_keys_pressed(modifier_names):

    if not modifier_names:
        return True

    # wayland
    if state.keyboard_state:

        try:
            for modifier_name in modifier_names:
                modifier_keysym_name = mod_name_to_specific_keysym_name(modifier_name)
                modifier_evdev_key = load_evdev_key_for_wayland(modifier_keysym_name, state.keyboard_state)
                if modifier_evdev_key not in state.active_modifiers:
                    log.debug("Modifier %s not pressed (evdev)", modifier_name)
                    return False
        except Exception:
            log.exception("Cannot check the co-activator keys")

    # x11
    if state.xkb_conn and X11_LIBS_AVAILABLE:

        X11_MODIFIER_INDEX = {
            "Shift": 0,
            "Control": 2,
            "Alt": 3
        }

        try:
            reply = state.xkb_conn(xcffib.xkb.key).GetState(
                xcffib.xkb.ID.UseCoreKbd
            ).reply()

            active_mods = reply.mods

            for modifier_name in modifier_names:
                idx = X11_MODIFIER_INDEX.get(modifier_name)
                if idx is not None and not (active_mods & (1 << idx)):
                    log.debug("Modifier %s not pressed (xcffib)", modifier_name)
                    return False

        except Exception as e:
            log.exception(f"Failed to get X11 modifier state via XKB: {e}")

    log.debug("All modifier keys pressed: %s", modifier_names)

    return True


def load_evdev_key_for_wayland(char, keyboard_state):
    keysym = xkb.keysym_from_name(char)

    keymap = keyboard_state.get_keymap()
    num_mods = keymap.num_mods()

    for keycode in keymap:

        key_layouts_count = keymap.num_layouts_for_key(keycode)
        for layout in range(key_layouts_count):

            num_levels = keymap.num_levels_for_key(keycode, layout)

            for level in range(0, num_levels):
                mod_masks_for_level = keymap.key_get_mods_for_level(keycode, layout, level)

                if len(mod_masks_for_level) < 1:
                    continue

                keysyms = keymap.key_get_syms_by_level(keycode, layout, level)

                if len(keysyms) != 1 or keysyms[0] != keysym:
                    continue

                for mod_mask_index in range(0, len(mod_masks_for_level)):

                    mod_evdev_keys = []
                    for mod_index in range(0, num_mods):

                        if (mod_masks_for_level[mod_mask_index] & (1 << mod_index) == 0):
                            continue

                        mod_name = keymap.mod_get_name(mod_index)

                        mod_as_evdev_key = load_evdev_key_for_wayland(mod_name_to_specific_keysym_name(mod_name), keyboard_state)
                        mod_evdev_keys.append(mod_as_evdev_key)

                        if not mod_as_evdev_key:
                            continue

                    if len(mod_evdev_keys) > 0:
                        key = mod_evdev_keys + [EV_KEY.codes[int(keycode - 8)]]
                    else:
                        key = EV_KEY.codes[int(keycode - 8)]


                    if state.layout_index is not None:
                        layout_is_active = state.layout_index % key_layouts_count == layout
                    else:
                        layout_is_active = keyboard_state.layout_index_is_active(layout, xkb.StateComponent.XKB_STATE_LAYOUT_EFFECTIVE)

                    virtual_device.enable_key(key)

                    if layout_is_active:
                        set_evdev_key_for_char(char, key)
                        return key


def use_characters(table):
    """Shortcuts from now on press the keys of this keymap; the virtual keyboard needs them."""
    state.character_keys = table
    virtual_device.enable_config_macro_capabilities()


def wl_load_keymap_state():
    log.debug("Wayland will try to load keymap")

    enabled_keys = len(state.enabled_evdev_keys)

    for char in get_keysym_name_associated_to_evdev_key_reflecting_current_layout().copy():
        load_evdev_key_for_wayland(char, state.keyboard_state)
    use_characters(characters.table_from_keymap(state.keyboard_state.get_keymap(), state.layout_index or 0))

    # one or more changed to something not enabled yet to send using udev device? -> udev device has to be re-created
    # (at the start there is none yet)
    if len(state.enabled_evdev_keys) > enabled_keys and state.udev:
        virtual_device.reset_udev_device()

    state.keymap_loaded = True

    log.debug("Wayland loaded keymap succesfully")
    log.debug(get_keysym_name_associated_to_evdev_key_reflecting_current_layout())

    load_evdev_keys_for_coactivator_modifiers(state.coactivator_keys)


def wl_keyboard_keymap_handler(keyboard, format_, fd, size):
    try:
        keymap_data = mmap.mmap(
           fd, size, prot=mmap.PROT_READ, flags=mmap.MAP_PRIVATE
        )
    finally:
        # The compositor's descriptor is ours to close; the mapping stays.
        os.close(fd)
    xkb_context = xkb.Context()
    keymap = xkb_context.keymap_new_from_buffer(keymap_data, length=size - 1)
    keymap_data.close()

    state.keyboard_state = keymap.state_new()
    state.keymap_from_names = False

    wl_load_keymap_state()


def wl_seat_capabilities_handler(seat, capabilities):
  # Asked for a keyboard it does not have, mutter 51 crashes and ends the session.
  if not capabilities & WlSeat.capability.keyboard:
    state.wayland_keyboards[seat] = None
  elif state.wayland_keyboards.get(seat) is None:
    keyboard = seat.get_keyboard()
    keyboard.dispatcher["keymap"] = wl_keyboard_keymap_handler
    state.wayland_keyboards[seat] = keyboard


def wl_registry_handler(registry, id_, interface, version):
  log.debug(registry)
  log.debug(id_)
  log.debug(interface)
  log.debug(version)
  if interface == "wl_seat":
    seat = registry.bind(id_, WlSeat, version)
    state.wayland_keyboards[seat] = None
    seat.dispatcher["capabilities"] = wl_seat_capabilities_handler


def load_keymap_listener_wayland():
    try:
        state.display_wayland = Display(state.display_wayland_var)
        state.display_wayland.connect()
        registry = state.display_wayland.get_registry()
        registry.dispatcher["global"] = wl_registry_handler
        state.display_wayland.dispatch(block=True)
        state.display_wayland.roundtrip()

        while not state.stop_threads and state.display_wayland.dispatch(block=True) != -1:
            pass
    except Exception:
        if state.stop_threads:
            return
        if not state.keymap_loaded:
            log.exception("Wayland load keymap listener error, the keyboard layout comes from the desktop settings")
            load_keymap_from_rule_names()
            return
        log.exception("Wayland load keymap listener error. Exiting")
        os.kill(os.getpid(), signal.SIGUSR1)


def wait_for_wayland():
    """The driver started before the compositor (default.target, sway without a
    session manager): take its keymap as soon as it answers."""
    while not state.stop_threads:
        sleep(2)
        try:
            probe = Display(state.display_wayland_var)
            probe.connect()
            probe.disconnect()
        except Exception:
            continue
        log.info("The Wayland compositor is there now, using its keyboard layout")
        load_keymap_listener_wayland()
        return


def load_keymap_from_rule_names():
    """Wayland without pywayland: compile the keymap from the layouts the
    desktop is set to (GNOME input sources, localectl, XKB_DEFAULT_*)."""
    names, source = keyboard_layout.rule_names()
    context = xkb.Context(no_environment_names=True)
    try:
        keymap = context.keymap_new_from_names(**names)
    except xkb.XKBKeymapCreationFailure:
        log.warning("Keyboard layout %s from %s does not compile, using %s", names, source, keyboard_layout.FALLBACK)
        names, source = dict(keyboard_layout.FALLBACK), "default"
        keymap = context.keymap_new_from_names(**names)
    log.info("Keyboard layout %s from %s", names, source)

    state.keyboard_state = keymap.state_new()
    state.keymap_from_names = True

    wl_load_keymap_state()


def wait_for_keymap():
    """Until a listener has loaded the keymap; the desktop's settings give one if it takes too long."""
    deadline = monotonic() + KEYMAP_WAIT_SECONDS
    while not state.keymap_loaded:
        if monotonic() > deadline:
            log.warning("No keymap from the compositor, the keyboard layout comes from the desktop settings")
            load_keymap_from_rule_names()
            return
        sleep(0.5)


def load_evdev_key_for_x11(char):
    keysym = Xlib.XK.string_to_keysym(char)

    if keysym == 0:
      return

    keycode = state.display.keysym_to_keycode(keysym)
    key = EV_KEY.codes[int(keycode) - 8]

    # bare
    if state.display.keycode_to_keysym(keycode, 0) == keysym:
      pass
    # shift
    elif state.display.keycode_to_keysym(keycode, 1) == keysym:
      key = [load_evdev_key_for_x11(mod_name_to_specific_keysym_name('Shift')), key]
    # altgr
    elif state.display.keycode_to_keysym(keycode, 2) == keysym:
      key = [load_evdev_key_for_x11(mod_name_to_specific_keysym_name('AltGr')), key]
    # shift altgr
    elif state.display.keycode_to_keysym(keycode, 3) == keysym:
      key = [load_evdev_key_for_x11(mod_name_to_specific_keysym_name('Shift')), load_evdev_key_for_x11(mod_name_to_specific_keysym_name('AltGr')), key]

    set_evdev_key_for_char(char, key)

    virtual_device.enable_key(key)

    return key


def load_evdev_keys_for_x11():
  log.debug("X11 will try to load keymap")

  enabled_keys_count = len(state.enabled_evdev_keys)

  for char in get_keysym_name_associated_to_evdev_key_reflecting_current_layout().copy():
    load_evdev_key_for_x11(char)
  use_characters(characters.table_from_x11(state.display))

  # one or more changed to something not enabled yet to send using udev device? -> udev device has to be re-created
  # (at the start there is none yet)
  if len(state.enabled_evdev_keys) > enabled_keys_count and state.udev:
    virtual_device.reset_udev_device()

  state.keymap_loaded = True

  log.debug("X11 loaded keymap succesfully")
  log.debug(get_keysym_name_associated_to_evdev_key_reflecting_current_layout())

  load_evdev_keys_for_coactivator_modifiers(state.coactivator_keys)


def load_keymap_listener_x11():
    try:

      while not state.stop_threads:

        event = state.display.next_event()
        if event.type == Xlib.X.MappingNotify and event.count > 0 and event.request == Xlib.X.MappingKeyboard:

          state.display.refresh_keyboard_mapping(event)
          load_evdev_keys_for_x11()
    except Exception:
      if state.stop_threads:
        return
      log.exception("X11 load keymap listener error. Exiting")
      os.kill(os.getpid(), signal.SIGUSR1)


def follow_layout():
    """Desktops switch layouts without a new keymap, and Wayland tells only the
    focused window: GNOME's settings or KWin tell the one in use. Elsewhere the first counts."""
    if state.xdg_session_type == "wayland" and kwin_script.is_kde():
        keyboard_layout.follow_kwin(use_layout)
    else:
        keyboard_layout.follow_gnome_sources(take_gnome_layout)


def use_layout(index):
    """Shortcuts from now on press the keys of this layout of the Wayland keymap."""
    if index != state.layout_index and state.keyboard_state and not state.stop_threads:
        state.layout_index = index
        wl_load_keymap_state()


def take_gnome_layout(sources, mru_sources, current):
    """Use the layout GNOME has switched to: the input source used last, else number ``current``."""
    if state.stop_threads:
        return
    used = mru_sources[0] if mru_sources and mru_sources[0] in sources else None
    if state.display is not None:
        if used is None and current < len(sources):
            used = sources[current]
            if state.gnome_current_layout is None:
                # The X server started with it.
                state.gnome_current_layout = xkb_layout(used)
        if used is not None:
            set_x11_layout(xkb_layout(used))
        return

    sources_changed = state.gnome_sources not in (None, sources)
    state.gnome_sources = sources
    if sources_changed and state.keymap_from_names:
        load_keymap_from_rule_names()
    if used is not None:
        use_layout(sources.index(used))


def xkb_layout(source):
    """"de" of the input source ("xkb", "de+nodeadkeys")."""
    return source[1].split("+")[0]


def set_x11_layout(layout):
    if layout == state.gnome_current_layout:
        return
    try:
        subprocess.call(['setxkbmap', layout, '-display', state.display_var])
        state.gnome_current_layout = layout
    except Exception:
        log.exception('setxkbmap set failed')


def listen_keyboard_events():
    """Follow Ctrl, Shift, Alt and the co-activator keys on every keyboard, also on
    one that comes later. Never grabs a keyboard."""
    log.info("Listening to keyboard events...")

    # Event node -> (file, Device, the followed keys held on it).
    opened = {}
    # What is wrong with the nodes that did not open, to log it once.
    problems = {}
    search_at = 0
    while not state.stop_threads:
        now = monotonic()
        if now >= search_at:
            search_at = now + KEYBOARD_SEARCH_SECONDS
            open_new_keyboards(opened, problems)
        files = [handle for handle, _keyboard, _held in opened.values()]
        # Without a file this only waits.
        readable, _, _ = select.select(files, [], [], KEYBOARD_SEARCH_SECONDS)
        if not readable:
            continue
        for node, (handle, keyboard, held) in list(opened.items()):
            if handle not in readable:
                continue
            try:
                follow_keyboard(keyboard, held)
            except Exception as e:
                # Unplugged: nobody tells about the release of its keys any more.
                log.info("Keyboard %s is gone: %s", node, e)
                handle.close()
                del opened[node]
        # Replaced, never changed: other threads read it.
        state.active_modifiers = frozenset(key for _handle, _keyboard, held in opened.values() for key in held)
        log.debug("Active modifiers: %s", set(state.active_modifiers))

    state.active_modifiers = frozenset()


def open_new_keyboards(opened, problems):
    try:
        present = keyboard_nodes(input_devices_text())
    except OSError:
        return
    if not present and "" not in problems:
        problems[""] = "none"
        log.info("No keyboard; Ctrl/Shift/Alt variants of functions need one")
    for node, name in present.items():
        if node in opened:
            continue
        handle = None
        try:
            handle = open('/dev/input/' + node, 'rb')
            os.set_blocking(handle.fileno(), False)
            opened[node] = (handle, Device(handle), set())
            problems.pop(node, None)
            log.info('Set keyboard id %s from "%s"', node.removeprefix("event"), name)
        except Exception as e:
            if handle is not None:
                handle.close()
            if problems.get(node) != str(e):
                problems[node] = str(e)
                log.error(f"Error opening the keyboard device: {e}")


def follow_keyboard(keyboard, held):
    """Read what a keyboard sent into its ``held`` keys; raises when it is gone."""
    def note(event):
        if event.type != EV_KEY:
            return
        if event.value == 0:
            held.discard(event.code)
        elif event.value == 1 and (event.code in state.modifiers or event.code in state.coactivator_modifiers):
            held.add(event.code)

    dropped = True
    while dropped:
        dropped = False
        try:
            for event in keyboard.events():
                note(event)
        except device.EventsDroppedException:
            # A plain sync tells what changed and ends (with force=True it starts
            # again on every call and never does).
            for event in keyboard.sync():
                note(event)
            dropped = True
